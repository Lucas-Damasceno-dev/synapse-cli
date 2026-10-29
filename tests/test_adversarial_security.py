import os
from pathlib import Path
from synapse.chunker import (
    CodeChunk,
    chunk_file,
    discover_files,
    is_binary_file,
)
from synapse.store import SearchResult, VectorStore
from synapse.ui import render_codemap, render_search_results


def test_fifo_named_pipe_protection(tmp_path):
    fifo_path = tmp_path / "blocker.py"
    try:
        os.mkfifo(fifo_path)
    except (AttributeError, OSError):
        return  # Skip if OS does not support mkfifo

    # FIFO must not hang and must be flagged as binary/non-regular
    assert is_binary_file(fifo_path) is True
    assert chunk_file(fifo_path) == []

    discovered = discover_files(str(tmp_path))
    assert fifo_path not in discovered


def test_binary_detection_null_byte(tmp_path):
    bin_file = tmp_path / "payload.bin"
    bin_file.write_bytes(b"hello world\x00corrupted\x01\x02")
    assert is_binary_file(bin_file) is True


def test_utf8_multibyte_boundary_handling(tmp_path):
    text_file = tmp_path / "unicode_border.py"
    # Construct 1022 ASCII bytes followed by 4-byte UTF-8 emoji
    # Byte 1023 and 1024 will be the start of the 4-byte sequence
    emoji = "🚀".encode("utf-8")  # 4 bytes: f0 9f 9a 80
    content = (b"a" * 1022) + emoji + (b"b" * 100)
    text_file.write_bytes(content)

    # Must NOT be falsely detected as binary despite boundary cut
    assert is_binary_file(text_file) is False


def test_symbol_extraction_modern_syntax(tmp_path):
    cases = [
        ("auth.py", "async def authenticate_user(): pass", "authenticate_user"),
        ("api.ts", "export async function fetchUsers() {}", "fetchUsers"),
        ("lib.rs", "pub fn calculate_hash() -> u64 { 0 }", "calculate_hash"),
        ("core.rs", "pub(crate) fn internal_op() {}", "internal_op"),
        ("service.kt", "fun processTransaction() {}", "processTransaction"),
        ("repo.go", "func (r *Repository) FindByID() {}", "FindByID"),
        ("util.go", "func GenerateToken() string { return \"\" }", "GenerateToken"),
    ]

    for fname, code, expected_symbol in cases:
        f = tmp_path / fname
        f.write_text(code, encoding="utf-8")
        chunks = chunk_file(f, base_dir=tmp_path)
        assert len(chunks) == 1, f"Expected 1 chunk for {fname}"
        assert chunks[0].symbol_name == expected_symbol, f"Failed extracting symbol from {fname}: got {chunks[0].symbol_name}"


def test_rich_markup_injection_protection():
    # File paths and queries with unclosed or special Rich markup tags
    res = [
        SearchResult(
            chunk=CodeChunk(
                chunk_id="chk1",
                file_path="/app/routes/[slug]/[id]/page.tsx",
                rel_path="routes/[slug]/[id]/page.tsx",
                language="tsx",
                start_line=1,
                end_line=10,
                symbol_name="[SpecialComponent]",
                content="export default function Page() { return null; }",
            ),
            score=0.95,
        )
    ]

    # Must execute without throwing rich.errors.MarkupError
    render_search_results("[slug]/[id] <unknown_tag>", res)
    render_codemap("root/[dir]", ["routes/[slug]/[id]/page.tsx", "test\\windows\\[file].py"])


def test_defensive_bounds_chunker(tmp_path):
    f = tmp_path / "bounds.py"
    f.write_text("line1\nline2\nline3\nline4\n", encoding="utf-8")

    # Negative max_lines, negative overlap, overlap >= max_lines
    chunks_neg = chunk_file(f, max_lines=-5, overlap=-2)
    assert len(chunks_neg) >= 1

    chunks_overlap = chunk_file(f, max_lines=2, overlap=10)
    assert len(chunks_overlap) >= 1

    # Empty file
    empty_f = tmp_path / "empty.py"
    empty_f.write_text("", encoding="utf-8")
    assert chunk_file(empty_f) == []

    # Non-existent file
    assert chunk_file(tmp_path / "nonexistent.py") == []


