#!/usr/bin/env python3
"""Server-side client for the Cloudflare Gemini/GitHub Worker endpoints.

Configuration is read from environment variables:
  CLOUDFLARE_WORKER_BASE_URL  Optional Worker origin.
  GEMINI_PROXY_SECRET         Required to call POST /gemini.
  WEBHOOK_SECRET              Required only for send_github_event().

Keep these secrets in a server-side secret manager. Do not bundle them in a
browser or mobile application. A successful /github call writes a row to D1.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from typing import Any
from uuid import uuid4

DEFAULT_BASE_URL = "https://github-webhook-receiver.icovelchev100.workers.dev"
DEFAULT_TIMEOUT_SECONDS = 60
MAX_PROMPT_CHARS = 10_000
MAX_BODY_BYTES = 2_000_000


class CloudflareWorkerError(RuntimeError):
    """HTTP or transport error returned by the Worker."""

    def __init__(self, message: str, *, status: int | None = None, response: Any = None):
        self.status = status
        self.response = response
        suffix = f" (HTTP {status})" if status is not None else ""
        super().__init__(f"{message}{suffix}")


class CloudflareWorkerClient:
    """Call the Worker from a trusted server-side application."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        gemini_proxy_secret: str | None = None,
        webhook_secret: str | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.base_url = (base_url or os.getenv("CLOUDFLARE_WORKER_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.gemini_proxy_secret = gemini_proxy_secret or os.getenv("GEMINI_PROXY_SECRET")
        self.webhook_secret = webhook_secret or os.getenv("WEBHOOK_SECRET")
        self.timeout_seconds = timeout_seconds

    def ask_gemini(self, prompt: str) -> dict[str, Any]:
        """Call POST /gemini and return the Worker JSON response."""
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        if len(prompt) > MAX_PROMPT_CHARS:
            raise ValueError(f"prompt must not exceed {MAX_PROMPT_CHARS} characters")
        if not self.gemini_proxy_secret:
            raise ValueError("Set GEMINI_PROXY_SECRET in the server-side secret manager")

        body = json.dumps({"prompt": prompt}, ensure_ascii=False).encode("utf-8")
        return self._post_json(
            "/gemini",
            body,
            {"Authorization": f"Bearer {self.gemini_proxy_secret}"},
        )

    def send_github_event(
        self,
        payload: dict[str, Any],
        *,
        event_name: str,
        delivery_id: str | None = None,
    ) -> dict[str, Any]:
        """Send a GitHub-compatible signed event to POST /github.

        The Worker inserts successful deliveries into D1. For ordinary GitHub
        webhooks, configure GitHub to call the endpoint directly; GitHub will
        generate the signature and headers. Use this method only when the
        application intentionally submits a signed event for ingestion.
        """
        if not self.webhook_secret:
            raise ValueError("Set WEBHOOK_SECRET in the server-side secret manager")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a JSON object")
        if not event_name or len(event_name) > 100 or "\r" in event_name or "\n" in event_name:
            raise ValueError("event_name must contain 1-100 characters and no line breaks")

        delivery_id = delivery_id or str(uuid4())
        if len(delivery_id) > 200 or "\r" in delivery_id or "\n" in delivery_id:
            raise ValueError("delivery_id must contain at most 200 characters and no line breaks")

        # The HMAC must be computed over exactly the bytes sent to the Worker.
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(body) > MAX_BODY_BYTES:
            raise ValueError(f"payload must not exceed {MAX_BODY_BYTES} bytes")
        signature = hmac.new(
            self.webhook_secret.encode("utf-8"),
            body,
            hashlib.sha256,
        ).hexdigest()

        return self._post_json(
            "/github",
            body,
            {
                "x-hub-signature-256": f"sha256={signature}",
                "x-github-delivery": delivery_id,
                "x-github-event": event_name,
            },
        )

    def _post_json(self, path: str, body: bytes, headers: dict[str, str]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "CloudflareWorkerClient/1.0",
                **headers,
            },
        )

        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                status = response.status
                response_body = response.read(MAX_BODY_BYTES + 1)
        except urllib.error.HTTPError as error:
            status = error.code
            response_body = error.read(MAX_BODY_BYTES + 1)
        except urllib.error.URLError as error:
            raise CloudflareWorkerError(f"Could not reach Cloudflare Worker: {error.reason}") from error

        try:
            data = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            data = {"error": response_body.decode("utf-8", "replace")[:1000]}

        if not 200 <= status < 300:
            message = data.get("error", "Worker request failed") if isinstance(data, dict) else "Worker request failed"
            raise CloudflareWorkerError(message, status=status, response=data)
        if not isinstance(data, dict):
            raise CloudflareWorkerError("Worker returned an unexpected JSON shape", status=status, response=data)
        return data


if __name__ == "__main__":
    # Safe smoke test. This makes one Gemini request and does not write to D1.
    client = CloudflareWorkerClient()
    result = client.ask_gemini("Reply exactly: Python integration OK")
    print(json.dumps(result, ensure_ascii=False, indent=2))
