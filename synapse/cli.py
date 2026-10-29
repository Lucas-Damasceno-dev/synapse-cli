import os
import sys
from pathlib import Path
from typing import Optional
import typer
from rich.progress import (
    Progress,
    SpinnerColumn,
    TextColumn,
    BarColumn,
    TaskProgressColumn,
)
from synapse.chunker import chunk_file, discover_files
from synapse.store import VectorStore
from synapse.ui import console, render_codemap, render_search_results, render_stats

app = typer.Typer(
    name="synapse",
    help="Offline Semantic Code Search and Workspace Mapper",
    add_completion=False,
)


@app.command()
def index(
    path: str = typer.Argument(".", help="Path to workspace or directory to index"),
    db_path: Optional[str] = typer.Option(
        None, "--db", help="Custom SQLite database path"
    ),
):
    """Index code files in the specified directory."""
    root = Path(path).resolve()
    if not root.exists():
        console.print(f"[red]Error: Path {root} does not exist.[/red]")
        raise typer.Exit(1)

    console.print(f"[bold cyan]🔍 Scanning workspace:[/bold cyan] {root}")
    files = discover_files(str(root))
    store = VectorStore(db_path)

    if not files:
        store.prune_stale_files(str(root), [])
        console.print("[yellow]No source files found to index.[/yellow]")
        raise typer.Exit(0)

    all_chunks = []
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task(f"Indexing {len(files)} files...", total=len(files))

        for f in files:
            chunks = chunk_file(f, base_dir=root)
            all_chunks.extend(chunks)
            progress.advance(task)

    scanned_file_paths = [str(f.resolve()) for f in files]
    store.save_chunks(all_chunks, scanned_files=scanned_file_paths)
    store.prune_stale_files(str(root), scanned_file_paths)
    console.print(
        f"[bold green]✓ Successfully indexed {len(all_chunks)} code chunks across {len(files)} files![/bold green]"
    )


@app.command()
def search(
    query: str = typer.Argument(..., help="Natural language or keyword search query"),
    limit: int = typer.Option(5, "--limit", "-n", help="Number of results to return"),
    db_path: Optional[str] = typer.Option(
        None, "--db", help="Custom SQLite database path"
    ),
):
    """Search indexed code semantically by natural language or keywords."""
    store = VectorStore(db_path)
    results = store.search(query, limit=limit)
    render_search_results(query, results)


@app.command()
def status(
    db_path: Optional[str] = typer.Option(
        None, "--db", help="Custom SQLite database path"
    ),
):
    """Show index statistics (chunks, files, languages)."""
    store = VectorStore(db_path)
    stats = store.get_stats()
    render_stats(stats)


@app.command()
def map(
    path: str = typer.Argument(".", help="Path to workspace or directory to map"),
):
    """Generate and display hierarchical structure of source code files."""
    root = Path(path).resolve()
    if not root.exists():
        console.print(f"[red]Error: Path {root} does not exist.[/red]")
        raise typer.Exit(1)

    files = discover_files(str(root))
    rel_files = [str(f.relative_to(root)) for f in files]
    render_codemap(root.name, rel_files)


@app.command()
def clear(
    db_path: Optional[str] = typer.Option(
        None, "--db", help="Custom SQLite database path"
    ),
):
    """Clear all indexed chunks from the database."""
    store = VectorStore(db_path)
    store.clear()
    console.print(
        "[bold yellow]✓ Cleared all indexed data from database.[/bold yellow]"
    )


if __name__ == "__main__":
    app()
