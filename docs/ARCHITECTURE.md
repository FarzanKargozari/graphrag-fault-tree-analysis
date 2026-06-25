# 🏭 GraphRAG Fault Tree Analysis Backend Architecture

> **Industrial GraphRAG for Fault‑Tree Analysis** — current production baseline (Phase 7).
> A maintenance engineer asks a fault question; the system walks an evidence‑grounded fault tree built from OEM manuals and returns the probable causes, solutions, and the exact PDF page each claim came from.
> *Every figure below is read from the live code / data, with source paths cited.*

---

## 🎨 Legend (used across all diagrams)

| Color | Meaning |
|---|---|
| 🟦 **Cohere API** | `embed-v4.0`, `rerank-v4.0-pro`, `command-a-03-2025` |
| 🟩 **Qdrant** | vector database |
| 🟨 **Local compute** | CPU/GPU work in‑process (PyMuPDF, dots.mocr, numpy, regex) |
| 🟪 **mem0 / OpenRouter** | optional short‑term chat memory |
| 🟥 **Validation / hard‑gate** | a check that blocks the pipeline if it fails |
| ⬜ **Data artifact** | a file or object on disk |

**🎤 One‑line pitch for the room:** *"We turn 5 messy OEM PDFs (592 pages) into a single, validated, cross‑vendor fault graph of 418 evidence‑linked nodes, and serve it through a two‑stage Cohere retrieval pipeline behind an interactive diagnosis agent."*

---

## 0. 📌 TL;DR — the whole system in numbers

| Dimension | Value |
|---|---|
| Source corpus | **5 manuals · 592 pages · 5 vendors** (AXIOM, HELIOS, Nova, VERTEX, ORION) |
| Fault graph | **418 nodes** — 63 problem · 142 sub‑problem · 213 solution‑leaf · depth 1–4 |
| Vector DB | Qdrant `fault_nodes` — **1536‑dim · COSINE · ~418 points** |
| Embedding | Cohere **`embed-v4.0`** (1536‑d) |
| Reranker | Cohere **`rerank-v4.0-pro`** → top‑5 |
| Generation / extraction | Cohere **`command-a-03-2025`** |
| Layout OCR | **`rednote-hilab/dots.mocr`** on vLLM (1×GPU) |
| Agent | **LangGraph** state machine, 7 nodes, per‑session checkpoint |
| Retrieval quality | ANN hit@5 = **1.00**, hierarchical‑rerank hit@5 = **1.00** (27 gold queries) |
| Answer quality (RAGAS) | faithfulness **0.64** · answer‑relevancy **0.65** · context‑recall **0.71** (17 Q&A) |

---

## 1. 🏗️ System context — who talks to what

```mermaid
flowchart TB
    subgraph users["👤 Users"]
        ENG["🔧 Maintenance Engineer<br/>asks fault questions"]
        REV["👔 CTO / Tech Head / Mentor<br/>reviews graphs + metrics"]
    end

    subgraph fta["🏭 GraphRAG Fault Tree Analysis GraphRAG System"]
        direction TB
        OFF["🌙 Offline Ingestion<br/>PDFs ➜ Fault Graph ➜ Vector DB"]
        STORE[("🗂️ Qdrant + 📁 Unified Graph")]
        ON["☀️ Online Serving<br/>FastAPI Dashboard + LangGraph Agent"]
        OFF -->|builds| STORE --> ON
    end

    subgraph ext["☁️ External Dependencies"]
        COH["🟦 Cohere API<br/>embed-v4.0 · rerank-v4.0-pro · command-a-03-2025"]
        DOTS["🟨 dots.mocr on vLLM<br/>layout OCR · 1x GPU"]
        OR["🟪 OpenRouter<br/>mem0: Gemini LLM + embed"]
        LF["📡 Langfuse<br/>optional tracing"]
    end

    ENG -->|HTTP /api| ON
    REV -->|browser| ON
    OFF -.->|OCR + extract| DOTS
    OFF -.->|classify + embed| COH
    ON -.->|embed / rerank / generate| COH
    ON -.->|recall / remember| OR
    ON -.->|spans| LF

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef qdrant fill:#059669,stroke:#064e3b,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef mem fill:#9333ea,stroke:#581c87,color:#fff;
    class COH cohere
    class DOTS local
    class OR mem
    class STORE qdrant
```

**What's happening:** Two worlds — a *batch* ingestion pipeline that builds the knowledge base offline, and an *online* serving layer that answers questions. Both lean on Cohere; only the offline layer touches the GPU (dots.mocr).

