import http.client
import json
import ssl
import time
import urllib.error
import urllib.request

RETRY_ATTEMPTS = 3
RETRY_DELAY = 0.6


class ModelError(Exception):
    pass


def connection_error_text(exc):
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(reason, TimeoutError) or isinstance(exc, TimeoutError):
        return "request timed out"
    text = str(reason) or str(exc)
    if isinstance(reason, ssl.SSLError) or "UNEXPECTED_EOF" in text or "SSL" in text:
        return (
            "the connection closed during TLS (SSL EOF). "
            "Check the base URL, network or proxy and try again."
        )
    if (
        isinstance(exc, (http.client.HTTPException, ConnectionError))
        or "Remote end closed" in text
        or "Connection reset" in text
        or "Broken pipe" in text
    ):
        return "the server closed the connection. Please try again."
    return text


def normalize_base_url(value):
    url = (value or "").strip().rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    return url.rstrip("/")


class ModelClient:
    def __init__(self, base_url, api_key, model, timeout=300, attempts=RETRY_ATTEMPTS, effort=""):
        self.base_url = normalize_base_url(base_url)
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.timeout = timeout
        self.attempts = max(1, attempts)
        self.effort = (effort or "").strip().lower()

    def _headers(self, has_body):
        headers = {"Accept": "application/json"}
        if has_body:
            headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _open(self, path, payload=None):
        if not self.base_url:
            raise ModelError("base URL is missing")
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers=self._headers(data is not None),
            method="POST" if data is not None else "GET",
        )
        last_error = "connection failed"
        for attempt in range(self.attempts):
            try:
                return urllib.request.urlopen(request, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                raise ModelError(self._read_error(exc)) from exc
            except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
                last_error = connection_error_text(exc)
                if attempt + 1 < self.attempts:
                    time.sleep(RETRY_DELAY * (attempt + 1))
        raise ModelError(last_error)

    @staticmethod
    def _read_error(exc):
        try:
            raw = exc.read().decode("utf-8", "replace")
        except Exception:
            return f"HTTP {exc.code}"
        try:
            data = json.loads(raw)
        except ValueError:
            return raw.strip()[:400] or f"HTTP {exc.code}"
        if not isinstance(data, dict):
            return str(data)[:400]
        error = data.get("error")
        if isinstance(error, dict):
            error = error.get("message")
        if not error:
            error = data.get("message") or data.get("detail")
        return str(error)[:400] if error else f"HTTP {exc.code}"

    def list_models(self):
        with self._open("/models") as response:
            raw = response.read().decode("utf-8", "replace")
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise ModelError("invalid JSON from models endpoint") from exc
        items = data.get("data") if isinstance(data, dict) else data
        models = []
        for item in items or []:
            if isinstance(item, dict) and item.get("id"):
                models.append(str(item["id"]))
            elif isinstance(item, str):
                models.append(item)
        return sorted(set(models))

    def complete(self, messages, usage=None, max_tokens=None):
        parts = []
        for kind, value in self.stream_chat(messages, max_tokens=max_tokens):
            if kind == "text":
                parts.append(value)
            elif kind == "usage" and isinstance(usage, dict):
                usage["prompt_tokens"] = usage.get("prompt_tokens", 0) + value["prompt_tokens"]
                usage["completion_tokens"] = (
                    usage.get("completion_tokens", 0) + value["completion_tokens"]
                )
        return "".join(parts).strip()

    def stream_chat(self, messages, tools=None, cancel_check=None, max_tokens=None):
        if not self.model:
            raise ModelError("model name is missing")
        efforts = [""]
        if self.effort:
            efforts = [self.effort]
            if self.effort in ("max", "ultra"):
                efforts.append("high")
            efforts.append("")
        last_error = None
        for effort in efforts:
            produced = False
            try:
                for kind, value in self._stream_chat_once(
                    messages, tools, effort, cancel_check=cancel_check, max_tokens=max_tokens
                ):
                    if kind != "usage":
                        produced = True
                    yield kind, value
                return
            except ModelError as exc:
                message = str(exc).lower()
                if (
                    produced
                    or not effort
                    or not any(
                        word in message
                        for word in ("effort", "unsupported", "unknown", "invalid", "extra")
                    )
                ):
                    raise
                last_error = exc
        if last_error is not None:
            raise last_error

    def _stream_chat_once(self, messages, tools, effort, cancel_check=None, max_tokens=None):
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if effort:
            payload["reasoning_effort"] = effort
        if tools:
            payload["tools"] = tools
        if max_tokens:
            payload["max_tokens"] = int(max_tokens)
        attempts = self.attempts
        for attempt in range(attempts):
            got_data = False
            try:
                with self._open("/chat/completions", payload) as response:
                    for raw in response:
                        if cancel_check is not None and cancel_check():
                            return
                        line = raw.decode("utf-8", "replace").strip()
                        if not line.startswith("data:"):
                            continue
                        chunk = line[5:].strip()
                        if chunk == "[DONE]":
                            return
                        try:
                            data = json.loads(chunk)
                        except ValueError:
                            continue
                        if not isinstance(data, dict):
                            continue
                        if data.get("error"):
                            error = data["error"]
                            message = (
                                error.get("message") if isinstance(error, dict) else error
                            )
                            raise ModelError(str(message))
                        usage = data.get("usage")
                        if isinstance(usage, dict) and (
                            usage.get("prompt_tokens") or usage.get("completion_tokens")
                        ):
                            yield "usage", {
                                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                                "completion_tokens": int(usage.get("completion_tokens") or 0),
                            }
                        choices = data.get("choices") or []
                        if not choices:
                            continue
                        got_data = True
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content")
                        if isinstance(content, str) and content:
                            yield "text", content
                        for call in delta.get("tool_calls") or []:
                            if isinstance(call, dict):
                                yield "tool", call
                if got_data:
                    return
                reason = "the server closed the stream before sending any data"
            except ModelError as exc:
                if (
                    "stream_options" in str(exc).lower()
                    and payload.pop("stream_options", None) is not None
                ):
                    continue
                if (
                    "max_tokens" in str(exc).lower()
                    and payload.pop("max_tokens", None) is not None
                ):
                    continue
                raise
            except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
                reason = connection_error_text(exc)
                if got_data:
                    raise ModelError(reason) from exc
            if attempt + 1 >= attempts:
                raise ModelError(reason)
            time.sleep(RETRY_DELAY * (attempt + 1))
