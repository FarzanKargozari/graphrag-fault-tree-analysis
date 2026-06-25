# nvm node: pick the highest installed version, fall back to system PATH if absent
NVM_NODE_BIN := $(shell ls -d $(HOME)/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -1)
ifneq ($(NVM_NODE_BIN),)
export PATH := $(NVM_NODE_BIN):$(PATH)
endif

.PHONY: install sample up frontend qdrant-up qdrant-down smoke test lint clean

install:
	uv sync --all-extras

# ── Demo: populate data/ from the synthetic sample corpus, then serve ──────────
# Runs with NO real manuals and NO GPU/API keys (OCR is pre-baked into the sample).
sample:
	mkdir -p data/processed
	cp -r data/sample/processed/. data/processed/
	@echo "✅ synthetic sample corpus copied into data/processed/"

frontend:
	cd frontend && npm ci && npm run build

up: sample
	uv run python -m gfta.dashboard

qdrant-up:
	mkdir -p ./volumes/qdrant/storage \
	         ./volumes/qdrant/snapshots \
	         ./volumes/qdrant/config \
	         ./volumes/hf_cache \
	         ./volumes/vllm_cache
	docker compose up -d

qdrant-down:
	docker compose down

smoke:
	uv run python -m gfta.pipeline.smoke

test:
	uv run pytest tests/ -v

lint:
	uv run ruff check src/ tests/

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ipynb_checkpoints -exec rm -rf {} + 2>/dev/null || true

# Usage: make newphase PHASE=ocr
#   Creates src/gfta/<PHASE>/ with __init__.py
newphase:
	@test -n "$(PHASE)" || (echo "Usage: make newphase PHASE=<name>" && exit 1)
	@mkdir -p src/gfta/$(PHASE)
	@touch src/gfta/$(PHASE)/__init__.py
	@echo "✅ Created src/gfta/$(PHASE)/"

# Usage: make newdata DIR=ocr_markdown
newdata:
	@test -n "$(DIR)" || (echo "Usage: make newdata DIR=<name>" && exit 1)
	@mkdir -p data/processed/$(DIR)
	@echo "✅ Created data/processed/$(DIR)/"

# Show tree without noise
tree:
	@tree -I "__pycache__|*.egg-info|.venv|uv.lock" -L 4 --dirsfirst

clean-pdfs:
	uv run jupyter nbconvert --to notebook --execute \
	    --inplace notebooks/02_pdf_cleaning.ipynb

ocr-serve:
	docker compose up -d dots_mocr
	@echo "warming up vLLM (~3 min on first run)…"
	@sleep 5 && docker compose logs --tail=10 dots_mocr

ocr-stop:
	docker compose stop dots_mocr

ocr-health:
	uv run python -m gfta.ocr.pipeline --health

ocr-one:
	@test -n "$(MANUAL)" || (echo "Usage: make ocr-one MANUAL=<clean_id> PAGE=<n>" && exit 1)
	uv run python -m gfta.ocr.pipeline --manual $(MANUAL) --page $(PAGE)

ocr-manual:
	@test -n "$(MANUAL)" || (echo "Usage: make ocr-manual MANUAL=<clean_id>" && exit 1)
	uv run python -m gfta.ocr.pipeline --manual $(MANUAL)

ocr-all:
	@echo "📄 Counting pending pages..."
	@TOTAL=$$(python3 -c "import fitz, glob; print(sum(fitz.open(f).page_count for f in glob.glob('data/raw/*.pdf')))" 2>/dev/null || echo "0"); \
	DONE=$$(find data/processed/ocr_pages -name "page_*.json" 2>/dev/null | wc -l | tr -d ' '); \
	PENDING=$$((TOTAL - DONE)); \
	SECS_PER_PAGE=45; \
	EST_MIN=$$((PENDING * SECS_PER_PAGE / 60)); \
	echo "📊 Total pages: $$TOTAL | Done: $$DONE | Pending: $$PENDING"; \
	echo "⏱  Estimated time: ~$$EST_MIN min (at $${SECS_PER_PAGE}s/page)"; \
	echo "🚀 Starting OCR..."; \
	START=$$(date +%s); \
	uv run python -m gfta.ocr.pipeline --all; \
	END=$$(date +%s); \
	ELAPSED=$$(((END - START) / 60)); \
	echo "✅ Done in $$ELAPSED min"

