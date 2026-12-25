"""Guard the answers: show the safety warnings of the manual, and check that the manual really says what the answer says.

The check uses a small language-inference model. It reads a piece of the page and one sentence of the answer, and says whether
the sentence follows from the piece. The model that wrote the answer does not judge itself. It runs on this computer and
needs no Ollama. Download it once: python -m manualchat.guard
"""
from __future__ import annotations

import json
import os
import platform
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = os.getenv("GUARD_MODEL", "cross-encoder/nli-deberta-v3-xsmall")
FOLDER = os.getenv("GUARD_FOLDER", "data/guard")
WEIGHTS = "onnx/model_qint8_arm64.onnx" if platform.machine() in ("arm64", "aarch64") else "onnx/model_quint8_avx2.onnx"
SIGNAL = re.compile(r"^\W*(?:\w\W+)?(DANGER|WARNING|CAUTION|(?:Danger|Warning|Caution)(?=\W*$|:))\s*[:!]?\s*(.*)$")
DEFINES = re.compile(r"^(?:[A-Z ]+ )?(?:[Aa]lerts? you|[Ii]ndicates?|[Ii]dentifies|[Mm]eans)\b")      # the page that explains the signal words
POWER = re.compile(r"(?:turn|switch|shut|cut|power)(?:ing)? off\b.{0,40}\b(?:before|unplug|power|suppl)|\bdisconnect\b.{0,30}\b(?:power|suppl|mains)"
                   r"|\bunplug\b|\bfollow\b.{0,40}\block ?-?out|\bhigh voltage\b", re.I)
UNSURE, WRONG = 0.7, 0.1      # below the first a sentence gets a mark, below the second it is left out
CAUSAL = re.compile(r"\b(?:because|due to|caused by|as a result|therefore|leads? to|results? in|so that|since)\b", re.I)


def whole(text, most=320):
    """The text up to the last full sentence within the limit."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= most:
        return text
    end = max(text.rfind(mark, 0, most) for mark in (". ", "! ", "; "))
    return text[:end + 1] if end > 60 else text[:most].rsplit(" ", 1)[0] + " …"


def warnings(text):
    """The safety warnings on a page, in its own words: what follows a signal word, and the orders to cut the power."""
    lines, found, at = [x.strip() for x in text.split("\n")], [], 0
    while at < len(lines):
        signal = SIGNAL.match(lines[at])
        at += 1
        if not signal:
            continue
        body = [signal.group(2)]
        while at < len(lines) and lines[at] and not lines[at].isdigit() and not SIGNAL.match(lines[at]) and sum(map(len, body)) < 400:
            if any(body) and re.match(r"^(?:NOTE\b|Fig|SECTION\b|\d+(?:[.-]\d+)+\.? |[A-Z][A-Z /&-]{8,}$|Page \d)", lines[at]):
                break
            body.append(lines[at])
            at += 1
        body = re.sub(r"\s*•\s*", " ", " ".join(body)).strip()
        if len(body) > 20 and not DEFINES.match(body):
            found.append(f"{signal.group(1).upper()}: {whole(body)}")
    joined = re.sub(r"(?<![.!?:;])\n(?=[a-z])", " ", text)
    for sentence in re.split(r"\n|(?<=[.!?])\s+(?=[A-Z(])", joined):
        sentence = re.sub(r"^\W*(?:\d+[.)\]]?\s+)?", "", sentence).strip()
        if 15 < len(sentence) < 300 and POWER.search(sentence) and not re.search(r"\bwill\b|^(?:A )?(?:WARNING|CAUTION|DANGER|REMARKS|NOTE)\b", sentence) and not any(sentence[:40] in f for f in found):
            found.append(sentence)
    return list(dict.fromkeys(found))


def level(warning):
    """The signal word of a warning, which sets its colour. An order to cut the power counts as WARNING when the manual gives no word."""
    signal = SIGNAL.match(warning)
    return signal.group(1).upper() if signal else "WARNING"


@lru_cache(maxsize=1)
def load(download=False):
    """The model with its word splitter and the place of each verdict, or None when it is not on this computer."""
    if not download and not Path(FOLDER).exists():
        return None
    try:
        import onnxruntime
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer
        config, words, weights = (hf_hub_download(MODEL, name, cache_dir=FOLDER, local_files_only=not download)
                                  for name in ("config.json", "tokenizer.json", WEIGHTS))
        labels = {v.lower(): int(k) for k, v in json.loads(Path(config).read_text())["id2label"].items()}
        splitter = Tokenizer.from_file(words)
        splitter.enable_truncation(384, strategy="only_first")
        splitter.enable_padding(pad_id=splitter.token_to_id("[PAD]") or 0)
        return onnxruntime.InferenceSession(weights, providers=["CPUExecutionProvider"]), splitter, labels
    except Exception:      # not installed, not downloaded or damaged: the word check still works
        if download:
            raise
        return None


def pieces(text, size=3):
    """A page as pieces of a few sentences that overlap. A sentence follows from a short piece more clearly than from a page."""
    text = re.sub(r"(?<![.!?:;])\n(?=[a-z(])", " ", text)
    parts = [p.strip() for p in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z(])", text) if len(p.strip()) > 2]
    return [" ".join(parts[i:i + size]) for i in range(0, max(len(parts) - size + 1, 1))] if parts else []


FACT = re.compile(r"^\s*(?:what|which|where|when|who|how (?:many|much|often|long|far|high|fast|big|heavy))\b", re.I)
BLAME = re.compile(r"\b(?:why|not|no|never|fix|fault|fail\w*|error|problem|wrong)\b|n't\b", re.I)


def follows(sentence, text, question="", most=24):
    """How surely a sentence follows from a text, from 0 to 1, or None without the model.

    A page says "The fuse is 10 A" and the answer "The control box uses a fuse of 10 A". The question gives the missing link. A question
    about a fault is not used, because it already says half of what a made-up reason needs.
    """
    model = load()
    if model is None:
        return None
    session, splitter, labels = model
    own = set(re.findall(r"\w+", sentence.lower()))
    near = sorted(pieces(text), key=lambda p: -len(own & set(re.findall(r"\w+", p.lower()))))[:most]
    if not near:
        return 0.0
    ready = [(p, sentence) for p in near]
    if FACT.match(question) and not BLAME.search(question):
        ready += [(f"The question is: {question} {p}", sentence) for p in near]
    ready = splitter.encode_batch(ready)
    names = {i.name for i in session.get_inputs()}
    fed = {"input_ids": [r.ids for r in ready], "attention_mask": [r.attention_mask for r in ready], "token_type_ids": [r.type_ids for r in ready]}
    logits = session.run(None, {k: np.array(v, np.int64) for k, v in fed.items() if k in names})[0]
    chance = np.exp(logits - logits.max(1, keepdims=True))
    return float((chance / chance.sum(1, keepdims=True))[:, labels["entailment"]].max())


def invents_reason(sentence, text):
    """True when a sentence names a reason, and no part of the text with the same words does. Needs no model."""
    if not CAUSAL.search(sentence):
        return False
    own = {w for w in re.findall(r"[a-z]{4,}", sentence.lower())}
    return not any(CAUSAL.search(p) and len(own & set(re.findall(r"[a-z]{4,}", p.lower()))) >= 0.4 * len(own) for p in pieces(text, 1))


if __name__ == "__main__":
    print(f"Downloading {MODEL}")
    load(download=True)
    print("The answer check is ready.")
