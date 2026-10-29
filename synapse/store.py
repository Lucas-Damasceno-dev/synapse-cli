import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from synapse.chunker import CodeChunk
from synapse.embeddings import compute_tf_vector, cosine_similarity, tokenize


class SearchResult:
    def __init__(self, chunk: CodeChunk, score: float):
        self.chunk = chunk
        self.score = score


class VectorStore:
    def __init__(self, db_path: Optional[str] = None):
        self._mem_conn: Optional[sqlite3.Connection] = None
        if db_path is None:
            db_dir = Path.home() / ".local" / "share" / "synapse"
            db_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = str(db_dir / "index.db")
        else:
            self.db_path = db_path
            if self.db_path != ":memory:":
                Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._init_db()

    def _configure_conn(self, conn: sqlite3.Connection):
        conn.execute("PRAGMA busy_timeout = 30000;")
        if self.db_path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")

    @contextmanager
    def _get_conn(self):
        if self.db_path == ":memory:":
            if self._mem_conn is None:
                self._mem_conn = sqlite3.connect(
                    ":memory:", timeout=30.0, check_same_thread=False
                )
                self._configure_conn(self._mem_conn)
            yield self._mem_conn
        else:
            conn = sqlite3.connect(
                self.db_path, timeout=30.0, check_same_thread=False
            )
            try:
                self._configure_conn(conn)
                yield conn
            finally:
                conn.close()

    def close(self):
        if self._mem_conn is not None:
            self._mem_conn.close()
            self._mem_conn = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def _init_db(self):
        with self._get_conn() as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS chunks (
                        chunk_id TEXT PRIMARY KEY,
                        file_path TEXT,
                        rel_path TEXT,
                        language TEXT,
                        start_line INTEGER,
                        end_line INTEGER,
                        symbol_name TEXT,
                        content TEXT,
                        vector_json TEXT,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_rel_path ON chunks(rel_path)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_symbol ON chunks(symbol_name)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_file_path ON chunks(file_path)")

    def save_chunks(self, chunks: List[CodeChunk], scanned_files: Optional[List[str]] = None):
        with self._get_conn() as conn:
            with conn:
                files_to_purge = set()
                if scanned_files is not None:
                    for f in scanned_files:
                        files_to_purge.add(str(f))
                        try:
                            files_to_purge.add(str(Path(f).resolve()))
                        except Exception:
                            pass
                else:
                    for chunk in chunks:
                        files_to_purge.add(chunk.file_path)

                if files_to_purge:
                    conn.executemany(
                        "DELETE FROM chunks WHERE file_path = ?",
                        [(f,) for f in files_to_purge],
                    )

                for chunk in chunks:
                    vec = compute_tf_vector(
                        f"{chunk.symbol_name or ''} {chunk.rel_path} {chunk.content}"
                    )
                    vec_json = json.dumps(vec)

                    conn.execute(
                        """
                        INSERT OR REPLACE INTO chunks
                        (chunk_id, file_path, rel_path, language, start_line, end_line, symbol_name, content, vector_json)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            chunk.chunk_id,
                            chunk.file_path,
                            chunk.rel_path,
                            chunk.language,
                            chunk.start_line,
                            chunk.end_line,
                            chunk.symbol_name,
                            chunk.content,
                            vec_json,
                        ),
                    )

    def prune_stale_files(self, root_dir: str, active_files: List[str]) -> int:
        resolved_root = str(Path(root_dir).resolve())
        active_set = set()
        for f in active_files:
            active_set.add(str(f))
            try:
                active_set.add(str(Path(f).resolve()))
            except Exception:
                pass

        with self._get_conn() as conn:
            cursor = conn.execute(
                "SELECT DISTINCT file_path FROM chunks WHERE file_path = ? OR file_path LIKE ? OR file_path LIKE ?",
                (resolved_root, f"{resolved_root}/%", f"{resolved_root}\\%"),
            )
            db_files = {row[0] for row in cursor.fetchall()}

            stale_files = {f for f in db_files if f not in active_set and str(Path(f).resolve()) not in active_set}
            if not stale_files:
                return 0

            with conn:
                conn.executemany(
                    "DELETE FROM chunks WHERE file_path = ?",
                    [(f,) for f in stale_files],
                )
            return len(stale_files)

    def search(self, query: str, limit: int = 5) -> List[SearchResult]:
        if not query or not query.strip() or limit <= 0:
            return []

        q_vec = compute_tf_vector(query)
        q_tokens = set(tokenize(query))

        with self._get_conn() as conn:
            cursor = conn.execute(
                """
                SELECT chunk_id, file_path, rel_path, language, start_line, end_line, symbol_name, content, vector_json
                FROM chunks
                """
            )
            rows = cursor.fetchall()

        scored: List[Tuple[float, CodeChunk]] = []

        for r in rows:
            chunk = CodeChunk(
                chunk_id=r[0],
                file_path=r[1],
                rel_path=r[2],
                language=r[3],
                start_line=r[4],
                end_line=r[5],
                symbol_name=r[6],
                content=r[7],
            )
            vec = json.loads(r[8]) if r[8] else {}

            score = cosine_similarity(q_vec, vec)

            # Boost if symbol or file name contains query token
            if chunk.symbol_name and any(
                tok in chunk.symbol_name.lower() for tok in q_tokens
            ):
                score += 0.25

            if any(tok in chunk.rel_path.lower() for tok in q_tokens):
                score += 0.15

            if score > 0.01:
                scored.append((score, chunk))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [SearchResult(chunk=c, score=s) for s, c in scored[:limit]]

    def get_stats(self) -> Dict[str, int]:
        with self._get_conn() as conn:
            total_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            total_files = conn.execute(
                "SELECT COUNT(DISTINCT file_path) FROM chunks"
            ).fetchone()[0]
            languages = conn.execute(
                "SELECT COUNT(DISTINCT language) FROM chunks"
            ).fetchone()[0]
        return {
            "total_chunks": total_chunks,
            "total_files": total_files,
            "languages": languages,
        }

    def clear(self):
        with self._get_conn() as conn:
            with conn:
                conn.execute("DELETE FROM chunks")
