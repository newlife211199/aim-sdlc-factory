#!/usr/bin/env python3
"""Voice (TTS) for v0.1.

Default is Edge-TTS (free, no key) as a DRAFT voice — labelled as such in the
UI. Real series voice stays "Ronan" (the voice used for Day 1/2); FPT.AI /
Vbee are configured later via environment variables only, never stored in
code. If Edge-TTS is missing or has no network, fall back to a silent audio
track of the estimated duration so the render pipeline still works, and the
job honestly reports voice_status="silent_sample".
"""
import json
import os
import subprocess
import time
import urllib.request

CIT_URL = os.environ.get("VIDEO_TOOL_CIT_URL", "http://127.0.0.1:8001").rstrip("/")
CIT_PREFIX = "cit:"   # giá trị giọng: "cit:<voice_id>" = CIT Voice Studio (chạy tại máy)
_cit_cache = {"t": 0, "voices": []}


def _cit_headers(extra=None):
    h = dict(extra or {})
    key = os.environ.get("VIDEO_TOOL_CIT_API_KEY")  # chỉ cần khi CIT chạy ở máy khác
    if key:
        h["X-API-Key"] = key
    return h


_health_cache = {"t": 0, "engine": None}


def cit_engine(max_age=30):
    """Tên model CIT đang chạy (vd "VieNeu-TTS-v3-Turbo (int8)"), None nếu app CIT chưa mở."""
    if time.time() - _health_cache["t"] < max_age:
        return _health_cache["engine"]
    engine = None
    try:
        req = urllib.request.Request(CIT_URL + "/health", headers=_cit_headers())
        with urllib.request.urlopen(req, timeout=2) as r:
            d = json.load(r)
        if d.get("status") == "ok":
            engine = d.get("engine") or "unknown"
    except Exception:
        pass
    _health_cache.update(t=time.time(), engine=engine)
    return engine


def cit_voices(max_age=30):
    """Danh sách giọng CIT Voice Studio [{id, name, description}] — rỗng nếu app chưa mở."""
    if time.time() - _cit_cache["t"] < max_age:
        return _cit_cache["voices"]
    voices = []
    try:
        req = urllib.request.Request(CIT_URL + "/voices", headers=_cit_headers())
        with urllib.request.urlopen(req, timeout=2) as r:
            voices = [{"id": v["id"], "name": v.get("name") or v["id"], "gender": v.get("gender", ""),
                       "region": v.get("region", ""), "description": v.get("description", "")}
                      for v in json.load(r)]
    except Exception:
        pass
    _cit_cache.update(t=time.time(), voices=voices)
    return voices


def _cit_speak(text, voice_id, rate, out_path):
    """Gọi POST /api/tts/generate → WAV → mp3 (ffmpeg). Ném lỗi nếu thất bại."""
    try:
        speed = round(1 + int(str(rate).replace("%", "")) / 100.0, 2) if rate else 1.0
    except ValueError:
        speed = 1.0
    body = json.dumps({"text": text, "voice_id": voice_id, "speed": speed, "format": "wav"}).encode()
    req = urllib.request.Request(CIT_URL + "/api/tts/generate", data=body, method="POST",
                                 headers=_cit_headers({"Content-Type": "application/json"}))
    wav = out_path + ".wav"
    with urllib.request.urlopen(req, timeout=600) as r, open(wav, "wb") as f:
        f.write(r.read())
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, "-ar", "44100", "-ac", "2",
                        "-c:a", "libmp3lame", "-q:a", "3", out_path], check=True)
    finally:
        if os.path.exists(wav):
            os.remove(wav)

EDGE_VOICE = os.environ.get("VIDEO_TOOL_EDGE_VOICE", "vi-VN-NamMinhNeural")
WPM = 150  # Vietnamese words per minute, estimate for silent fallback


def estimate_duration_s(text):
    from . import voicetags as T
    words = len(T.strip(text).split())
    return max(3.0, round(words / (WPM / 60.0) + 0.5 + T.pause_seconds(text), 2))


def silent_mp3(text, out_path):
    dur = estimate_duration_s(text)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                    "-i", f"anullsrc=r=44100:cl=stereo", "-t", str(dur),
                    "-c:a", "libmp3lame", "-q:a", "4", out_path], check=True)
    return dur


def make_voice(text, out_path, voice=None, rate=None):
    """Returns (status, duration_s). status in edge_tts | cit_voice | silent_sample | silent_chosen.
    voice: tên giọng Edge-TTS, hoặc "silent" = người làm chọn không giọng (không phải lỗi)."""
    if voice == "silent":
        return "silent_chosen", silent_mp3(text, out_path)
    from . import voicetags as T
    if voice and voice.startswith(CIT_PREFIX):
        try:
            # Thẻ [nghỉ …]/[cười]… giữ nếu model CIT hiểu; thẻ lạ bị bỏ để không bị đọc thành chữ
            _cit_speak(T.prepare(text, voice, cit_engine()), voice[len(CIT_PREFIX):], rate, out_path)
            if os.path.getsize(out_path) > 1000:
                from .generic import audio_dur
                return "cit_voice", audio_dur(out_path)
        except Exception:
            pass
        return "silent_sample", silent_mp3(text, out_path)
    cmd = ["edge-tts", "--voice", voice or EDGE_VOICE, "--text", T.strip(text), "--write-media", out_path]
    if rate and rate != "+0%":
        cmd.insert(1, f"--rate={rate}")
    try:
        subprocess.run(cmd,
                       check=True, capture_output=True, timeout=120)
        if os.path.getsize(out_path) > 1000:
            from .generic import audio_dur
            return "edge_tts", audio_dur(out_path)
    except Exception:
        pass
    return "silent_sample", silent_mp3(text, out_path)
