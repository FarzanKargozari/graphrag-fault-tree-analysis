#!/bin/bash
# Double-click on a Mac to read the pages of the manuals again. The figures and their descriptions stay. Takes about 5 to 15 minutes.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH:/Applications/Ollama.app/Contents/Resources" PYTHONPATH=src PYTHONUNBUFFERED=1
command -v tesseract >/dev/null || { echo "Install Tesseract first: brew install tesseract"; exit 1; }
curl -s -m 3 localhost:11434 >/dev/null || { ollama serve >/dev/null 2>&1 & sleep 4; }
caffeinate -i -w $$ &
echo "Installing packages"
.venv/bin/pip install -q -r requirements-manualchat.txt && cp requirements-manualchat.txt .venv/ready || exit 1
echo "Reading the manuals"
.venv/bin/python -m manualchat.build --read-pictures && echo "Done. You can close this window."