ocr-status:
	@find data/processed/ocr_pages -name "page_*.md" 2>/dev/null | wc -l | xargs -I{} echo "Pages completed: {}"

profile:
	uv run jupyter nbconvert --to notebook --execute \
	    --ExecutePreprocessor.kernel_name=gfta \
	    --inplace notebooks/03_corpus_profile.ipynb

ocr-logs:
	docker compose logs --tail=80 dots_mocr

ocr-models:
	curl -fsS http://localhost:8000/v1/models | uv run python -m json.tool

ocr-test-curl:
	@curl -fsS http://localhost:8000/v1/chat/completions \
	  -H "Content-Type: application/json" \
	  -d '{"model":"dots.mocr","messages":[{"role":"user","content":"hi"}],"max_tokens":10}' \
	  | uv run python -m json.tool

ocr-diagnose:
	@test -n "$(MANUAL)" || (echo "Usage: make ocr-diagnose MANUAL=<id> PAGE=<n> [DPI=200]" && exit 1)
	uv run python -m gfta.ocr.diagnose --manual $(MANUAL) --page $(PAGE) $(if $(DPI),--dpi $(DPI),)

ocr-stitch:
	@test -n "$(MANUAL)" || (echo "Usage: make ocr-stitch MANUAL=<clean_id>  OR  make ocr-stitch-all" && exit 1)
	uv run python -m gfta.ocr.stitch --manual $(MANUAL)

ocr-stitch-all:
	uv run python -m gfta.ocr.stitch --all

overlay-one:
	@test -n "$(MANUAL)" || (echo "Usage: make overlay-one MANUAL=<id> PAGE=<n> [WITH_TEXT=1]" && exit 1)
	uv run python -m gfta.ocr.overlay --manual $(MANUAL) --page $(PAGE) $(if $(WITH_TEXT),--with-text,)

overlay-manual:
	@test -n "$(MANUAL)" || (echo "Usage: make overlay-manual MANUAL=<id> [WITH_TEXT=1]" && exit 1)
	uv run python -m gfta.ocr.overlay --manual $(MANUAL) $(if $(WITH_TEXT),--with-text,)

overlay-all:
	uv run python -m gfta.ocr.overlay --all $(if $(WITH_TEXT),--with-text,)

# === Mass run with multi-key Cohere pool + Rich dashboard ===
.PHONY: keys-status keys-test mass-run mass-run-retry mass-run-manual mass-run-pages

keys-status:
	uv run python -m gfta.ocr.cohere_pool

keys-test:
	uv run python -m gfta.ocr.cohere_pool --test

mass-run:
	uv run python -m gfta.ocr.mass_run $(if $(MANUALS),--manuals $(MANUALS),) $(if $(CONCURRENCY),--concurrency $(CONCURRENCY),)

mass-run-retry:
	uv run python -m gfta.ocr.mass_run --retry

# === Telegram notifier ===
.PHONY: notifier-test notifier-status notifier-clear

notifier-test:
	@uv run python -c "from gfta.ocr.notifier import notifier; n=notifier(); print('enabled:', n.enabled); print('subscribed chats:', len(n._chats))"

notifier-status:
	@cat data/processed/notifier_auth.json 2>/dev/null || echo "(no subscribers yet — send /start <password> to your bot)"

mass-run-manual:  ## Mass run for one manual: make mass-run-manual MANUAL=<id>
	@test -n "$(MANUAL)" || (echo "Usage: make mass-run-manual MANUAL=<clean_id>" && exit 1)
	uv run python -m gfta.ocr.mass_run --manuals $(MANUAL) $(if $(CONCURRENCY),--concurrency $(CONCURRENCY),)

mass-run-pages:  ## Mass run specific pages: make mass-run-pages MANUAL=<id> PAGES=10,20,30
	@test -n "$(MANUAL)" || (echo "Usage: make mass-run-pages MANUAL=<clean_id> PAGES=N,N,N" && exit 1)
	@test -n "$(PAGES)" || (echo "Usage: make mass-run-pages MANUAL=<clean_id> PAGES=N,N,N" && exit 1)
	uv run python -m gfta.ocr.mass_run --manuals $(MANUAL) --pages $(PAGES)

notifier-clear:  ## Wipe all Telegram subscribers (forces re-auth)
	@rm -f data/processed/notifier_auth.json && echo "subscribers cleared"
