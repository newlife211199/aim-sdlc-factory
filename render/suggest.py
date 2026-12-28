#!/usr/bin/env python3
"""AI đề xuất (v0.2) — tự tổng hợp từ dữ liệu thật trong repo, KHÔNG gọi
API AI trả phí, KHÔNG bịa số liệu.

Nguồn dữ liệu duy nhất: data/seed_topics.json (30 chủ đề + hook + ý chính)
và bảng projects trong SQLite (video nào đã xong, dài bao nhiêu, giọng ra sao,
đã hẹn đăng chưa). Mọi đề xuất đều sinh bằng rule/template từ 2 nguồn đó,
và mọi con số đều là số thật từ DB.
"""
import json
import os
import re


def cap1(s):
    """Viết hoa chữ cái đầu, giữ nguyên phần còn lại (không làm hỏng tên riêng)."""
    s = (s or "").strip()
    return s[:1].upper() + s[1:]


def low1(s):
    """Hạ chữ cái đầu để ghép giữa câu, trừ khi từ đầu là tên riêng/viết tắt
    (từ thứ 2 cũng viết hoa, vd "Vua Hùng", "Mặt Trăng", "AI")."""
    s = (s or "").strip()
    w = s.split()
    if len(w) > 1 and w[1][:1].isupper() or (w and w[0].isupper() and len(w[0]) > 1):
        return s
    return s[:1].lower() + s[1:]

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED_PATH = os.path.join(BASE, "data", "seed_topics.json")

# Nhóm chủ đề theo từ khóa — để lý giải "vì sao chọn chủ đề này sau chủ đề kia"
# và để xen kẽ nhóm khi đề xuất dự phòng (đỡ nhàm khi 2 video liên tiếp cùng nhóm).
THEMES = {
    # Lưu ý: không dùng từ "sao" — nó xuất hiện trong "Vì sao" của mọi tiêu đề.
    "vũ trụ": ["mặt trời", "trái đất", "mặt trăng", "hố đen", "quỹ đạo", "vũ trụ"],
    "cơ thể người": ["mơ", "ngáp", "nấc", "da gà", "hắt hơi", "tim", "não", "hành tây", "cay mắt"],
    "thiên nhiên & vật lý": ["nước đá", "chớp", "sấm", "biển", "máy bay", "gương", "la bàn", "cầu vồng", "lá cây"],
    "động vật": ["mèo", "chó", "cá voi", "sao biển"],
    "đời sống & tư duy": ["thời gian", "ai ", "quay"],
}


def _words(text):
    return set(re.findall(r"[a-zà-ỹ]+", (text or "").lower()))


def theme_of(topic):
    """Nhóm chủ đề theo từ khoá khoa học; None nếu không khớp (series khác chủ đề)."""
    hay = (topic.get("title", "") + " " + " ".join(topic.get("ideas", []))).lower()
    for name, kws in THEMES.items():
        if any(k in hay for k in kws):
            return name
    return None


def load_seed():
    return json.load(open(SEED_PATH))


def next_undone_day(topics, projects):
    done_days = {p["day"] for p in projects}
    for t in sorted(topics, key=lambda x: x["day"]):
        if t["day"] not in done_days:
            return t["day"]
    return None


# Cụm từ có nghĩa — dùng để giải thích "nối tiếp" (tránh tách từ đơn lẻ
# như "trái", "đất" đọc rất kỳ).
MEANINGFUL_PHRASES = ["trái đất", "mặt trời", "mặt trăng", "hố đen", "ánh sáng",
                       "nước đá", "cầu vồng", "cơ thể", "mưa", "nắng"]


def _overlap(a, b):
    ta = (a.get("title", "") + " " + " ".join(a.get("ideas", []))).lower()
    tb = (b.get("title", "") + " " + " ".join(b.get("ideas", []))).lower()
    return [p for p in MEANINGFUL_PHRASES if p in ta and p in tb]


