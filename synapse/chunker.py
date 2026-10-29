import hashlib
import os
import re
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel

IGNORED_DIRS = {
    ".git",
    "node_modules",
    "target",
    ".opencode",
    "dist",
    "build",
    "__pycache__",
    ".venv",
    "venv",
    ".cache",
    ".idea",
    ".vscode",
}

EXTENSIONS_MAP = {
    ".py": "python",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".kt": "kotlin",
    ".sql": "sql",
    ".sh": "bash",
    ".md": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".json": "json",
}


class CodeChunk(BaseModel):
    chunk_id: str
    file_path: str
    rel_path: str
    language: str
    start_line: int
    end_line: int
    symbol_name: Optional[str] = None
    content: str


def compute_chunk_id(rel_path: str, start_line: int, content: str) -> str:
    raw = f"{rel_path}:{start_line}:{content}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def is_binary_file(filepath: Path) -> bool:
    if not filepath.is_file():
        return True
    try:
        with open(filepath, "rb") as f:
            chunk = f.read(1024)
            if not chunk:
                return False
            if b"\x00" in chunk:
                return True
            try:
                chunk.decode("utf-8")
                return False
            except UnicodeDecodeError:
                for trim in range(1, 4):
                    if len(chunk) > trim:
                        try:
                            chunk[:-trim].decode("utf-8")
                            return False
                        except UnicodeDecodeError:
                            continue
                return True
    except Exception:
        return True


def discover_files(root_dir: str) -> List[Path]:
    root = Path(root_dir).resolve()
    discovered = []

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune ignored directories in-place
        dirnames[:] = [
            d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")
        ]

        for filename in filenames:
            ext = Path(filename).suffix.lower()
            if ext in EXTENSIONS_MAP:
                full_path = Path(dirpath) / filename
                if not full_path.is_file():
                    continue
                if not is_binary_file(full_path):
                    discovered.append(full_path)

    return sorted(discovered)


def chunk_file(
    filepath: Path,
    base_dir: Optional[Path] = None,
    max_lines: int = 40,
    overlap: int = 5,
) -> List[CodeChunk]:
    if not filepath.is_file():
        return []

    # Defensive bounds clamping
    max_lines = max(1, max_lines)
    overlap = min(max(0, overlap), max_lines - 1)

    if base_dir is None:
        base_dir = filepath.parent

    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception:
        return []

    if not lines:
        return []

    rel_path = str(
        filepath.relative_to(base_dir)
        if filepath.is_relative_to(base_dir)
        else filepath.name
    )
    language = EXTENSIONS_MAP.get(filepath.suffix.lower(), "text")

    chunks = []
    total_lines = len(lines)
    idx = 0
    step = max(1, max_lines - overlap)

    symbol_pattern = re.compile(
        r"^\s*(?:(?:export|default|pub(?:\([^)]+\))?|async|declare|static|public|private|protected)\s+)*(?:def|class|function|fn|func|fun|interface)\s+(?:\([^)]+\)\s+)?([A-Za-z0-9_]+)"
    )

    while idx < total_lines:
        end_idx = min(idx + max_lines, total_lines)
        chunk_lines = lines[idx:end_idx]
        chunk_content = "".join(chunk_lines).strip()

        if chunk_content:
            start_line = idx + 1
            end_line = end_idx

            symbol_name = None
            for l in chunk_lines:
                match = symbol_pattern.search(l)
                if match:
                    symbol_name = match.group(1)
                    break

            cid = compute_chunk_id(rel_path, start_line, chunk_content)
            chunks.append(
                CodeChunk(
                    chunk_id=cid,
                    file_path=str(filepath.resolve()),
                    rel_path=rel_path,
                    language=language,
                    start_line=start_line,
                    end_line=end_line,
                    symbol_name=symbol_name,
                    content=chunk_content,
                )
            )

        if end_idx >= total_lines:
            break
        idx += step

    return chunks
