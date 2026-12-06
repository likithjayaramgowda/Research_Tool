"""Time an authenticated API request on a deployed site, and say how its token was signed.

Run it once BEFORE the local-token-verification deploy and once AFTER (slice 2.2, Part C), as the
person whose token it is. Nothing is written: the request asks for a paper that does not exist,
so the API checks the token, asks the database once, and answers 404.

    LITLENS_SITE=https://<site> LITLENS_TOKEN=<access token> uv run python scripts/measure_auth.py

Get the token in the signed-in app: browser dev tools, Application, Local Storage (or Cookies),
the `sb-...-auth-token` entry, its `access_token`. It is a password for about an hour: keep it out
of chat, files and shell history (this script reads it from the environment and never prints it).
The anonymous demo's token works too, but the API refuses anonymous callers at the identity
check, which is the part being timed, so a signed-in token is the real measurement.
"""

from __future__ import annotations

import base64
import json
import os
import statistics
import sys
import time
import uuid

import httpx2

RUNS = 10
WARMUP = 3


def algorithm(token: str) -> str:
    """The signing algorithm named in the token's header (HS256 = old shared secret)."""
    try:
        head = token.split(".")[0]
        header = json.loads(base64.urlsafe_b64decode(head + "=" * (-len(head) % 4)))
        return f"{header.get('alg')} (key id {'present' if header.get('kid') else 'absent'})"
    except (ValueError, IndexError):
        return "unreadable"


def main() -> int:
    site = os.environ.get("LITLENS_SITE", "").rstrip("/")
    token = os.environ.get("LITLENS_TOKEN", "")
    if not site.startswith("https://") or not token:
        print("set LITLENS_SITE (https://...) and LITLENS_TOKEN", file=sys.stderr)
        return 2
    print(f"token signed with: {algorithm(token)}")
    url = f"{site}/api/v1/uploads/{uuid.uuid4()}/complete"
    times: list[float] = []
    with httpx2.Client(timeout=30, headers={"Authorization": f"Bearer {token}"}) as http:
        for n in range(WARMUP + RUNS):
            started = time.perf_counter()
            response = http.post(url)
            elapsed = (time.perf_counter() - started) * 1000
            if response.status_code != 404:
                print(f"unexpected status {response.status_code}: {response.text[:120]}")
                return 1
            if n >= WARMUP:
                times.append(elapsed)
    print(f"{RUNS} warm requests (after {WARMUP} warm-ups), milliseconds:")
    print("  " + " ".join(f"{t:.0f}" for t in times))
    print(f"  median {statistics.median(times):.0f}  min {min(times):.0f}  max {max(times):.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
