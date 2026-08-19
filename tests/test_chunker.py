from pathlib import Path
from synapse.chunker import chunk_file, discover_files, compute_chunk_id


def test_compute_chunk_id():
    cid1 = compute_chunk_id("app/main.py", 1, "def test(): pass")
    cid2 = compute_chunk_id("app/main.py", 1, "def test(): pass")
    assert cid1 == cid2
    assert len(cid1) == 16


def test_chunk_file_python(tmp_path):
    py_file = tmp_path / "service.py"
    code = """import os

class AuthService:
    def __init__(self, secret: str):
        self.secret = secret

    def verify_token(self, token: str) -> bool:
        return token == self.secret
"""
    py_file.write_text(code, encoding="utf-8")
    chunks = chunk_file(py_file, base_dir=tmp_path)

    assert len(chunks) >= 1
    assert chunks[0].language == "python"
    assert chunks[0].symbol_name == "AuthService"
    assert "class AuthService" in chunks[0].content


def test_discover_files(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "node_modules").mkdir()

    (tmp_path / "src" / "main.rs").write_text("fn main() {}", encoding="utf-8")
    (tmp_path / "node_modules" / "pkg.js").write_text(
        "console.log('ignore')", encoding="utf-8"
    )

    discovered = discover_files(str(tmp_path))
    assert len(discovered) == 1
    assert discovered[0].name == "main.rs"
