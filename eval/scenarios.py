"""Phase 6 — Track 3 regression scenario definitions.

Each Scenario represents a canned fault query with assertions on what must
(and must not) appear in the top-5 reranked results. These are deterministic
integration tests that catch regressions in the retrieval pipeline.

Actual node IDs are taken from the unified_fault_graph.json at the time
these scenarios were written (2026-05-26, 418 nodes).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Scenario:
    id: str
    query: str
    vendor: str | None           # None = unfiltered cross-vendor search
    expect_in_top5: list[str]    # at least one of these must appear
    expect_not_in_top5: list[str] = field(default_factory=list)
    min_rerank_score: float = 0.20
    description: str = ""


SCENARIOS: list[Scenario] = [
    # ── AXIOM ──────────────────────────────────────────────────────────────
    Scenario(
        id="axiom_mechanical_issues",
        query="AXIOM robot making grinding noise and arm jerking during movement",
        vendor="AXIOM",
        expect_in_top5=["axiom_mechanical_system_issues", "axiom_daily_inspection_issues"],
        description="Mechanical noise/jerk → daily inspection or mechanical sub-issue",
    ),
    Scenario(
        id="axiom_cable_damage",
        query="exposed cable jacket and loose connector plug on AXIOM arm",
        vendor="AXIOM",
        expect_in_top5=["axiom_cable_connector_damage"],
        description="Visible cable/connector damage → cable_connector_damage node",
    ),

    # ── HELIOS ────────────────────────────────────────────────────────────────
    Scenario(
        id="helios_heat_zone_overtemp",
        query="heat zone temperature alarm, sensor reading too high and overheating",
        vendor="HELIOS",
        expect_in_top5=[
            "helios_heat_zone_problems",
            "helios_sys6000_heat_zone_faults",
            "helios_heat_zone_faults",
        ],
        description="Heat zone overheating → one of the three heat-zone problem nodes",
    ),
    Scenario(
        id="helios_load_error",
        query="heat zone showing load error with excessive current draw on HELIOS system",
        vendor="HELIOS",
        expect_in_top5=[
            "helios_heat_zone_load_error",       # parent problem node
            "helios_pump_cabinet_load_error",     # sibling node also titled "Load Error in Heating Zone"
            "helios_heat_zone_component_failure", # child of helios_heat_zone_load_error
        ],
        description="Load error / current draw → one of the HELIOS load-error cluster nodes",
    ),

    # ── Nova ──────────────────────────────────────────────────────────────
    Scenario(
        id="nova_spindle_high_speed",
        query="Nova spindle not rotating properly, abnormal vibration at 8000 RPM",
        vendor="Nova",
        expect_in_top5=[
            "nova_spindle_high_speed_operation",   # parent problem (d1)
            "nova_spindle_insufficient_warmup",     # child — query classifier depth-pushes here
            "nova_spindle_imbalanced_tools",        # child — returned when query reads as SPECIFIC
        ],
        description="Spindle vibration at high RPM → parent or direct children (depth depends on classifier)",
    ),
    Scenario(
        id="nova_atc_tool_drop",
        query="tool dropping out of Nova ATC tool changer during automatic cycle",
        vendor="Nova",
        expect_in_top5=["nova_atc_unsafe_operation"],
        description="ATC tool drop → atc_unsafe_operation",
    ),

    # ── VERTEX ─────────────────────────────────────────────────────────────────
    Scenario(
        id="vertex_electric_eye",
        query="photocell not detecting, indicator light stays on when it should change",
        vendor="VERTEX",
        expect_in_top5=["cam_electric_eye_misalignment"],
        description="Photocell detection failure → electric_eye_misalignment",
    ),
    Scenario(
        id="vertex_power_no_display",
        query="machine will not power on, touch screen completely blank no display",
        vendor="VERTEX",
        expect_in_top5=["cam_power_reset_issues"],
        description="No power / blank screen → power_reset_issues",
    ),

    # ── ORION ───────────────────────────────────────────────────────────────
    Scenario(
        id="orion_scale_negative",
        query="weighing hopper showing negative weight values after zeroing",
        vendor="ORION",
        expect_in_top5=["cam_scale_calibration_failure"],
        description="Negative weight on hopper → scale_calibration_failure",
    ),
    Scenario(
        id="orion_scale_auto_zero",
        query="auto zeroing function not working on ORION scale, calibration fails",
        vendor="ORION",
        expect_in_top5=["cam_scale_calibration_failure"],
        description="Auto-zeroing failure → scale_calibration_failure",
    ),

    # ── Cross-vendor (no filter) ───────────────────────────────────────────
    Scenario(
        id="unfiltered_heat_zone",
        query="heat zone temperature sensor broken causing overheating alarm",
        vendor=None,
        expect_in_top5=[
            "helios_heat_zone_problems",
            "helios_sys6000_heat_zone_faults",
            "helios_heat_zone_faults",
        ],
        description="No vendor filter — heat zone overheating should still hit HELIOS nodes",
    ),
]
