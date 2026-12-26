#!/bin/bash
# Double-click on a Mac to download the free models for the Maintenance Copilot. Several GB.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH:/Applications/Ollama.app/Contents/Resources"
command -v ollama >/dev/null || { echo "Install Ollama first: https://ollama.com/download"; exit 1; }
curl -s -m 3 localhost:11434 >/dev/null || { ollama serve >/dev/null 2>&1 & sleep 3; }
size=7b; [ "$(sysctl -n hw.memsize)" -le 8589934592 ] && size=3b
cd "$(dirname "$0")/.." || exit 1
[ -x .venv/bin/python ] && PYTHONPATH=src HF_HUB_DISABLE_TELEMETRY=1 .venv/bin/python -m manualchat.rerank
[ -x .venv/bin/python ] && PYTHONPATH=src HF_HUB_DISABLE_TELEMETRY=1 .venv/bin/python -m manualchat.guard
ollama pull "qwen2.5:$size" && ollama pull nomic-embed-text && ollama pull "qwen2.5vl:$size" && echo "Done. Start run.command again."
