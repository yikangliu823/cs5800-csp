"""Provider-neutral chat client, JSON recovery and raw logging for E4 and E5.

The client speaks plain HTTP through the standard library, so E4 and E5 add no
dependency to a project whose requirements are one plotting library. Network
deadlines are set here because solver timeouts are cooperative and cannot
interrupt a blocked value-ordering callback.
"""

from __future__ import annotations

from collections.abc import Mapping
import dataclasses
import datetime
import hashlib
import json
import os
import pathlib
import shlex
import subprocess
import time
import urllib.error
import urllib.request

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
        effort: str = "",
    ) -> None:
        if provider not in _ENDPOINTS:
            raise ClientError(f"Unknown provider {provider!r}")
        if timeout <= 0 or retries < 0:
            raise ClientError("Require timeout > 0 and retries >= 0")
        self.effort = effort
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
                "max_completion_tokens": self.max_tokens,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
            if self.effort:
                # Reasoning models take a flat reasoning_effort on this
                # endpoint and reject temperature, so it is not sent.
                payload["reasoning_effort"] = self.effort
            else:
                payload["temperature"] = self.temperature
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
        payload = json.dumps(request["json"]).encode("utf-8")
        start = time.perf_counter()
        last = ""
        for attempt in range(1, self.retries + 2):
            message = urllib.request.Request(
                _ENDPOINTS[self.provider],
                data=payload,
                headers=request["headers"],
                method="POST",
            )
            try:
                with urllib.request.urlopen(
                    message, timeout=self.timeout
                ) as response:
                    body = json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", "replace")[:500]
                if error.code not in (429,) and error.code < 500:
                    # A rejected request will be rejected again: surface the
                    # server's explanation rather than retrying it.
                    raise ClientError(f"HTTP {error.code}: {detail}") from None
                last = f"HTTP {error.code}: {detail}"
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last = f"{type(error).__name__}: {error}"
            except json.JSONDecodeError as error:
                raise ClientError(f"Reply was not JSON: {error}") from None
            else:
                text, prompt_tokens, completion_tokens = self._parse(body)
                return Reply(
                    text=text,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_s=time.perf_counter() - start,
                    attempts=attempt,
                )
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


class CliClient:
    """Drive Claude Code's print mode as the experiment's model backend.

    A premium seat grants the app and Claude Code, not a Console API key, so
    this client shells out to `claude -p` instead of calling the HTTP endpoint.

    Two flags matter for the measurement, not for convenience. `--restricted`
    removes the built-in tools that run commands or code: without it the agent
    can write a Python solver and E4 would measure tool use rather than the
    model's own reasoning. `--max-turns 1` keeps one prompt to one answer.

    What is measured is therefore Claude Code answering with its tools removed,
    not a bare model endpoint. The report must say so.
    """

    def __init__(
        self,
        model: str,
        *,
        effort: str = "medium",
        timeout: float = 180.0,
        restricted: bool = True,
        binary: str = "claude",
    ) -> None:
        self.model = model
        self.provider = "claude-code"
        self.effort = effort
        self.temperature = None
        self.timeout = timeout
        self.restricted = restricted
        self.binary = binary
        self._warned = False

    def _command(self, system: str, user: str, restricted: bool) -> list[str]:
        command = [
            self.binary,
            "-p",
            user,
            "--system-prompt",
            system,
            "--model",
            self.model,
            "--effort",
            self.effort,
            "--output-format",
            "json",
            "--max-turns",
            "1",
            "--permission-prompts",
            "none",
        ]
        if restricted:
            command.append("--restricted")
        return command

    @staticmethod
    def _text(stdout: str) -> tuple[str, int | None, int | None]:
        """Read print mode's JSON envelope, falling back to the raw output."""
        try:
            body = json.loads(stdout)
        except json.JSONDecodeError:
            return stdout, None, None
        if not isinstance(body, dict):
            return stdout, None, None
        for key in ("result", "text", "content", "response"):
            value = body.get(key)
            if isinstance(value, str):
                usage = body.get("usage") or {}
                return (
                    value,
                    usage.get("input_tokens"),
                    usage.get("output_tokens"),
                )
        return stdout, None, None

    def complete(self, system: str, user: str) -> Reply:
        """Run one print-mode call and return its text."""
        start = time.perf_counter()
        restricted = self.restricted
        for attempt in (1, 2):
            try:
                finished = subprocess.run(
                    self._command(system, user, restricted),
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                )
            except subprocess.TimeoutExpired:
                raise ClientError(f"claude -p exceeded {self.timeout}s") from None
            except FileNotFoundError:
                raise ClientError(
                    f"{self.binary!r} is not on PATH; run this where Claude Code is installed"
                ) from None
            stderr = (finished.stderr or "").strip()
            if finished.returncode != 0:
                unknown = "--restricted" in stderr or "unknown option" in stderr.lower()
                if attempt == 1 and restricted and unknown:
                    if not self._warned:
                        print(
                            "WARNING: this Claude Code does not support "
                            "--restricted; the agent keeps its tools and E4 may "
                            "measure tool use rather than reasoning"
                        )
                        self._warned = True
                    restricted = False
                    continue
                raise ClientError(
                    f"claude -p exited {finished.returncode}: {stderr[:300]}"
                )
            text, prompt_tokens, completion_tokens = self._text(finished.stdout)
            return Reply(
                text=text,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_s=time.perf_counter() - start,
                attempts=attempt,
            )
        raise ClientError("claude -p could not be run")


def build_client(args) -> object:
    """Construct the client the parsed arguments select."""
    if args.provider == "claude-code":
        return CliClient(
            args.model or "claude-opus-5-5",
            effort=args.effort,
            timeout=max(args.timeout, 120.0),
            restricted=not args.no_restricted,
        )
    return Client(
        args.model,
        provider=args.provider,
        temperature=args.temperature,
        timeout=args.timeout,
        effort=args.effort if args.provider == "openai" else "",
    )


def add_client_arguments(parser) -> None:
    """Register the flags every experiment shares for choosing a backend."""
    parser.add_argument("--model", default="")
    parser.add_argument(
        "--provider",
        default="claude-code",
        choices=["claude-code", "anthropic", "openai"],
    )
    parser.add_argument(
        "--effort",
        default="medium",
        choices=["low", "medium", "high", "xhigh", "max"],
    )
    parser.add_argument("--no-restricted", action="store_true")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--timeout", type=float, default=180.0)
