from typer.testing import CliRunner
from synapse.cli import app

runner = CliRunner()


def test_cli_help():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Offline Semantic Code Search" in result.stdout


def test_cli_index_and_search(tmp_path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    code_file = src_dir / "auth.py"
    code_file.write_text(
        "def jwt_authenticator(token: str): return True\n", encoding="utf-8"
    )

    db_path = str(tmp_path / "test.db")

    # 1. Index
    res_idx = runner.invoke(app, ["index", str(src_dir), "--db", db_path])
    assert res_idx.exit_code == 0

    # 2. Status
    res_status = runner.invoke(app, ["status", "--db", db_path])
    assert res_status.exit_code == 0
    assert "Total Chunks" in res_status.stdout

    # 3. Search
    res_search = runner.invoke(app, ["search", "jwt authenticator", "--db", db_path])
    assert res_search.exit_code == 0
    assert "jwt_authenticator" in res_search.stdout
