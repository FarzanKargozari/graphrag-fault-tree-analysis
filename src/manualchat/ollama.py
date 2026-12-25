"""A small client for Ollama, which runs language models on your own computer."""
from __future__ import annotations

import base64
import json
import math
import os
import re
import urllib.error
import urllib.request

import numpy as np

URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
CHAT = os.getenv("CHAT_MODEL", "qwen2.5:7b")
EMBED = os.getenv("EMBED_MODEL", "nomic-embed-text")
VISION = os.getenv("VISION_MODEL", "qwen2.5vl:7b")


class NotRunning(RuntimeError):
    pass


def call(path, body=None, timeout=300):
    request = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as error:
        raise NotRunning(f"Ollama refused the request: {error.read().decode('utf-8', 'ignore')[:200]}") from error
    except OSError as error:
        raise NotRunning(f"Ollama does not answer at {URL}. Start it, then try again.") from error


def models():
    """The names of the installed models, or an empty list when Ollama is not running."""
    try:
        return [m["name"] for m in call("/api/tags", timeout=3)["models"]]
    except NotRunning:
        return []


def installed(name):
    return any(m == name or m.split(":")[0] == name for m in models())


def chat(system, prompt, model=None):
    body = {"model": model or CHAT, "stream": False, "options": {"temperature": 0, "num_ctx": 8192},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    return call("/api/chat", body)["message"]["content"].strip()


def embed(texts, kind="document"):
    """Unit vectors. The model expects a word that says whether a text is a document or a query."""
    rows = []
    for start in range(0, len(texts), 32):
        batch = [f"search_{kind}: {t[:6000]}" for t in texts[start:start + 32]]
        rows += call("/api/embed", {"model": EMBED, "input": batch})["embeddings"]
    out = np.array(rows, dtype=np.float32)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def pick(question, options, default=0):
    """Ask the language model which option fits the question best. Returns its index, or the default for an unclear reply."""
    listing = "\n".join(f"{i}. {o}" for i, o in enumerate(options, 1))
    reply = chat("You choose the best match for a technician's request. Reply with one number and nothing else.",
                 f"Request: {question}\n\nOptions:\n{listing}")
    number = re.search(r"\d+", reply)
    return int(number.group()) - 1 if number and 1 <= int(number.group()) <= len(options) else default


def describe_photo(image, question=""):
    """Say in words what a user's photo shows, so that the manuals can be searched with it."""
    return look(image, "Describe this photo of industrial equipment for a search in service manuals. Name the parts, any visible "
                       "text, codes and messages, and any damage. Two sentences, no guesses."
                       + (f" The user asks: {question}" if question else ""))


def describe_figure(image, heading, caption):
    """Say in words what a figure of a manual shows, given the section and the caption around it."""
    return look(image, f"This figure is from a machine manual. Section: {heading or 'unknown'}. Caption: {caption or 'none'}. "
                       "Say in two or three sentences what it shows and name the parts that are labelled. No guesses.")


def yes_or_no(prompt, image):
    """How likely the vision model answers yes, and no, from the probabilities of its first word."""
    body = {"model": VISION, "stream": False, "logprobs": True, "top_logprobs": 10, "options": {"temperature": 0, "num_predict": 3},
            "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(image).decode()]}]}
    first = (call("/api/chat", body).get("logprobs") or [{}])[0].get("top_logprobs") or []
    return tuple(sum(math.exp(t["logprob"]) for t in first if t["token"].strip().lower() == word) for word in ("yes", "no"))


def look(image, prompt):
    body = {"model": VISION, "stream": False, "options": {"temperature": 0},
            "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(image).decode()]}]}
    return call("/api/chat", body)["message"]["content"].strip()
