#!/bin/bash
# Double-click on a Mac to start the manual assistant. The first run installs the Python packages.
# For written answers, double-click get-models.command once.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH:/Applications/Ollama.app/Contents/Resources" PYTHONPATH=src
for v in python3.13 python3.12 python3.11 python3.10; do command -v $v >/dev/null && PY=$v && break; done
[ -z "$PY" ] && { echo "Install Python 3.12 first: https://www.python.org/downloads/"; exit 1; }
if ! cmp -s requirements-manualchat.txt .venv/ready; then   # the first run, or the list of packages has changed
  echo "Installing Python packages"
  { [ -x .venv/bin/python ] || $PY -m venv .venv; } && .venv/bin/pip install -q -r requirements-manualchat.txt && cp requirements-manualchat.txt .venv/ready || exit 1
fi
if [ "$(sysctl -n hw.memsize)" -le 8589934592 ]; then
  export CHAT_MODEL="${CHAT_MODEL:-qwen2.5:3b}" VISION_MODEL="${VISION_MODEL:-qwen2.5vl:3b}"
fi
echo "Memory: $(($(sysctl -n hw.memsize) / 1073741824)) GB. Free disk: $(df -h . | awk 'NR==2 {print $4}')"
if ! curl -s -m 3 localhost:11434 >/dev/null && command -v ollama >/dev/null; then
  ollama serve >/dev/null 2>&1 &
  sleep 3
fi
if curl -s -m 3 localhost:11434 >/dev/null; then
  ollama list
  if ! ollama show "${CHAT_MODEL:-qwen2.5:7b}" >/dev/null 2>&1; then   # use the qwen2.5 that is already here
    have=$(ollama list | awk '/^qwen2.5:/ {print $1}' | sort | head -1)
    [ -n "$have" ] && export CHAT_MODEL="$have" && echo "Using $have"
  fi
  if [ -f data/manualchat/library.json ] && [ ! -f data/manualchat/vectors.npz ] && ollama show "${EMBED_MODEL:-nomic-embed-text}" >/dev/null 2>&1; then
    .venv/bin/python -m manualchat.build --embed-only
  fi
else
  echo "Ollama is not installed or not running. The app starts with page search only."
fi
[ -f data/manualchat/library.json ] || .venv/bin/python -m manualchat.build data/manuals || exit 1
pkill -f "streamlit run src/manualchat/app.py" && sleep 2   # a copy that is still open would keep the old program
.venv/bin/streamlit run src/manualchat/app.py --browser.gatherUsageStats false --server.address localhost --client.toolbarMode viewer