**🎤 Talking points**
- **Single source of truth at the boundary:** everything online reads from Qdrant + one `unified_fault_graph.json`. Ingestion can be re‑run without touching the serving code.
- **The only GPU dependency is OCR** (dots.mocr via vLLM). Retrieval/generation are pure API calls — cheap to scale horizontally.
- **mem0 + Langfuse are optional**: if their keys/services are absent the system degrades gracefully (memory returns empty, tracing is skipped). No hard dependency.
- **Vendor‑neutral by design:** 5 different OEMs are normalized into one schema, which is what makes cross‑vendor diagnosis possible.

---

## 2. 🔭 End‑to‑end pipeline — the map everything zooms into

```mermaid
flowchart LR
    RAW["📄 Raw PDFs<br/>5 manuals · 592 pages"]:::data
    subgraph offline["🌙 OFFLINE INGESTION — batch, driven by Makefile"]
        direction LR
        OCR["🔎 OCR<br/>page ➜ structured md+json"]:::local
        STITCH["🧵 Stitch<br/>pages ➜ sections"]:::local
        EXTRACT["🧠 Extract<br/>section ➜ fault NodeDrafts"]:::cohere
        ASSEMBLE["🧩 Assemble<br/>per-manual FaultGraph"]:::local
        INDEX["🧮 Index<br/>embed ➜ Qdrant"]:::qdrant
        MERGE["🔗 Merge<br/>cross-manual unify"]:::local
        OCR --> STITCH --> EXTRACT --> ASSEMBLE --> INDEX --> MERGE
    end
    RAW --> OCR
    MERGE --> VDB[("🗂️ Qdrant fault_nodes<br/>418 points")]:::qdrant
    MERGE --> UG["📁 unified_fault_graph.json<br/>418 nodes"]:::data
    subgraph online["☀️ ONLINE SERVING"]
        direction LR
        RET["🔍 Retrieval<br/>classify ➜ ANN ➜ rerank ➜ expand"]:::cohere
        AG["🤖 LangGraph Agent<br/>interactive fault tree"]:::local
        API["🧰 FastAPI + React<br/>/api + dashboard UI"]:::local
        RET --> AG --> API
    end
    VDB --> RET
    UG --> RET
    API --> ANS["💬 Answer + diagnosis path<br/>+ PDF evidence"]:::data

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef qdrant fill:#059669,stroke:#064e3b,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef data fill:#e5e7eb,stroke:#6b7280,color:#111827;
```

**What's happening:** 6 offline stages convert raw PDFs into a Qdrant index + a unified graph; 3 online stages turn a question into a grounded answer. Each stage is an idempotent Makefile target.

**🎤 Talking points**
- **Every stage is resumable and idempotent** — re‑running skips finished work and atomically overwrites outputs, so a crash mid‑run never corrupts the corpus.
- **Two artifacts, two jobs:** Qdrant answers *"which faults are semantically similar to this query"*; the JSON graph answers *"what are this fault's children/solutions/evidence"*. Retrieval uses both.
- **The graph is built once, queried forever** — ingestion cost is paid offline; online latency is just embed + ANN + rerank.

---

## 3. 📄➜🧩 OCR ingestion (full detail) — the hardest part

```mermaid
flowchart TB
    IN["📄 PDF page"]:::data
    PM["📝 PyMuPDF<br/>text layer + word count"]:::local
    R300["🖼️ Render 300 DPI PNG<br/>archive + overlay"]:::local
    R200["🖼️ Render 200 DPI PNG<br/>token-efficient"]:::local
    DOTS["🧠 dots.mocr layout<br/>DOTS_LAYOUT_FULL_EN · max 16384 tok<br/>11 categories + bboxes"]:::local
    REC["🔧 Reconcile per region<br/>IoU + text-similarity match"]:::local
    WM["🚫 Watermark filter"]:::gate
    CJK["🌐 CJK garbage filter (>= 5%)"]:::gate
    IMG["🖼️ Image extract + classify<br/>command-a-03-2025<br/>12 types · relevance 0-1"]:::cohere
    FIG["🧩 Figure decompose, 2-pass<br/>labels · inner tables · key-values"]:::cohere
    TBL["📊 Table extract<br/>dots.mocr ➜ headers / rows / md"]:::local
    FREQ["📈 Frequency-cue mining<br/>weighted regex 0.10-0.90"]:::local
    POL["✨ Polish<br/>clean key-values · render markdown"]:::local
    OUT["📁 PageArtifact<br/>page_XXXX.md + .json<br/>+ overlay PNG + _status"]:::data

    IN --> PM
    IN --> R300
    IN --> R200 --> DOTS
    PM --> REC
    DOTS --> REC
    REC --> WM --> CJK --> IMG --> FIG --> TBL --> FREQ --> POL --> OUT

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef gate fill:#dc2626,stroke:#7f1d1d,color:#fff;
    classDef data fill:#e5e7eb,stroke:#6b7280,color:#111827;
```

