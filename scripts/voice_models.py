import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import voice


def main():
    args = [item.lower() for item in sys.argv[1:] if not item.startswith("-")]
    if not args or "all" in args:
        targets = list(voice.LANGUAGES)
    else:
        targets = [voice.clean_lang(item) for item in args]
    if not voice.has_vosk():
        print("The voice packages are not installed. Run: pip install -r requirements-voice.txt")
        return 1
    sizes = voice.status()["sizes"]
    for lang in targets:
        print(f"Downloading the {lang} voice models (about {sizes[lang]} MB)...")
        try:
            result = voice.install(lang)
        except voice.VoiceError as exc:
            print(f"  failed: {exc}")
            return 1
        print(f"  speech to text: {result['stt']}")
        print(f"  text to speech: {result['tts']}")
    print("Voice models are ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
