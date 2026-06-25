"""Rich-based live dashboard for mass OCR runs.

Shows:
  - Overall progress bar with M/N, ETA, throughput
  - Per-manual mini-bars with status (running/done/failed)
  - Cohere key pool snapshot (which keys active, cooldowns)
  - Recent events scrolling window
  - Failure list with retry-queue path

Usage:
  from gfta.ocr.dashboard import MassRunDashboard
  dash = MassRunDashboard(manuals)
  with dash.live():
      for ...:
          dash.record_page(manual_id, page, ok=True, time_s=12.3)
"""
from __future__ import annotations

import json
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.progress import (
    BarColumn, MofNCompleteColumn, Progress, SpinnerColumn,
    TextColumn, TimeElapsedColumn, TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from gfta.ocr.cohere_pool import CohereKeyPool


def _fmt_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)}s"
    if seconds < 3600:
        return f"{int(seconds // 60)}m{int(seconds % 60):02d}s"
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    return f"{h}h{m:02d}m"


@dataclass
class ManualStats:
    clean_id: str
    total: int
    done: int = 0
    failed: int = 0
    skipped: int = 0           # already-done at start
    in_flight: int = 0


class MassRunDashboard:
    """Live rendering dashboard for the mass OCR run."""

    def __init__(self, manuals: list[dict],
                 retry_queue_path: Optional[Path] = None):
        """
        manuals: list of {clean_id, total_pages, done_already, name}
        """
        self.console = Console()
        self.manuals: dict[str, ManualStats] = {}
        for m in manuals:
            self.manuals[m["clean_id"]] = ManualStats(
                clean_id=m["clean_id"],
                total=m["total_pages"],
                done=m.get("done_already", 0),
                skipped=m.get("done_already", 0),
            )

        self.start_time = time.time()
        self.recent_times = deque(maxlen=50)
        self.events: deque = deque(maxlen=10)
        self.failures_seen = 0
        self.successes_now = 0  # excludes skipped

        self.retry_queue_path = retry_queue_path
        self.retry_queue: list[dict] = []

    # ---- public API ------------------------------------------------------

    @property
    def total_pages(self) -> int:
        return sum(m.total for m in self.manuals.values())

    @property
    def done_pages(self) -> int:
        return sum(m.done for m in self.manuals.values())

    @property
    def skipped_pages(self) -> int:
        return sum(m.skipped for m in self.manuals.values())

    def start_page(self, manual_id: str, page: int):
        m = self.manuals.get(manual_id)
        if m: m.in_flight += 1
        self.events.appendleft((time.time(), "start", f"{manual_id[:30]} p{page}"))

    def record_page(self, manual_id: str, page: int, *,
                    ok: bool, time_s: float, error: str = "",
                    needs_cohere_retry: bool = False):
        m = self.manuals.get(manual_id)
        if m:
            m.in_flight = max(0, m.in_flight - 1)
            if ok:
                m.done += 1
            else:
                m.failed += 1
        if ok:
            self.successes_now += 1
            self.recent_times.append(time_s)
            self.events.appendleft(
                (time.time(), "ok",
                 f"{manual_id[:30]} p{page}  {time_s:.1f}s")
            )
        else:
            self.failures_seen += 1
            self.events.appendleft(
                (time.time(), "fail",
                 f"{manual_id[:30]} p{page}  {error[:50]}")
            )
            if needs_cohere_retry:
                self.retry_queue.append({"manual_id": manual_id, "page": page,
                                          "reason": "cohere_exhausted"})
                self._persist_retry_queue()

    def event(self, msg: str, kind: str = "info"):
        self.events.appendleft((time.time(), kind, msg))

    def _persist_retry_queue(self):
        if self.retry_queue_path is None:
            return
        self.retry_queue_path.parent.mkdir(parents=True, exist_ok=True)
        self.retry_queue_path.write_text(
            json.dumps(self.retry_queue, indent=2)
        )

    # ---- rendering -------------------------------------------------------

    def _avg_time(self) -> float:
        if not self.recent_times:
            return 0.0
        return sum(self.recent_times) / len(self.recent_times)

    def _eta_seconds(self) -> float:
        rem = self.total_pages - self.done_pages
        avg = self._avg_time()
        if avg <= 0 or rem <= 0:
            return 0
        # Assume effective concurrency of ~3 (some overhead)
        return rem * avg / 3.0

    def _render_overall(self) -> Panel:
        done = self.done_pages
        total = self.total_pages
        pct = (done / total * 100) if total else 0
        avg = self._avg_time()
        eta = self._eta_seconds()
        elapsed = time.time() - self.start_time
        rate = self.successes_now / elapsed if elapsed > 0 else 0

        bar_w = 40
        filled = int(bar_w * (done / max(1, total)))
        bar = "█" * filled + "░" * (bar_w - filled)

        body = Text()
        body.append(f"  {bar}  ", style="bold cyan")
        body.append(f"{done}/{total}  ", style="bold")
        body.append(f"({pct:5.1f}%)\n", style="dim")
        body.append(f"  Elapsed: {_fmt_duration(elapsed)}    ", style="white")
        body.append(f"ETA: {_fmt_duration(eta)}    ", style="yellow")
        body.append(f"Avg: {avg:5.1f}s/page    ", style="cyan")
        body.append(f"Rate: {rate*60:5.1f} pages/min", style="green")
        body.append(f"\n  Successes: {self.successes_now}  ", style="green")
        body.append(f"Failures: {self.failures_seen}  ", style="red")
        body.append(f"Skipped (resumed): {self.skipped_pages}  ",
                    style="dim")
        body.append(f"Retry-queue: {len(self.retry_queue)}",
                    style="magenta" if self.retry_queue else "dim")

        return Panel(body, title="[bold]📊 Overall Progress[/]",
                     border_style="cyan", padding=(0, 1))

    def _render_per_manual(self) -> Panel:
        table = Table(show_header=True, header_style="bold",
                      box=None, padding=(0, 1), expand=True)
        table.add_column("Manual", style="cyan", no_wrap=True, ratio=4)
        table.add_column("Progress", ratio=4)
        table.add_column("Done", justify="right")
        table.add_column("Fail", justify="right", style="red")
        table.add_column("Live", justify="right", style="yellow")

        for mid, m in self.manuals.items():
            pct = m.done / m.total * 100 if m.total else 0
            bar_w = 24
            filled = int(bar_w * (m.done / max(1, m.total)))
            color = "green" if m.done >= m.total else (
                "yellow" if m.in_flight > 0 else "white")
            bar = (f"[{color}]" + "█" * filled + "[/]"
                   + "[dim]" + "░" * (bar_w - filled) + "[/]")
            status = "✓" if m.done >= m.total else (
                "●" if m.in_flight > 0 else " ")
            table.add_row(
                f"{status} {mid[:48]}",
                f"{bar} {pct:5.1f}%",
                f"{m.done}/{m.total}",
                str(m.failed) if m.failed else "—",
                str(m.in_flight) if m.in_flight else "—",
            )
        return Panel(table, title="[bold]📚 Per-Manual[/]",
                     border_style="blue", padding=(0, 1))

    def _render_keys(self) -> Panel:
        pool = CohereKeyPool()
        snap = pool.snapshot()
        if not snap:
            return Panel("[red]No Cohere keys configured[/]",
                         title="[bold]🔑 Cohere Keys[/]", border_style="red")
        table = Table(show_header=True, header_style="bold",
                      box=None, padding=(0, 1), expand=True)
        table.add_column("Key", style="cyan")
        table.add_column("State")
        table.add_column("OK", justify="right", style="green")
        table.add_column("Fail", justify="right", style="red")
        table.add_column("Cooldown", justify="right")
        for k in snap:
            state_color = {
                "active":             "green",
                "rate_limited":       "yellow",
                "budget_exhausted":   "red",
                "invalid":            "red",
            }.get(k["state"], "white")
            cd = f"{k['cooldown_remaining']}s" if k["cooldown_remaining"] else "—"
            table.add_row(
                f"#{k['index']} {k['masked']}",
                f"[{state_color}]{k['emoji']} {k['state']}[/]",
                str(k["successes"]),
                str(k["failures"]),
                cd,
            )
        avail = pool.n_available()
        title = f"[bold]🔑 Cohere Keys[/]  ({avail}/{len(snap)} available)"
        border = "green" if avail >= 2 else ("yellow" if avail >= 1 else "red")
        return Panel(table, title=title, border_style=border, padding=(0, 1))

    def _render_events(self) -> Panel:
        if not self.events:
            return Panel("[dim]Waiting for events…[/]",
                         title="[bold]📡 Recent Events[/]", border_style="white")
        lines = []
        now = time.time()
        for ts, kind, msg in list(self.events)[:8]:
            ago = now - ts
            ago_s = f"{int(ago):3d}s ago" if ago < 60 else f"{int(ago//60)}m ago"
            color = {"ok": "green", "fail": "red",
                     "start": "cyan", "info": "white"}.get(kind, "white")
            icon = {"ok": "✓", "fail": "✗",
                    "start": "▶", "info": "ⓘ"}.get(kind, "•")
            lines.append(f"[dim]{ago_s}[/]  [{color}]{icon}[/]  {msg}")
        return Panel("\n".join(lines), title="[bold]📡 Recent Events[/]",
                     border_style="white", padding=(0, 1))

    def render(self) -> Group:
        return Group(
            self._render_overall(),
            self._render_per_manual(),
            self._render_keys(),
            self._render_events(),
        )

    @contextmanager
    def live(self, refresh_per_second: float = 4.0):
        """Use as: `with dash.live(): ...`."""
        with Live(self.render(), console=self.console,
                  refresh_per_second=refresh_per_second,
                  screen=False) as live:
            self._live = live
            try:
                yield self
            finally:
                # Final render
                live.update(self.render())

    def update(self):
        """Manually trigger re-render (when not inside .live())."""
        if hasattr(self, "_live"):
            self._live.update(self.render())


# =============================================================================
# Auto-discovery of manuals + already-done pages
# =============================================================================

def discover_manuals(root: Path) -> list[dict]:
    """Inspect the manifest + ocr_pages dir to find current state."""
    manifest = json.loads((root / "data/processed/manifest.json").read_text())
    out = []
    for doc in manifest["documents"]:
        mid = doc["clean_id"]
        pages = doc["pages"]
        done_dir = root / "data/processed/ocr_pages" / mid
        done = 0
        if done_dir.exists():
            done = len(list(done_dir.glob("page_*.json")))
        out.append({
            "clean_id": mid,
            "total_pages": pages,
            "done_already": done,
            "name": doc.get("name", mid),
        })
    return out