**What's happening (`src/gfta/ocr/pipeline.py`):** every page is processed by **two engines in parallel** — PyMuPDF (native text) and dots.mocr (visual layout) — then *reconciled* region‑by‑region, cleaned of watermarks and non‑English garbage, enriched with image/figure/table understanding from Cohere, mined for probability hints, and emitted as a structured `PageArtifact`.

**🎤 Talking points**
- **Why two OCR engines?** Text‑layer PDFs (AXIOM, HELIOS…) are read cheaply by PyMuPDF; the scanned Nova manual (*no text layer*) falls back to **dots.mocr‑primary**. Reconciliation picks the better source per region (numbers/codes prefer structured context, prose prefers the cleaner run).
- **Defensive cleaning is real engineering value:** watermark phrases and CJK OCR‑garbage (≥5% threshold) are stripped *before* extraction, so junk never reaches the LLM or the graph.
- **Images aren't thrown away** — schematics/wiring diagrams are classified (12 types), captioned, and decomposed into labels + inner tables + key‑values. A wiring diagram becomes searchable text.
- **Frequency cues are mined here:** phrases like *"most often / usually / rarely"* are captured with weights (0.10–0.90) and later become the **prior probabilities** on fault nodes — this is how the graph "knows" which causes are common.
- **Resilience:** adaptive token‑budget retry (halve tokens + shrink image), a **multi‑key Cohere pool** with 429 rotation, and a **hard‑stop** if all keys are exhausted (never writes partial garbage).

| Per‑page output | Location |
|---|---|
| Reconciled markdown + JSON artifact | `data/processed/ocr_pages/<manual>/page_XXXX.{md,json}` |
| Page render (300 DPI) | `data/processed/ocr_images/<manual>/page_XXXX.png` |
| Bounding‑box overlay (debug) | `data/processed/ocr_overlays/<manual>/…` |
| Extracted tables | `data/processed/ocr_tables/<manual>/…` |

---

## 4. 🧠 Extraction ➜ Assembly ➜ Merge — building the fault graph

```mermaid
flowchart TB
    SEC["🧵 Section markdown (<= 6000 chars)<br/>+ 📈 top-20 frequency cues"]:::data
    LLM["🟦 command-a-03-2025 + Instructor<br/>structured extraction"]:::cohere
    ND["📝 NodeDraft x N<br/>type · depth · symptoms · keywords<br/>prior_probability · evidence"]:::data
    GATE1["🟥 Sibling probs sum = 1.0 +/- 0.05<br/>retry x3"]:::gate
    ASM["🧩 Assemble per manual<br/>dedup by node_id · repair links"]:::local
    GATE2["🟥 Structural hard-gates<br/>refs valid · reaches a leaf · no leaf-leak"]:::gate
    FG["📁 FaultGraph per manual (x5)"]:::data
    EMB["🧮 Embed + upsert ➜ Qdrant"]:::qdrant
    COS["📐 Cosine prefilter >= 0.48<br/>problem / sub_problem only"]:::local
    COMB["⚖️ Combined score >= 0.40<br/>0.70*cos + 0.15*symptom + 0.15*keyword"]:::local
    UF["🔗 Union-find equivalence classes<br/>canonical = max confidence"]:::local
    UG["📁 unified_fault_graph.json (418)<br/>+ merge_map.json"]:::data

    SEC --> LLM --> ND --> GATE1 --> ASM --> GATE2 --> FG --> EMB --> COS --> COMB --> UF --> UG

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef qdrant fill:#059669,stroke:#064e3b,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef gate fill:#dc2626,stroke:#7f1d1d,color:#fff;
    classDef data fill:#e5e7eb,stroke:#6b7280,color:#111827;
```

**What's happening:** Cohere + **Instructor** turn each section into a validated set of fault nodes; nodes are deduped and link‑repaired into a per‑manual graph; then a **semantic merge** finds the *same* fault across different vendors and cross‑links them — without destroying each manual's original tree.

