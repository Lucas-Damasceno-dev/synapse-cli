from typing import Dict, List
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table
from rich.tree import Tree
from synapse.store import SearchResult

console = Console()


def render_search_results(query: str, results: List[SearchResult]):
    if not results:
        console.print(
            f"[yellow]No relevant code chunks found for query: '{query}'[/yellow]"
        )
        return

    console.print(
        f"\n[bold green]✓ Found {len(results)} matches for query:[/bold green] [bold cyan]'{query}'[/bold cyan]\n"
    )

    for i, res in enumerate(results, start=1):
        chunk = res.chunk
        score_pct = int(min(1.0, res.score) * 100)

        header = f"[bold cyan]#{i}[/bold cyan] [bold white]{chunk.rel_path}[/bold white]:{chunk.start_line}-{chunk.end_line}"
        if chunk.symbol_name:
            header += f" │ [bold magenta]{chunk.symbol_name}[/bold magenta]"
        header += f" │ [bold yellow]Relevance: {score_pct}%[/bold yellow]"

        syntax = Syntax(
            chunk.content,
            chunk.language,
            theme="monokai",
            line_numbers=True,
            start_line=chunk.start_line,
        )

        console.print(Panel(syntax, title=header, border_style="cyan", padding=(0, 1)))


def render_stats(stats: Dict[str, int]):
    table = Table(
        title="[bold cyan]Synapse Index Status[/bold cyan]", border_style="cyan"
    )
    table.add_column("Metric", style="bold white")
    table.add_column("Value", style="bold green", justify="right")

    table.add_row("Total Chunks", f"{stats.get('total_chunks', 0):,}")
    table.add_row("Indexed Files", f"{stats.get('total_files', 0):,}")
    table.add_row("Languages", f"{stats.get('languages', 0):,}")

    console.print(table)


def render_codemap(root_path: str, files: List[str]):
    tree = Tree(f"[bold cyan]📁 {root_path}[/bold cyan]")
    dir_nodes = {}

    for file_path in files:
        parts = file_path.split("/")
        curr_node = tree
        curr_path = ""

        for part in parts[:-1]:
            curr_path = f"{curr_path}/{part}" if curr_path else part
            if curr_path not in dir_nodes:
                dir_nodes[curr_path] = curr_node.add(
                    f"[bold yellow]📁 {part}[/bold yellow]"
                )
            curr_node = dir_nodes[curr_path]

        curr_node.add(f"[white]📄 {parts[-1]}[/white]")

    console.print(tree)
