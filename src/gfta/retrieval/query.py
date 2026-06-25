"""Phase 4 retrieval CLI.

Usage:
    uv run python -m gfta.retrieval.query "robot arm not moving"
    uv run python -m gfta.retrieval.query "SV-001 alarm axis 1" --vendor AXIOM
    uv run python -m gfta.retrieval.query "hydraulic leak" --top-k 10 --top-n 3 -v
"""
from __future__ import annotations

import argparse
import logging

from rich.console import Console
from rich.rule import Rule
from rich.table import Table

from gfta.retrieval.pipeline import retrieve

console = Console()


def _render(result) -> None:  # RetrievalResult
    console.print(
        f"\n[bold cyan]Query:[/] {result.query}\n"
        f"[dim]Specificity:[/] {result.specificity.value}  "
        f"[dim]ANN top-{result.ann_top_k} → {len(result.top_nodes)} after rerank  "
        f"({result.elapsed_ms:.0f} ms)[/]\n"
    )

    if not result.top_nodes:
        console.print("[red]No results.[/]")
        return

    for ctx in result.expanded:
        r = ctx.root
        node = r.node
        mc = node.machine_context

        console.print(Rule(
            f"[bold green]#{r.final_rank}  {node.title}[/]  "
            f"[dim]{node.node_type.value} · depth={node.depth} · "
            f"{mc.vendor} {mc.machine}[/]"
        ))
        scores = f"ANN={r.ann_score:.3f}"
        if r.rerank_score is not None:
            scores += f"  rerank={r.rerank_score:.4f}"
        console.print(f"  [cyan]{scores}[/]  P(prior)={node.prior_probability:.2f}  "
                      f"severity={node.severity.value}")

        if node.description:
            console.print(f"  [dim]{node.description[:160]}[/]")
        if node.symptoms:
            console.print(f"  [yellow]Symptoms:[/] {'; '.join(node.symptoms[:4])}")
        if node.context_path:
            console.print(f"  [dim]Path: {' > '.join(node.context_path)}[/]")

        if ctx.children:
            t = Table(title="Sub-causes", show_header=True, header_style="bold magenta",
                      box=None, padding=(0, 1))
            t.add_column("ID", style="dim", no_wrap=True)
            t.add_column("Title")
            t.add_column("P", justify="right", style="cyan")
            for c in ctx.children:
                t.add_row(c.node_id, c.title[:70], f"{c.prior_probability:.2f}")
            console.print(t)

        if ctx.solutions:
            t = Table(title="Solutions", show_header=True, header_style="bold blue",
                      box=None, padding=(0, 1))
            t.add_column("ID", style="dim", no_wrap=True)
            t.add_column("Action")
            for s in ctx.solutions[:6]:
                t.add_row(s.node_id, s.title[:80])
            console.print(t)

        if ctx.related:
            labels = ", ".join(
                f"{n.title} ({n.machine_context.vendor})" for n in ctx.related
            )
            console.print(f"  [magenta]Cross-manual:[/] {labels}")

        console.print()


def main() -> None:
    ap = argparse.ArgumentParser(description="Phase 4 fault retrieval query")
    ap.add_argument("query", help="Fault description")
    ap.add_argument("--vendor", default="",
                    help="Filter by vendor: AXIOM | HELIOS | Nova | VERTEX | ORION")
    ap.add_argument("--top-k", type=int, default=20,
                    help="ANN candidates before reranking (default: 20)")
    ap.add_argument("--top-n", type=int, default=5,
                    help="Results after reranking (default: 5)")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="Show INFO logs")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING)

    result = retrieve(
        args.query,
        vendor=args.vendor or None,
        top_k=args.top_k,
        rerank_top_n=args.top_n,
    )
    _render(result)


if __name__ == "__main__":
    main()
