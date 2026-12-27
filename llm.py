import json
import urllib.error
import urllib.request


class ModelError(Exception):
    pass


def normalize_base_url(value):
    url = (value or "").strip().rstrip("/")
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    return url.rstrip("/")


class ModelClient:
    def __init__(self, base_url, api_key, model, timeout=300):
        self.base_url = normalize_base_url(base_url)
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.timeout = timeout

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
        try:
            return urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            raise ModelError(self._read_error(exc)) from exc
        except urllib.error.URLError as exc:
            raise ModelError(str(exc.reason)) from exc
        except TimeoutError as exc:
            raise ModelError("request timed out") from exc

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

    def stream_chat(self, messages, tools=None):
        if not self.model:
            raise ModelError("model name is missing")
        payload = {"model": self.model, "messages": messages, "stream": True}
        if tools:
            payload["tools"] = tools
        with self._open("/chat/completions", payload) as response:
            try:
                for raw in response:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        data = json.loads(chunk)
                    except ValueError:
                        continue
                    if not isinstance(data, dict):
                        continue
                    if data.get("error"):
                        error = data["error"]
                        message = error.get("message") if isinstance(error, dict) else error
                        raise ModelError(str(message))
                    choices = data.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = delta.get("content")
                    if isinstance(content, str) and content:
                        yield "text", content
                    for call in delta.get("tool_calls") or []:
                        if isinstance(call, dict):
                            yield "tool", call
            except (TimeoutError, urllib.error.URLError) as exc:
                raise ModelError(str(exc)) from exc
