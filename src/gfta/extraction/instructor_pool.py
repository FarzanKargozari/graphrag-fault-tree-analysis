"""Instructor-powered structured extraction wrapping CohereKeyPool rotation.

Uses the same key-rotation and exhaustion-guard logic as the OCR phase.
"""
from __future__ import annotations

import logging
import time
from typing import TypeVar

import cohere
import instructor

from gfta.ocr.cohere_pool import (
    CohereExhaustedError,
    CohereKeyPool,
    KeyState,
    _classify_error,
    _parse_retry_after,
)

log = logging.getLogger(__name__)

T = TypeVar("T")

_MAX_COOLDOWN_WAIT_S = 120.0  # max seconds to wait for a rate-limited key to recover


class StructuredPool:
    """Structured extraction with automatic Cohere key rotation.

    Outer loop: rotate keys on API errors (mirrors CohereKeyPool.chat logic).
    Inner loop: instructor retries on JSON validation failures (same key).

    When all keys are simultaneously rate-limited, waits for the earliest
    cooldown to expire rather than raising CohereExhaustedError.
    CohereExhaustedError is only raised when all keys are permanently dead
    (BUDGET_EXHAUSTED or INVALID).
    """

    def __init__(self):
        self._pool = CohereKeyPool()

    def extract(
        self,
        *,
        model: str,
        messages: list,
        response_model: type[T],
        max_retries: int = 3,
    ) -> T:
        pool = self._pool
        if not pool.keys:
            raise CohereExhaustedError(
                "No Cohere keys configured (set COHERE_API_KEY [+ _2, _3, ...])"
            )

        # Allow each key to be tried, plus one retry cycle after cooldown recovery.
        for _ in range(len(pool.keys) * 3):
            ks = pool._get_active()
            if ks is None:
                # All keys currently unavailable — check if any can recover.
                with pool._state_lock:
                    rate_limited = [
                        k for k in pool.keys if k.state == KeyState.RATE_LIMITED
                    ]
                    permanent_dead = [
                        k for k in pool.keys
                        if k.state in (KeyState.BUDGET_EXHAUSTED, KeyState.INVALID)
                    ]

                if len(permanent_dead) == len(pool.keys):
                    raise CohereExhaustedError("All Cohere keys budget-exhausted or invalid")

                if not rate_limited:
                    raise CohereExhaustedError("All Cohere keys exhausted")

                # Wait for the earliest rate-limited key to become available.
                with pool._state_lock:
                    earliest = min(k.cooldown_until for k in rate_limited)
                wait_s = min(_MAX_COOLDOWN_WAIT_S, max(1.0, earliest - time.time() + 1.0))
                log.info("All keys rate-limited; waiting %.0fs for cooldown...", wait_s)
                time.sleep(wait_s)
                continue

            try:
                ic = instructor.from_cohere(cohere.ClientV2(api_key=ks.key))
                result = ic.chat.completions.create(
                    model=model,
                    response_model=response_model,
                    messages=messages,
                    max_retries=max_retries,
                )
                pool._mark_success(ks)
                return result

            except CohereExhaustedError:
                raise

            except Exception as exc:
                kind = _classify_error(exc)
                log.warning(
                    "StructuredPool key#%d %s: %s", ks.index, kind, str(exc)[:120]
                )
                if kind == "rate_limit":
                    pool._mark_rate_limited(ks, _parse_retry_after(exc))
                elif kind == "budget":
                    pool._mark_budget(ks, str(exc))
                elif kind == "invalid_key":
                    pool._mark_invalid(ks, str(exc))
                else:
                    with pool._state_lock:
                        ks.failures += 1
                        ks.last_error = str(exc)[:200]

                # Only raise if keys are permanently dead (not just rate-limited).
                with pool._state_lock:
                    all_permanent = all(
                        k.state in (KeyState.BUDGET_EXHAUSTED, KeyState.INVALID)
                        for k in pool.keys
                    )
                if all_permanent:
                    raise CohereExhaustedError("All Cohere keys exhausted") from exc

        raise CohereExhaustedError("All keys tried without success")
