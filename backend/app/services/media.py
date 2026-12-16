"""Speech-recognition, text-to-speech, OCR and handwriting-recognition providers.

Each service has the same shape: a `none` provider (raises IntegrationMissing with
instructions), an `http` provider (POSTs to your service), and — where a reliable open-source
engine runs locally — a local provider. Only OCR has a local engine here (Tesseract).
"""
from __future__ import annotations

import base64
import io
import shutil
import subprocess
import tempfile
from functools import lru_cache

import httpx

from ..ai.base import IntegrationMissing, ProviderError
from ..config import get_settings


def _http(url: str, key: str, path: str, *, json=None, files=None, data=None):
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        r = httpx.post(url.rstrip("/") + path, json=json, files=files, data=data, headers=headers, timeout=60)
        r.raise_for_status()
        return r
    except httpx.HTTPError as exc:
        raise ProviderError(f"{path} provider error: {exc.__class__.__name__}") from exc


# ------------------------------------------------------------------ ASR
class ASRService:
    """POST {ASR_PROVIDER_URL}/transcribe  multipart: audio=<file>, language=<ar|en|auto>
       reply: {"text": str, "language": str?, "dialect": str?, "confidence": float?, "segments": [...]?}"""

    def __init__(self):
        s = get_settings()
        self.kind, self.url, self.key = s.asr_provider, s.asr_provider_url, s.asr_api_key

    def info(self):
        return {"provider": self.kind, "available": self.kind == "http" and bool(self.url)}

    def transcribe(self, audio: bytes, filename: str, mime: str, language: str = "auto") -> dict:
        if self.kind != "http" or not self.url:
            raise IntegrationMissing("asr", "Speech recognition (ASR) is not connected yet. Your recording was "
                                     "captured, but it cannot be converted to text.",
                                     "Set ASR_PROVIDER=http and ASR_PROVIDER_URL in backend/.env (e.g. a Whisper or "
                                     "dialect-tuned ASR service).")
        r = _http(self.url, self.key, "/transcribe", files={"audio": (filename, audio, mime)}, data={"language": language})
        return r.json()


# ------------------------------------------------------------------ TTS
class TTSService:
    """POST {TTS_PROVIDER_URL}/speak  json: {"text", "language", "dialect", "voice"?} -> audio/mpeg|wav bytes"""

    def __init__(self):
        s = get_settings()
        self.kind, self.url, self.key = s.tts_provider, s.tts_provider_url, s.tts_api_key

    def info(self):
        return {"provider": self.kind, "available": self.kind == "http" and bool(self.url)}

    def speak(self, text: str, language: str, dialect: str | None) -> tuple[bytes, str]:
        if self.kind != "http" or not self.url:
            raise IntegrationMissing("tts", "Server text-to-speech is not connected. The app falls back to the "
                                     "device's built-in voice (MSA-style, no dialect pronunciation).",
                                     "Set TTS_PROVIDER=http and TTS_PROVIDER_URL in backend/.env.")
        r = _http(self.url, self.key, "/speak", json={"text": text, "language": language, "dialect": dialect})
        return r.content, r.headers.get("content-type", "audio/mpeg")


# ------------------------------------------------------------------ OCR
class OCRService:
    def __init__(self):
        s = get_settings()
        self.kind, self.url, self.key = s.ocr_provider, s.ocr_provider_url, s.ocr_api_key

    @staticmethod
    @lru_cache
    def tesseract_langs() -> list[str]:
        exe = shutil.which("tesseract")
        if not exe:
            return []
        try:
            out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=10).stdout
            return [l.strip() for l in out.splitlines()[1:] if l.strip()]
        except Exception:
            return []

    def info(self):
        if self.kind == "tesseract":
            langs = self.tesseract_langs()
            return {"provider": "tesseract", "available": "ara" in langs, "languages": langs,
                    "note": "Tesseract recognizes Arabic letters well on clean print; it usually drops diacritics."}
        return {"provider": self.kind, "available": self.kind == "http" and bool(self.url)}

    def extract(self, image: bytes, languages: str = "ara+eng") -> dict:
        if self.kind == "http" and self.url:
            r = _http(self.url, self.key, "/ocr", files={"image": ("image", image, "application/octet-stream")},
                      data={"languages": languages})
            return r.json()
        if self.kind == "tesseract":
            return self._tesseract(image, languages)
        raise IntegrationMissing("ocr", "OCR is not configured.",
                                 "Install Tesseract with the Arabic model (tesseract-ocr-ara) and set OCR_PROVIDER=tesseract, "
                                 "or OCR_PROVIDER=http with OCR_PROVIDER_URL.")

    def _tesseract(self, image: bytes, languages: str) -> dict:
        langs = self.tesseract_langs()
        if "ara" not in langs:
            raise IntegrationMissing("ocr", "Tesseract (or its Arabic model) is not installed on the server.",
                                     "apt-get install tesseract-ocr tesseract-ocr-ara")
        wanted = "+".join(l for l in languages.split("+") if l in langs) or "ara"
        from PIL import Image, ImageOps
        img = Image.open(io.BytesIO(image))
        img = ImageOps.exif_transpose(img).convert("L")
        if max(img.size) < 1400:   # upscale small photos — Tesseract prefers ~300 dpi text
            f = 1400 / max(img.size)
            img = img.resize((int(img.width * f), int(img.height * f)))
        with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
            img.save(tmp.name)
            p = subprocess.run(["tesseract", tmp.name, "stdout", "-l", wanted, "--psm", "6", "tsv"],
                               capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            raise ProviderError("Tesseract failed to read the image")
        lines: dict[tuple, list] = {}
        confs = []
        words = []
        for row in p.stdout.splitlines()[1:]:
            c = row.split("\t")
            if len(c) < 12 or not c[11].strip():
                continue
            conf = float(c[10])
            if conf < 0:
                continue
            lines.setdefault((c[2], c[3], c[4]), []).append(c[11])
            confs.append(conf)
            words.append({"text": c[11], "confidence": round(conf / 100, 3)})
        text = "\n".join(" ".join(ws) for ws in lines.values()).strip()
        return {"text": text, "confidence": round(sum(confs) / len(confs) / 100, 3) if confs else None,
                "engine": f"tesseract ({wanted})", "words": words,
                "diacritics_preserved": False,
                "note": "Check and edit the text before translating; diacritics in the image are usually not kept."}


# ------------------------------------------------------------------ Handwriting
class HandwritingService:
    """POST {HANDWRITING_PROVIDER_URL}/recognize  json: {"image_png_base64", "strokes": [[[x,y,t],...],...], "language": "ar"}
       reply: {"candidates": [{"text": str, "confidence": float?}, ...]}  (several when writing is unclear)"""

    def __init__(self):
        s = get_settings()
        self.kind, self.url, self.key = s.handwriting_provider, s.handwriting_provider_url, s.handwriting_api_key

    def info(self):
        return {"provider": self.kind, "available": self.kind == "http" and bool(self.url)}

    def recognize(self, png: bytes, strokes: list | None, language: str = "ar") -> dict:
        if self.kind != "http" or not self.url:
            raise IntegrationMissing("handwriting", "Handwriting recognition is not connected yet. Your drawing was "
                                     "captured; type the word below to continue.",
                                     "Set HANDWRITING_PROVIDER=http and HANDWRITING_PROVIDER_URL in backend/.env "
                                     "(an online-handwriting model that accepts strokes works best for Arabic).")
        r = _http(self.url, self.key, "/recognize",
                  json={"image_png_base64": base64.b64encode(png).decode(), "strokes": strokes or [], "language": language})
        return r.json()
