import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import config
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


def _pick_model(settings, explicit, configured, keyword, fallback):
    name = (explicit or configured or "").strip()
    if name:
        return name
    try:
        models = _client(settings).list_models()
    except ModelError:
        models = []
    for item in models:
        if keyword in item.lower():
            return item
    return fallback


def _image_bytes(data):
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


def generate_image(settings, prompt, size="", model=""):
    client = _client(settings)
    payload = {
        "model": _pick_model(settings, model, config.IMAGE_MODEL, "image", "gpt-image-1"),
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
        try:
            return _image_bytes(data)
        except MediaError as exc:
            image_error = str(exc)
    try:
        return _svg_from_text(settings, prompt, size)
    except MediaError as fallback_error:
        raise MediaError(f"{image_error}; {fallback_error}") from fallback_error


def _multipart(fields, files):
    boundary = "----TozBoundary" + uuid.uuid4().hex
    chunks = []
    for name, value in fields.items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8")
        )
    for name, filename, content_type, data in files:
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'.encode("utf-8")
        )
        chunks.append(data)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return boundary, b"".join(chunks)


def edit_image(settings, prompt, image_bytes, filename, mime, size="", model=""):
    client = _client(settings)
    fields = {
        "model": _pick_model(settings, model, config.IMAGE_MODEL, "image", "gpt-image-1"),
        "prompt": prompt,
        "n": "1",
    }
    if size:
        fields["size"] = size
    boundary, body = _multipart(fields, [("image", filename, mime, image_bytes)])
    headers = {
        "Accept": "application/json",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    if client.api_key:
        headers["Authorization"] = f"Bearer {client.api_key}"
    request = urllib.request.Request(
        f"{client.base_url}/images/edits", data=body, headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=client.timeout) as response:
            data = _read_json(response)
    except urllib.error.HTTPError as exc:
        raise MediaError(ModelClient._read_error(exc)) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise MediaError(f"could not reach the server: {exc}") from exc
    return _image_bytes(data)


def _speech_format(wav):
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        mp3 = wav.with_suffix(".mp3")
        try:
            proc = subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", str(wav), str(mp3)],
                capture_output=True,
                timeout=120,
            )
            if proc.returncode == 0 and mp3.is_file() and mp3.stat().st_size > 0:
                return mp3.read_bytes(), "mp3"
        except Exception:
            pass
    return wav.read_bytes(), "wav"


def _local_speech(text):
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "speech.wav"
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if exe:
            lang = "fa" if re.search(r"[\u0600-\u06FF]", text) else "en"
            source = Path(tmp) / "text.txt"
            source.write_text(text[:8000], encoding="utf-8")
            try:
                proc = subprocess.run(
                    [exe, "-v", lang, "-f", str(source), "-w", str(wav)],
                    capture_output=True,
                    timeout=120,
                )
            except Exception:
                proc = None
            if proc is not None and proc.returncode == 0 and wav.is_file() and wav.stat().st_size > 44:
                return _speech_format(wav)
        pico = shutil.which("pico2wave")
        if pico and not re.search(r"[\u0600-\u06FF]", text):
            try:
                proc = subprocess.run([pico, "-w", str(wav), text[:4000]], capture_output=True, timeout=120)
            except Exception:
                proc = None
            if proc is not None and proc.returncode == 0 and wav.is_file() and wav.stat().st_size > 44:
                return _speech_format(wav)
        if os.name == "nt" and shutil.which("powershell"):
            script = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.SetOutputToWaveFile('{wav}'); "
                "$s.Speak([Console]::In.ReadToEnd()); $s.Dispose()"
            )
            try:
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", script],
                    input=text[:4000],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
            except Exception:
                proc = None
            if proc is not None and proc.returncode == 0 and wav.is_file() and wav.stat().st_size > 44:
                return _speech_format(wav)
    raise MediaError("no speech model or local speech engine is available")


def generate_speech(settings, text, voice="", model=""):
    client = _client(settings)
    tts_model = (model or config.TTS_MODEL or "").strip()
    if not tts_model:
        try:
            models = client.list_models()
        except ModelError:
            models = []
        for item in models:
            if any(word in item.lower() for word in ("tts", "speech", "audio")):
                tts_model = item
                break
    error = "no speech model is available on the server"
    if tts_model:
        payload = {
            "model": tts_model,
            "input": text[:4000],
            "voice": (voice or "alloy").strip(),
            "response_format": "mp3",
        }
        try:
            with client._open("/audio/speech", payload) as response:
                data = response.read(60 * 1024 * 1024)
        except ModelError as exc:
            error = str(exc)
        else:
            if data:
                return data, "mp3"
            error = "audio response is empty"
    try:
        return _local_speech(text)
    except MediaError as exc:
        raise MediaError(f"{error}; {exc}") from exc


def generate_video(settings, prompt, seconds=4, size="", model=""):
    client = _client(settings)
    payload = {
        "model": _pick_model(settings, model, config.VIDEO_MODEL, "video", "sora-2"),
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
