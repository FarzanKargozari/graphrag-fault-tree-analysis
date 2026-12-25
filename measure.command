#!/bin/bash
# Double-click on a Mac to measure the assistant with the models in Ollama.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH:/Applications/Ollama.app/Contents/Resources" PYTHONPATH=src PYTHONUNBUFFERED=1
if [ -z "$CHAT_MODEL" ]; then
  size=7b; [ "$(sysctl -n hw.memsize)" -le 8589934592 ] && size=3b
  export CHAT_MODEL="qwen2.5:$size"
  ollama show "$CHAT_MODEL" >/dev/null 2>&1 || CHAT_MODEL=$(ollama list | awk '/^qwen2.5:/ {print $1}' | sort | head -1)
fi
mkdir -p data/results
caffeinate -i -w $$ &      # the Mac stays awake until the end
files=$(ls eval/manualchat/*.jsonl)
[ -f data/heldout/figures.jsonl ] && files="$files data/heldout/figures.jsonl"
total=$(echo $files | wc -w | tr -d ' ')
for file in $files; do
  name=$(basename "$file" .jsonl)
  part=$((part + 1)); echo "Part $part of $total: $(grep -c . "$file") questions, with $CHAT_MODEL" | tee "data/results/$name.txt"
  .venv/bin/python -m manualchat.evaluate "$file" --model --out "data/results/$name.json" 2>&1 | tee -a "data/results/$name.txt"
done
echo "Finished. You can close this window."
