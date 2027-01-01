import json
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

import config


class VoiceError(Exception):
    pass


VOICE_DIR = Path(config.DATA_DIR) / "instance" / "models" / "voice"
SAMPLE_RATE = 16000
LANGUAGES = ("fa", "en")

STT_MODELS = {
    "en": {
        "id": "vosk-model-small-en-us-0.15",
        "url": "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip",
        "mb": 40,
    },
    "fa": {
        "id": "vosk-model-small-fa-0.5",
        "url": "https://alphacephei.com/vosk/models/vosk-model-small-fa-0.5.zip",
        "mb": 57,
    },
}

TTS_MODELS = {
    "en": {
        "id": "en_US-amy-low",
        "base": "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/low/en_US-amy-low",
        "mb": 63,
    },
    "fa": {
        "id": "fa_IR-amir-medium",
        "base": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fa/fa_IR/amir/medium/fa_IR-amir-medium",
        "mb": 63,
    },
}

_STT_CACHE = {}
_STT_LOCK = threading.Lock()


def clean_lang(value):
    text = str(value or "").strip().lower()
    if text.startswith(("fa", "per")):
        return "fa"
    return "en"


def lang_of_text(text):
    for char in str(text or ""):
        if "\u0600" <= char <= "\u06ff":
            return "fa"
    return "en"


def stt_path(lang):
    return VOICE_DIR / STT_MODELS[clean_lang(lang)]["id"]


def tts_path(lang):
    return VOICE_DIR / (TTS_MODELS[clean_lang(lang)]["id"] + ".onnx")


def tts_config_path(lang):
    return VOICE_DIR / (TTS_MODELS[clean_lang(lang)]["id"] + ".onnx.json")


def _importable(name):
    try:
        __import__(name)
    except Exception:
        return False
    return True


def has_vosk():
    return _importable("vosk")


def piper_binary():
    found = shutil.which("piper")
    if found:
        return found
    scripts = Path(sys.executable).parent
    for name in ("piper", "piper.exe"):
        candidate = scripts / name
        if candidate.is_file():
            return str(candidate)
    return None


def espeak_binary():
    return shutil.which("espeak-ng") or shutil.which("espeak")


def stt_ready(lang):
    return has_vosk() and stt_path(lang).is_dir()


def has_piper_model(lang):
    return tts_path(lang).is_file() and tts_config_path(lang).is_file()


def tts_ready(lang):
    if piper_binary() and has_piper_model(lang):
        return True
    return espeak_binary() is not None


def can_install():
    return has_vosk()


def _download(url, target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "TozAgent/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=120) as response, open(temp, "wb") as handle:
            shutil.copyfileobj(response, handle, length=1024 * 1024)
    except Exception as exc:
        temp.unlink(missing_ok=True)
        raise VoiceError(f"could not download {url}: {exc}") from exc
    temp.replace(target)
    return target


def install_stt(lang):
    lang = clean_lang(lang)
    if not has_vosk():
        raise VoiceError("the vosk package is not installed; run: pip install -r requirements-voice.txt")
    target = stt_path(lang)
    if target.is_dir():
        return "ready"
    info = STT_MODELS[lang]
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    archive = VOICE_DIR / (info["id"] + ".zip")
    _download(info["url"], archive)
    try:
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(VOICE_DIR)
    except zipfile.BadZipFile as exc:
        raise VoiceError("the speech model archive is damaged") from exc
    finally:
        archive.unlink(missing_ok=True)
    if not target.is_dir():
        raise VoiceError("the speech model archive did not contain the expected folder")
    return "installed"


def install_tts(lang):
    lang = clean_lang(lang)
    if has_piper_model(lang):
        return "ready"
    info = TTS_MODELS[lang]
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    _download(info["base"] + ".onnx", tts_path(lang))
    _download(info["base"] + ".onnx.json", tts_config_path(lang))
    return "installed"


def install(lang):
    lang = clean_lang(lang)
    return {"lang": lang, "stt": install_stt(lang), "tts": install_tts(lang)}


def _stt_model(lang):
    model = _STT_CACHE.get(lang)
    if model is not None:
        return model
    with _STT_LOCK:
        model = _STT_CACHE.get(lang)
        if model is None:
            from vosk import Model, SetLogLevel

            SetLogLevel(-1)
            try:
                model = Model(str(stt_path(lang)))
            except Exception as exc:
                raise VoiceError(f"could not load the speech model: {exc}") from exc
            _STT_CACHE[lang] = model
    return model


def transcribe(pcm, lang=None):
    audio = bytes(pcm or b"")
    if len(audio) < SAMPLE_RATE:
        return ""
    lang = clean_lang(lang)
    if not stt_ready(lang):
        raise VoiceError("the speech recognition model is not installed")
    from vosk import KaldiRecognizer

    recognizer = KaldiRecognizer(_stt_model(lang), SAMPLE_RATE)
    try:
        for start in range(0, len(audio), SAMPLE_RATE * 2):
            recognizer.AcceptWaveform(audio[start : start + SAMPLE_RATE * 2])
        result = json.loads(recognizer.FinalResult())
    except Exception as exc:
        raise VoiceError(f"speech recognition failed: {exc}") from exc
    return str(result.get("text") or "").strip()


def _piper(text, lang):
    binary = piper_binary()
    if not binary:
        return None
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "speech.wav"
        try:
            proc = subprocess.run(
                [
                    binary,
                    "--model",
                    str(tts_path(lang)),
                    "--config",
                    str(tts_config_path(lang)),
                    "--output_file",
                    str(target),
                ],
                input=text[:2000],
                text=True,
                capture_output=True,
                timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if proc.returncode != 0 or not target.is_file() or target.stat().st_size <= 44:
            return None
        return target.read_bytes()


def _espeak(text, lang):
    binary = espeak_binary()
    if not binary:
        return None
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "speech.wav"
        source = Path(folder) / "text.txt"
        source.write_text(text[:2000], encoding="utf-8")
        try:
            proc = subprocess.run(
                [binary, "-v", lang, "-f", str(source), "-w", str(target)],
                capture_output=True,
                timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if proc.returncode != 0 or not target.is_file() or target.stat().st_size <= 44:
            return None
        return target.read_bytes()


def synthesize(text, lang=None):
    value = str(text or "").strip()
    if not value:
        raise VoiceError("text is required")
    lang = clean_lang(lang) if lang else lang_of_text(value)
    audio = None
    if piper_binary() and has_piper_model(lang):
        audio = _piper(value, lang)
    if audio is None:
        audio = _espeak(value, lang)
    if audio is None:
        raise VoiceError("no speech engine is available on this computer")
    return audio, "audio/wav"


def status():
    return {
        "stt": {lang: stt_ready(lang) for lang in LANGUAGES},
        "tts": {lang: tts_ready(lang) for lang in LANGUAGES},
        "models": {
            "stt": {lang: stt_path(lang).is_dir() for lang in LANGUAGES},
            "tts": {lang: has_piper_model(lang) for lang in LANGUAGES},
        },
        "can_install": can_install(),
        "sizes": {lang: STT_MODELS[lang]["mb"] + TTS_MODELS[lang]["mb"] for lang in LANGUAGES},
    }
