"""Minimal JSON HTTP fetcher (stdlib only) with an injectable seam for tests."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping

from .models import ProviderError

Fetcher = Callable[[str, Mapping[str, Any]], Any]


def _build_url(url: str, params: Mapping[str, Any] | None) -> str:
    query = urllib.parse.urlencode({key: value for key, value in (params or {}).items() if value is not None})
    return f"{url}?{query}" if query else url


def fetch_json(url: str, params: Mapping[str, Any] | None = None, timeout: float = 20.0) -> Any:
    full_url = _build_url(url, params)
    try:
        with urllib.request.urlopen(full_url, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"HTTP {exc.code} for {url}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ProviderError(f"network error for {url}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ProviderError(f"invalid JSON from {url}: {exc}") from exc


def fetch_text(url: str, params: Mapping[str, Any] | None = None, timeout: float = 20.0) -> str:
    full_url = _build_url(url, params)
    try:
        with urllib.request.urlopen(full_url, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise ProviderError(f"HTTP {exc.code} for {url}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ProviderError(f"network error for {url}: {exc}") from exc