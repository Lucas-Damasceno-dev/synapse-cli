import concurrent.futures
import os
from pathlib import Path
from synapse.chunker import CodeChunk
from synapse.store import VectorStore


def test_zero_fd_leak_on_repeated_operations(tmp_path):
    db_file = tmp_path / "fd_test.db"
    store = VectorStore(str(db_file))

    chunk = CodeChunk(
        chunk_id="chk1",
        file_path="/app/test.py",
        rel_path="test.py",
        language="python",
        start_line=1,
        end_line=10,
        symbol_name="hello",
        content="def hello(): pass",
    )
    store.save_chunks([chunk])

    fd_dir = Path("/proc/self/fd")
    if not fd_dir.exists():
        # Fallback if /proc is not mounted
        for _ in range(50):
            store.get_stats()
            store.search("hello", limit=5)
        return

    # Baseline FDs
    initial_fds = len(os.listdir(fd_dir))

    # Run 60 consecutive DB operations
    for _ in range(60):
        store.get_stats()
        store.search("hello", limit=5)

    final_fds = len(os.listdir(fd_dir))

    # No connections leaked
    assert final_fds <= initial_fds + 1


def test_concurrent_read_write_stress(tmp_path):
    db_file = tmp_path / "concurrent_stress.db"
    store = VectorStore(str(db_file))

    def write_worker(worker_id: int):
        worker_store = VectorStore(str(db_file))
        chunks = [
            CodeChunk(
                chunk_id=f"worker_{worker_id}_{i}",
                file_path=f"/app/worker_{worker_id}.py",
                rel_path=f"worker_{worker_id}.py",
                language="python",
                start_line=i * 10 + 1,
                end_line=(i + 1) * 10,
                symbol_name=f"worker_func_{worker_id}_{i}",
                content=f"def worker_func_{worker_id}_{i}(): return {i}",
            )
            for i in range(5)
        ]
        worker_store.save_chunks(chunks)

    def read_worker(worker_id: int):
        worker_store = VectorStore(str(db_file))
        res = worker_store.search(f"worker_func_{worker_id}", limit=3)
        worker_store.get_stats()
        return len(res)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = []
        for w in range(20):
            futures.append(executor.submit(write_worker, w))
            futures.append(executor.submit(read_worker, w))

        for f in concurrent.futures.as_completed(futures):
            # Must raise no sqlite3.OperationalError or locks
            f.result()

    stats = store.get_stats()
    assert stats["total_chunks"] == 20 * 5
    assert stats["total_files"] == 20


def test_in_memory_persistence():
    store = VectorStore(":memory:")
    chunk = CodeChunk(
        chunk_id="mem1",
        file_path="/mem/app.py",
        rel_path="app.py",
        language="python",
        start_line=1,
        end_line=5,
        symbol_name="mem_test",
        content="def mem_test(): return True",
    )
    store.save_chunks([chunk])

    # In-memory database must retain table and data across separate method calls
    stats = store.get_stats()
    assert stats["total_chunks"] == 1
    assert stats["total_files"] == 1

    results = store.search("mem_test")
    assert len(results) == 1
    assert results[0].chunk.symbol_name == "mem_test"

    store.close()
