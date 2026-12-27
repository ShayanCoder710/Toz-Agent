import base64
import json
import time
import urllib.request
from pathlib import Path

import config
from llm import ModelClient, ModelError

VIDEO_POLL_SECONDS = 5
VIDEO_MAX_WAIT = 240


class MediaError(Exception):
    pass


def _client(settings):
    base_url = (settings or {}).get("base_url") or ""
    api_key = (settings or {}).get("api_key") or ""
    if not base_url:
        raise MediaError("server URL is missing; set it in Settings")
    return ModelClient(base_url, api_key, "")


def _read_json(response):
    raw = response.read().decode("utf-8", "replace")
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise MediaError("the server returned invalid JSON") from exc


def _download(url, limit=60 * 1024 * 1024):
    request = urllib.request.Request(url, headers={"User-Agent": "TozAgent/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise MediaError("downloaded file is too large")
    return data


def generate_image(settings, prompt, size="", model=""):
    client = _client(settings)
    payload = {
        "model": (model or config.IMAGE_MODEL or "gpt-image-1").strip(),
        "prompt": prompt,
        "n": 1,
    }
    if size:
        payload["size"] = size
    try:
        with client._open("/images/generations", payload) as response:
            data = _read_json(response)
    except ModelError as exc:
        raise MediaError(str(exc)) from exc
    items = data.get("data") if isinstance(data, dict) else None
    if not items or not isinstance(items[0], dict):
        raise MediaError("image response has no data")
    item = items[0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    if item.get("url"):
        try:
            return _download(item["url"])
        except Exception as exc:
            raise MediaError(f"could not download image: {exc}") from exc
    raise MediaError("image response has no b64_json or url")


def generate_speech(settings, text, voice="", model=""):
    client = _client(settings)
    payload = {
        "model": (model or config.TTS_MODEL or "tts-1").strip(),
        "input": text,
        "voice": (voice or "alloy").strip(),
        "response_format": "mp3",
    }
    try:
        with client._open("/audio/speech", payload) as response:
            data = response.read(60 * 1024 * 1024)
    except ModelError as exc:
        raise MediaError(str(exc)) from exc
    if not data:
        raise MediaError("audio response is empty")
    return data


def generate_video(settings, prompt, seconds=4, size="", model=""):
    client = _client(settings)
    payload = {
        "model": (model or config.VIDEO_MODEL or "sora-2").strip(),
        "prompt": prompt,
        "seconds": str(int(seconds)),
    }
    if size:
        payload["size"] = size
    try:
        with client._open("/videos", payload) as response:
            data = _read_json(response)
    except ModelError as exc:
        raise MediaError(str(exc)) from exc
    if not isinstance(data, dict):
        raise MediaError("video response is not valid")
    if data.get("url"):
        try:
            return _download(data["url"], limit=200 * 1024 * 1024)
        except Exception as exc:
            raise MediaError(f"could not download video: {exc}") from exc
    video_id = data.get("id")
    if not video_id:
        raise MediaError("video response has no id")
    deadline = time.time() + VIDEO_MAX_WAIT
    while time.time() < deadline:
        status = str(data.get("status") or "").lower()
        if status in ("completed", "succeeded", "done"):
            break
        if status in ("failed", "error", "cancelled", "canceled"):
            reason = data.get("error") or status
            raise MediaError(f"video generation failed: {reason}")
        time.sleep(VIDEO_POLL_SECONDS)
        try:
            with client._open(f"/videos/{video_id}") as response:
                data = _read_json(response)
        except ModelError as exc:
            raise MediaError(str(exc)) from exc
        if not isinstance(data, dict):
            raise MediaError("video status response is not valid")
    else:
        raise MediaError(f"video is still not ready after {VIDEO_MAX_WAIT}s")
    try:
        with client._open(f"/videos/{video_id}/content") as response:
            raw = response.read(200 * 1024 * 1024)
    except ModelError as exc:
        raise MediaError(str(exc)) from exc
    if not raw:
        raise MediaError("video content is empty")
    return raw