def test_defensive_bounds_store_search():
    store = VectorStore(":memory:")
    assert store.search("", limit=5) == []
    assert store.search("   ", limit=5) == []
    assert store.search("test", limit=0) == []
    assert store.search("test", limit=-5) == []
    store.close()


def test_stale_files_pruning_and_workspace_isolation(tmp_path):
    shared_db = str(tmp_path / "shared_index.db")
    store = VectorStore(shared_db)

    ws_a = tmp_path / "workspace_a"
    ws_b = tmp_path / "workspace_b"
    ws_a.mkdir()
    ws_b.mkdir()

    file_a1 = ws_a / "service_a.py"
    file_a2 = ws_a / "obsolete_a.py"
    file_b1 = ws_b / "service_b.py"

    file_a1.write_text("def service_a(): pass\n", encoding="utf-8")
    file_a2.write_text("def obsolete_a(): pass\n", encoding="utf-8")
    file_b1.write_text("def service_b(): pass\n", encoding="utf-8")

    # Index both workspaces into the same shared database
    chunks_a1 = chunk_file(file_a1, base_dir=ws_a)
    chunks_a2 = chunk_file(file_a2, base_dir=ws_a)
    chunks_b1 = chunk_file(file_b1, base_dir=ws_b)

    store.save_chunks(chunks_a1 + chunks_a2, scanned_files=[str(file_a1), str(file_a2)])
    store.save_chunks(chunks_b1, scanned_files=[str(file_b1)])

    stats = store.get_stats()
    assert stats["total_files"] == 3
    assert stats["total_chunks"] == 3

    # Now simulate deleting file_a2 and truncating file_a1 in workspace_a
    file_a2.unlink()
    file_a1.write_text("", encoding="utf-8")

    # Re-scan workspace_a: file_a1 produces 0 chunks; file_a2 is gone
    chunks_a1_updated = chunk_file(file_a1, base_dir=ws_a)
    assert chunks_a1_updated == []

    # Save and prune for workspace_a
    store.save_chunks(chunks_a1_updated, scanned_files=[str(file_a1)])
    pruned_count = store.prune_stale_files(str(ws_a), active_files=[str(file_a1)])

    # Obsolete file a2 was pruned
    assert pruned_count == 1

    # In workspace_a, chunks are 0 (a1 was emptied, a2 deleted)
    res_a = store.search("service_a")
    assert len(res_a) == 0

    # In workspace_b, chunks MUST REMAIN 100% INTACT!
    res_b = store.search("service_b")
    assert len(res_b) == 1
    assert res_b[0].chunk.symbol_name == "service_b"

    final_stats = store.get_stats()
    assert final_stats["total_files"] == 1
    assert final_stats["total_chunks"] == 1


def test_sqlite_parameter_limit_batch_pruning(tmp_path):
    db_file = tmp_path / "batch_prune.db"
    store = VectorStore(str(db_file))
    ws_dir = tmp_path / "large_ws"
    ws_dir.mkdir()

    # Create 1,200 simulated chunks across 1,200 distinct files (> 999 SQLITE limit)
    chunks = []
    for i in range(1200):
        chunks.append(
            CodeChunk(
                chunk_id=f"chk_batch_{i}",
                file_path=str(ws_dir / f"mod_{i}.py"),
                rel_path=f"mod_{i}.py",
                language="python",
                start_line=1,
                end_line=5,
                symbol_name=f"func_{i}",
                content=f"def func_{i}(): pass",
            )
        )

    store.save_chunks(chunks)
    assert store.get_stats()["total_files"] == 1200

    # Prune keeping only the first 50 files
    active = [str(ws_dir / f"mod_{i}.py") for i in range(50)]
    pruned = store.prune_stale_files(str(ws_dir), active_files=active)

    assert pruned == 1150
    assert store.get_stats()["total_files"] == 50
