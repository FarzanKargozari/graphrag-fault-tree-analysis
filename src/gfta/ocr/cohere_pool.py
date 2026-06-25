"""Thread-safe Cohere API key pool with automatic rotation.

Reads keys from environment:
  COHERE_API_KEY        (primary)
  COHERE_API_KEY_2      (first fallback)
  COHERE_API_KEY_3      (second fallback)
  COHERE_API_KEY_4      ...

Behavior:
  - Returns first AVAILABLE key (active or cooled-down rate-limit)
  - On rate-limit (429) → cooldown 60s, rotate
  - On budget/quota exhaustion → mark EXHAUSTED permanently this session
  - On invalid key (401) → mark INVALID permanently
  - On unknown error → retry next key, increment failure count
  - When all keys dead → returns None (caller saves to retry-queue)
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Optional

import cohere


def _load_dotenv_if_needed():
    """Load .env from project root if COHERE_API_KEY is not in env yet.

    Searches: cwd/.env -> repo-root/.env (parents up to 4 levels)
    """
    if os.environ.get("COHERE_API_KEY"):
        return  # already loaded
    try:
        from dotenv import load_dotenv
    except ImportError:
        return  # python-dotenv not installed; user must export manually
    here = Path(__file__).resolve()
    candidates = [
        Path.cwd() / ".env",
        here.parents[3] / ".env",   # GraphRAG Fault Tree Analysis root
        here.parents[2] / ".env",
        here.parents[4] / ".env",
    ]
    for env_path in candidates:
        if env_path.is_file():
            load_dotenv(env_path, override=False)
            return

log = logging.getLogger(__name__)


class KeyState(str, Enum):
    ACTIVE             = "active"
    RATE_LIMITED       = "rate_limited"      # temporary cooldown
    BUDGET_EXHAUSTED   = "budget_exhausted"  # permanent this session
    INVALID            = "invalid"           # bad key (401)


@dataclass
class KeyStatus:
    index: int
    key: str
    state: KeyState = KeyState.ACTIVE
    cooldown_until: float = 0.0
    successes: int = 0
    failures: int = 0
    last_error: str = ""

    @property
    def masked(self) -> str:
        if len(self.key) <= 8:
            return "***"
        return self.key[:4] + "..." + self.key[-4:]

    def is_available(self) -> bool:
        if self.state == KeyState.ACTIVE:
            return True
        if self.state == KeyState.RATE_LIMITED:
            return time.time() >= self.cooldown_until
        return False

    def state_emoji(self) -> str:
        return {
            KeyState.ACTIVE:           "●",
            KeyState.RATE_LIMITED:     "◐",
            KeyState.BUDGET_EXHAUSTED: "✗",
            KeyState.INVALID:          "⊘",
        }.get(self.state, "?")


def _classify_error(exc: Exception) -> str:
    """Return 'rate_limit' | 'budget' | 'invalid_key' | 'other'."""
    msg = str(exc).lower()
    type_name = type(exc).__name__.lower()

    # Rate limiting — checked FIRST: 429 must win over "trial key" billing hints.
    # Cohere trial-key 429s say "You are using a Trial key, which is limited to
    # 20 API calls / minute" — that string contains "trial key" but is rate-limit,
    # not budget exhaustion.
    if any(s in msg for s in (
        "rate limit", "rate_limit", "too many requests", "429",
    )):
        return "rate_limit"
    if "toomanyrequests" in type_name or "ratelimit" in type_name:
        return "rate_limit"
    # Auth
    if any(s in msg for s in ("unauthorized", "401", "invalid api key", "authentication failed")):
        return "invalid_key"
    if "unauthorized" in type_name or "auth" in type_name:
        return "invalid_key"
    # Budget / quota / billing (permanent — trial-key rate limits excluded above)
    if any(s in msg for s in (
        "billing", "quota", "credit", "payment",
        "insufficient funds", "exceeded your quota", "monthly limit",
        "spend limit", "account limit"
    )):
        return "budget"
    return "other"


def _parse_retry_after(exc: Exception, default: float = 60.0) -> float:
    """Best-effort retry-after parsing. Cohere SDK exposes it inconsistently."""
    msg = str(exc)
    m = re.search(r"retry[\-_ ]?after[:\s]+(\d+)", msg, re.I)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return default



class CohereExhaustedError(RuntimeError):
    """Raised when ALL Cohere keys are unavailable (budget/invalid/rate-limited).

    Pipeline catches this and aborts the page WITHOUT writing partial output,
    so resume-on-restart still works correctly.
    """

class CohereKeyPool:
    """Singleton key pool. Thread-safe."""

    _instance: Optional["CohereKeyPool"] = None
    _instance_lock = threading.Lock()

    def __new__(cls):
        with cls._instance_lock:
            if cls._instance is None:
                inst = super().__new__(cls)
                inst._state_lock = threading.RLock()
                inst.keys = []
                inst._load_keys()
                inst._first_use_logged = False
                cls._instance = inst
        return cls._instance

    def _load_keys(self):
        _load_dotenv_if_needed()
        primary = (os.environ.get("COHERE_API_KEY") or "").strip()
        if primary:
            self.keys.append(KeyStatus(index=1, key=primary))
        i = 2
        while True:
            k = (os.environ.get(f"COHERE_API_KEY_{i}") or "").strip()
            if not k:
                break
            self.keys.append(KeyStatus(index=i, key=k))
            i += 1
        if not self.keys:
            log.warning("No Cohere keys configured "
                        "(set COHERE_API_KEY [+ COHERE_API_KEY_2, _3, ...])")

    # ---- introspection ---------------------------------------------------

    def status_lines(self) -> list[str]:
        with self._state_lock:
            out = []
            for k in self.keys:
                tail = ""
                if k.state == KeyState.RATE_LIMITED:
                    rem = max(0, int(k.cooldown_until - time.time()))
                    tail = f" cooldown={rem}s"
                out.append(
                    f"  key#{k.index} {k.state_emoji()} {k.masked} "
                    f"[{k.state.value}]  ok={k.successes}  fail={k.failures}{tail}"
                )
            return out

    def snapshot(self) -> list[dict]:
        with self._state_lock:
            return [
                {
                    "index": k.index,
                    "masked": k.masked,
                    "state": k.state.value,
                    "emoji": k.state_emoji(),
                    "successes": k.successes,
                    "failures": k.failures,
                    "cooldown_remaining": (
                        max(0, int(k.cooldown_until - time.time()))
                        if k.state == KeyState.RATE_LIMITED else 0
                    ),
                }
                for k in self.keys
            ]

    def all_exhausted(self) -> bool:
        with self._state_lock:
            return all(not k.is_available() for k in self.keys)

    def n_available(self) -> int:
        with self._state_lock:
            return sum(1 for k in self.keys if k.is_available())

    # ---- selection -------------------------------------------------------

    def _get_active(self) -> Optional[KeyStatus]:
        with self._state_lock:
            for k in self.keys:
                if k.is_available():
                    return k
        return None

    def _mark_success(self, k: KeyStatus):
        with self._state_lock:
            k.successes += 1
            # Rate-limited key may have auto-recovered; flip back to active
            if k.state == KeyState.RATE_LIMITED and time.time() >= k.cooldown_until:
                k.state = KeyState.ACTIVE

    def _mark_rate_limited(self, k: KeyStatus, cooldown: float = 60.0):
        with self._state_lock:
            k.state = KeyState.RATE_LIMITED
            k.cooldown_until = time.time() + cooldown
            k.failures += 1
            k.last_error = f"rate-limited (cooldown {int(cooldown)}s)"

    def _mark_budget(self, k: KeyStatus, err: str):
        with self._state_lock:
            k.state = KeyState.BUDGET_EXHAUSTED
            k.failures += 1
            k.last_error = (err or "budget exhausted")[:200]

    def _mark_invalid(self, k: KeyStatus, err: str):
        with self._state_lock:
            k.state = KeyState.INVALID
            k.failures += 1
            k.last_error = (err or "invalid key")[:200]

    # ---- the actual API call --------------------------------------------

    def chat(
        self,
        *,
        model: str,
        messages: list,
        temperature: float = 0.0,
    ) -> Optional[str]:
        """Run a chat completion with auto key rotation.

        Returns the text content, or None if all keys exhausted.
        """
        if not self.keys:
            log.error("CohereKeyPool: no keys configured")
            raise CohereExhaustedError(
                "No Cohere API keys configured (set COHERE_API_KEY [+ _2, _3, ...])"
            )

        if not self._first_use_logged:
            with self._state_lock:
                if not self._first_use_logged:
                    log.info("CohereKeyPool initialized with %d keys", len(self.keys))
                    self._first_use_logged = True

        # Try up to len(keys) different keys per call
        last_err: Optional[Exception] = None
        attempts = 0
        max_attempts = len(self.keys)

        while attempts < max_attempts:
            key_status = self._get_active()
            if key_status is None:
                log.error("All Cohere keys unavailable. Pool status:\n%s",
                          "\n".join(self.status_lines()))
                raise CohereExhaustedError(
                    "All Cohere keys exhausted/invalid. Pool: " +
                    "; ".join(s.strip() for s in self.status_lines())
                )
            attempts += 1
            try:
                client = cohere.ClientV2(api_key=key_status.key)
                resp = client.chat(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                )
                text = resp.message.content[0].text
                self._mark_success(key_status)
                return text
            except Exception as e:
                last_err = e
                kind = _classify_error(e)
                if kind == "rate_limit":
                    cooldown = _parse_retry_after(e, default=60.0)
                    log.warning("Cohere key#%d rate-limited (%ds cooldown); rotating",
                                key_status.index, int(cooldown))
                    self._mark_rate_limited(key_status, cooldown)
                elif kind == "budget":
                    log.warning("Cohere key#%d budget exhausted; rotating: %s",
                                key_status.index, str(e)[:120])
                    self._mark_budget(key_status, str(e))
                elif kind == "invalid_key":
                    log.warning("Cohere key#%d invalid; rotating: %s",
                                key_status.index, str(e)[:120])
                    self._mark_invalid(key_status, str(e))
                else:
                    log.warning("Cohere key#%d transient error (will try next): %s",
                                key_status.index, e)
                    with self._state_lock:
                        key_status.failures += 1
                        key_status.last_error = str(e)[:200]
                # try next available key
                continue

        log.error("Cohere call failed after %d attempts. Last error: %s",
                  attempts, last_err)
        # If pool is entirely dead now, escalate to caller; otherwise return None
        # so a single transient failure doesn't kill the whole run.
        if self.all_exhausted():
            raise CohereExhaustedError(
                "All Cohere keys exhausted after %d attempts. Last error: %r"
                % (attempts, last_err)
            )
        return None


    def rerank(
        self,
        *,
        query: str,
        documents: list[str],
        top_n: int = 5,
        model: str = "rerank-v4.0-pro",
    ) -> list:
        """Rerank documents with auto key rotation. Returns list of RerankResponseResultsItem."""
        if not self.keys:
            raise CohereExhaustedError(
                "No Cohere API keys configured (set COHERE_API_KEY [+ _2, _3, ...])"
            )

        last_err: Optional[Exception] = None
        attempts = 0
        max_attempts = len(self.keys)

        while attempts < max_attempts:
            key_status = self._get_active()
            if key_status is None:
                raise CohereExhaustedError(
                    "All Cohere keys exhausted/invalid. Pool: " +
                    "; ".join(s.strip() for s in self.status_lines())
                )
            attempts += 1
            try:
                client = cohere.ClientV2(api_key=key_status.key)
                resp = client.rerank(
                    model=model,
                    query=query,
                    documents=documents,
                    top_n=top_n,
                )
                self._mark_success(key_status)
                return resp.results
            except Exception as e:
                last_err = e
                kind = _classify_error(e)
                if kind == "rate_limit":
                    cooldown = _parse_retry_after(e, default=60.0)
                    log.warning("Cohere key#%d rate-limited (%ds cooldown); rotating",
                                key_status.index, int(cooldown))
                    self._mark_rate_limited(key_status, cooldown)
                elif kind == "budget":
                    log.warning("Cohere key#%d budget exhausted; rotating: %s",
                                key_status.index, str(e)[:120])
                    self._mark_budget(key_status, str(e))
                elif kind == "invalid_key":
                    log.warning("Cohere key#%d invalid; rotating: %s",
                                key_status.index, str(e)[:120])
                    self._mark_invalid(key_status, str(e))
                else:
                    log.warning("Cohere key#%d transient error: %s", key_status.index, e)
                    with self._state_lock:
                        key_status.failures += 1
                        key_status.last_error = str(e)[:200]
                continue

        raise CohereExhaustedError(
            "All Cohere keys exhausted after %d rerank attempts. Last error: %r"
            % (attempts, last_err)
        )

    def embed(
        self,
        *,
        texts: list[str],
        model: str = "embed-v4.0",
        input_type: str = "search_document",
    ) -> list[list[float]]:
        """Embed texts with auto key rotation. Raises CohereExhaustedError if all keys dead."""
        if not self.keys:
            raise CohereExhaustedError(
                "No Cohere API keys configured (set COHERE_API_KEY [+ _2, _3, ...])"
            )

        last_err: Optional[Exception] = None
        attempts = 0
        max_attempts = len(self.keys)

        while attempts < max_attempts:
            key_status = self._get_active()
            if key_status is None:
                log.error("All Cohere keys unavailable. Pool status:\n%s",
                          "\n".join(self.status_lines()))
                raise CohereExhaustedError(
                    "All Cohere keys exhausted/invalid. Pool: " +
                    "; ".join(s.strip() for s in self.status_lines())
                )
            attempts += 1
            try:
                client = cohere.ClientV2(api_key=key_status.key)
                resp = client.embed(
                    texts=texts,
                    model=model,
                    input_type=input_type,
                    embedding_types=["float"],
                )
                vectors = resp.embeddings.float_
                self._mark_success(key_status)
                return vectors
            except Exception as e:
                last_err = e
                kind = _classify_error(e)
                if kind == "rate_limit":
                    cooldown = _parse_retry_after(e, default=60.0)
                    log.warning("Cohere key#%d rate-limited (%ds cooldown); rotating",
                                key_status.index, int(cooldown))
                    self._mark_rate_limited(key_status, cooldown)
                elif kind == "budget":
                    log.warning("Cohere key#%d budget exhausted; rotating: %s",
                                key_status.index, str(e)[:120])
                    self._mark_budget(key_status, str(e))
                elif kind == "invalid_key":
                    log.warning("Cohere key#%d invalid; rotating: %s",
                                key_status.index, str(e)[:120])
                    self._mark_invalid(key_status, str(e))
                else:
                    log.warning("Cohere key#%d transient error (will try next): %s",
                                key_status.index, e)
                    with self._state_lock:
                        key_status.failures += 1
                        key_status.last_error = str(e)[:200]
                continue

        raise CohereExhaustedError(
            "All Cohere keys exhausted after %d embed attempts. Last error: %r"
            % (attempts, last_err)
        )


# =============================================================================
# Module-level convenience
# =============================================================================

def chat(*, model: str, messages: list, temperature: float = 0.0) -> Optional[str]:
    """Convenience wrapper: pool.chat(...)."""
    return CohereKeyPool().chat(model=model, messages=messages, temperature=temperature)


def embed(
    *,
    texts: list[str],
    model: str = "embed-v4.0",
    input_type: str = "search_document",
) -> list[list[float]]:
    """Convenience wrapper: pool.embed(...)."""
    return CohereKeyPool().embed(texts=texts, model=model, input_type=input_type)


def rerank(
    *,
    query: str,
    documents: list[str],
    top_n: int = 5,
    model: str = "rerank-v4.0-pro",
) -> list:
    """Convenience wrapper: pool.rerank(...)."""
    return CohereKeyPool().rerank(query=query, documents=documents, top_n=top_n, model=model)


# =============================================================================
# CLI: validate pool / test each key
# =============================================================================

def _main():
    import argparse, json
    ap = argparse.ArgumentParser(description="Cohere key pool inspector")
    ap.add_argument("--test", action="store_true",
                    help="Send a tiny ping to each key to validate it")
    args = ap.parse_args()

    pool = CohereKeyPool()
    if not pool.keys:
        print("❌ No Cohere keys configured.")
        print("   Set COHERE_API_KEY (and optionally COHERE_API_KEY_2, _3, ...)")
        return

    print(f"Configured keys: {len(pool.keys)}")
    for line in pool.status_lines():
        print(line)

    if args.test:
        print()
        print("Testing each key with a 1-token ping...")
        # Test EACH key individually (don't go through rotation)
        for k in pool.keys:
            try:
                client = cohere.ClientV2(api_key=k.key)
                resp = client.chat(
                    model="command-a-03-2025",
                    messages=[{"role": "user", "content": "hi"}],
                    temperature=0.0,
                )
                _ = resp.message.content[0].text
                print(f"  key#{k.index} [{k.masked}] ✅ working")
            except Exception as e:
                kind = _classify_error(e)
                print(f"  key#{k.index} [{k.masked}] ❌ {kind}: {str(e)[:120]}")


if __name__ == "__main__":
    _main()
