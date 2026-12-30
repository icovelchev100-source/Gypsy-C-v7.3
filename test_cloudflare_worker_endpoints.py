#!/usr/bin/env python3
"""Safely test the Cloudflare Worker endpoints.

A successful /github delivery is intentionally not sent: it requires the
WEBHOOK_SECRET and writes a row to the production D1 database.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4

DEFAULT_BASE_URL = "https://github-webhook-receiver.icovelchev100.workers.dev"
TIMEOUT_SECONDS = 60


def read_secret(secret_file: str | None) -> str:
    secret = os.environ.get("GEMINI_PROXY_SECRET", "").strip()
    if secret:
        return secret

    if secret_file:
        path = Path(secret_file).expanduser()
        info = path.stat()
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError(
                f"Secret file permissions are too open: {path}. "
                "On Linux/macOS, run chmod 600 on the file."
            )
        secret = path.read_text(encoding="utf-8").strip()
        if secret:
            return secret

    raise ValueError(
        "Set GEMINI_PROXY_SECRET or pass --secret-file /path/to/secret. "
        "Do not paste the secret into the script or commit it to source control."
    )


def request(base_url: str, path: str, method: str, body: bytes | None = None,
            headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    req = urllib.request.Request(
        base_url.rstrip("/") + path,
        data=body,
        method=method,
        headers={"User-Agent": "Cloudflare-Worker-endpoint-test/1.0", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
            return response.status, response.read(4096)
    except urllib.error.HTTPError as error:
        return error.code, error.read(4096)


def check_status(name: str, actual: int, expected: int) -> bool:
    passed = actual == expected
    print(f"{'PASS' if passed else 'FAIL'}  {name}: HTTP {actual} (expected {expected})")
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL,
                        help="Worker origin; default is the configured workers.dev host")
    parser.add_argument("--secret-file", help="File containing GEMINI_PROXY_SECRET (mode 600 recommended)")
    args = parser.parse_args()

    try:
        secret = read_secret(args.secret_file)
    except (OSError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    base_url = args.base_url.rstrip("/")
    all_passed = True

    # /gemini must reject unauthenticated requests before calling Gemini.
    unauth_status, _ = request(
        base_url,
        "/gemini",
        "POST",
        body=b'{"prompt":"auth guard check"}',
        headers={"Content-Type": "application/json"},
    )
    all_passed &= check_status("/gemini rejects missing auth", unauth_status, 401)

    # This is the one billable/upstream test: a short prompt through the full Worker-to-Gemini path.
    prompt = "Reply exactly: endpoint test OK"
    payload = json.dumps({"prompt": prompt}).encode("utf-8")
    gemini_status, gemini_body = request(
        base_url,
        "/gemini",
        "POST",
        body=payload,
        headers={
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    gemini_data: dict[str, object] = {}
    try:
        gemini_data = json.loads(gemini_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        pass

    gemini_ok = (
        gemini_status == 200
        and gemini_data.get("ok") is True
        and isinstance(gemini_data.get("text"), str)
        and bool(gemini_data.get("text", "").strip())
    )
    print(f"{'PASS' if gemini_ok else 'FAIL'}  /gemini authenticated request: HTTP {gemini_status}")
    if gemini_ok:
        print(f"      model={gemini_data.get('model')}; text={gemini_data.get('text')}")
    else:
        print(f"      response={gemini_data or gemini_body.decode('utf-8', 'replace')[:500]}")
    all_passed &= gemini_ok

    # /github is a signed webhook receiver. These negative checks do not write to D1.
    github_get_status, _ = request(base_url, "/github", "GET")
    all_passed &= check_status("/github allows POST only", github_get_status, 405)

    missing_headers_status, _ = request(
        base_url,
        "/github",
        "POST",
        body=b"{}",
        headers={"Content-Type": "application/json"},
    )
    all_passed &= check_status("/github rejects missing webhook headers", missing_headers_status, 400)

    invalid_signature_status, _ = request(
        base_url,
        "/github",
        "POST",
        body=b"{}",
        headers={
            "Content-Type": "application/json",
            "x-hub-signature-256": "sha256=" + ("0" * 64),
            "x-github-delivery": f"safe-test-{uuid4()}",
            "x-github-event": "ping",
        },
    )
    all_passed &= check_status("/github rejects an invalid signature (no D1 write)", invalid_signature_status, 401)

    print("\nResult:", "ALL CHECKS PASSED" if all_passed else "ONE OR MORE CHECKS FAILED")
    print("A successful signed /github test is not included because it writes a delivery row to D1.")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
