"""Async vLLM client with token-budget-aware adaptive retry.

If vLLM returns 400 with a context-length / max_tokens error, we:
  1. Halve the max_tokens budget
  2. Shrink the image by 25%
  3. Retry (up to 2 more times)

If vLLM returns connection / timeout errors, we use plain exponential backoff
(handled by tenacity).
"""
from __future__ import annotations

import base64
import logging
import os
import re
from typing import Optional

import httpx
from tenacity import (
    retry, stop_after_attempt, wait_exponential,
    retry_if_exception_type, before_sleep_log,
)

from gfta.ocr.image_utils import shrink_for_retry, fit_to_token_budget

log = logging.getLogger(__name__)


CONTEXT_LEN_RX = re.compile(
    r"(max_tokens|max_completion_tokens|context length|maximum context)",
    re.I,
)


def _b64_image(image_bytes: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(image_bytes).decode()}"


class DotsMOCRError(RuntimeError):
    """Generic vLLM error not caused by token budget."""


class TokenBudgetError(RuntimeError):
    """Specifically a 400 caused by hitting context length."""


class DotsMOCRClient:
    def __init__(
        self,
        base_url: Optional[str] = None,
        model: str = "dots.mocr",
        timeout: float = 240.0,
        max_concurrency: int = 4,
    ):
        self.base_url = (base_url or os.getenv("DOTS_MOCR_URL", "http://localhost:8000")).rstrip("/")
        self.model = model
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None
        self._semaphore = None
        self._max_concurrency = max_concurrency

    async def __aenter__(self):
        import asyncio
        self._client = httpx.AsyncClient(timeout=self.timeout)
        self._semaphore = asyncio.Semaphore(self._max_concurrency)
        return self

    async def __aexit__(self, *exc):
        if self._client:
            await self._client.aclose()

    async def health(self) -> bool:
        try:
            r = await self._client.get(f"{self.base_url}/health")
            return r.status_code == 200
        except Exception:
            return False

    async def list_models(self) -> dict:
        r = await self._client.get(f"{self.base_url}/v1/models")
        r.raise_for_status()
        return r.json()

    @retry(
        retry=retry_if_exception_type(
            (httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError)
        ),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=20),
        before_sleep=before_sleep_log(log, logging.WARNING),
    )
    async def _post_chat(self, image_bytes: bytes, prompt: str,
                         max_tokens: int, temperature: float) -> tuple[int, str, dict]:
        """Single POST attempt. Returns (status, body, parsed_or_empty)."""
        assert self._client is not None
        async with self._semaphore:
            payload = {
                "model": self.model,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url",
                         "image_url": {"url": _b64_image(image_bytes)}},
                    ],
                }],
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
            r = await self._client.post(
                f"{self.base_url}/v1/chat/completions", json=payload
            )
            return r.status_code, r.text, (r.json() if r.status_code < 400 else {})

    async def chat_image(
        self,
        image_bytes: bytes,
        prompt: str,
        max_tokens: int = 6144,
        temperature: float = 0.0,
        adaptive_retries: int = 2,
    ) -> str:
        """Send image+prompt, with token-budget-aware adaptive retry."""
        # Pre-flight: shrink image if it's already too big for our budget
        image_bytes = fit_to_token_budget(image_bytes)

        attempt = 0
        cur_image = image_bytes
        cur_max_tokens = max_tokens

        while True:
            status, body, parsed = await self._post_chat(
                cur_image, prompt, cur_max_tokens, temperature
            )
            if status < 400:
                return parsed["choices"][0]["message"]["content"]

            # 400 — figure out if it's context-budget related
            if status == 400 and CONTEXT_LEN_RX.search(body or ""):
                attempt += 1
                if attempt > adaptive_retries:
                    raise TokenBudgetError(
                        f"Token budget exceeded after {adaptive_retries} adaptive retries: "
                        f"{body[:512]}"
                    )
                # Halve output, shrink image
                cur_max_tokens = max(1024, cur_max_tokens // 2)
                cur_image = shrink_for_retry(cur_image, factor=0.75)
                log.warning(
                    "vLLM context-length 400; adaptive retry %d/%d "
                    "(max_tokens=%d, image shrunk 0.75×)",
                    attempt, adaptive_retries, cur_max_tokens,
                )
                continue

            # Other 4xx/5xx — surface immediately, no retry
            raise DotsMOCRError(f"vLLM returned {status}: {body[:1024]}")
