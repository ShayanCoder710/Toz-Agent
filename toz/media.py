import base64
import json
import re
import time
import urllib.request
from pathlib import Path

from . import config
from .llm import ModelClient, ModelError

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


def _parse_size(size):
    text = str(size or "").strip().lower()
    match = re.match(r"^(\d+)\s*[x*]\s*(\d+)$", text)
    if match:
        return int(match.group(1)), int(match.group(2))
    return 512, 512


def _svg_from_text(settings, prompt, size):
    base_url = (settings or {}).get("base_url") or ""
    api_key = (settings or {}).get("api_key") or ""
    chat_model = str((settings or {}).get("model") or "").strip()
    if not base_url or not chat_model:
        raise MediaError("no text model is configured for the image fallback")
    width, height = _parse_size(size)
    client = ModelClient(base_url, api_key, chat_model)
    messages = [
        {
            "role": "system",
            "content": (
                "You create a single self-contained SVG image. "
                "Reply with the SVG markup only, no markdown and no explanation. "
                "Use a viewBox, valid SVG elements, and inline styles."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Create an SVG image for this request: {prompt}. "
                f"Use a canvas of about {width} by {height} pixels."
            ),
        },
    ]
    try:
        text = client.complete(messages)
    except ModelError as exc:
        raise MediaError(f"text model could not create an image: {exc}") from exc
    match = re.search(r"<svg\b.*?</svg>", text, re.S | re.I)
    if match is None:
        fence = re.search(r"```(?:svg|xml|html)?\s*\n(.*?)```", text, re.S | re.I)
        if fence is not None:
            match = re.search(r"<svg\b.*?</svg>", fence.group(1), re.S | re.I)
    if match is None:
        raise MediaError("the text model did not return SVG markup")
    svg = match.group(0).strip()
    if "xmlns" not in svg.lower():
        svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    return svg.encode("utf-8")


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
    except Exception as exc:
        image_error = str(exc)
    else:
        items = data.get("data") if isinstance(data, dict) else None
        if items and isinstance(items[0], dict):
            item = items[0]
            if item.get("b64_json"):
                return base64.b64decode(item["b64_json"])
            if item.get("url"):
                try:
                    return _download(item["url"])
                except Exception as exc:
                    image_error = f"could not download image: {exc}"
            else:
                image_error = "image response has no b64_json or url"
        else:
            image_error = "image response has no data"
    try:
        return _svg_from_text(settings, prompt, size)
    except MediaError as fallback_error:
        raise MediaError(f"{image_error}; {fallback_error}") from fallback_error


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
