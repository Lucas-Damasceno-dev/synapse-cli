import tempfile
from synapse.chunker import CodeChunk
from synapse.embeddings import compute_tf_vector, cosine_similarity, tokenize
from synapse.store import VectorStore


def test_tokenize():
    tokens = tokenize("class JwtAuthenticationMiddleware:")
    assert "jwt" in tokens
    assert "authentication" in tokens
    assert "middleware" in tokens


def test_cosine_similarity():
    v1 = compute_tf_vector("jwt token authentication secret")
    v2 = compute_tf_vector("jwt token verification")
    v3 = compute_tf_vector("database postgres connection sql")

    score_match = cosine_similarity(v1, v2)
    score_unrelated = cosine_similarity(v1, v3)

    assert score_match > 0.3
    assert score_unrelated < 0.1


def test_vector_store_crud(tmp_path):
    db_file = tmp_path / "test_index.db"
    store = VectorStore(str(db_file))

    chunks = [
        CodeChunk(
            chunk_id="chunk1",
            file_path="/app/auth.py",
            rel_path="auth.py",
            language="python",
            start_line=1,
            end_line=20,
            symbol_name="verify_jwt",
            content="def verify_jwt(token: str): return decode(token)",
        ),
        CodeChunk(
            chunk_id="chunk2",
            file_path="/app/db.py",
            rel_path="db.py",
            language="python",
            start_line=1,
            end_line=15,
            symbol_name="get_db_pool",
            content="def get_db_pool(): return create_pool()",
        ),
    ]

    store.save_chunks(chunks)
    stats = store.get_stats()
    assert stats["total_chunks"] == 2
    assert stats["total_files"] == 2

    results = store.search("jwt token verification", limit=2)
    assert len(results) >= 1
    assert results[0].chunk.symbol_name == "verify_jwt"
