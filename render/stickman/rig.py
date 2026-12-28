"""Nhân vật có xương (v3.1 · C1): người que đi/đứng/diễn tư thế theo dòng thời gian — vẽ bằng code (cairo).

Học từ github.com/JDhruv14/line-art-animation (MIT © JDhruv14) — lib/gait.ts (dáng đi giải bằng cơ học:
chân trụ trượt lùi đúng bằng tốc độ đi nên bàn chân không trượt, chân bước theo đường minimum-jerk, gót
nhấc trước, hông cao theo tầm với của chân trụ), lib/ink.ts (`limb`: tay chân là HAI NÉT HỞ, IK 2 đoạn),
references/motion.md (tư thế khoá + chuyển mượt, tay/đầu trễ nhịp). Viết lại bằng Python; mọi thứ là
HÀM THUẦN theo t (dựng lại / lấy khung bất kỳ đều y hệt).

Toạ độ nội bộ của nhân vật: đơn vị "u", cao ≈ 96 u, mặt đất y = 0, trục y hướng LÊN, hông ở x = 0.
Kiểu vẽ (look): "stick" — người que nét đơn, đầu tròn trắng, mặt biểu cảm (hợp b1/classic/explainer);
"ink" — nét mực: tay chân hai nét hở, đầu oval không mặt, áo khoác, khăn màu nhấn (hợp line_ink).
"""
import math

import cairocffi as cairo
from PIL import Image

from render.stickman import physics as PH

W, H = 1080, 1920


