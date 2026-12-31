import base64
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import config
from .llm import ModelClient, ModelError

VIDEO_POLL_SECONDS = 2
VIDEO_MAX_WAIT = 1800
VIDEO_RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")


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


IMAGE_RATIOS = ("1:1", "3:4", "4:3", "16:9", "9:16", "2:3", "3:2", "21:9")


def _image_tier(size):
    text = str(size or "").strip().lower()
    if text in ("1k", "2k", "3k", "4k"):
        return text.upper()
    match = re.match(r"^(\d{3,5})\s*[x*]\s*(\d{3,5})$", text)
    if match:
        largest = max(int(match.group(1)), int(match.group(2)))
        if largest >= 3800:
            return "4K"
        if largest >= 2800:
            return "3K"
        if largest >= 1800:
            return "2K"
        return "1K"
    return "1K"


def _image_dimensions(data):
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
            return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
        if data[:2] == b"\xff\xd8":
            pos = 2
            while pos + 9 < len(data):
                if data[pos] != 0xFF:
                    pos += 1
                    continue
                marker = data[pos + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    height = int.from_bytes(data[pos + 5 : pos + 7], "big")
                    width = int.from_bytes(data[pos + 7 : pos + 9], "big")
                    if width and height:
                        return width, height
                    break
                if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                    pos += 2
                    continue
                length = int.from_bytes(data[pos + 2 : pos + 4], "big")
                if length < 2:
                    break
                pos += 2 + length
    except Exception:
        return 0, 0
    return 0, 0


def _image_ratio(data):
    width, height = _image_dimensions(data)
    if not width or not height:
        return "1:1"
    value = width / height
    best = "1:1"
    best_gap = None
    for ratio in IMAGE_RATIOS:
        a, b = ratio.split(":")
        gap = abs(value - int(a) / int(b))
        if best_gap is None or gap < best_gap:
            best_gap = gap
            best = ratio
    return best


_SD_PIPELINE = None
_pipe_lock = threading.Lock()


def _sd_pipe():
    """Lazily load and cache one Stable Diffusion img2img pipeline.

    A single pipeline does both jobs: text-to-image (strength 1.0 from a
    blank canvas) and prompt editing (partial strength keeps the
    composition). One model download, one in-memory copy.
    """
    global _SD_PIPELINE
    with _pipe_lock:
        if _SD_PIPELINE is not None:
            return _SD_PIPELINE
        import torch
        from diffusers import StableDiffusionImg2ImgPipeline
        device = "cuda" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if device == "cuda" else torch.float32
        _SD_PIPELINE = StableDiffusionImg2ImgPipeline.from_pretrained(
            config.SD_MODEL, torch_dtype=dtype
        ).to(device)
        return _SD_PIPELINE


def _server_image_model(settings, model):
    """Image model usable on the server, or None when it has none."""
    name = (model or config.IMAGE_MODEL or "").strip()
    if name:
        return name
    try:
        models = _client(settings).list_models()
    except (ModelError, MediaError):
        # No usable server (no URL, or no model list) -> let local handle it
        return None
    matches = [
        item
        for item in models
        if any(word in item.lower() for word in ("image", "img", "dall-e", "flux"))
    ]
    # Prefer the newest model name (models arrive sorted, so the last match wins)
    return matches[-1] if matches else None


def _local_generate(prompt, size=""):
    """Generate an image locally: full-strength img2img from a blank canvas."""
    import torch
    from PIL import Image
    pipe = _sd_pipe()
    w, h = _parse_size(size) if size else (512, 512)
    # SD 1.5 native range
    w, h = min(max(w, 512), 768), min(max(h, 512), 768)
    canvas = Image.new("RGB", (w, h), "black")
    with torch.no_grad():
        img = pipe(prompt, image=canvas, strength=1.0,
                   num_inference_steps=20, guidance_scale=7.5).images[0]
    target_w, target_h = _parse_size(size) if size else (w, h)
    if img.size != (target_w, target_h):
        img = img.resize((target_w, target_h), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _local_edit(image_bytes, prompt):
    """Edit an image locally: partial-strength img2img keeps the composition."""
    import torch
    from PIL import Image
    pipe = _sd_pipe()
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    img = img.resize((512, 512), Image.LANCZOS)
    with torch.no_grad():
        result = pipe(prompt, image=img, strength=0.55,
                      num_inference_steps=20, guidance_scale=7.5).images[0]
    buf = io.BytesIO()
    result.save(buf, format="PNG")
    return buf.getvalue()


def generate_image(settings, prompt, size="", model=""):
    errors = []
    server_model = _server_image_model(settings, model)
    if server_model:
        try:
            client = _client(settings)
            payload = {
                "model": server_model,
                "prompt": prompt,
                "n": 1,
            }
            if server_model.lower().startswith("agnes"):
                text = str(size or "").strip()
                if text in IMAGE_RATIOS:
                    payload["size"] = "1K"
                    payload["ratio"] = text
                else:
                    payload["size"] = _image_tier(text)
                # Request b64_json so the image bytes arrive in the API
                # response itself; "url" would force a second download from
                # a separate host, which may be unreachable.
                payload["extra_body"] = {"response_format": "b64_json"}
            elif size:
                payload["size"] = size
            with client._open("/images/generations", payload) as response:
                data = _read_json(response)
            return _image_bytes(data)
        except Exception as exc:
            errors.append(str(exc))
    try:
        return _local_generate(prompt, size)
    except ImportError:
        errors.append("local image generation unavailable (diffusers/torch not installed)")
    except Exception as exc:
        errors.append(f"local image generation failed: {exc}")
    try:
        return _svg_from_text(settings, prompt, size)
    except MediaError as fallback_error:
        raise MediaError("; ".join(errors + [str(fallback_error)])) from fallback_error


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
    errors = []
    server_model = _server_image_model(settings, model)
    if server_model:
        try:
            client = _client(settings)
        except MediaError as exc:
            errors.append(str(exc))
            client = None
        if client is not None and server_model.lower().startswith("agnes"):
            data_uri = f"data:{mime or 'image/png'};base64,{base64.b64encode(image_bytes).decode('ascii')}"
            payload = {
                "model": server_model,
                "prompt": prompt,
                "size": _image_tier(size),
                "ratio": _image_ratio(image_bytes),
                "n": 1,
                "extra_body": {
                    "image": [data_uri],
                    "response_format": "b64_json",
                },
            }
            try:
                with client._open("/images/generations", payload) as response:
                    data = _read_json(response)
                return _image_bytes(data)
            except Exception as exc:
                errors.append(str(exc))
        elif client is not None:
            fields = {
                "model": server_model,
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
                return _image_bytes(data)
            except urllib.error.HTTPError as exc:
                errors.append(ModelClient._read_error(exc))
            except (urllib.error.URLError, OSError) as exc:
                errors.append(f"could not reach the server: {exc}")
    try:
        return _local_edit(image_bytes, prompt)
    except ImportError:
        errors.append("local image editing unavailable (diffusers/torch not installed)")
    except Exception as exc:
        errors.append(f"local image editing failed: {exc}")
    raise MediaError("; ".join(errors))


def _speech_format(wav):
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        mp3 = wav.with_suffix(".mp3")
        try:
            # Use ffmpeg with better quality settings
            proc = subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", str(wav), 
                 "-vn", "-acodec", "libmp3lame", "-ab", "128k", "-ar", "22050", str(mp3)],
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
        
        # Try Piper-TTS first (highest quality)
        piper = shutil.which("piper")
        if piper:
            piper_dirs = [
                "/usr/share/piper/models",
                "/usr/local/share/piper/models",
                "/opt/piper/models",
                str(Path.home() / ".local" / "share" / "piper" / "models"),
            ]
            is_persian = bool(re.search(r"[\u0600-\u06FF]", text))
            lang_code = "fa" if is_persian else "en"
            voice_model = None
            for models_dir in piper_dirs:
                models_path = Path(models_dir)
                if not models_path.is_dir():
                    continue
                # Piper voice names look like "en_US-amy-low" or "fa_ir-...";
                # only use a model that matches the text language
                for model_file in sorted(models_path.glob("*.onnx")):
                    name = model_file.stem.lower()
                    if name.startswith(f"{lang_code}_") or name.startswith(f"{lang_code}-") or f"_{lang_code}" in name:
                        voice_model = str(model_file)
                        break
                if voice_model:
                    break
            if voice_model:
                try:
                    proc = subprocess.run(
                        [piper, "--model", voice_model, "--output_file", str(wav)],
                        input=text[:4000],
                        text=True,
                        capture_output=True,
                        timeout=300,
                    )
                    if proc.returncode == 0 and wav.is_file() and wav.stat().st_size > 44:
                        return _speech_format(wav)
                except Exception:
                    pass
        
        # Try espeak-ng/espeak as fallback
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
        
        # Try pico2wave for English text
        pico = shutil.which("pico2wave")
        if pico and not re.search(r"[\u0600-\u06FF]", text):
            try:
                proc = subprocess.run([pico, "-w", str(wav), text[:4000]], capture_output=True, timeout=120)
            except Exception:
                proc = None
            if proc is not None and proc.returncode == 0 and wav.is_file() and wav.stat().st_size > 44:
                return _speech_format(wav)
        
        # Try macOS say command
        say = shutil.which("say")
        if say:
            source = Path(tmp) / "say.txt"
            source.write_text(text[:8000], encoding="utf-8")
            try:
                proc = subprocess.run(
                    [say, "-o", str(wav), "--file-format=WAVE", "--data-format=LEI16@22050", "-f", str(source)],
                    capture_output=True,
                    timeout=180,
                )
            except Exception:
                proc = None
            if proc is not None and proc.returncode == 0 and wav.is_file() and wav.stat().st_size > 44:
                return _speech_format(wav)
        
        # Try Windows PowerShell as last resort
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
    tts_model = (model or config.TTS_MODEL or "").strip()
    error = "no speech model is available on the server"
    client = None
    if (settings or {}).get("base_url"):
        try:
            client = _client(settings)
        except MediaError as exc:
            error = str(exc)
    else:
        error = "server URL is missing; set it in Settings"
    if client is not None and not tts_model:
        try:
            models = client.list_models()
        except ModelError:
            models = []
        for item in models:
            if any(word in item.lower() for word in ("tts", "speech", "audio")):
                tts_model = item
                break
    if client is not None and tts_model:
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
    
    # Try local speech with Piper-TTS as primary option
    try:
        return _local_speech(text)
    except MediaError as exc:
        raise MediaError(f"{error}; {exc}") from exc


def _pick_video_model(settings, explicit):
    name = (explicit or config.VIDEO_MODEL or "").strip()
    if name:
        return name
    try:
        models = _client(settings).list_models()
    except (ModelError, MediaError):
        models = []
    videos = sorted(item for item in models if "video" in item.lower())
    for item in videos:
        if "flash" in item.lower():
            return item
    if videos:
        return videos[0]
    return "sora-2"


def _video_size(model_name, size):
    raw = str(size or "").strip()
    if not model_name.lower().startswith("agnes"):
        return raw
    if model_name.lower().startswith("agnes-video-3.0"):
        return "1080P"
    if not raw:
        return "720P"
    text = raw.lower()
    match = re.match(r"^(\d{3,4})\s*[x*]\s*(\d{3,4})$", text)
    if match:
        small = min(int(match.group(1)), int(match.group(2)))
        if small >= 2000:
            return "2K"
        if small >= 1400:
            return "1080P"
        return "720P"
    upper = text.upper()
    if upper in ("720P", "1080P", "1K", "2K"):
        return upper
    return "720P"


def _video_url(data):
    if not isinstance(data, dict):
        return ""
    for key in ("url", "video_url", "output_url"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    for key in ("data", "result", "output", "video"):
        nested = data.get(key)
        if isinstance(nested, dict):
            found = _video_url(nested)
            if found:
                return found
    return ""


def _video_status(data):
    if not isinstance(data, dict):
        return ""
    status = data.get("status")
    if isinstance(status, str) and status.strip():
        return status.strip().lower()
    for key in ("data", "result", "output"):
        nested = data.get(key)
        if isinstance(nested, dict):
            nested_status = _video_status(nested)
            if nested_status:
                return nested_status
    return ""


def _video_error(data):
    if not isinstance(data, dict):
        return ""
    error = data.get("error") or data.get("message") or data.get("detail")
    if isinstance(error, dict):
        error = error.get("message") or error.get("reason")
    return str(error)[:300] if error else ""


def _poll_video(client, origin, video_id, model_name):
    if origin:
        query = urllib.parse.urlencode({"video_id": video_id, "model_name": model_name})
        headers = {"Accept": "application/json", "User-Agent": "TozAgent/1.0"}
        if client.api_key:
            headers["Authorization"] = f"Bearer {client.api_key}"
        request = urllib.request.Request(f"{origin}/agnesapi?{query}", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = _read_json(response)
            if isinstance(data, dict):
                return data
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise MediaError(ModelClient._read_error(exc)) from exc
        except (urllib.error.URLError, OSError, MediaError):
            pass
    try:
        with client._open(f"/videos/{video_id}") as response:
            data = _read_json(response)
        if isinstance(data, dict):
            return data
    except ModelError:
        pass
    return None


def _download_video(url, client):
    headers = {"User-Agent": "TozAgent/1.0"}
    if client.api_key:
        headers["Authorization"] = f"Bearer {client.api_key}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            raw = response.read(200 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return _download(url, limit=200 * 1024 * 1024)
        raise MediaError(ModelClient._read_error(exc)) from exc
    except Exception as exc:
        raise MediaError(f"could not download video: {exc}") from exc
    if len(raw) > 200 * 1024 * 1024:
        raise MediaError("video file is too large")
    if not raw:
        raise MediaError("video file is empty")
    return raw


def generate_video(settings, prompt, seconds=5, size="", model="", aspect_ratio=""):
    client = _client(settings)
    model_name = _pick_video_model(settings, model)
    agnes = model_name.lower().startswith("agnes")
    try:
        length = int(seconds or 5)
    except (TypeError, ValueError):
        length = 5
    if agnes:
        length = max(4, min(12, length))
    else:
        length = max(1, min(60, length))
    payload = {
        "model": model_name,
        "prompt": prompt,
        "seconds": str(length),
        "n": 1,
    }
    if agnes:
        payload["mode"] = "text"
        chosen_size = _video_size(model_name, size)
        if chosen_size:
            payload["size"] = chosen_size
        ratio = str(aspect_ratio or "").strip()
        if ratio in VIDEO_RATIOS:
            payload["aspect_ratio"] = ratio
        elif not ratio:
            payload["aspect_ratio"] = "16:9"
    elif size:
        payload["size"] = size.strip()
    try:
        with client._open("/videos", payload) as response:
            data = _read_json(response)
    except ModelError as exc:
        raise MediaError(str(exc)) from exc
    if not isinstance(data, dict):
        raise MediaError("video response is not valid")
    url = _video_url(data)
    if url and _video_status(data) in ("completed", "succeeded", "done", "success", ""):
        return _download_video(url, client)
    video_id = data.get("video_id") or data.get("id") or data.get("task_id")
    if not video_id:
        raise MediaError(_video_error(data) or "video response has no video id")
    parts = urllib.parse.urlsplit(client.base_url)
    origin = f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""
    deadline = time.time() + VIDEO_MAX_WAIT
    while time.time() < deadline:
        status = _video_status(data)
        if status in ("completed", "succeeded", "done", "success"):
            break
        if status in ("failed", "error", "cancelled", "canceled"):
            reason = _video_error(data) or status
            raise MediaError(f"video generation failed: {reason}")
        time.sleep(VIDEO_POLL_SECONDS)
        polled = _poll_video(client, origin, str(video_id), model_name)
        if polled is not None:
            data = polled
    else:
        raise MediaError(f"video is still not ready after {VIDEO_MAX_WAIT}s")
    url = _video_url(data)
    if url:
        return _download_video(url, client)
    try:
        with client._open(f"/videos/{video_id}/content") as response:
            raw = response.read(200 * 1024 * 1024)
    except ModelError as exc:
        raise MediaError(str(exc)) from exc
    if not raw:
        raise MediaError("video content is empty")
    return raw
