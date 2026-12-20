"""Minimal JSON/text HTTP fetcher (stdlib only).

Some public quote endpoints close the connection for Python's default TLS
client. When ``curl`` is available we retry once through it, which keeps the
connectors usable without adding a third-party HTTP dependency.
"""

from __future__ import annotations

import http.client
import json
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping

from .models import ProviderError

Fetcher = Callable[[str, Mapping[str, Any]], Any]

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/csv, */*",
}


def _build_url(url: str, params: Mapping[str, Any] | None) -> str:
    query = urllib.parse.urlencode({key: value for key, value in (params or {}).items() if value is not None})
    return f"{url}?{query}" if query else url


def _curl(url: str, timeout: float) -> str:
    curl = shutil.which("curl")
    if not curl:
        raise ProviderError("curl fallback is not available")
    process = subprocess.run(
        [curl, "-sS", "-L", "--max-time", str(int(timeout)), "-A", DEFAULT_HEADERS["User-Agent"], url],
        capture_output=True,
        text=True,
    )
    if process.returncode != 0:
        raise ProviderError(f"curl failed for {url}: {process.stderr.strip()[:200]}")
    return process.stdout


def _should_fallback(exc: BaseException) -> bool:
    return isinstance(exc, (urllib.error.URLError, http.client.RemoteDisconnected, TimeoutError, ConnectionError))


def fetch_json(url: str, params: Mapping[str, Any] | None = None, timeout: float = 20.0) -> Any:
    full_url = _build_url(url, params)
    try:
        request = urllib.request.Request(full_url, headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"HTTP {exc.code} for {url}: {detail}") from exc
    except Exception as exc:
        if not _should_fallback(exc):
            raise ProviderError(f"network error for {url}: {exc}") from exc
        try:
            return json.loads(_curl(full_url, timeout))
        except ProviderError:
            raise
        except json.JSONDecodeError:
            raise ProviderError(f"invalid JSON from {url}") from exc


def fetch_text(url: str, params: Mapping[str, Any] | None = None, timeout: float = 20.0) -> str:
    full_url = _build_url(url, params)
    try:
        request = urllib.request.Request(full_url, headers=DEFAULT_HEADERS)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"HTTP {exc.code} for {url}: {detail}") from exc
    except Exception as exc:
        if not _should_fallback(exc):
            raise ProviderError(f"network error for {url}: {exc}") from exc
        return _curl(full_url, timeout)