def _smooth(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


# ---------------- dáng đi (port gait.ts) ----------------

GAIT = {   # toạ độ của repo: chân ở y = 120 (trục y xuống), hông trên x = 40
    "walk": dict(period=1.0, duty=0.62, stride=24, lift=3.4, heelOff=15, heelKick=0, thigh=23, shin=23, ankleY=118.4, ground=120, toe=4.2),
    "run": dict(period=0.5, duty=0.36, stride=16, lift=12, heelOff=10, heelKick=3.5, thigh=23, shin=23, ankleY=118, ground=120, toe=3),
}


class Gait:
    def __init__(self, kind="walk"):
        self.o = GAIT[kind]
        o = self.o
        self.reach = (o["thigh"] + o["shin"]) * 0.983
        self.rest_hip = o["ankleY"] - self.reach
        self.speed = o["stride"] / (o["duty"] * o["period"])   # u/giây
        self.period = o["period"]

    def _foot(self, u):
        o = self.o
        S, duty = o["stride"], o["duty"]
        u = u % 1.0
        if u < duty:
            x = 40 + S / 2 - S * u / duty
            peel = _smooth(duty - 0.14, duty, u)
            th = math.radians(o["heelOff"] * peel)
            px, py, ox, oy = x + o["toe"], o["ground"], -o["toe"], o["ankleY"] - o["ground"]
            return [px + ox * math.cos(th) - oy * math.sin(th), py + ox * math.sin(th) + oy * math.cos(th)], True
        s = (u - duty) / (1 - duty)
        x = 40 - S / 2 + S * PH.min_jerk(s) - o["heelKick"] * math.sin(math.pi * min(1, s * 1.6))
        y = o["ankleY"] - o["lift"] * math.sin(math.pi * (s ** (0.7 if o["heelKick"] else 1))) ** 1.2
        return [x, y], False

    def pose(self, phase):
        """→ (hip_up, [ankle0, ankle1]) theo toạ độ nhân vật (x quanh 0, y hướng lên, đất = 0)."""
        o = self.o
        raw = [self._foot(phase), self._foot(phase + 0.5)]
        hip_y = self.rest_hip
        if o["heelKick"]:
            half = phase % 0.5
            d = o["duty"]
            hip_y = (self.rest_hip + 1.4 * math.sin(math.pi * half / d) if half < d
                     else self.rest_hip - 2.6 * math.sin(math.pi * (half - d) / (0.5 - d)))
        else:
            for (ax, ay), st in raw:
                if st:
                    dx = ax - 40
                    hip_y = max(hip_y, ay - math.sqrt(max(1, self.reach ** 2 - dx * dx)))
        ankles = [(ax - 40, 120 - ay) for (ax, ay), _ in raw]
        return 120 - hip_y, ankles


def ik(a, b, l1, l2, bend):
    """IK 2 đoạn: khớp giữa giữa a và b, bend = +1 → khớp lệch về +x."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = min(math.hypot(dx, dy), l1 + l2 - 0.01)
    th = math.atan2(dy, dx)
    al = math.acos(max(-1, min(1, (l1 * l1 + d * d - l2 * l2) / (2 * l1 * max(d, 1e-6)))))
    c1 = (a[0] + l1 * math.cos(th - al), a[1] + l1 * math.sin(th - al))
    c2 = (a[0] + l1 * math.cos(th + al), a[1] + l1 * math.sin(th + al))
    return c1 if (c1[0] - c2[0]) * bend > 0 else c2


# ---------------- tư thế ----------------
# Góc tay: a = độ lệch khỏi phương thẳng xuống, DƯƠNG = dang ra ngoài (tay phải về +x, tay trái về −x);
# b = độ gập khuỷu, dương = cẳng tay gập lên/ra ngoài, âm = gập vào trong (khoanh tay, ôm bụng).
POSES = {
    "show":      {"R": (58, 72), "L": (18, 20), "lean": 1, "tilt": -4, "face": "talk", "wide": 9, "talk": 1},
    "stand":     {"R": (14, 10), "L": (14, 10), "lean": 0, "tilt": 0, "face": "neutral", "wide": 9},
    "explain":   {"R": (38, 70), "L": (18, 20), "lean": 1, "tilt": -3, "face": "talk", "wide": 9, "talk": 1},
    "point":     {"R": (96, 4), "L": (14, 12), "lean": 2, "tilt": 0, "face": "talk", "wide": 10, "talk": 1},
    "point_up":  {"R": (168, 4), "L": (16, 14), "lean": -2, "tilt": 6, "face": "talk", "wide": 9, "talk": 1},
    "surprised": {"R": (142, 22), "L": (142, 22), "lean": -5, "tilt": 0, "face": "surprised", "wide": 14},
    "think":     {"R": (22, 150), "L": (30, -95), "lean": 0, "tilt": 9, "face": "think", "wide": 8, "look": (0.6, 0.8)},
    "shrug":     {"R": (52, 105), "L": (52, 105), "lean": 0, "tilt": -7, "face": "unsure", "wide": 10},
    "worried":   {"R": (118, 125), "L": (118, 125), "lean": 3, "tilt": 0, "face": "worried", "wide": 11},
    "arms_cross": {"R": (28, -110), "L": (28, -110), "lean": -1, "tilt": -4, "face": "smug", "wide": 11},
    "cheer":     {"R": (152, 12), "L": (152, 12), "lean": -3, "tilt": 0, "face": "happy", "wide": 13, "hop": 1},
    "wave":      {"R": (150, 30), "L": (14, 10), "lean": 0, "tilt": -4, "face": "happy", "wide": 9, "wave": 1},
    "nod":       {"R": (14, 10), "L": (14, 10), "lean": 1, "tilt": 0, "face": "happy", "wide": 9, "nod": 1},
    "no":        {"R": (14, 10), "L": (14, 10), "lean": 0, "tilt": 0, "face": "unsure", "wide": 9, "shake": 1},
}
LABELS = {"show": "cầm cho xem", "hold": "cầm lên", "put": "đặt xuống", "stand": "đứng", "walk": "đi", "explain": "giảng giải", "point": "chỉ tay", "point_up": "chỉ lên",
          "surprised": "ngạc nhiên", "think": "suy nghĩ", "shrug": "nhún vai", "worried": "ôm đầu lo lắng",
          "arms_cross": "khoanh tay", "cheer": "reo mừng", "wave": "vẫy tay", "nod": "gật đầu", "no": "lắc đầu"}

# ---------------- nhân dạng (C4): cùng một nhân vật cho cả series ----------------
HAIRS = ("none", "spiky", "bun", "side", "curly", "long")
STICK_HATS = ("none", "none", "none", "cap", "beanie")
INK_HATS = ("bowler", "cap", "straw", "none")
NECKS = ("none", "tie", "bow", "scarf")
_DEF_ACCENTS = ["#e0393e", "#2f6fd6", "#e8a33d", "#3f9a5f", "#8a55c7", "#d9574a"]
_COATS = ["#3a4a7a", "#6b4a32", "#4f6b4a", "#7a3b34", "#55555c"]


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def persona(seed, look="stick", palette=None):
    """Nhân dạng cố định theo seed (id series, hoặc id video với chủ đề lẻ): tóc, mũ, kính, đồ ở cổ, màu nhấn.
    Màu lấy từ bảng màu phong cách (bỏ màu quá sáng/quá tối) để nhân vật hợp tranh."""
    import hashlib
    import random
    rng = random.Random(int(hashlib.md5(f"persona|{seed}".encode("utf-8")).hexdigest()[:10], 16))
    cols = [v for v in (palette or {}).values() if isinstance(v, str) and v.startswith("#") and len(v) == 7]
    cols = [c for c in cols if 200 < sum(_hex(c)) < 600 and max(_hex(c)) - min(_hex(c)) > 70] or _DEF_ACCENTS   # bỏ xám
    p = {"seed": str(seed), "look": look, "accent": rng.choice(cols)}
    if look == "ink":
        p["hat"] = rng.choice(INK_HATS)
        p["hair"] = "bun" if p["hat"] == "none" else "none"
        p["coat"] = rng.choice(_COATS)
        p["neck"] = rng.choice(("scarf", "scarf", "tie", "none"))
        p["glasses"] = False
    else:
        p["hair"] = rng.choice(HAIRS)
        p["hat"] = rng.choice(STICK_HATS)
        p["glasses"] = rng.random() < 0.35
        p["neck"] = rng.choice(NECKS)
    return p


def persona_text(p):
    vi = {"none": "", "spiky": "tóc dựng", "bun": "búi tóc", "side": "tóc rẽ ngôi", "curly": "tóc xoăn",
          "long": "tóc dài", "cap": "mũ lưỡi trai", "beanie": "mũ len", "bowler": "mũ quả dưa", "straw": "mũ cói",
          "tie": "cà vạt", "bow": "nơ", "scarf": "khăn quàng"}
    bits = [vi.get(p.get("hair"), ""), vi.get(p.get("hat"), ""), "đeo kính" if p.get("glasses") else "",
            vi.get(p.get("neck"), "")]
    return ", ".join(b for b in bits if b) or "người que đơn giản"


UPPER, FORE, THIGH, SHIN = 17, 16, 23, 23
SPINE, NECK, HEAD_R = 29, 3, 8.6


class Actor:
    """Một nhân vật theo dòng thời gian.

    actions: [{"t": giây, "act": tên tư thế | "walk", "to_x": px (walk), "target": (x, y) px (point)}]
    x0: vị trí ban đầu (px), ground: y mặt đất (px), h: chiều cao (px), look: "stick" | "ink".
    """

    def __init__(self, actions, x0=540, ground=1330, h=640, look="stick", ink=(28, 28, 30),
                 accent=(214, 64, 52), dir0=1, kind="walk", persona=None):
        self.acts = sorted(actions, key=lambda a: a["t"])
        self.p = persona or {}
        if self.p.get("accent"):
            accent = _hex(self.p["accent"])
        self.s = h / 96.0
        self.ground, self.look = ground, look
        self.ink = tuple(c / 255 for c in ink)
        self.accent = tuple(c / 255 for c in accent)
        self.gait = Gait(kind)
        self.v = self.gait.speed * self.s          # px/s đúng tốc độ dáng đi → chân không trượt
        # quãng đi: (bắt đầu, kết thúc, x_from, x_to)
        self.walks, x, d = [], x0, dir0
        for i, a in enumerate(self.acts):
            if a["act"] == "walk":
                dist = abs(a["to_x"] - x)
                dur = dist / self.v + 0.35            # +0,35 s tăng/giảm tốc
                self.walks.append((a["t"], a["t"] + dur, x, a["to_x"]))
                d = 1 if a["to_x"] >= x else -1
                x = a["to_x"]
        self.x0, self.dir0 = x0, dir0
        # cầm đồ: "hold" từ lúc t tới "put"/"hold" kế tiếp (hoặc hết cảnh)
        self.holds = []
        for i, a in enumerate(self.acts):
            if a["act"] == "hold":
                end = next((b["t"] for b in self.acts[i + 1:] if b["act"] in ("put", "hold")), 1e9)
                self.holds.append((a["t"], end))

    # ---- vị trí + pha bước (tích phân go(t) để chân trụ khớp đúng quãng đã đi) ----
    def _go(self, t, a, b):
        return _smooth(a, a + 0.35, t) * (1 - _smooth(b - 0.35, b, t))

    def _walk_state(self, t):
        x, d, phase, go = self.x0, self.dir0, 0.0, 0.0
        for a, b, xf, xt in self.walks:
            if t < a:
                break
            dd = 1 if xt >= xf else -1
            n = int(max(1, (min(t, b) - a) * 120))
            dt = (min(t, b) - a) / n
            dist = sum(self._go(a + (i + 0.5) * dt, a, b) for i in range(n)) * dt * self.v
            total = abs(xt - xf)
            # thu nhỏ để kết thúc đúng chỗ (go làm hụt quãng)
            full = sum(self._go(a + (i + 0.5) * (b - a) / 240, a, b) for i in range(240)) * (b - a) / 240 * self.v
            k = total / full if full > 0 else 1
            x = xf + dd * dist * k
            phase += dist / (self.gait.speed * self.s * self.gait.period)
            d = dd
            go = self._go(t, a, b) if t < b else 0.0
        return x, d, phase, go

    def _pose_at(self, act, t_in, target, x, d):
        p = dict(POSES.get(act) or POSES["stand"])
        R, L = list(p["R"]), list(p["L"])
        if act == "point" and target:   # tay chỉ đúng vào vật
            sx, sy = x, self.ground - (47 + SPINE - 2) * self.s
            ang = math.degrees(math.atan2(target[0] - sx, target[1] - sy))   # 0 = thẳng xuống, + về +x
            if ang * d < 0 or (ang < 0 and d > 0):
                d = -d
            R = [abs(ang), 4]
            p["look"] = (math.copysign(1, ang), max(-1, min(1, -(target[1] - sy) / 300)))
            p["side"] = 1 if ang >= 0 else -1
        if p.get("wave"):
            R[1] += 28 * math.sin(t_in * 9)
        p["R"], p["L"] = R, L
        p["tilt"] = p["tilt"] + (6 * math.sin(t_in * 7) * math.exp(-t_in * 0.5) if p.get("nod") else 0)
        p["turn"] = 1.6 * math.sin(t_in * 8) * math.exp(-t_in * 0.6) if p.get("shake") else 0
        p["hop"] = 18 * abs(math.sin(t_in * 6)) * math.exp(-t_in * 0.9) if p.get("hop") else 0
        return p

    def state(self, t):
        x, d, phase, go = self._walk_state(t)
        cur = prev = None
        for a in self.acts:
            if a["t"] <= t:
                prev, cur = cur, a
        cur = cur or {"t": 0, "act": "stand"}
        prev = prev or cur
        mv = {"walk": "stand", "hold": "show", "put": "stand"}
        act = mv.get(cur["act"], cur["act"])
        pact = mv.get(prev["act"], prev["act"])
        p1 = self._pose_at(act, t - cur["t"], cur.get("target"), x, d)
        p0 = self._pose_at(pact, t - prev["t"], prev.get("target"), x, d)
        k_arm = PH.spring(t - cur["t"], 0.55, 2.2)          # tay vượt nhẹ rồi về
        k_body = PH.min_jerk((t - cur["t"]) / 0.4)
        k_head = PH.spring(t - cur["t"] - 0.07, 0.6, 1.8)   # đầu trễ một nhịp
        mix = lambda a, b, k: a + (b - a) * k
        st = {
            "x": x, "dir": d, "phase": phase, "go": go,
            "R": [mix(p0["R"][i], p1["R"][i], k_arm) for i in (0, 1)],
            "L": [mix(p0["L"][i], p1["L"][i], k_arm) for i in (0, 1)],
            "lean": mix(p0["lean"], p1["lean"], k_body) + 4 * go * d,
            "tilt": mix(p0["tilt"], p1["tilt"], k_head),
            "wide": mix(p0["wide"], p1["wide"], k_body),
            "hop": p1["hop"] + p0["hop"] * (1 - k_body),
            "turn": p1["turn"],
            "face": p1["face"] if t - cur["t"] > 0.06 else p0["face"],
            "talk": p1.get("talk", 0),
            "look": p1.get("look", (0.35 * d if go > 0.1 else 0, 0)),
            "side": p1.get("side", d),   # tay chính hướng vào nội dung (nhân vật bên phải → tay trái)
            "t": t,
        }
        hold = next(((a, b) for a, b in self.holds if a <= t < b + 0.45), None)
        if hold:   # đang cầm: tay R giữ vật trước ngực; nếu đang chỉ tay thì chỉ bằng tay kia
            a0, b0 = hold
            k_in = PH.spring(t - a0, 0.6, 2.0) * ((1 - PH.min_jerk((t - b0) / 0.45)) if t > b0 else 1)
            HR = (58 + 4 * math.sin(t * 2.1), 72)
            if act in ("point", "point_up", "explain", "wave", "think"):   # cử chỉ một tay → làm bằng tay kia
                st["L"] = list(st["R"])
                if act == "point":
                    st["side"] = -st["side"]
            st["R"] = [mix(st["R"][i], HR[i], k_in) for i in (0, 1)]
            st["holding"] = k_in
        if go > 0.01:   # đi: tay vung ngược chân (thay cho tư thế), mặt nhìn hướng đi
            sw = 24 * math.sin(phase * 2 * math.pi)   # tay vung ngược chân: một tay trước, một tay sau
            if not st.get("holding"):   # tay đang cầm vật thì không vung
                st["R"] = [mix(st["R"][0], sw * d, go), mix(st["R"][1], 14 + 10 * max(0, sw * d) / 24, go)]
            st["L"] = [mix(st["L"][0], -sw * d, go), mix(st["L"][1], 14 + 10 * max(0, -sw * d) / 24, go)]
            st["walkarms"] = go
        return st

    # ---------------- vẽ ----------------
    def draw(self, ctx, t):
        g = self.geom(t)
        if self.look == "ink":
            self._draw_ink(ctx, g["P"], g["st"], g["hip"], g["neck"], g["head"], g["sh"], g["armR"], g["armL"], g["legs"])
        else:
            self._draw_stick(ctx, g["P"], g["st"], g["hip"], g["neck"], g["head"], g["armR"], g["armL"], g["legs"], t)

    def hand(self, t):
        """Toạ độ px bàn tay cầm đồ (tay "R") ở giây t — để vật được cầm đi theo tay."""
        g = self.geom(t)
        return g["P"](*g["armR"][2])

    def geom(self, t):
        st = self.state(t)
        s, gy, x = self.s, self.ground, st["x"]
        P = lambda u, v: (x + u * s, gy - v * s)   # toạ độ nhân vật → px
        breath = 0.5 * math.sin(t * 2 * math.pi / 3.4)
        # chân
        hip_up, ankles = self.gait.pose(st["phase"])
        go = st["go"]
        rest = [(-st["wide"] / 2, 1.6), (st["wide"] / 2, 1.6)]
        ank = []
        for i, (ax, ay) in enumerate(ankles):
            ax *= st["dir"]
            ank.append((rest[i][0] + (ax - rest[i][0]) * go, rest[i][1] + (ay - rest[i][1]) * go))
        rest_hip = 120 - self.gait.rest_hip
        hip_v = rest_hip + (hip_up - rest_hip) * go - (1 - go) * max(0, (st["wide"] - 9) * 0.25) + st["hop"] / s
        hip = (0.0, hip_v + breath * 0.2)
        # thân + đầu
        lean = math.radians(st["lean"])
        neck = (hip[0] + math.sin(lean) * SPINE, hip[1] + math.cos(lean) * SPINE * (1 + 0.006 * breath))
        tilt = math.radians(st["tilt"]) + lean
        head = (neck[0] + math.sin(tilt) * (NECK + HEAD_R) + st["turn"], neck[1] + math.cos(tilt) * (NECK + HEAD_R))
        sh = (neck[0] + math.sin(lean) * -2.5, neck[1] - math.cos(lean) * 2.5)

        def arm(a_deg, b_deg, side):
            a = math.radians(a_deg) * side
            el = (sh[0] + math.sin(a) * UPPER, sh[1] - math.cos(a) * UPPER)
            f = a + math.radians(b_deg) * side
            hand = (el[0] + math.sin(f) * FORE, el[1] - math.cos(f) * FORE)
            return [sh, el, hand]

        side_r = st["side"]
        if st.get("walkarms"):
            armR, armL = arm(st["R"][0], st["R"][1], 1), arm(st["L"][0], st["L"][1], 1)
        else:
            armR = arm(st["R"][0], st["R"][1], side_r)
            armL = arm(st["L"][0], st["L"][1], -side_r)
        bend_dir = st["dir"] if go > 0.3 else None
        legs = []
        for i, a in enumerate(ank):
            bd = bend_dir if bend_dir is not None else (-1 if a[0] < 0 else 1)
            kn = ik(hip, a, THIGH, SHIN, bd if go > 0.3 else 1)
            if go <= 0.3:   # đứng: gối thẳng, hơi chĩa ra ngoài
                kn = ((hip[0] + a[0]) / 2 + 0.6 * bd, (hip[1] + a[1]) / 2)
            legs.append([hip, kn, a])
        return {"P": P, "st": st, "hip": hip, "neck": neck, "head": head, "sh": sh, "armR": armR, "armL": armL,
                "legs": legs}

    # --- người que nét đơn, mặt biểu cảm ---
    def _poly(self, ctx, P, pts, w):
        ctx.set_line_width(w)
        ctx.move_to(*P(*pts[0]))
        if len(pts) == 3:   # hai đoạn thẳng gập ở khớp, bo nhẹ ngay tại khớp (người que, không cong chuối)
            (x0, y0), (x1, y1), (x2, y2) = [P(*q) for q in pts]
            k = 0.18
            ax, ay = x1 + (x0 - x1) * k, y1 + (y0 - y1) * k
            bx, by = x1 + (x2 - x1) * k, y1 + (y2 - y1) * k
            ctx.line_to(ax, ay)
            ctx.curve_to(x1, y1, x1, y1, bx, by)
            ctx.line_to(x2, y2)
        else:
            for q in pts[1:]:
                ctx.line_to(*P(*q))
        ctx.stroke()

    def _draw_stick(self, ctx, P, st, hip, neck, head, armR, armL, legs, t):
        s = self.s
        lw = 1.15 * s
        ctx.set_source_rgb(*self.ink)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        for lg in legs:
            self._poly(ctx, P, lg, lw)
            ax, ay = P(*lg[2])
            ctx.save(); ctx.translate(ax + 2.2 * s * (st["dir"] if st["go"] > 0.3 else (1 if lg[2][0] > 0 else -1)), ay + 0.6 * s)
            ctx.scale(3.4 * s, 1.3 * s); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore(); ctx.fill()
        self._poly(ctx, P, [hip, neck], lw)
        self._neckwear(ctx, P, st, hip, neck)
        for a in (armL, armR):
            self._poly(ctx, P, a, lw)
            hx, hy = P(*a[2])
            ctx.arc(hx, hy, 1.7 * s, 0, 2 * math.pi); ctx.fill()
        hx, hy = P(*head)
        r = HEAD_R * s
        ctx.arc(hx, hy, r, 0, 2 * math.pi)
        ctx.set_source_rgb(1, 1, 1); ctx.fill_preserve()
        ctx.set_source_rgb(*self.ink); ctx.set_line_width(lw); ctx.stroke()
        self._hair(ctx, hx, hy, r, st, lw)
        self._face(ctx, hx, hy, r, st, t)
        if self.p.get("glasses"):
            self._glasses(ctx, hx, hy, r, st)
        self._hat(ctx, hx, hy, r, st, lw)

    # --- nhân dạng: tóc, mũ, kính, đồ ở cổ (người que) ---
    def _neckwear(self, ctx, P, st, hip, neck):
        kind = self.p.get("neck", "none")
        if kind == "none":
            return
        s = self.s
        acc = self.accent
        nx, ny = P(*neck)
        d = st["dir"]
        ctx.set_line_width(0.45 * s)
        if kind == "tie":
            pts = [(nx - 1.2 * s, ny + 0.6 * s), (nx + 1.2 * s, ny + 0.6 * s), (nx + 1.6 * s, ny + 9 * s), (nx, ny + 11 * s),
                   (nx - 1.6 * s, ny + 9 * s)]
        elif kind == "bow":
            ctx.move_to(nx, ny + 1.4 * s); ctx.line_to(nx - 3.6 * s, ny - 0.4 * s); ctx.line_to(nx - 3.6 * s, ny + 3.2 * s)
            ctx.close_path(); ctx.move_to(nx, ny + 1.4 * s); ctx.line_to(nx + 3.6 * s, ny - 0.4 * s)
            ctx.line_to(nx + 3.6 * s, ny + 3.2 * s); ctx.close_path()
            ctx.set_source_rgb(*acc); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            return
        else:   # khăn quàng: vòng quấn quanh cổ + đuôi rủ xuống, đung đưa theo bước
            sw = math.sin(st["t"] * 6) * st["go"]
            tx = nx + 1.6 * s * (1 if d >= 0 else -1)
            tail = [(tx - 1.3 * s, ny + 1.6 * s), (tx + 1.3 * s, ny + 1.6 * s), (tx + (1.6 - 1.2 * sw) * s, ny + 9.5 * s),
                    (tx - (1.0 + 1.2 * sw) * s, ny + 9.5 * s)]
            ctx.move_to(*tail[0])
            for q in tail[1:]:
                ctx.line_to(*q)
            ctx.close_path()
            ctx.set_source_rgb(*acc); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            ctx.save(); ctx.translate(nx, ny + 0.8 * s); ctx.scale(3.4 * s, 1.5 * s); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore()
            ctx.set_source_rgb(*acc); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            return
        ctx.move_to(*pts[0])
        for q in pts[1:]:
            ctx.line_to(*q)
        ctx.close_path()
        ctx.set_source_rgb(*acc); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()

    def _hair(self, ctx, hx, hy, r, st, lw):
        kind = self.p.get("hair", "none")
        if kind == "none" or self.p.get("hat") in ("cap", "beanie") and kind in ("spiky", "curly", "side"):
            return
        ctx.set_source_rgb(*self.ink)
        ctx.set_line_width(lw * 0.85)
        if kind == "spiky":
            for a in (-50, -25, 0, 25, 50):
                t = math.radians(a - 90)
                ctx.move_to(hx + math.cos(t) * r * 0.95, hy + math.sin(t) * r * 0.95)
                ctx.line_to(hx + math.cos(t) * r * 1.4, hy + math.sin(t) * r * 1.4)
            ctx.stroke()
        elif kind == "bun":
            ctx.arc(hx, hy - r * 1.22, r * 0.36, 0, 2 * math.pi); ctx.fill()
        elif kind == "side":   # mái tóc đặc phủ đỉnh đầu, rẽ ngôi lệch
            ctx.arc(hx, hy, r * 1.04, math.radians(195), math.radians(345))
            ctx.curve_to(hx + r * 0.6, hy - r * 0.35, hx - r * 0.2, hy - r * 0.55, hx - r * 0.4, hy - r * 0.42)
            ctx.close_path(); ctx.fill()
        elif kind == "curly":
            for a in range(-80, 81, 32):
                t = math.radians(a - 90)
                ctx.arc(hx + math.cos(t) * r * 0.98, hy + math.sin(t) * r * 0.98, r * 0.24, 0, 2 * math.pi)
                ctx.fill()
        elif kind == "long":
            for sx in (-1, 1):
                ctx.move_to(hx + sx * r * 0.6, hy - r * 0.8)
                ctx.curve_to(hx + sx * r * 1.25, hy - r * 0.2, hx + sx * r * 1.05, hy + r * 0.8, hx + sx * r * 1.25, hy + r * 1.35)
            ctx.stroke()
            ctx.arc(hx, hy, r * 1.04, math.radians(200), math.radians(340)); ctx.stroke()

    def _hat(self, ctx, hx, hy, r, st, lw):
        kind = self.p.get("hat", "none")
        if kind == "none":
            return
        acc = self.accent
        d = st["dir"] if abs(st.get("go", 0)) > 0.1 else (st["look"][0] or 1)
        d = 1 if d >= 0 else -1
        ctx.set_line_width(lw * 0.8)
        if kind == "cap":
            ctx.arc(hx, hy - r * 0.15, r * 1.02, math.radians(185), math.radians(355)); ctx.close_path()
            ctx.set_source_rgb(*acc); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            ctx.move_to(hx + d * r * 0.2, hy - r * 0.2); ctx.line_to(hx + d * r * 1.55, hy - r * 0.08)
            ctx.set_line_width(lw * 1.4); ctx.stroke()
        elif kind == "beanie":
            ctx.arc(hx, hy - r * 0.2, r * 1.0, math.radians(180), math.radians(360)); ctx.close_path()
            ctx.set_source_rgb(*acc); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            ctx.rectangle(hx - r * 1.05, hy - r * 0.38, r * 2.1, r * 0.3)
            ctx.set_source_rgb(*acc); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            ctx.arc(hx, hy - r * 1.32, r * 0.2, 0, 2 * math.pi); ctx.fill()

    def _glasses(self, ctx, hx, hy, r, st):
        lx, ly = st["look"]
        ex, ey = hx + lx * r * 0.18 + st["turn"] * self.s * 0.6, hy - ly * r * 0.15 - r * 0.08
        ctx.set_source_rgb(*self.ink)
        ctx.set_line_width(r * 0.07)
        for sx in (-1, 1):
            ctx.arc(ex + sx * r * 0.36, ey, r * 0.27, 0, 2 * math.pi); ctx.stroke()
        ctx.move_to(ex - r * 0.1, ey - r * 0.04); ctx.line_to(ex + r * 0.1, ey - r * 0.04); ctx.stroke()

    def _face(self, ctx, hx, hy, r, st, t):
        f = st["face"]
        lx, ly = st["look"]
        ex, ey = hx + lx * r * 0.18 + st["turn"] * self.s * 0.6, hy - ly * r * 0.15 - r * 0.08
        ink = self.ink
        blink = (t % 3.7) < 0.12 or ((t + 1.3) % 5.3) < 0.1
        ctx.set_source_rgb(*ink)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        big = f in ("surprised",)
        for sx in (-1, 1):
            cx = ex + sx * r * 0.36
            if blink:
                ctx.set_line_width(r * 0.07); ctx.move_to(cx - r * 0.12, ey); ctx.line_to(cx + r * 0.12, ey); ctx.stroke()
            elif big:
                ctx.set_line_width(r * 0.06)
                ctx.arc(cx, ey, r * 0.2, 0, 2 * math.pi); ctx.set_source_rgb(1, 1, 1); ctx.fill_preserve()
                ctx.set_source_rgb(*ink); ctx.stroke()
                ctx.arc(cx + lx * r * 0.06, ey, r * 0.08, 0, 2 * math.pi); ctx.fill()
            else:
                ctx.save(); ctx.translate(cx, ey); ctx.scale(r * 0.085, r * 0.12); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore(); ctx.fill()
            # lông mày
            by = ey - r * (0.42 if f in ("surprised", "happy") else 0.32)
            tilt_b = {"worried": 0.12, "unsure": 0.08 * sx, "think": -0.1 if sx > 0 else 0.05, "smug": -0.06,
                      "surprised": -0.02}.get(f, 0)
            inner = -sx * (0.12 if f == "worried" else 0)
            ctx.set_line_width(r * 0.07)
            ctx.move_to(cx - r * 0.16, by + r * (tilt_b * -sx + inner))
            ctx.line_to(cx + r * 0.16, by + r * (tilt_b * sx - inner))
            ctx.stroke()
        my = hy + r * 0.42
        mx = hx + lx * r * 0.12 + st["turn"] * self.s * 0.6
        ctx.set_line_width(r * 0.07)
        talking = st["talk"] or f == "talk"
        if f == "surprised":
            ctx.save(); ctx.translate(mx, my); ctx.scale(r * 0.13, r * 0.17); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore(); ctx.fill()
        elif talking:
            o = 0.5 + 0.5 * abs(math.sin(t * 11)) * (0.6 + 0.4 * math.sin(t * 3.1))
            ctx.save(); ctx.translate(mx, my); ctx.scale(r * 0.2, r * 0.05 + r * 0.12 * o); ctx.arc(0, 0, 1, 0, math.pi * 2); ctx.restore(); ctx.fill()
        elif f == "happy":
            ctx.arc(mx, my - r * 0.12, r * 0.26, math.radians(20), math.radians(160)); ctx.stroke()
        elif f == "worried":
            ctx.arc(mx, my + r * 0.16, r * 0.2, math.radians(205), math.radians(335)); ctx.stroke()
            ctx.set_source_rgb(0.73, 0.84, 0.93)
            sx0, sy0 = hx + r * 0.95, hy - r * 0.35
            ctx.move_to(sx0, sy0 - r * 0.2); ctx.curve_to(sx0 + r * 0.14, sy0, sx0 + r * 0.1, sy0 + r * 0.14, sx0, sy0 + r * 0.14)
            ctx.curve_to(sx0 - r * 0.1, sy0 + r * 0.14, sx0 - r * 0.14, sy0, sx0, sy0 - r * 0.2); ctx.fill()
        elif f in ("unsure", "think"):
            ctx.move_to(mx - r * 0.18, my); ctx.curve_to(mx - r * 0.06, my - r * 0.08, mx + r * 0.06, my + r * 0.08, mx + r * 0.18, my); ctx.stroke()
        elif f == "smug":
            ctx.move_to(mx - r * 0.2, my + r * 0.02); ctx.curve_to(mx, my + r * 0.08, mx + r * 0.12, my, mx + r * 0.22, my - r * 0.1); ctx.stroke()
        else:
            ctx.move_to(mx - r * 0.14, my); ctx.line_to(mx + r * 0.14, my); ctx.stroke()

    # --- nét mực: tay chân hai nét hở, đầu oval không mặt, áo khoác ---
    def _limb(self, ctx, P, pts, width):
        s = self.s
        (x0, y0), (x1, y1), (x2, y2) = [P(*q) for q in pts]
        c = (x1 + 0.55 * (x1 - (x0 + x2) / 2), y1 + 0.55 * (y1 - (y0 + y2) / 2))
        B = []
        for i in range(17):
            u = i / 16
            B.append(((1 - u) ** 2 * x0 + 2 * (1 - u) * u * c[0] + u * u * x2, (1 - u) ** 2 * y0 + 2 * (1 - u) * u * c[1] + u * u * y2))
        half = width * s / 2
        def side(sg):
            out = []
            for i, p in enumerate(B):
                q, o = B[min(16, i + 1)], B[max(0, i - 1)]
                dx, dy = q[0] - o[0], q[1] - o[1]
                l = math.hypot(dx, dy) or 1
                out.append((p[0] - dy / l * half * sg, p[1] + dx / l * half * sg))
            return out
        Lp, Rp = side(1), side(-1)
        ctx.move_to(*Lp[0])
        for p in Lp[1:] + Rp[::-1]:
            ctx.line_to(*p)
        ctx.close_path()
        ctx.set_source_rgb(0.992, 0.988, 0.972); ctx.fill()
        ctx.set_source_rgb(*self.ink)
        for arr, gap in ((Lp, 1), (Rp, 2)):   # hai nét dừng sớm ở đầu xa — chất riêng của phong cách
            ctx.move_to(*arr[0])
            for p in arr[1:len(arr) - gap]:
                ctx.line_to(*p)
            ctx.stroke()

    def _draw_ink(self, ctx, P, st, hip, neck, head, sh, armR, armL, legs):
        s = self.s
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.set_line_width(0.55 * s)
        ctx.set_source_rgb(*self.ink)
        far, near = (armL, armR) if st["dir"] > 0 else (armR, armL)
        self._limb(ctx, P, far, 3.6)
        front = 0 if legs[0][2][0] * st["dir"] >= legs[1][2][0] * st["dir"] else 1
        for i in (1 - front, front):
            self._limb(ctx, P, legs[i], 4.4)
            ax, ay = P(*legs[i][2])
            ctx.save(); ctx.translate(ax + 1.8 * s * st["dir"], ay + 0.5 * s); ctx.scale(3.2 * s, 1.2 * s)
            ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore(); ctx.set_source_rgb(*self.ink); ctx.fill()
        d = st["dir"]
        # cổ: hai nét hở ngắn nối đầu với thân
        hb = (head[0] - math.sin(math.radians(st["tilt"])) * HEAD_R * 0.9, head[1] - HEAD_R * 0.9)
        self._limb(ctx, P, [neck, ((neck[0] + hb[0]) / 2, (neck[1] + hb[1]) / 2), hb], 2.6)
        # áo khoác dáng chữ A: vai → dưới hông; vạt mở theo hai gối khi bước (repo: vải đi theo chân)
        kx = [lg[1][0] for lg in legs]
        hem_y = hip[1] - 12
        hl = min(min(kx) - 3.2, hip[0] - 6.5)
        hr = max(max(kx) + 3.2, hip[0] + 6.5)
        coat = [(sh[0] - 4.6, sh[1] + 0.6), (sh[0] + 4.6, sh[1] + 0.6), (hr, hem_y), (hl, hem_y)]
        ctx.move_to(*P(*coat[0]))
        for q in coat[1:]:
            ctx.line_to(*P(*q))
        ctx.close_path()
        ctx.set_source_rgb(*[c / 255 for c in _hex(self.p.get("coat") or "#3a4a7a")]); ctx.fill_preserve()
        ctx.set_source_rgb(*self.ink); ctx.stroke()
        ctx.set_line_width(0.3 * s)   # đường nẹp giữa áo + túi (nét chi tiết mảnh hơn)
        mid_top = (sh[0], sh[1] + 0.6)
        mid_bot = ((hl + hr) / 2 + 0.8 * d, hem_y)
        ctx.move_to(*P(*mid_top)); ctx.line_to(*P(*mid_bot)); ctx.stroke()
        ctx.move_to(*P(mid_bot[0] + 1.5 * d, hip[1] - 4)); ctx.line_to(*P(mid_bot[0] + 4.5 * d, hip[1] - 4)); ctx.stroke()
        ctx.set_line_width(0.55 * s)
        if self.p.get("neck") == "tie":   # cà vạt thay khăn
            nx, ny = neck
            ctx.move_to(*P(nx - 1, ny - 0.4)); ctx.line_to(*P(nx + 1, ny - 0.4)); ctx.line_to(*P(nx + 1.4, ny - 8))
            ctx.line_to(*P(nx, ny - 10)); ctx.line_to(*P(nx - 1.4, ny - 8)); ctx.close_path()
            ctx.set_source_rgb(*self.accent); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
        # khăn màu nhấn quấn cổ, đuôi bay theo bước
        tail = (neck[0] - 6 * d, neck[1] - 7 - 2 * math.sin(st["t"] * 6) * st["go"])
        ctx.move_to(*P(neck[0] - 3, neck[1] + 1)); ctx.line_to(*P(neck[0] + 3, neck[1] + 1))
        ctx.line_to(*P(neck[0] + 1, neck[1] - 1.5)); ctx.line_to(*P(*tail)); ctx.line_to(*P(neck[0] - 2.2, neck[1] - 1)); ctx.close_path()
        if self.p.get("neck", "scarf") == "scarf":
            ctx.set_source_rgb(*self.accent); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
        else:
            ctx.new_path()
        # đầu oval không mặt + mũ quả dưa đặt sát đỉnh đầu
        hx, hy = P(*head)
        r = HEAD_R * s
        ctx.save(); ctx.translate(hx, hy); ctx.scale(r * 0.82, r); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore()
        ctx.set_source_rgb(0.992, 0.988, 0.972); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
        hat = self.p.get("hat", "bowler")
        if hat == "bowler":
            ctx.save(); ctx.translate(hx, hy - r * 0.62); ctx.scale(r * 1.05, r * 0.16); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore(); ctx.fill()
            ctx.save(); ctx.translate(hx, hy - r * 0.7); ctx.scale(r * 0.66, r * 0.55); ctx.arc(0, 0, 1, math.pi, 2 * math.pi); ctx.restore(); ctx.fill()
        elif hat == "straw":   # mũ cói vành rộng
            ctx.save(); ctx.translate(hx, hy - r * 0.6); ctx.scale(r * 1.5, r * 0.22); ctx.arc(0, 0, 1, 0, 2 * math.pi); ctx.restore()
            ctx.set_source_rgb(0.89, 0.70, 0.24); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            ctx.rectangle(hx - r * 0.6, hy - r * 1.15, r * 1.2, r * 0.52)
            ctx.set_source_rgb(0.89, 0.70, 0.24); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            ctx.rectangle(hx - r * 0.6, hy - r * 0.78, r * 1.2, r * 0.14); ctx.set_source_rgb(*self.accent); ctx.fill()
        elif hat == "cap":
            ctx.arc(hx, hy - r * 0.2, r * 0.86, math.radians(185), math.radians(355)); ctx.close_path()
            ctx.set_source_rgb(*self.accent); ctx.fill_preserve(); ctx.set_source_rgb(*self.ink); ctx.stroke()
            dd = 1 if st["dir"] >= 0 else -1
            ctx.move_to(hx + dd * r * 0.2, hy - r * 0.25); ctx.line_to(hx + dd * r * 1.35, hy - r * 0.15); ctx.stroke()
        else:   # không mũ: búi tóc
            ctx.set_source_rgb(*self.ink)
            ctx.arc(hx - (r * 0.5 if st["dir"] >= 0 else -r * 0.5), hy - r * 0.95, r * 0.34, 0, 2 * math.pi); ctx.fill()
            ctx.save(); ctx.translate(hx, hy - r * 0.45); ctx.scale(r * 0.84, r * 0.6); ctx.arc(0, 0, 1, math.pi, 2 * math.pi); ctx.restore(); ctx.fill()
        self._limb(ctx, P, near, 3.6)


def persona_preview(p, st, out_path):
    """Ảnh vuông 600×600: nhân vật của series vẫy tay trên nền phong cách (giao diện xem trước)."""
    from render.stickman import anim as N
    ink = tuple(st["heading"].get("color") or (28, 28, 30))[:3]
    acc = tuple(st["heading"].get("underline") or (214, 64, 52))[:3]
    a = Actor([{"t": 0, "act": "wave"}], x0=540, ground=1500, h=640, look=p.get("look", "stick"), ink=ink,
              accent=acc, persona=p)
    fr = N.background(st)
    fr.alpha_composite(render_frame([a], 0.55))
    # đỉnh đầu + mũ ≈ mặt đất − 640 − 90 px → cắt từ y 740 để không mất mũ/tóc
    fr.convert("RGB").crop((200, 740, 880, 1540)).resize((600, 706), Image.LANCZOS).save(out_path, quality=88)
    return out_path


def render_frame(actors, t, size=(W, H), offset=(0, 0)):
    """Các nhân vật ở giây t → ảnh RGBA trong suốt kích thước `size`, góc trên trái ở `offset` của khung."""
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, *size)
    ctx = cairo.Context(surf)
    ctx.translate(-offset[0], -offset[1])
    for a in actors:
        a.draw(ctx, t)
    surf.flush()
    return Image.frombuffer("RGBA", size, bytes(surf.get_data()), "raw", "BGRa", 0, 1)
