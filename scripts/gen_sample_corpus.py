#!/usr/bin/env python3
"""Generate a small, fully-synthetic sample fault corpus under data/sample/.

The shapes match exactly what the dashboard read-only routes expect
(unified_fault_graph.json, fault_graphs/<id>.json, manifest.json, merge_map.json)
and every node satisfies the FaultGraph/ FaultNode validators in
gfta.schemas.node. No real manual text, no real vendor names.

Run:  uv run python scripts/gen_sample_corpus.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gfta.schemas.node import FaultGraph  # noqa: E402 (after sys.path)

OUT = ROOT / "data" / "sample" / "processed"

# (vendor, machine, subsystem, clean_id, doc_type, pages)
VENDORS = [
    ("AXIOM", "AR-500/20", "servo", "axiom_ar500_operator_manual", "operator_manual", 160),
    ("NOVA", "Mill-200", "spindle", "nova_mill_user_manual", "user_manual", 120),
    ("HELIOS", "HX-100", "thermal", "helios_troubleshooting_guide", "troubleshooting", 95),
    ("VERTEX", "VX-520", "coolant", "vertex_lathe_operator_manual", "operator_manual", 80),
    ("ORION", "OR-1016", "hydraulic", "orion_press_operator_manual", "operator_manual", 70),
]

# Per-vendor fault tree templates: (problem, [(sub_problem, [solution_leaf, ...]), ...])
TREES = {
    "AXIOM": [
        ("servo overheat on motion axis",
         [("cooling fan degraded", ["clean or replace the axis cooling fan",
                                    "verify fan tachometer feedback"]),
          ("excessive duty cycle", ["reduce continuous-path feed override",
                                    "add dwell between high-load moves"])]),
        ("arm vibration during travel",
         [("reducer backlash", ["measure backlash and replace the reducer if out of spec"]),
          ("loose mounting bolts", ["torque base bolts to specification"])]),
    ],
    "NOVA": [
        ("spindle vibration at high rpm",
         [("worn spindle bearing", ["inspect bearing play and replace if scored"]),
          ("tool imbalance", ["rebalance the tool holder assembly"])]),
        ("spindle fails to reach speed",
         [("drive belt slip", ["retension or replace the spindle drive belt"])]),
    ],
    "HELIOS": [
        ("heat zone faulted with LOAD ERROR",
         [("multibox cable fault", ["inspect and reseat the multibox-to-servo cable"]),
          ("sensor open circuit", ["replace the heat-zone temperature sensor"])]),
        ("dispense meter underfill",
         [("purge system air lock", ["run the purge cycle until air is cleared"])]),
    ],
    "VERTEX": [
        ("coolant pressure drop during cycle",
         [("clogged coolant filter", ["clean or replace the coolant filter"]),
          ("pump cavitation", ["check coolant level and prime the pump"])]),
        ("chuck fails to clamp",
         [("hydraulic pressure low", ["verify clamp circuit pressure setpoint"])]),
    ],
    "ORION": [
        ("ram does not return to top",
         [("directional valve stuck", ["clean or replace the directional control valve"]),
          ("return line restriction", ["inspect and clear the return line"])]),
        ("hydraulic overheat shutdown",
         [("cooler fouling", ["flush the hydraulic oil cooler"])]),
    ],
}


def _slug(vendor: str, text: str) -> str:
    s = f"{vendor.lower()}_" + "".join(c if c.isalnum() else "_" for c in text.lower())
    while "__" in s:
        s = s.replace("__", "_")
    return s.strip("_")[:120]


def build_vendor(vendor, machine, subsystem, clean_id):
    nodes = []
    mc = {"vendor": vendor, "machine": machine, "subsystem": subsystem}
    root_id = f"{vendor.lower()}_root"
    root = {
        "node_id": root_id, "title": f"{vendor} {machine}",
        "description": f"Top-level system node for the {vendor} {machine}.",
        "node_type": "root", "is_matchable": False, "depth": 0,
        "parent_id": None, "children_ids": [], "solution_ids": [], "related_ids": [],
        "symptoms": [], "context_path": [vendor], "keywords": [vendor.lower(), subsystem],
        "source_document_id": clean_id, "machine_context": mc,
        "severity": "info", "confidence": 1.0, "prior_probability": 0.5, "evidence": [],
    }
    nodes.append(root)

    for prob_text, subs in TREES[vendor]:
        pid = _slug(vendor, prob_text)
        root["children_ids"].append(pid)
        prob = {
            "node_id": pid, "title": prob_text.capitalize(),
            "description": f"{prob_text} observed on the {vendor} {machine}.",
            "node_type": "problem", "is_matchable": True, "depth": 1,
            "parent_id": root_id, "children_ids": [], "solution_ids": [], "related_ids": [],
            "symptoms": [prob_text], "context_path": [vendor, prob_text],
            "keywords": prob_text.split(), "source_document_id": clean_id,
            "machine_context": mc, "severity": "high", "confidence": 0.85,
            "prior_probability": 0.6,
            "evidence": [{"source_document_id": clean_id, "page": 12,
                          "section": "Troubleshooting",
                          "text_snippet": f"Synthetic evidence snippet for {prob_text}."}],
        }
        nodes.append(prob)
        for sub_text, sols in subs:
            sid = _slug(vendor, sub_text)
            prob["children_ids"].append(sid)
            sub = {
                "node_id": sid, "title": sub_text.capitalize(),
                "description": f"Probable cause: {sub_text}.",
                "node_type": "sub_problem", "is_matchable": True, "depth": 2,
                "parent_id": pid, "children_ids": [], "solution_ids": [], "related_ids": [],
                "symptoms": [sub_text], "context_path": [vendor, prob_text, sub_text],
                "keywords": sub_text.split(), "source_document_id": clean_id,
                "machine_context": mc, "severity": "medium", "confidence": 0.8,
                "prior_probability": 0.5, "evidence": [],
            }
            nodes.append(sub)
            for sol_text in sols:
                lid = _slug(vendor, sol_text)
                sub["solution_ids"].append(lid)
                nodes.append({
                    "node_id": lid, "title": sol_text.capitalize(),
                    "description": sol_text,
                    "node_type": "solution_leaf", "is_matchable": False, "depth": 3,
                    "parent_id": sid, "children_ids": [], "solution_ids": [],
                    "related_ids": [], "symptoms": [], "context_path": [],
                    "keywords": sol_text.split()[:4], "source_document_id": clean_id,
                    "machine_context": mc, "severity": "low", "confidence": 0.9,
                    "prior_probability": 0.5, "evidence": [],
                })
    return nodes


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "fault_graphs").mkdir(exist_ok=True)

    all_nodes = []
    documents = []
    for vendor, machine, subsystem, clean_id, doc_type, pages in VENDORS:
        nodes = build_vendor(vendor, machine, subsystem, clean_id)
        FaultGraph.model_validate({"nodes": nodes})  # hard-validate per-manual
        (OUT / "fault_graphs" / f"{clean_id}.json").write_text(
            json.dumps({"nodes": nodes}, indent=2))
        all_nodes.extend(nodes)
        documents.append({"clean_id": clean_id, "vendor": vendor, "machine": machine,
                          "doc_type": doc_type, "pages": pages})

    FaultGraph.model_validate({"nodes": all_nodes})  # hard-validate unified
    (OUT / "unified_fault_graph.json").write_text(
        json.dumps({"nodes": all_nodes}, indent=2))

    (OUT / "manifest.json").write_text(json.dumps({
        "n_documents": len(documents),
        "total_pages": sum(d["pages"] for d in documents),
        "documents": documents,
    }, indent=2))

    (OUT / "merge_map.json").write_text(json.dumps({
        "version": "1.0-sample",
        "summary": {"total_nodes": len(all_nodes), "equivalence_classes": 2,
                    "nodes_enriched": 4},
    }, indent=2))

    print(f"✅ wrote {len(all_nodes)} synthetic nodes across {len(documents)} manuals to {OUT}")


if __name__ == "__main__":
    main()