notifier-listen:  ## Foreground Telegram poller; send /start <pass> to subscribe
	@uv run python -c "from gfta.ocr.notifier import notifier; notifier().serve()"


# === Stack readiness (dots.mocr vLLM server) ===
.PHONY: stack-up stack-down stack-status stack-wait stack-ready

stack-up:  ## Bring up dots.mocr Docker stack (does NOT OCR anything)
	@echo "▶ Bringing up Docker compose..."
	docker compose up -d
	@echo ""
	@echo "▶ Containers:"
	@docker compose ps
	@echo ""
	@$(MAKE) -s stack-wait

stack-wait:  ## Block until dots.mocr is healthy (max 5 minutes)
	@echo "▶ Waiting for dots.mocr vLLM server (http://localhost:8000)..."
	@for i in $$(seq 1 60); do \
		if curl -sf http://localhost:8000/v1/models -o /dev/null 2>&1; then \
			echo "✅ dots.mocr is ready (after $$i polls)"; \
			exit 0; \
		fi; \
		printf "."; \
		sleep 5; \
	done; \
	echo ""; \
	echo "❌ dots.mocr did not become ready in 5 minutes"; \
	echo "   Check logs: make ocr-logs"; \
	exit 1

stack-ready:  ## Quick health check (no waiting)
	@echo "▶ dots.mocr health check:"
	@curl -sf http://localhost:8000/v1/models 2>&1 \
		&& echo "✅ vLLM server responding" \
		|| echo "❌ vLLM not responding (run 'make stack-up')"
	@echo ""
	@echo "▶ Cohere key pool:"
	@uv run python -m gfta.ocr.cohere_pool 2>&1 | head -10
	@echo ""
	@echo "▶ Telegram notifier:"
	@uv run python -c "from gfta.ocr.notifier import notifier; n=notifier(); print('  enabled:', n.enabled, ' subscribers:', len(n._chats))"

stack-status:  ## Show all stack components
	@$(MAKE) -s stack-ready

stack-down:  ## Stop the dots.mocr stack
	docker compose down

refine-cohere:  ## Targeted Cohere re-call for pages with empty image classifications
	uv run python -m gfta.ocr.refine_cohere $(if $(MANUALS),--manuals $(MANUALS),) $(if $(CONCURRENCY),--concurrency $(CONCURRENCY),)

refine-scan:  ## Count pages needing refinement (no API calls)
	@uv run python -m gfta.ocr.refine_cohere --scan-only


# =============================================================================
# Phase 2 — Fault Graph Extraction
# =============================================================================
.PHONY: stitch-one freq-cues freq-cues-all extract-one extract-all extract-retry assemble-one assemble-all validate-graphs phase2

stitch-one:  ## Stitch one manual: make stitch-one MANUAL=<clean_id>
	@test -n "$(MANUAL)" || (echo "Usage: make stitch-one MANUAL=<clean_id>" && exit 1)
	uv run python -m gfta.ocr.stitch --manual $(MANUAL)

freq-cues:  ## Aggregate frequency cues for one manual: make freq-cues MANUAL=<clean_id>
	@test -n "$(MANUAL)" || (echo "Usage: make freq-cues MANUAL=<clean_id>" && exit 1)
	uv run python -m gfta.extraction.freq_cues --manual $(MANUAL)

freq-cues-all:  ## Aggregate frequency cues for all manuals
	uv run python -m gfta.extraction.freq_cues --all

extract-one:  ## Extract fault nodes for one manual: make extract-one MANUAL=<clean_id>
	@test -n "$(MANUAL)" || (echo "Usage: make extract-one MANUAL=<clean_id> [CONCURRENCY=4]" && exit 1)
	uv run python -m gfta.extraction.mass_extract --manual $(MANUAL) $(if $(CONCURRENCY),--concurrency $(CONCURRENCY),)

extract-all:  ## Extract fault nodes for all manuals
	uv run python -m gfta.extraction.mass_extract --all $(if $(CONCURRENCY),--concurrency $(CONCURRENCY),)

extract-retry:  ## Retry failed/missing extractions
	uv run python -m gfta.extraction.mass_extract --retry $(if $(CONCURRENCY),--concurrency $(CONCURRENCY),)

assemble-one:  ## Assemble fault graph for one manual: make assemble-one MANUAL=<clean_id>
	@test -n "$(MANUAL)" || (echo "Usage: make assemble-one MANUAL=<clean_id>" && exit 1)
	uv run python -m gfta.extraction.assembler --manual $(MANUAL)

