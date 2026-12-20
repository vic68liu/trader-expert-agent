"""Optional external narrators (LLM). The engine guardrail still applies."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import urllib.error
import urllib.request
from typing import Any, Callable, Mapping, Sequence

from .narrative import Narrator

Transport = Callable[[str, Mapping[str, str], Mapping[str, Any]], Any]


def command_narrator(command: str | Sequence[str], timeout: float = 120.0) -> Narrator:
    args = shlex.split(command) if isinstance(command, str) else list(command)
    if not args:
        raise ValueError("narrator command is empty")

    def narrator(prompt: str) -> str:
        process = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=timeout)
        if process.returncode != 0:
            detail = (process.stderr or process.stdout or "").strip()[:300]
            raise RuntimeError(f"narrator command failed ({process.returncode}): {detail}")
        return process.stdout

    return narrator


def _post_json(url: str, headers: Mapping[str, str], payload: Mapping[str, Any], timeout: float = 60.0) -> Any:
    request = urllib.request.Request(
        url,
        data=json.dumps(dict(payload)).encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"LLM HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"LLM network error: {exc}") from exc


def http_narrator(
    url: str,
    model: str,
    api_key: str | None = None,
    transport: Transport | None = None,
) -> Narrator:
    transport = transport or _post_json

    def narrator(prompt: str) -> str:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        payload = {
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": "You write investment research prose. Never change the decision."},
                {"role": "user", "content": prompt},
            ],
        }
        response = transport(url, headers, payload)
        try:
            return str(response["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("unexpected LLM response shape") from exc

    return narrator


def narrator_from_env(environ: Mapping[str, str] | None = None) -> Narrator | None:
    environ = environ or os.environ
    if environ.get("FTEA_NARRATOR_CMD"):
        return command_narrator(environ["FTEA_NARRATOR_CMD"])
    if environ.get("FTEA_LLM_URL"):
        return http_narrator(
            environ["FTEA_LLM_URL"],
            model=environ.get("FTEA_LLM_MODEL", "gpt-4o-mini"),
            api_key=environ.get("FTEA_LLM_API_KEY"),
        )
    return None