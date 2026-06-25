"""Phase 5 — Interactive fault diagnosis REPL.

Usage:
    uv run python -m gfta.agent.cli
    uv run python -m gfta.agent.cli --vendor AXIOM
    uv run python -m gfta.agent.cli --thread my-session-id   # resume
    uv run python -m gfta.agent.cli --demo                   # canned queries
    uv run python -m gfta.agent.cli --verbose                # INFO logging

Makefile targets:
    make agent
    make agent-demo
    make agent-vendor VENDOR=AXIOM

Langfuse tracing:
    Set LANGFUSE_PUBLIC_KEY + LANGFUSE_SECRET_KEY in .env to enable.
    Each graph.invoke() becomes a traced LangChain run; all turns of one
    thread_id share a single Langfuse session_id for conversation-level visibility.
"""
from __future__ import annotations

import argparse
import logging
import uuid

from langchain_core.messages import AIMessage, HumanMessage
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.text import Text

from gfta.agent.graph import GRAPH
from gfta.agent.state import initial_state
from gfta.agent.tracing import (
    build_invoke_config,
    flush_langfuse,
    langfuse_enabled,
    langfuse_session,
)

console = Console()

_DEMO_QUERIES = [
    ("robot arm not moving", None),
    ("SV-001 alarm axis 1 overcurrent", "AXIOM"),
    ("hydraulic pressure dropping during operation", None),
    ("1", None),  # select first option from previous
]

_BANNER = """
[bold cyan]Industrial Fault Diagnosis Agent[/bold cyan]  [dim](Phase 5 — LangGraph)[/dim]

Commands:
  [green]<number>[/green]      Select an option from the list
  [green]fork N[/green]        Explore option N as an alternative branch
  [green]new[/green]           Start a new session (new thread_id)
  [green]path[/green]          Show current navigation path
  [green]exit[/green]          Quit
"""


def _print_response(state: dict) -> None:
    messages = state.get("messages", [])
    if not messages:
        return
    last = messages[-1]
    if isinstance(last, AIMessage):
        console.print(Markdown(last.content))
    else:
        console.print(str(last))


def _print_path(state: dict) -> None:
    path = state.get("main_path", [])
    branches = state.get("branches", {})
    active = state.get("active_branch", "main")

    if not path and not branches:
        console.print("[dim]No navigation path yet.[/dim]")
        return

    console.print(Panel(
        "\n".join(f"  {i+1}. {p['title']}" for i, p in enumerate(path)) or "(empty)",
        title=f"Main path (active={active})",
        border_style="dim",
    ))
    for bid, bpath in branches.items():
        flag = " ← active" if bid == active else ""
        console.print(Panel(
            "\n".join(
                f"  {i+1}. {p['title']}" for i, p in enumerate(bpath)
            ) or "(empty)",
            title=f"Fork {bid}{flag}",
            border_style="dim yellow",
        ))


def run_repl(
    thread_id: str,
    vendor: str | None = None,
    verbose: bool = False,
) -> None:
    if verbose:
        logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")

    console.print(_BANNER)
    console.print(
        f"[dim]Session thread: [bold]{thread_id}[/bold] | "
        f"Vendor filter: {vendor or 'none'} | "
        f"Langfuse: {'on' if langfuse_enabled() else 'off'}[/dim]"
    )
    console.print()

    base_cfg = {"configurable": {"thread_id": thread_id}}
    is_first_turn = True

    try:
        while True:
            try:
                user_input = Prompt.ask("[bold green]>[/bold green]").strip()
            except (KeyboardInterrupt, EOFError):
                console.print(
                    "\n[dim]Exiting. Resume with: --thread " + thread_id + "[/dim]"
                )
                break

            if not user_input:
                continue

            lower = user_input.lower()

            if lower in ("exit", "quit", "q"):
                console.print("[dim]Bye.[/dim]")
                break

            if lower == "new":
                thread_id = uuid.uuid4().hex[:8]
                base_cfg = {"configurable": {"thread_id": thread_id}}
                is_first_turn = True
                console.print(f"[dim]New session: [bold]{thread_id}[/bold][/dim]")
                continue

            if lower == "path":
                snap = GRAPH.get_state(base_cfg)
                if snap and snap.values:
                    _print_path(snap.values)
                else:
                    console.print(
                        "[dim]No session state yet — ask a question first.[/dim]"
                    )
                continue

            # Build invocation payload
            human_msg = HumanMessage(content=user_input)
            if is_first_turn:
                payload = {
                    **initial_state(vendor_filter=vendor),
                    "messages": [human_msg],
                }
                is_first_turn = False
            else:
                payload = {"messages": [human_msg]}

            invoke_cfg = build_invoke_config(thread_id, base_cfg)

            console.print("[dim]Thinking…[/dim]")
            try:
                with langfuse_session(thread_id=thread_id):
                    result = GRAPH.invoke(payload, invoke_cfg)
            except Exception as exc:
                console.print(f"[bold red]Error:[/bold red] {exc}")
                logging.getLogger(__name__).exception("Agent invocation failed")
                continue

            console.print()
            _print_response(result)
            console.print()
    finally:
        flush_langfuse()


def run_demo(vendor: str | None = None) -> None:
    """Run a scripted demo sequence and print all responses."""
    thread_id = f"demo_{uuid.uuid4().hex[:8]}"
    base_cfg = {"configurable": {"thread_id": thread_id}}
    is_first_turn = True

    console.print(Panel(
        "[bold cyan]Demo mode — running canned queries[/bold cyan]",
        border_style="cyan",
    ))
    if langfuse_enabled():
        console.print(f"[dim]Langfuse tracing active — session: {thread_id}[/dim]")
    console.print()

    try:
        for query, demo_vendor in _DEMO_QUERIES:
            effective_vendor = demo_vendor or vendor
            console.print(Text(f"> {query}", style="bold green"))

            human_msg = HumanMessage(content=query)
            if is_first_turn:
                payload = {
                    **initial_state(vendor_filter=effective_vendor),
                    "messages": [human_msg],
                }
                is_first_turn = False
            else:
                payload = {"messages": [human_msg]}

            invoke_cfg = build_invoke_config(thread_id, base_cfg)

            try:
                with langfuse_session(thread_id=thread_id):
                    result = GRAPH.invoke(payload, invoke_cfg)
            except Exception as exc:
                console.print(f"[bold red]Error:[/bold red] {exc}")
                continue

            console.print()
            _print_response(result)
            console.print()
            console.rule(style="dim")
            console.print()
    finally:
        flush_langfuse()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Industrial Fault Diagnosis Agent (Phase 5)"
    )
    parser.add_argument(
        "--vendor", help="Filter to one vendor: AXIOM, HELIOS, Nova, VERTEX, ORION"
    )
    parser.add_argument("--thread", help="Resume an existing session by thread_id")
    parser.add_argument("--demo", action="store_true", help="Run canned demo queries")
    parser.add_argument("--verbose", action="store_true", help="Enable INFO logging")
    args = parser.parse_args()

    if args.demo:
        run_demo(vendor=args.vendor)
        return

    thread_id = args.thread or uuid.uuid4().hex[:8]
    run_repl(thread_id=thread_id, vendor=args.vendor, verbose=args.verbose)


if __name__ == "__main__":
    main()