assemble-all:  ## Assemble fault graphs for all manuals
	uv run python -m gfta.extraction.assembler --all

validate-graphs:  ## Run leaf-leak validation on all assembled graphs
	uv run python -m gfta.extraction.assembler --validate

phase2:  ## Full Phase 2 pipeline: stitch → freq-cues → extract → assemble
	$(MAKE) ocr-stitch-all
	$(MAKE) freq-cues-all
	$(MAKE) extract-all
	$(MAKE) assemble-all
	$(MAKE) validate-graphs


# =============================================================================
# Phase 3 — Vector Indexing + QA Visualization
# =============================================================================
.PHONY: index-one index-all viz-graph viz-all

index-one:  ## Index one manual into Qdrant: make index-one MANUAL=<id>
	@test -n "$(MANUAL)" || (echo "Usage: make index-one MANUAL=<clean_id>" && exit 1)
	uv run python -m gfta.indexing.mass_index --manual $(MANUAL)

index-all:  ## Index all 5 fault graphs into Qdrant
	uv run python -m gfta.indexing.mass_index --all

viz-graph:  ## Render static Plotly fault tree for one manual: make viz-graph MANUAL=<id>
	@test -n "$(MANUAL)" || (echo "Usage: make viz-graph MANUAL=<clean_id>" && exit 1)
	uv run python -m gfta.viz.graph --manual $(MANUAL)

viz-all:  ## Render static Plotly fault trees for all 5 manuals
	@for m in axiom_ar500_operator_manual helios_troubleshooting_guide nova_mill_user_manual vertex_lathe_operator_manual orion_press_operator_manual; do \
		uv run python -m gfta.viz.graph --manual $$m; \
	done


# =============================================================================
# Phase 3.5 — Cross-Manual Graph Merger
# =============================================================================
.PHONY: merge merge-dry-run

merge:  ## Phase 3.5: merge equivalent nodes across manuals → unified_fault_graph.json + merge_map.json
	uv run python -m gfta.merger.mass_merge

merge-dry-run:  ## Phase 3.5: dry-run merger — find pairs/clusters, skip file writes
	uv run python -m gfta.merger.mass_merge --dry-run


# =============================================================================
# Phase 4 — Retrieval Pipeline (embed + ANN + rerank + expand)
# =============================================================================
.PHONY: retrieve retrieve-vendor

retrieve:  ## Phase 4: run a retrieval query: make retrieve QUERY="robot arm not moving"
	@test -n "$(QUERY)" || (echo 'Usage: make retrieve QUERY="<fault description>" [VENDOR=AXIOM] [TOP_K=20] [TOP_N=5]' && exit 1)
	uv run python -m gfta.retrieval.query $(if $(VENDOR),--vendor $(VENDOR),) \
	    $(if $(TOP_K),--top-k $(TOP_K),) \
	    $(if $(TOP_N),--top-n $(TOP_N),) \
	    "$(QUERY)"

retrieve-verbose:  ## Phase 4: retrieval with INFO logs: make retrieve-verbose QUERY="..."
	@test -n "$(QUERY)" || (echo 'Usage: make retrieve-verbose QUERY="<fault description>"' && exit 1)
	uv run python -m gfta.retrieval.query --verbose \
	    $(if $(VENDOR),--vendor $(VENDOR),) \
	    "$(QUERY)"


# =============================================================================
# Phase 5 — LangGraph Agent
# =============================================================================
.PHONY: agent agent-demo agent-vendor

agent:  ## Phase 5: start interactive fault diagnosis REPL
	uv run python -m gfta.agent.cli

agent-demo:  ## Phase 5: run canned demo queries (non-interactive)
	uv run python -m gfta.agent.cli --demo

agent-vendor:  ## Phase 5: start agent filtered to one vendor: make agent-vendor VENDOR=AXIOM
	@test -n "$(VENDOR)" || (echo "Usage: make agent-vendor VENDOR=<AXIOM|HELIOS|Nova|VERTEX|ORION>" && exit 1)
	uv run python -m gfta.agent.cli --vendor $(VENDOR)


# =============================================================================
# Phase 6 — Evaluation (retrieval precision + Ragas + regression)
# =============================================================================
.PHONY: eval-seed eval-track1 eval-track2 eval-track3 eval-all eval-report