**🎤 Talking points**
- **Structured output, not free text.** Instructor forces the LLM into a Pydantic `NodeDraft`; invalid output is **retried up to 3×**. The model can't "wander."
- **Probabilities are constrained at the source:** a parent's children must have priors that **sum to 1.0 (±0.05)** — so the tree is a valid probability distribution, not arbitrary numbers.
- **Two hard‑gates block bad data:** (1) every problem/sub‑problem must *reach a solution leaf* (no dead ends); (2) **leaf‑leak = 0** — solution leaves must never be "matchable" (they're answers, not search targets). Currently **205 matchable / 213 leaves**, leak rate 0%.
- **Merge is conservative and explainable:** a cheap cosine prefilter (≥0.48) shortlists pairs, then a weighted score (mostly cosine, plus symptom/keyword overlap ≥0.40) confirms them; union‑find clusters them. Result today: **3 equivalence classes, 6 nodes enriched** — e.g. AXIOM `motor_replacement` ↔ HELIOS `servo_motor_replacement`. The full mapping is auditable in `merge_map.json`.
- **Non‑destructive:** merging only *adds cross‑links*; each manual keeps its own parent/child/solution structure.

---

## 5. 🗂️ Data model — the fault‑tree schema (`schemas/node.py`)

```mermaid
classDiagram
    class FaultNode {
        +str node_id
        +str title
        +str description
        +NodeType node_type
        +bool is_matchable
        +int depth
        +str parent_id
        +List~str~ children_ids
        +List~str~ solution_ids
        +List~str~ related_ids
        +List~str~ symptoms
        +List~str~ keywords
        +List~str~ context_path
        +str source_document_id
        +Severity severity
        +float confidence
        +float prior_probability
        +to_embedding_doc() str
        +to_qdrant_payload() dict
    }
    class MachineContext {
        +str vendor
        +str machine
        +str subsystem
    }
    class EvidenceSpan {
        +str source_document_id
        +int page
        +str section
        +str text_snippet
    }
    class FaultGraph {
        +List~FaultNode~ nodes
        +leaf_leak_check() dict
    }
    FaultGraph "1" *-- "many" FaultNode
    FaultNode "1" *-- "1" MachineContext
    FaultNode "1" *-- "many" EvidenceSpan
```

The four node types form the tree (current corpus uses PROBLEM → SUB_PROBLEM → SOLUTION_LEAF; `ROOT` exists in the schema but the unified graph's matchable tree starts at depth 1):

```mermaid
flowchart TB
    P["🔴 PROBLEM<br/>depth 1 · matchable ✅<br/>63 nodes"]:::p
    SP["🟠 SUB_PROBLEM<br/>depth 2-4 · matchable ✅<br/>142 nodes"]:::sp
    SL["🟢 SOLUTION_LEAF<br/>action step · matchable ❌<br/>213 nodes"]:::sl
    P -->|children| SP
    SP -->|children| SP
    P -->|solutions| SL
    SP -->|solutions| SL

    classDef p fill:#dc2626,stroke:#7f1d1d,color:#fff;
    classDef sp fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef sl fill:#059669,stroke:#064e3b,color:#fff;
```

**🎤 Talking points**
- **`is_matchable` is the key invariant:** only PROBLEM/SUB_PROBLEM are search targets. Solution leaves are *reached by walking the tree*, never matched directly — this keeps "answers" out of the candidate pool.
- **Every node is evidence‑grounded:** each carries `EvidenceSpan`s (document + page + snippet), which is how the UI can show the engineer the exact manual page. No ungrounded claims.
- **`prior_probability` + `context_path`** make the tree both probabilistic and explainable (you always know the path from top fault to a leaf).

---

## 6. 🧮 What is stored in the vector DB

```mermaid
flowchart LR
    N["📦 FaultNode"]:::data
    subgraph emb["🧮 EMBEDDED text — to_embedding_doc()"]
        E["Title<br/>Path (context_path)<br/>Machine (vendor + machine)<br/>Description<br/>Symptoms<br/>Keywords<br/>Evidence[0] (<= 300 chars)"]:::data
    end
    subgraph pay["🗃️ PAYLOAD — to_qdrant_payload() · 12 fields"]
        P["node_id · node_type · is_matchable<br/>depth · parent_id · title · severity<br/>prior_probability · source_document_id<br/>vendor · machine · subsystem"]:::data
    end
    N --> emb
    N --> pay
    E -->|"🟦 embed-v4.0 · search_document · batch 96"| VEC["➡️ 1536-d vector"]:::cohere
    VEC --> Q
    P --> Q
    Q[("🗂️ Qdrant 'fault_nodes'<br/>1536-d · COSINE · ON_DISK payload<br/>6 payload indexes · UUID5 ids<br/>~418 points")]:::qdrant

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef qdrant fill:#059669,stroke:#064e3b,color:#fff;
    classDef data fill:#e5e7eb,stroke:#6b7280,color:#111827;
```

**What's happening (`indexing/` + `schemas/node.py`):** each node becomes **one point** = a 1536‑d vector (from a *composite* embedding doc) plus a 12‑field filterable payload. Point IDs are a deterministic UUID5 of `node_id`, so re‑indexing is an idempotent upsert.

| Aspect | Value |
|---|---|
| Collection | `fault_nodes` |
| Vector size / metric | **1536** / **COSINE** |
| Indexed payload fields | `node_type`, `source_document_id`, `vendor`, `machine`, `is_matchable`, `depth` |
| Payload storage | on‑disk (`ON_DISK_PAYLOAD=true`) |
| Embedding model | `embed-v4.0`, `input_type=search_document`, batch 96 |
| Upsert batch | 256 · point id = `uuid5(NAMESPACE_DNS, node_id)` |
| Storage volume | `./volumes/qdrant/storage` |

**🎤 Talking points**
- **We embed a *composite document*, not just the title** — title + path + machine + description + symptoms + keywords + first evidence. This packs the most discriminative signal into one vector.
- **Payload ≠ embedded text.** Heavy fields (full description, all evidence, child lists) live in the JSON graph; the payload holds only what we *filter or display* on. Keeps the index lean.
- **Idempotent by construction:** deterministic UUID5 ids mean re‑running indexing never duplicates points.
- ⚠️ **Ops gotcha:** the Qdrant volume lives on persistent studio storage (`./volumes/qdrant`). If that path isn't mounted on boot, the collection looks empty and triggers a needless full Cohere re‑index — check the mount first.

---

## 7. 🔍 Retrieval methodology *(headline)*

```mermaid
flowchart TB
    Q["💬 User query"]:::data
    CLS["🏷️ Classify — regex, no LLM<br/>SPECIFIC / SYMPTOMATIC / VAGUE<br/>➜ depth window"]:::local
    HY{"🧪 HyDE?<br/>off by default"}:::gate
    HYD["🟦 command-a-03-2025<br/>hypothetical doc · temp 0.2"]:::cohere
    EMB["🟦 embed-v4.0<br/>input_type = search_query"]:::cohere
    ANN["🗂️ Qdrant ANN — top_k 40<br/>FILTER is_matchable=true (always)<br/>+ vendor? + depth range"]:::qdrant
    RR["🟦 rerank-v4.0-pro<br/>candidates ➜ top_n = 5<br/>uses ORIGINAL query"]:::cohere
    EXP["🌿 Expand 1-hop<br/>children · solutions · related"]:::local
    OUT["📦 RetrievalResult<br/>top_nodes + expanded + elapsed_ms"]:::data

    Q --> CLS --> HY
    HY -->|no| EMB
    HY -->|yes| HYD --> EMB
    EMB --> ANN --> RR --> EXP --> OUT

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef qdrant fill:#059669,stroke:#064e3b,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef gate fill:#dc2626,stroke:#7f1d1d,color:#fff;
    classDef data fill:#e5e7eb,stroke:#6b7280,color:#111827;
```

**What's happening (`retrieval/pipeline.py`):** a **two‑stage retrieve** — cheap, recall‑oriented ANN first; precise Cohere rerank second — bracketed by a query classifier that narrows the search by tree depth, and a graph expansion that pre‑fetches each hit's sub‑tree.

| Classifier tier | Trigger | Depth window |
|---|---|---|
| **SPECIFIC** | alarm/error code, or ≥12 tokens | 2–10 |
| **SYMPTOMATIC** | ≥5 tokens, or a domain keyword (servo, encoder, overheat…) | 1–5 |
| **VAGUE** | otherwise (short query) | 1–3 |

**🎤 Talking points**
- **Two‑stage retrieval = recall *and* precision.** ANN (cosine) casts a wide net (top‑40); `rerank-v4.0-pro` re‑scores against the *original* query and keeps the best 5. Even if HyDE rewrites the query for embedding, reranking still judges against what the user actually asked.
- **The classifier is deliberately LLM‑free** — pure regex/heuristics, so it adds *zero latency and zero cost* while pruning the search by depth.
- **Hard filter `is_matchable=true` on every query** guarantees solution leaves are never returned as candidates — the agent reaches them by walking the tree.
- **Optional metadata filters** (`vendor`, `depth`) ride along as native Qdrant payload filters — fast because those fields are indexed.
- **HyDE is built but off by default** — available to boost recall on vague queries without re‑architecting.
- **1‑hop expansion** means a single match returns its children, solutions, *and* cross‑manual related nodes — the agent has the local neighborhood ready without extra round‑trips.

---

## 8. 🤖 The agent — LangGraph interactive diagnosis (`agent/graph.py`)

```mermaid
flowchart TB
    S(["▶️ START"]):::data
    RI["🧭 route_intent<br/>parse last message"]:::local
    RN["🔍 retrieve_nodes<br/>Phase-4 retrieve · top_n 7"]:::local
    HS["🌿 handle_selection<br/>expand chosen node"]:::local
    HF["🍴 handle_fork<br/>new branch"]:::local
    DM{"🎚️ detect_mode<br/>rerank >= 0.85 AND gap >= 0.20 ?"}:::gate
    GA["🟦 generate_auto_answer<br/>command-a-03-2025 · Mode B"]:::cohere
    FO["🌳 format_options<br/>interactive tree · Mode A"]:::local
    PS["✅ present_solution<br/>leaf reached"]:::local
    E(["⏹️ END"]):::data

    S --> RI
    RI -->|new_query| RN
    RI -->|selection| HS
    RI -->|fork| HF
    HF --> RN
    RN --> DM
    DM -->|Mode B| GA --> E
    DM -->|Mode A| FO --> E
    HS -->|leaf| PS --> E
    HS -->|more options| FO --> E

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef gate fill:#dc2626,stroke:#7f1d1d,color:#fff;
    classDef data fill:#e5e7eb,stroke:#6b7280,color:#111827;
```

**What's happening:** a stateful graph routes each message to *new query*, *selection*, or *fork*. After retrieval it picks one of **two modes**; the user then drills down the fault tree (or forks an alternate hypothesis) until a solution leaf is reached. State is checkpointed per `thread_id` (`MemorySaver`), so the conversation has memory of the path so far.

**🎤 Talking points**
- **Mode A vs Mode B — confidence‑gated UX.** Mode B (auto‑answer) fires **only** when the top result is both *confident* (rerank ≥ 0.85) **and** *clearly ahead* (gap ≥ 0.20). Otherwise Mode A presents the ranked options as an interactive tree — the system doesn't bluff a single answer when it isn't sure.
- **Forking = multiple hypotheses.** An engineer can branch off any node to explore an alternate cause without losing the main path — modeled as named branches in state.
- **Probabilities are normalized per level** so the options the engineer sees always sum to 100% — readable as "45% likely / 30% / …".
- **Deterministic control flow, LLM only where it adds value:** routing/selection are code; the LLM is used for the Mode‑B narrative answer. Cheaper, more predictable, easier to test.

---

## 9. 🌐 Online request flow — what goes out to the user

```mermaid
sequenceDiagram
    autonumber
    actor U as 🔧 Engineer
    participant FE as ⚛️ React UI
    participant API as 🧰 FastAPI
    participant SS as 🧩 session_service
    participant M as 🟪 mem0
    participant AG as 🤖 LangGraph
    participant RET as 🔍 Retrieval
    participant COH as 🟦 Cohere
    participant QD as 🗂️ Qdrant

    U->>FE: type fault question
    FE->>API: POST /api/session/{id}/message
    API->>SS: send_message(text, vendor)
    SS->>M: recall(text)
    M-->>SS: relevant memories
    SS->>AG: invoke(graph, thread_id)
    AG->>RET: retrieve(query + context)
    RET->>COH: embed (search_query)
    RET->>QD: ANN search (filters)
    QD-->>RET: candidates
    RET->>COH: rerank-v4.0-pro
    COH-->>RET: top 5
    RET-->>AG: RetrievalResult
    AG->>COH: command-a-03-2025 (Mode B only)
    AG-->>SS: SessionState
    SS->>M: remember(turn)
    SS-->>API: serialized state
    API-->>FE: JSON {messages, options, path, mode, recalled}
    FE-->>U: 💬 answer / options + PDF evidence
```

**🎤 Talking points**
- **The response is rich, not just text:** the UI gets the ranked `options`, the navigation `path`/`branches`, the chosen `mode`, and `recalled` memories — enough to render the interactive tree *and* explain itself.
- **Memory is recall‑before / remember‑after**, scoped per session — and wrapped so any mem0 failure is swallowed (the answer still returns).
- **One synchronous call** does recall → agent → retrieval → (optional) generation → persist, then returns. If Cohere is exhausted the endpoint returns **503** rather than a wrong answer.

---

## 10. 🧰 Dashboard API surface + dependencies (`dashboard/`)

```mermaid
flowchart LR
    subgraph R["🧰 5 Routers — prefix /api"]
        OV["overview"]:::local
        GR["graph"]:::local
        PD["pdf"]:::local
        SE["session"]:::local
        PL["playground"]:::local
    end
    subgraph SV["⚙️ 5 Services"]
        EVS["eval_service"]:::local
        GRS["graph_service"]:::local
        PDS["pdf_service"]:::local
        SSV["session_service"]:::local
        RSV["retrieval_service"]:::local
    end
    subgraph D["🔌 Singletons — lru_cache"]
        POOL["🟦 Cohere pool"]:::cohere
        QC["🗂️ Qdrant client"]:::qdrant
        GAPP["🤖 compiled graph"]:::local
        MEM["🟪 mem0"]:::mem
    end
    OV --> EVS
    GR --> GRS
    PD --> PDS
    SE --> SSV
    PL --> RSV
    SSV --> GAPP & MEM
    RSV --> POOL & QC & MEM
    GAPP --> POOL & QC

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef qdrant fill:#059669,stroke:#064e3b,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef mem fill:#9333ea,stroke:#581c87,color:#fff;
```

| Router | Key endpoints | Purpose |
|---|---|---|
| `overview` | `GET /api/overview` | corpus stats + eval metrics for landing page |
| `graph` | `GET /api/graphs`, `/graphs/{id}`, `/graphs/{id}/search`, `/nodes/{id}` | browse/search fault graphs (React‑Flow payload) |
| `pdf` | `GET /api/nodes/{id}/pdf`, `/pdf/{doc}/page/{n}.png` | map evidence → highlighted PDF page image |
| `session` | `POST /api/session`, `POST /api/session/{id}/message`, `GET /api/session/{id}` | run the agent / chat |
| `playground` | `POST /api/retrieve` | raw retrieval (bypasses the agent) |
| _app_ | `GET /api/health` + SPA static serve | health + serves the built React app |

**🎤 Talking points**
- **Clean layering:** routers (HTTP) → services (logic) → singletons (Cohere/Qdrant/graph/mem0). Heavy clients are created **once** via `lru_cache` and shared.
- **The `playground` endpoint is a debugging superpower** — hit retrieval directly (with `top_k`, `hyde`, `vendor`) to inspect ranking without the agent in the way. Great for demos and tuning.
- **PDF grounding is a first‑class feature:** the UI can jump from any node to the *highlighted region* on the source page — fuzzy‑matched back to OCR bounding boxes.
- **Single deployable:** FastAPI serves both `/api/*` and the built React SPA (one container, port 8050).

---

## 11. 📊 Evaluation — how we know it works (`eval/`)

```mermaid
flowchart LR
    GOLD["📋 gold_queries.jsonl"]:::data --> T1["1️⃣ Retrieval hit@k<br/>ANN vs rerank vs hierarchical"]:::local
    SYN["📋 synthetic_qa.jsonl"]:::data --> T2["2️⃣ RAGAS<br/>faithfulness · relevancy · context-recall"]:::cohere
    SCN["📋 scenarios.py"]:::data --> T3["3️⃣ Regression<br/>canned scenarios · pytest"]:::local
    T1 --> R1["📁 track1_results.json<br/>hit@5: ANN 1.00 · hier 1.00"]:::data
    T2 --> R2["📁 ragas_scores.json<br/>faith 0.64 · rel 0.65 · recall 0.71"]:::data
    T3 --> R3["✅ pass / fail gate"]:::data
    R1 & R2 --> OVP["📊 Dashboard Overview"]:::data

    classDef cohere fill:#2563eb,stroke:#1e3a8a,color:#fff;
    classDef local fill:#f59e0b,stroke:#92400e,color:#1f2937;
    classDef data fill:#e5e7eb,stroke:#6b7280,color:#111827;
```

| Track | What it measures | Headline result |
|---|---|---|
| **1 — Retrieval** | hit@{1,3,5} for ANN, rerank, and *hierarchical* (gold node or its parent/child) | ANN hit@5 **1.00**; hier‑rerank hit@5 **1.00**, hit@1 **0.81** (27 queries) |
| **2 — RAGAS** | answer faithfulness / relevancy / context‑recall | **0.64 / 0.65 / 0.71** (17 Q&A) |
| **3 — Regression** | canned scenarios must surface expected nodes in top‑5 | pass/fail in CI (`pytest`) |

**🎤 Talking points**
- **Read the metrics honestly:** *ANN* recall is essentially perfect (gold node in top‑5 every time). Strict *exact‑node* rerank hit@5 is ~0.56 — but that's because the reranker often promotes a **sibling/parent** of the exact gold node, which is *fine* for an interactive tree. The **hierarchical** metric (the one that matches the UX) is **1.00 @5 / 0.81 @1**. This is the number to quote.
- **Three independent lenses:** retrieval quality (Track 1), generation quality (Track 2, RAGAS), and behavioral regression (Track 3) — so a change that helps one and hurts another is caught.
- **RAGAS at ~0.64–0.71 is a solid baseline** for a strict "use only retrieved context" prompt; it's the obvious next lever (better evidence selection / answer prompt).
- **Metrics are surfaced in the dashboard Overview** — non‑engineers can see system health without running anything.

---

## 🧠 Appendix A — Model & service registry (exact IDs)

| Where | Provider | Model / Image | Notes |
|---|---|---|---|
| Layout OCR | vLLM (self‑hosted, GPU) | `rednote-hilab/dots.mocr` | image `vllm/vllm-openai:v0.11.0`, max‑model‑len 24576 |
| Image classify / figure / table / extraction / HyDE / agent answer / eval | **Cohere** | **`command-a-03-2025`** | the single generation/extraction LLM |
| Embeddings (index + query) | **Cohere** | **`embed-v4.0`** | 1536‑d; `search_document` (index) vs `search_query` (retrieve) |
| Reranking | **Cohere** | **`rerank-v4.0-pro`** | highest accuracy; `…-fast` available for latency |
| Short‑term memory (optional) | OpenRouter | `google/gemini-3.1-flash-lite` + `google/gemini-embedding-2` (3072‑d) | via mem0, separate `mem0_fta` Qdrant collection |
| Tracing (optional) | Langfuse | — | enabled only if keys present |
| Vector DB | Qdrant | `qdrant/qdrant:v1.12.4` | collection `fault_nodes` |

> **⭐ Key message for the CTO:** the **core RAG path — embed, rerank, generate — is 100% Cohere.** dots.mocr is OCR‑only (offline, GPU); mem0/OpenRouter is an *optional* chat‑memory side‑car, fully isolated in its own collection and safe to disable. Cohere calls go through a **multi‑key pool** that rotates on rate‑limits (429) and hard‑stops cleanly if budget is exhausted.

## ⚙️ Appendix B — Key parameters

| Parameter | Value | Where |
|---|---|---|
| ANN `top_k` | 40 (API default) / 20 (CLI) | `retrieval/pipeline.py`, `searcher.py` |
| Rerank `top_n` | 5 | `reranker.py` |
| Embed batch / Upsert batch | 96 / 256 | `embedder.py` / `indexer.py` |
| Merge cosine prefilter | ≥ 0.48 | `merger/pipeline.py` |
| Merge combined score | ≥ 0.40 = 0.70·cos + 0.15·symptom + 0.15·keyword | `merger/matcher.py` |
| Mode‑B gate | rerank ≥ 0.85 **and** gap ≥ 0.20 | `agent/probability.py` |
| Sibling probability sum | 1.0 ± 0.05 (retry ×3) | `extraction/` |
| CJK garbage threshold | ≥ 5% → drop region | `ocr/lang_filter.py` |
| dots.mocr token budget | 16384 (adaptive shrink retry) | `ocr/pipeline.py` |

## 📦 Appendix C — Corpus

| Vendor | Machine | Pages | Text layer? | OCR route | Nodes |
|---|---|---|---|---|---|
| AXIOM | M‑16iB/20 & M‑16iB/10L | 138 | yes | pymupdf‑first | 162 |
| HELIOS | HELIOS Assembly Line | 254 | yes | pymupdf‑first | 160 |
| Nova | Mill-200‑Mate | 112 | **no** | **dots.mocr‑primary** | 64 |
| VERTEX | VERTEX‑520‑45S | 35 | yes | pymupdf‑first | 19 |
| ORION | ORION 10‑16 | 53 | yes | pymupdf‑first | 13 |
| **Total** | **5 manuals** | **592** | — | — | **418** |

---

## ▶️ How to run (for reference)

| Goal | Command |
|---|---|
| Full stack (Qdrant + index + UI on :8050) | `make up` |
| Dashboard (API + built React UI) | `make dashboard` |
| Interactive agent (CLI) | `make agent` |
| Offline pipeline | `make mass-run` → `make phase2` → `make index-all` → `make merge` |
| Evaluation | `make eval-track1` · `make eval-track2` · `make eval-track3` · `make eval-report` |

*Generated from a verified read of the live codebase. All model IDs, parameters, and counts are cited to source files / data artifacts.*
