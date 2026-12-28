"""Thẻ giọng đọc trong lời đọc (`text`) của kịch bản / dàn ý.

CIT Voice Studio hiểu (đã đo trên VieNeu-TTS-v3-Turbo, 09/11/2026):
  [nghỉ 2s] [nghỉ 1.5s] [nghỉ 500ms] [nghỉ]  — khoảng lặng chính xác, MỌI model, tối đa 10 s/thẻ
  [cười] [hắng giọng] [thở dài]                — cảm xúc, chỉ model VieNeu-TTS-v3-Turbo
  Supertonic 3 dùng bộ riêng: [cười] [thở dài] [lấy hơi] <laugh> <breath> <sigh> (bỏ qua [hắng giọng]).
Thẻ KHÔNG phải chữ để đọc: không tính vào số từ, không hiện ở phụ đề/chữ trên hình, và giọng khác CIT
(Edge-TTS, MuseAI, không giọng) phải bỏ hết thẻ — nếu không sẽ bị đọc thành "mở ngoặc cười…".
"""
import re

PAUSE_RE = re.compile(r"\[\s*(?:nghỉ|nghi|pause)\b\s*([0-9]+(?:[.,][0-9]+)?)?\s*(ms|s|giây|giay)?\s*\]", re.I)
EMO_BRACKET_RE = re.compile(r"\[\s*(cười|hắng giọng|thở dài|lấy hơi)\s*\]", re.I)
EMO_ANGLE_RE = re.compile(r"<\s*(laugh|breath|sigh)\s*>", re.I)
MAX_PAUSE_S = 10.0

CIT_PREFIX = "cit:"
# Thẻ cảm xúc mỗi model giữ lại (còn lại bị bỏ trước khi gửi, tránh bị đọc thành chữ)
KEEP = {
    "turbo": {"cười", "hắng giọng", "thở dài"},
    "supertonic": {"cười", "thở dài", "lấy hơi", "<laugh>", "<breath>", "<sigh>"},
    "other": set(),     # Nano / lạ: chỉ giữ thẻ nghỉ
}


def engine_kind(engine):
    e = (engine or "").lower()
    if "turbo" in e:
        return "turbo"
    if "supertonic" in e:
        return "supertonic"
    return "other"


def _tidy(t):
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s+([,.;:!?…])", r"\1", t)
    return t.strip()


def strip(text):
    """Bỏ MỌI thẻ — dùng để đếm từ, phụ đề, Edge-TTS, MuseAI, ước lượng thời lượng."""
    t = PAUSE_RE.sub(" ", str(text or ""))
    t = EMO_BRACKET_RE.sub(" ", t)
    t = EMO_ANGLE_RE.sub(" ", t)
    return _tidy(t)


def pause_seconds(text):
    """Tổng khoảng nghỉ (giây) trong đoạn — để cộng vào thời lượng ước tính."""
    total = 0.0
    for num, unit in PAUSE_RE.findall(str(text or "")):
        try:
            v = float(num.replace(",", ".")) if num else 1.0
        except ValueError:
            continue
        u = (unit or "s").lower()
        total += min(MAX_PAUSE_S, v / 1000.0 if u == "ms" else v)
    return round(total, 2)


def for_cit(text, engine):
    """Giữ thẻ nghỉ + các thẻ cảm xúc mà model đang chạy hiểu, bỏ phần còn lại."""
    keep = KEEP[engine_kind(engine)]

    def emo(m):
        return m.group(0) if m.group(1).lower() in keep else " "

    def ang(m):
        return m.group(0) if m.group(0).lower().replace(" ", "") in keep else " "

    t = EMO_BRACKET_RE.sub(emo, str(text or ""))
    t = EMO_ANGLE_RE.sub(ang, t)
    return _tidy(t)


def prepare(text, voice, engine=None):
    """Văn bản gửi cho TTS: giọng CIT → thẻ hợp lệ với model; giọng khác → bỏ hết thẻ."""
    if voice and str(voice).startswith(CIT_PREFIX):
        return for_cit(text, engine)
    return strip(text)


def has_tags(text):
    t = str(text or "")
    return bool(PAUSE_RE.search(t) or EMO_BRACKET_RE.search(t) or EMO_ANGLE_RE.search(t))


def prompt_rules(engine):
    """Đoạn hướng dẫn thêm vào prompt AI viết kịch bản/dàn ý; "" nếu CIT không chạy."""
    if not engine:
        return ""
    kind = engine_kind(engine)
    emo = {"turbo": "[cười], [hắng giọng], [thở dài]",
           "supertonic": "[cười], [thở dài], [lấy hơi]",
           "other": ""}[kind]
    rules = ("\nTHẺ GIỌNG ĐỌC — chèn thẳng vào \"text\" (lời đọc) của cảnh; giọng đọc sẽ hiểu chứ không đọc thành chữ, "
             "không tính vào số từ. Chỉ đặt trong \"text\", KHÔNG đặt trong title/caption/visual.\n"
             "- Khoảng nghỉ: [nghỉ 0.5s] … [nghỉ 1.5s] (tối đa 10s, viết kiểu [nghỉ 1s]). Đặt sau câu móc mở đầu, "
             "trước chỗ lật lại hiểu lầm / con số bất ngờ, và trước câu kết. Mỗi cảnh 0–2 chỗ nghỉ, "
             "tổng cả video ≤ ~6s nghỉ.\n")
    if emo:
        rules += (f"- Cảm xúc: {emo}. [cười] khi chi tiết vui/bất ngờ nhẹ; [thở dài] khi nói về hiểu lầm quen thuộc "
                  "hay điều đáng tiếc; [hắng giọng] trước khi đính chính hoặc vào ý nghiêm túc. "
                  "Dùng TIẾT KIỆM: tối đa 1 thẻ cảm xúc mỗi cảnh, cả video ≤ 4 thẻ, không lặp cùng một thẻ ở hai cảnh liền nhau, "
                  "không đặt giữa số liệu hay thuật ngữ; chỉ chèn nơi người thật kể chuyện sẽ làm thế.\n")
    rules += "- Ví dụ: \"Ai cũng tưởng là bóng Trái Đất. [nghỉ 1s] [thở dài] Nhưng không phải.\"\n"
    return rules