eval-seed:  ## Phase 6: generate gold query candidates → eval/gold_queries_candidates.jsonl
	uv run python eval/seed_gold.py $(if $(COUNT),--count $(COUNT),)

eval-track1:  ## Phase 6: retrieval hit@k precision/recall (needs gold_queries.jsonl)
	uv run python eval/track1_retrieval.py $(if $(TOP_K),--top-k $(TOP_K),) $(if $(TOP_N),--rerank-top-n $(TOP_N),)

eval-track2-setup:  ## Phase 6: generate synthetic_qa.jsonl for Ragas (Step 1)
	uv run python eval/track2_ragas.py --setup $(if $(MAX_PAIRS),--max-pairs $(MAX_PAIRS),)

eval-track2:  ## Phase 6: run Ragas metrics (needs synthetic_qa.jsonl from eval-track2-setup)
	uv run python eval/track2_ragas.py $(if $(MAX_SAMPLES),--max-samples $(MAX_SAMPLES),)

eval-track3:  ## Phase 6: regression suite (pytest) — requires Qdrant up
	uv run pytest eval/track3_regression.py -v

eval-report:  ## Phase 6: print evaluation summary across all 3 tracks
	uv run python eval/report.py

eval-all:  ## Phase 6: run all 3 tracks + print report (Qdrant must be up)
	$(MAKE) eval-track1
	$(MAKE) eval-track2
	uv run pytest eval/track3_regression.py -v && \
	    uv run python eval/report.py --track3-result pass || \
	    uv run python eval/report.py --track3-result fail


# =============================================================================
# Phase 7 — Interactive Dashboard (FastAPI + React)
# =============================================================================
.PHONY: up dashboard dashboard-api frontend-install frontend-build frontend-dev

up:  ## 🚀 ONE COMMAND: Qdrant + index + build frontend + serve dashboard (http://localhost:8050)
	@echo "▶ [1/4] Starting Qdrant…"
	docker compose up -d qdrant
	@for i in $$(seq 1 30); do curl -sf http://localhost:6333/collections >/dev/null 2>&1 && { echo "  ✅ Qdrant ready"; break; }; sleep 1; done
	@echo "▶ [2/4] Ensuring fault graph is indexed…"
	@POINTS=$$(curl -sf http://localhost:6333/collections/fault_nodes 2>/dev/null | python3 -c "import sys,json;print(json.load(sys.stdin)['result']['points_count'])" 2>/dev/null || echo 0); \
	if [ "$$POINTS" -ge 1 ]; then echo "  ✅ already indexed ($$POINTS points)"; else echo "  indexing 418 nodes (uses Cohere embed)…"; $(MAKE) index-all; fi
	@echo "▶ [3/4] Ensuring frontend deps…"
	@test -d frontend/node_modules || $(MAKE) frontend-install
	@echo "▶ [4/4] Building frontend + serving on http://localhost:8050 (Ctrl-C to stop)…"
	$(MAKE) dashboard

dashboard: frontend-build  ## Build frontend then serve dashboard (API + UI) on :8050
	uv run python -m gfta.dashboard $(if $(PORT),--port $(PORT),)

dashboard-api:  ## Backend only, with auto-reload (dev): API on :8050
	uv run python -m gfta.dashboard --reload $(if $(PORT),--port $(PORT),)

frontend-install:  ## Install frontend npm dependencies
	cd frontend && npm install

frontend-build:  ## Production build of the React frontend → frontend/dist
	cd frontend && npm run build

frontend-dev:  ## Vite dev server on :5173 (proxies /api → :8050). Run `make dashboard-api` too.
	cd frontend && npm run dev

# ── Dockerized dashboard ──────────────────────────────────────────────────────
.PHONY: docker-build docker-up docker-down docker-logs

docker-build:  ## Build the slim dashboard image (frontend + FastAPI)
	docker compose build dashboard

docker-up: docker-build  ## 🐳 Run dashboard + Qdrant in Docker → http://localhost:8050
	docker compose up -d qdrant dashboard
	@echo "✅ Dashboard: http://localhost:8050  (logs: make docker-logs)"

docker-down:  ## Stop the dockerized dashboard (Qdrant keeps running)
	docker compose stop dashboard

docker-logs:  ## Tail the dashboard container logs
	docker compose logs -f dashboard
