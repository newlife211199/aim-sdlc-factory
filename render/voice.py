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
import random
import re
import subprocess
import sys
import tempfile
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


def _remove_if_exists(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _split_sentences(text):
    """Tách đoạn văn thành các câu ngắn (giữ nguyên số thập phân như 3.5)."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    parts = re.split(r"(?<=[.?!;:])\s+(?=\S)", cleaned)
    return [p.strip() for p in parts if p.strip()]


def _edge_tts_once(text, out_path, selected_voice, rate):
    cmd = ["edge-tts", f"--voice={selected_voice}", f"--text={text}", f"--write-media={out_path}"]
    if rate and rate != "+0%":
        cmd.append(f"--rate={rate}")
    try:
        res = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=120)
        if res.returncode == 0 and os.path.isfile(out_path) and os.path.getsize(out_path) > 1000:
            return True, ""
        detail = (res.stderr or res.stdout or f"returncode={res.returncode}").strip()
        err = detail.splitlines()[-1][:240] if detail else f"returncode={res.returncode}"
        if res.returncode == 0 and os.path.isfile(out_path):
            err = f"output too small ({os.path.getsize(out_path)} bytes)"
    except Exception as e:
        err = str(e)[:240]
    _remove_if_exists(out_path)
    return False, err


def _backoff_with_jitter(attempt):
    return round(1.5 * (2 ** attempt) + random.uniform(0.0, 0.4), 3)


def make_voice(text, out_path, voice=None, rate=None, retries=3, retry_budget=None):
    """Returns (status, duration_s). status in edge_tts | cit_voice | silent_sample | silent_chosen.
    voice: tên giọng Edge-TTS, hoặc "silent" = người làm chọn không giọng (không phải lỗi).
    Tự retry có backoff + jitter; nếu đoạn nhiều câu lỗi (vd. NoAudioReceived), tách từng câu ngắn rồi nối bằng ffmpeg."""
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
        except Exception as e:
            sys.stderr.write(f"[voice] cit_speak failed for {voice}: {str(e)[:240]}\n")
            _remove_if_exists(out_path)
        return "silent_sample", silent_mp3(text, out_path)
    selected_voice = voice or EDGE_VOICE
    plain = T.strip(text)
    attempts = max(1, int(retries))
    sentences = _split_sentences(plain)

    # Nhánh 1: thử cả đoạn trước (nhanh nhất khi dịch vụ ổn định)
    first_ok, first_err = _edge_tts_once(plain, out_path, selected_voice, rate)
    if first_ok:
        from .generic import audio_dur
        return "edge_tts", audio_dur(out_path)
    sys.stderr.write(f"[voice] edge-tts attempt 1/{attempts} failed ({selected_voice}): {first_err}\n")

    # Nhánh 2: nếu đoạn có >= 2 câu, tách từng câu ngắn để tránh lỗi NoAudioReceived trên đoạn dài
    if len(sentences) >= 2:
        chunk_dir = tempfile.mkdtemp(prefix="vtf_tts_")
        chunk_paths = []
        try:
            all_ok = True
            for ci, sent in enumerate(sentences):
                cp = os.path.join(chunk_dir, f"c{ci + 1:02d}.mp3")
                sent_ok = False
                for attempt in range(attempts):
                    if attempt > 0:
                        if retry_budget is not None and not retry_budget.consume_retry():
                            sys.stderr.write(f"[voice] retry budget exhausted on sentence {ci + 1}/{len(sentences)}\n")
                            break
                        time.sleep(_backoff_with_jitter(attempt - 1))
                    ok, err = _edge_tts_once(sent, cp, selected_voice, rate)
                    if ok:
                        sent_ok = True
                        break
                    sys.stderr.write(
                        f"[voice] edge-tts chunk {ci + 1}/{len(sentences)} attempt {attempt + 1}/{attempts} failed ({selected_voice}): {err}\n"
                    )
                if not sent_ok:
                    all_ok = False
                    break
                chunk_paths.append(cp)
            if all_ok and chunk_paths:
                list_path = os.path.join(chunk_dir, "list.txt")
                with open(list_path, "w", encoding="utf-8") as f:
                    for cp in chunk_paths:
                        f.write(f"file '{cp}'\n")
                tmp_out = out_path + ".concat.mp3"
                subprocess.run(
                    ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
                     "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-q:a", "3", tmp_out],
                    check=True, capture_output=True, timeout=60,
                )
                if os.path.isfile(tmp_out) and os.path.getsize(tmp_out) > 1000:
                    os.replace(tmp_out, out_path)
                    from .generic import audio_dur
                    return "edge_tts", audio_dur(out_path)
                _remove_if_exists(tmp_out)
        except Exception as e:
            sys.stderr.write(f"[voice] edge-tts sentence concat failed ({selected_voice}): {str(e)[:240]}\n")
        finally:
            import shutil
            shutil.rmtree(chunk_dir, ignore_errors=True)
        return "silent_sample", silent_mp3(text, out_path)

    # Nhánh 3: đoạn 1 câu — tiếp tục retry đủ số lần với backoff + jitter
    for attempt in range(1, attempts):
        if retry_budget is not None and not retry_budget.consume_retry():
            sys.stderr.write("[voice] retry budget exhausted\n")
            break
        time.sleep(_backoff_with_jitter(attempt - 1))
        ok, err = _edge_tts_once(plain, out_path, selected_voice, rate)
        if ok:
            from .generic import audio_dur
            return "edge_tts", audio_dur(out_path)
        sys.stderr.write(f"[voice] edge-tts attempt {attempt + 1}/{attempts} failed ({selected_voice}): {err}\n")
    return "silent_sample", silent_mp3(text, out_path)
