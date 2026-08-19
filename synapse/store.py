import json
import sqlite3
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
        if db_path is None:
            db_dir = Path.home() / ".local" / "share" / "synapse"
            db_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = str(db_dir / "index.db")
        else:
            self.db_path = db_path
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        self._init_db()

    def _get_conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._get_conn() as conn:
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
            conn.commit()

    def save_chunks(self, chunks: List[CodeChunk]):
        with self._get_conn() as conn:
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
            conn.commit()

    def search(self, query: str, limit: int = 5) -> List[SearchResult]:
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
            conn.execute("DELETE FROM chunks")
            conn.commit()