def build_suggestion(day, topics, projects, schedule_time="19:30",
                     series_name="Khoa học 30 ngày", unit="Ngày", hashtags=None, fmt=None):
    """Đề xuất cho tập `day` (số thứ tự trong series). topics/projects đã lọc theo
    series; mỗi topic có "day" = số thứ tự tập, mỗi project có "day" tương ứng."""
    topic = next((t for t in topics if t["day"] == day), None)
    if not topic:
        return None
    seed_days = {t["day"] for t in topics}
    projects = [p for p in projects if p["day"] in seed_days]
    U = unit
    total = len(topics)
    by_day = {p["day"]: p for p in projects}
    done = sorted([p for p in projects if p.get("status") in ("done", "scheduled")],
                  key=lambda p: p["day"])
    last = done[-1] if done else None
    last_topic = next((t for t in topics if last and t["day"] == last["day"]), None)

    # --- Lý do chọn: nối tiếp chủ đề trước + thứ tự kế hoạch ---
    reasons = []
    if last_topic:
        shared = _overlap(last_topic, topic)
        if shared:
            reasons.append(
                f"Nối tiếp {U} {last['day']} “{last_topic['title']}”: cùng nhắc tới "
                f"{', '.join(p.capitalize() for p in shared[:3])} — khán giả vừa nghe xong "
                f"khái niệm này nên dễ theo dõi.")
        elif theme_of(topic) and theme_of(topic) == theme_of(last_topic):
            reasons.append(
                f"Cùng nhóm “{theme_of(topic)}” với {U} {last['day']} — giữ mạch series không bị nhảy chủ đề.")
        elif theme_of(topic) and theme_of(last_topic):
            reasons.append(
                f"Đổi nhóm sang “{theme_of(topic)}” sau {U} {last['day']} "
                f"(nhóm “{theme_of(last_topic)}”) — xen kẽ để series đỡ nhàm.")
    reasons.append(f"Đúng thứ tự series “{series_name}”: đây là video tiếp theo chưa làm "
                   f"({len(done)}/{total} đã xong).")
    if by_day.get(day, {}).get("status") in ("done", "scheduled"):
        reasons.append("Lưu ý: video này đã có trong tool — đề xuất chỉ để xem lại / làm lại.")

    # --- 3 chủ đề dự phòng: 2 ngày tiếp theo + 1 ngày khác nhóm ---
    # Tập tổng kết (tiêu đề bắt đầu "Tổng kết") — không làm đề xuất dự phòng.
    undone = [t for t in sorted(topics, key=lambda x: x["day"])
              if t["day"] != day and t["day"] not in by_day
              and not t["title"].lower().startswith("tổng kết")]
    alternates = []
    for t in undone[:2]:
        alternates.append({"day": t["day"], "title": t["title"],
                           "reason": f"{U} tiếp theo trong series — làm luôn nếu muốn đổi."})
    other_theme = next((t for t in undone[2:]
                        if theme_of(t) and theme_of(topic) and theme_of(t) != theme_of(topic)), None)
    if other_theme:
        alternates.append({"day": other_theme["day"], "title": other_theme["title"],
                           "reason": f"Đổi nhóm sang “{theme_of(other_theme)}” để xen kẽ, "
                                     f"không làm 2 video cùng nhóm liên tiếp."})
    alternates = alternates[:3]

    # --- 3 hook mở đầu, đều sinh từ hook + ý chính thật của chủ đề ---
    hook = topic.get("hook", "")
    ideas = topic.get("ideas", []) or []
    hooks = [hook]
    if ideas:
        hooks.append(f"{cap1(ideas[0])} — nghe vô lý, nhưng đó là sự thật. "
                     f"Vì sao lại thế?")
    hooks.append(f"Bạn tưởng mình đã biết “{low1(topic['title'].rstrip('?'))}”, "
                 f"nhưng câu trả lời thật sẽ làm bạn bất ngờ. Xem hết 1 phút nhé!")
    hooks = [h for h in dict.fromkeys(hooks) if h][:3]

    # --- Dàn ý 6 cảnh tóm tắt (khớp đúng với kịch bản auto sẽ viết) ---
    from render import auto as _A
    outline = [
        {"scene": 1, "title": topic["title"].upper(), "summary": hook},
        {"scene": 2, "title": _A.short_title(ideas, 0, "Ý THỨ NHẤT"),
         "summary": ideas[0] if len(ideas) > 0 else "Giới thiệu hiện tượng"},
        {"scene": 3, "title": _A.short_title(ideas, 1, "Ý THỨ HAI"),
         "summary": ideas[1] if len(ideas) > 1 else "Nhìn kỹ hơn vào nguyên nhân"},
        {"scene": 4, "title": _A.short_title(ideas, 2, "Ý THỨ BA"),
         "summary": ideas[2] if len(ideas) > 2 else "Mảnh ghép cuối cùng"},
        {"scene": 5, "title": "TÓM LẠI",
         "summary": f"Gộp 3 ý thành 1 câu trả lời cho “{low1(topic['title'])}”."},
        {"scene": 6, "title": "NHỚ NHÉ!",
         "summary": "Câu kết + hỏi khán giả: bạn còn thắc mắc gì?"},
    ]

    # --- Mô tả hình vẽ + số hình theo nội dung từng cảnh, màu nhấn khác nhau ---
    from render import auto as _A
    for o, v in zip(outline, _A.scene_visuals(topic)):
        o["visual"] = v

    # --- Caption đề xuất (tái dùng captions_for — FB và YouTube khác nhau) ---
    from render import auto as A
    captions = A.captions_for(topic, hashtags)

    # --- Gợi ý cải tiến từ video trước (số liệu thật từ DB) ---
    tips = []
    F = A.norm_format(fmt)
    wmin, wmax = A.word_range(F)
    if last:
        if last.get("duration_s") and last["duration_s"] > F["dur_max"] + 5:
            tips.append(f"Video {U} {last['day']} dài {last['duration_s']}s, "
                        f"vượt mục tiêu {F['dur_min']}–{F['dur_max']}s — video này nên giữ kịch bản "
                        f"trong {wmin}–{wmax} từ.")
        if last.get("voice_status") in ("silent_sample", "silent"):
            tips.append(f"{U} {last['day']} vẫn chưa có giọng thật (track im lặng) — "
                        f"test Edge-TTS trên Mac trước khi đăng, đừng đăng bản im lặng.")
        if not last.get("scheduled_at"):
            tips.append(f"{U} {last['day']} đã xong nhưng chưa hẹn đăng — "
                        f"nhớ hẹn {schedule_time} sau khi duyệt.")
    if not tips:
        tips.append(f"Định dạng series: {A.format_label(F)}, tay vẽ 30fps, không viền.")

    # --- AI tổng hợp: tiến độ + nhắc việc ---
    pending = []
    for p in done:
        if p.get("voice_status") in ("silent_sample", "silent"):
            pending.append(f"{U} {p['day']} “{p['title']}” chưa có giọng thật.")
        if p.get("status") == "done" and not p.get("scheduled_at"):
            pending.append(f"{U} {p['day']} đã xong nhưng chưa hẹn đăng.")
    summary = {
        "done_count": len(done),
        "total": len(topics),
        "next_day": next_undone_day(topics, projects),
        "pending": pending,
        "stats_note": "Chưa có số liệu view/lượt xem — chưa nối tài khoản nào, "
                      "tool không bịa số liệu hiệu quả.",
    }

    return {
        "day": day,
        "title": topic["title"],
        "hook": hook,
        "theme": theme_of(topic),
        "reasons": reasons,
        "alternates": alternates,
        "hooks": hooks,
        "outline": outline,
        "captions": {"facebook": captions["facebook"], "youtube": captions["youtube"]},
        "schedule": {"time": schedule_time,
                     "reason": f"Giờ đăng của series “{series_name}” là {schedule_time}, "
                               "1 video/ngày — đăng đúng giờ để khán giả quen lịch."},
        "tips": tips,
        "summary": summary,
    }
