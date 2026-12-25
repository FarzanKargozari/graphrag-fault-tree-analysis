# GraphRAG Fault Tree Analysis

**Ask industrial machine manuals a question and get an answer that you can check.** This repository holds two systems for fault diagnosis from PDF manuals:

| | What it is | Runs on |
|---|---|---|
| **[Maintenance Copilot](#maintenance-copilot)** | A chat over your own PDF manuals: written answers, figures and guided fault trees, each with its source page | Your own computer, free local models, no API key |
| **[GraphRAG agent](#graphrag-agent)** | A validated fault graph, node-level retrieval and an agent that walks the fault tree | Cohere, Qdrant, FastAPI and React |

[![Demo of the Maintenance Copilot](docs/media/demo.gif)](docs/media/demo.mp4)

<sub>Click for the full video (68 seconds, 1080p). It uses the sample manuals of this repository, for machines that do not exist. The answers come from qwen2.5 3B on a Mac with 8 GB of memory. The waiting time is cut.</sub>

---

## Maintenance Copilot

| You send | You get |
|---|---|
| A question | A short answer, the figure on that page, and the page itself |
| A fault, such as "the pump is leaking at the shaft" | The causes and steps from the manual, checked one by one |
| "Show me the tool changer" | The figure, its caption and its page |
| A photo of a screen or a part | The same figure in the manual, when there is one |
| Something that is not in the manuals | "I could not find this in the manuals" |

<p>
<img src="docs/media/answer.png" width="49%" alt="A written answer with a safety note and the figure of the coolant system">
<img src="docs/media/fault-tree.png" width="49%" alt="A guided fault tree, solved at the second cause">
</p>

### Try it

You need Python 3.10 or newer, [Ollama](https://ollama.com/download), and Tesseract if your manuals are scanned.

```bash
git clone https://github.com/FarzanKargozari/graphrag-fault-tree-analysis && cd graphrag-fault-tree-analysis
pip install -r requirements-manualchat.txt
export PYTHONPATH=src CHAT_MODEL=qwen2.5:3b            # with 16 GB of memory or more, use qwen2.5:7b

ollama pull qwen2.5:3b && ollama pull nomic-embed-text
python -m manualchat.rerank && python -m manualchat.guard   # two small models, about 0.7 GB together
python -m manualchat.build data/sample/manuals              # or a folder with your own PDF files
streamlit run src/manualchat/app.py
```

On a Mac, put your PDF files in `data/manuals`, then double-click `run.command` and `get-models.command`. Without Ollama the app still finds pages, figures and fault trees, but it does not write answers.

### How it works

```mermaid
flowchart LR
    subgraph build["Build once"]
        PDF["PDF manuals"] --> READ["Read text, tables, figures<br/>PyMuPDF, Tesseract"]
        READ --> TREES["Fault trees from<br/>troubleshooting tables"]
        READ --> INDEX["Index<br/>BM25 + nomic-embed-text"]
    end
    subgraph ask["Every question"]
        Q["Question or photo"] --> SEARCH["Search and rerank<br/>rank fusion, bge-reranker-v2-m3"]
        SEARCH --> TYPE{"Type of<br/>answer"}
        TYPE --> TEXT["Written answer<br/>qwen2.5"]
        TYPE --> FIG["Figure"]
        TYPE --> TREE["Guided fault tree"]
        TEXT --> GUARD["Guard<br/>every sentence against its page"]
        GUARD --> OUT["Answer, page, safety note"]
        FIG --> OUT
        TREE --> OUT
    end
    INDEX -.-> SEARCH
    TREES -.-> TREE
```

- **The language model does not write fault trees.** They come from the tables of the manual, and each cause and step keeps its page number.
- **A guard checks the answers.** A small language-inference model (nli-deberta-v3-xsmall) compares each sentence with its page. A sentence that the page does not back gets a mark or is left out.
- **Safety notes use the words of the manual.** DANGER is red, WARNING is orange and CAUTION is yellow, as in the ANSI signal words.
- **No rules for one manual.** The code holds no titles, page numbers or fault codes of the manuals that it was tested on.

### Results

Measured on five real manuals (513 pages) with qwen2.5 3B on a Mac with 8 GB of memory. An answer counts when it has the right type and points to the right page.

| Test | Result |
|---|---|
| 102 development questions | **95 (93%)** |
| of these: text, figure, fault | 39/42, 21/22, 24/27 |
| of these: not in the manuals, and it says so | 11/11 |
| Written answers that hold the expected fact | 36/40 |
| Fault tree nodes whose words are on their source page | 1,310 of 1,317 |
| Time for one answer | 11 s on average, 36 s at most |

The program was tuned on these 102 questions, so 93% is optimistic. A harder test used 30 questions about figures that were not used to build it. At the first try, 18 of 30 were right when the program was told to show a figure, and 6 of 30 when it chose the type of answer itself. An earlier version with GPT-5.2 and OpenAI embeddings reached 26 of 30. [All results, with the later improvements](docs/MANUAL_ASSISTANT.md#results).

**Known limits**

- It can read a value from the wrong row of a table. Check numbers on the source page before you work on a machine.
- The guard also marks correct sentences (21 of 76 answers have a mark), so a mark means "check this".
- A safety note can include some of the text that follows it on the page.
- Each question stands alone. The app does not remember the one before.

More: [how it works in detail](docs/MANUAL_ASSISTANT.md) · [notebook, step by step](notebooks/manual_chat_pipeline.ipynb) · [sample questions](eval/manualchat/sample_questions.jsonl)

---

## GraphRAG agent

Instead of retrieving raw manual chunks, this system builds a *validated fault graph* (problems → sub-problems →
solutions), matches a technician's free-text symptom to **PROBLEM nodes** (never to solution leaves), expands down
the tree, and reasons with an LLM agent that walks the branch interactively, with full traceability back to the source page.

### Results (original private corpus)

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

### Architecture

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

### Quickstart (synthetic demo, no GPU / no API keys)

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

### What's inside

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

---

## About the data

Both systems were built on copyrighted service manuals that cannot be redistributed. **No manual, OCR output or real fault graph is in this repository.** It ships invented data instead: two small PDF manuals for the Maintenance Copilot ([`data/sample/manuals`](data/sample/manuals), made by [`scripts/make_sample_manuals.py`](scripts/make_sample_manuals.py)) and a small fault graph for the agent ([`data/sample/processed`](data/sample/processed)). The metrics were measured on the real manuals. The real test questions are not included, because they name those manuals.

## Repository layout

```
src/manualchat/    Maintenance Copilot: reading, search, fault trees, guard, Streamlit app
src/gfta/          GraphRAG agent: ocr, extraction, indexing, retrieval, agent, dashboard
frontend/          React + Vite dashboard of the agent
eval/              evaluation of both systems, with sample questions
data/sample/       invented manuals and fault graph (the only data shipped)
docs/              architecture deck, details of the Maintenance Copilot, demo video
tests/             pytest suite
```

## Tech stack

**Maintenance Copilot:** Python · Streamlit · Ollama (qwen2.5, nomic-embed-text, qwen2.5vl) · fastembed (bge-reranker-v2-m3) · PyMuPDF · Tesseract · OpenCV

**GraphRAG agent:** Python · Pydantic · FastAPI · LangGraph · Qdrant · Cohere (embed / rerank / generate) · dots.ocr on vLLM · React + Vite + TypeScript · uv

## Author and licence

Built by **Farzaneh Kargozari**. Apache-2.0, see [LICENSE](LICENSE).

The GraphRAG agent was originally developed during an internship and rebuilt as a public portfolio project with all proprietary manual content removed. The idea of the Maintenance Copilot comes from an earlier team project. This version is a new implementation with other models.
