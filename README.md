# GraphRAG Fault Tree Analysis

**Node-level Graph RAG for industrial fault diagnosis.** Instead of retrieving raw
manual chunks, the system builds a *validated fault graph* (problems → sub-problems →
solutions), matches a technician's free-text symptom to **PROBLEM nodes** (never to
solution leaves), expands down the tree, and reasons with an LLM agent that walks the
branch interactively — with full traceability back to the source page.

> **Author:** Farzaneh Kargozari · **License:** Apache-2.0

> ⚠️ **About the data:** this project was originally built on copyrighted OEM service
> manuals that cannot be redistributed. **All manuals, OCR output, and the real fault
> graph have been removed.** The repo ships a small **synthetic sample corpus**
> (`data/sample/`, invented vendors AXIOM / NOVA / HELIOS / VERTEX / ORION) so the app
> and tests run end-to-end with no proprietary content. The metrics below were measured
> on the original private corpus.

---

## Results (original private corpus)

| Track | Metric | Score |
|---|---|---|
| **Retrieval** (27 queries) | Recall@1 (hierarchical rerank) | **0.81** |
| | Recall@3 | **0.96** |
| | Recall@5 | **1.00** |
| **Generation** (RAGAS, 17 samples) | Faithfulness | **0.64** |
| | Answer relevancy | **0.65** |
| | Context recall | **0.71** |

The hierarchical reranker (match PROBLEM nodes, then expand) lifted Recall@1 from
**0.52 → 0.81** versus reranking flat chunks — the core thesis of the project.
The full 3-track harness lives in [`eval/`](eval/).

---

## Architecture

```mermaid
flowchart LR
    subgraph offline["⚙️ Offline build"]
        PDF["Source manuals"] --> OCR["Layout OCR<br/>(dots.ocr / vLLM)"]
        OCR --> EXT["LLM fault-node<br/>extraction"]
        EXT --> VAL["Pydantic schema<br/>validation"]
        VAL --> GRAPH["Per-manual graphs<br/>+ unified merge"]
        GRAPH --> IDX["Embed + index<br/>(Cohere → Qdrant)"]
    end
    subgraph online["🔎 Online serving"]
        Q["Technician query"] --> EMB["Embed + ANN"]
        EMB --> RR["Hierarchical<br/>rerank"]
        RR --> AG["LangGraph agent<br/>(branch walk)"]
        AG --> UI["React dashboard<br/>+ source grounding"]
    end
    IDX -.-> EMB
    GRAPH -.-> AG
```

Full deck (12 diagrams): [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
([rendered HTML](docs/ARCHITECTURE.html)).

---

## Quickstart (synthetic demo, no GPU / no API keys)

```bash
# 1. Install deps
make install            # uv sync --all-extras

# 2. Populate data/ from the synthetic sample corpus and launch the dashboard API
make up                 # → http://localhost:8050  (browse the fault graph offline)

# (optional) build the React UI as well — needs Node
make frontend
```

`make up` copies `data/sample/` into `data/processed/` and starts the FastAPI server.
The **graph browse / search / node-detail** routes work fully offline. The
**live retrieval + agent** path additionally needs a Cohere key and a running Qdrant
(`make qdrant-up`) — see [`.env.template`](.env.template).

```bash
make test               # run the test suite (offline)
make lint               # ruff
```

---

## What's inside

- **Typed fault-graph schema** ([`src/gfta/schemas/node.py`](src/gfta/schemas/node.py)) —
  hard invariants (matchability, no dead-end problems, leaf parenting) enforced by Pydantic validators.
- **OCR pipeline** ([`src/gfta/ocr/`](src/gfta/ocr/)) — layout OCR, table/figure
  decomposition, config-driven watermark stripping, language filtering.
- **Extraction + merge** ([`src/gfta/extraction/`](src/gfta/extraction/),
  [`indexing/`](src/gfta/indexing/)) — LLM extraction into the schema, cross-manual node merging.
- **Retrieval** ([`src/gfta/retrieval/`](src/gfta/retrieval/)) — embed → ANN → hierarchical rerank.
- **Agent** ([`src/gfta/agent/`](src/gfta/agent/)) — LangGraph dual-mode branch-walking agent.
- **Dashboard** ([`src/gfta/dashboard/`](src/gfta/dashboard/) + [`frontend/`](frontend/)) —
  FastAPI + React/Vite UI with source grounding.
- **Evaluation** ([`eval/`](eval/)) — 3 tracks: retrieval recall, RAGAS generation quality, regression.

## Repository layout

```
src/gfta/      core library (ocr, extraction, indexing, retrieval, agent, dashboard)
frontend/          React + Vite dashboard
eval/              3-track evaluation harness + synthetic gold set
data/sample/       synthetic demo corpus (the only data shipped)
docs/ARCHITECTURE.md   full architecture deck
tests/             pytest suite
```

## Tech stack

Python · Pydantic · FastAPI · LangGraph · Qdrant · Cohere (embed / rerank / generate) ·
dots.ocr on vLLM · React + Vite + TypeScript · uv.

---

*Built by Farzaneh Kargozari. Originally developed during an internship; rebuilt as a
public portfolio project with all proprietary manual content removed.*
