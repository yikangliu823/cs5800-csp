"""Provider-neutral chat client, JSON recovery and raw logging for E4 and E5.

The client speaks plain HTTP through `requests`, which the project already
depends on, so neither experiment adds a vendor SDK. Network deadlines are set
here because solver timeouts are cooperative and cannot interrupt a blocked
value-ordering callback.
"""

from __future__ import annotations

from collections.abc import Mapping
import dataclasses
import datetime
import hashlib
import json
import os
import pathlib
import subprocess
import time

import requests

_ENDPOINTS = {
    "anthropic": "https://api.anthropic.com/v1/messages",
    "openai": "https://api.openai.com/v1/chat/completions",
}
_KEY_VARS = {
    "anthropic": ("CSP_LLM_API_KEY", "ANTHROPIC_API_KEY"),
    "openai": ("CSP_LLM_API_KEY", "OPENAI_API_KEY"),
}


class ClientError(RuntimeError):
    """A call did not return a usable reply within its deadline."""


@dataclasses.dataclass(frozen=True)
class Reply:
    """One completed call, with the counters the CSV schemas record."""

    text: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_s: float
    attempts: int


def api_key(provider: str) -> str:
    """Read the key from the first environment variable that is set."""
    for name in _KEY_VARS[provider]:
        value = os.environ.get(name)
        if value:
            return value
    names = " or ".join(_KEY_VARS[provider])
    raise ClientError(f"Set {names} before a live run")


class Client:
    """Send one system/user pair and return the assistant's text."""

    def __init__(
        self,
        model: str,
        *,
        provider: str = "anthropic",
        temperature: float = 0.0,
        timeout: float = 60.0,
        max_tokens: int = 4096,
        retries: int = 2,
    ) -> None:
        if provider not in _ENDPOINTS:
            raise ClientError(f"Unknown provider {provider!r}")
        if timeout <= 0 or retries < 0:
            raise ClientError("Require timeout > 0 and retries >= 0")
        self.model = model
        self.provider = provider
        self.temperature = temperature
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.retries = retries
        self._key = api_key(provider)

    def _request(self, system: str, user: str) -> dict:
        if self.provider == "anthropic":
            headers = {
                "x-api-key": self._key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            }
            payload = {
                "model": self.model,
                "max_tokens": self.max_tokens,
                "temperature": self.temperature,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            }
        else:
            headers = {
                "Authorization": f"Bearer {self._key}",
                "content-type": "application/json",
            }
            payload = {
                "model": self.model,
                "max_tokens": self.max_tokens,
                "temperature": self.temperature,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
        return {"headers": headers, "json": payload}

    def _parse(self, body: Mapping[str, object]) -> tuple[str, int | None, int | None]:
        if self.provider == "anthropic":
            blocks = body.get("content") or []
            text = "".join(
                block.get("text", "")
                for block in blocks
                if isinstance(block, Mapping) and block.get("type") == "text"
            )
            usage = body.get("usage") or {}
            return (
                text,
                usage.get("input_tokens"),
                usage.get("output_tokens"),
            )
        choices = body.get("choices") or []
        text = ""
        if choices and isinstance(choices[0], Mapping):
            message = choices[0].get("message") or {}
            text = message.get("content") or ""
        usage = body.get("usage") or {}
        return text, usage.get("prompt_tokens"), usage.get("completion_tokens")

    def complete(self, system: str, user: str) -> Reply:
        """Call the model, retrying transport failures within the deadline."""
        request = self._request(system, user)
        start = time.perf_counter()
        last = ""
        for attempt in range(1, self.retries + 2):
            try:
                response = requests.post(
                    _ENDPOINTS[self.provider], timeout=self.timeout, **request
                )
                if response.status_code >= 500 or response.status_code == 429:
                    last = f"HTTP {response.status_code}"
                    time.sleep(min(2 ** attempt, 8))
                    continue
                response.raise_for_status()
                text, prompt_tokens, completion_tokens = self._parse(
                    response.json()
                )
                return Reply(
                    text=text,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_s=time.perf_counter() - start,
                    attempts=attempt,
                )
            except requests.RequestException as error:  # Transport only.
                last = f"{type(error).__name__}: {error}"
                if attempt > self.retries:
                    break
                time.sleep(min(2 ** attempt, 8))
        raise ClientError(f"No reply after {self.retries + 1} attempts: {last}")


class StubClient:
    """Offline stand-in that exercises the pipeline without any network call.

    It returns whatever the caller registered for a prompt prefix, so a dry run
    walks the same parsing, classification and CSV code as a paid run.
    """

    def __init__(self, replies: Mapping[str, str], default: str = "{}") -> None:
        self.model = "stub"
        self.provider = "stub"
        self.temperature = 0.0
        self.replies = dict(replies)
        self.default = default
        self.calls = 0

    def complete(self, system: str, user: str) -> Reply:
        """Return the first registered reply whose key appears in the prompt."""
        del system
        self.calls += 1
        for key, value in self.replies.items():
            if key in user:
                return Reply(value, None, None, 0.0, 1)
        return Reply(self.default, None, None, 0.0, 1)


def extract_json(text: str) -> dict | None:
    """Recover one JSON object from a reply, tolerating fences and prose.

    Scans for the first balanced brace span that parses, so a model that wraps
    its object in ```json or adds a sentence is still read rather than scored
    as unparseable. A reply with no such span returns None.
    """
    if not isinstance(text, str):
        return None
    depth = 0
    start = -1
    in_string = False
    escaped = False
    for index, character in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            if depth == 0:
                start = index
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    value = json.loads(text[start : index + 1])
                except json.JSONDecodeError:
                    start = -1
                    continue
                return value if isinstance(value, dict) else None
    return None


class RawLog:
    """Append one JSON record per call so replies can be quoted verbatim."""

    def __init__(self, path: pathlib.Path) -> None:
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("w", encoding="utf-8")

    def write(self, record: Mapping[str, object]) -> None:
        """Write one record, flushing so a crashed run keeps what it had."""
        json.dump(record, self._handle, ensure_ascii=False, sort_keys=True)
        self._handle.write("\n")
        self._handle.flush()

    def close(self) -> None:
        """Close the underlying file."""
        self._handle.close()

    def __enter__(self) -> "RawLog":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def provenance() -> dict[str, object]:
    """Record the revision and source hashes a later reader needs to reproduce."""
    root = pathlib.Path(__file__).resolve().parents[2]
    try:
        revision = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        revision = "unknown"
    hashes = {}
    for name in ("csp/solver.py", "csp/checker.py", "csp/problems.py"):
        path = root / name
        if path.exists():
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return {
        "revision": revision,
        "source_sha256": hashes,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
