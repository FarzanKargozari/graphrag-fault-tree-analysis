#!/bin/bash
# Double-click on a Mac to describe every figure with the vision model. Takes hours, so start it in the evening.
# You can stop it and start it again: finished figures are kept.
cd "$(dirname "$0")/.." || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH:/Applications/Ollama.app/Contents/Resources" PYTHONPATH=src PYTHONUNBUFFERED=1
command -v ollama >/dev/null || { echo "Install Ollama first: https://ollama.com/download"; exit 1; }
curl -s -m 3 localhost:11434 >/dev/null || { ollama serve >/dev/null 2>&1 & sleep 3; }
size=7b; [ "$(sysctl -n hw.memsize)" -le 8589934592 ] && size=3b
export VISION_MODEL="${VISION_MODEL:-qwen2.5vl:$size}"
caffeinate -i -w $$ &                      # keep the Mac awake while this runs
for try in 1 2 3 4 5; do
  ollama show "$VISION_MODEL" >/dev/null 2>&1 && break
  echo "Downloading $VISION_MODEL (3 GB or more), try $try"
  ollama pull "$VISION_MODEL"
done
ollama show "$VISION_MODEL" >/dev/null 2>&1 || { echo "The download did not finish. Start this file again later."; exit 1; }
.venv/bin/python -m manualchat.build --embed-only --describe && echo "Done. You can close this window."
