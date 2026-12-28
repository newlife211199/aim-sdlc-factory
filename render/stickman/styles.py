"""Phong cách của bộ dựng Người que (build key `stick_style`).

Mỗi phong cách = nền + bảng màu + chữ (tiêu đề cảnh, phụ đề) + khu vực vẽ + chỉ dẫn vẽ cho AI.
Lấy theo mô tả phong cách trong github.com/kaomei/stickman-video-director (MIT):
  b1        ← "B1 · Minimal Line Art"  (references/b1-minimal-handdrawn.md)
  classic_* ← "Style 1 · Classic Minimalist" sáng / tối (references/style-catalog.md)
  retro_tv  ← "B3 · Retro TV"          (references/b3-television.md)
  explainer ← "B5 · Character Explainer" (references/b5-character-explainer.md) — người dẫn là nhân
              vật gốc vẽ bằng code (không dùng nhân vật có bản quyền như mẫu của repo)
Font: chỉ dùng font macOS có đủ dấu tiếng Việt (đã kiểm từng ký tự ặ ỗ ự ẫ ờ ỹ Đ).
"""
SUP = "/System/Library/Fonts/Supplemental/"
SYS = "/System/Library/Fonts/"
CHALK_BOLD = (SUP + "ChalkboardSE.ttc", 2)
AVENIR_DEMI = (SYS + "Avenir Next.ttc", 2)
AVENIR_BOLD = (SYS + "Avenir Next.ttc", 0)
AVENIR_MED = (SYS + "Avenir Next.ttc", 5)
HELV_BOLD = (SYS + "HelveticaNeue.ttc", 1)
HELV_MED = (SYS + "HelveticaNeue.ttc", 10)
HELV_COND_BLACK = (SYS + "HelveticaNeue.ttc", 9)
NOTE_BOLD = (SYS + "Noteworthy.ttc", 1)
ARIAL_BOLD = (SUP + "Arial Bold.ttf", 0)       # dự phòng khi thiếu font trên
GEORGIA_BOLD = (SUP + "Georgia Bold.ttf", 0)
MENLO_BOLD = (SYS + "Menlo.ttc", 1)
COURIER_BOLD = (SUP + "Courier New Bold.ttf", 0)

# Chỉ dẫn chung cho mọi phong cách: cách ghép SVG nhiều lớp mà anim.py hiểu được
COMMON_RULES = """
CÁCH CHIA LỚP (bắt buộc — máy sẽ cử động từng lớp theo lời đọc):
- Thẻ gốc: <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920" width="1080" height="1920">.
  Con trực tiếp của <svg> chỉ gồm 1 <defs> (tuỳ chọn) và 3–9 nhóm <g> — mỗi nhóm là một LỚP.
- Mỗi lớp có: id (duy nhất), data-at (0–0.85: lúc hiện ra, tính theo phần lời đọc đã nói — ví dụ vật
  được nhắc ở giữa câu thì 0.5), data-enter (pop | draw | fade | slide-left | slide-right | rise | drop | cut),
  data-idle (none | breathe | bob | sway | shake | pulse | nod), data-pivot="x,y" (điểm xoay cho sway/nod —
  chân hoặc cổ nhân vật), tuỳ chọn data-out (0.1–1: lúc biến mất), data-move="dx,dy" (trượt dần sau khi hiện)
  và data-react="từ" (1–3 từ/cụm CÓ THẬT trong lời đọc, ngăn bằng |: lớp nảy lên đúng lúc giọng đọc tới từ đó).
- ĐỔI TƯ THẾ / TRẠNG THÁI (hành động thật, không chỉ hiện đồ vật): vẽ 2 lớp cùng nhân vật ở 2 tư thế —
  lớp trước có data-out=0.5, lớp sau data-at=0.5 data-enter="cut". Ví dụ đứng thẳng → ôm đầu, hộp đóng →
  hộp mở, cột đứng → cột đổ. Mỗi cảnh nên có ít nhất 1 thay đổi như vậy hoặc 1 data-move có ý nghĩa.
- Nhân vật đứng yên/đang nghe: breathe (thở nhẹ); đang nói/hào hứng: bob; cố sức/sợ: shake; suy nghĩ/lưỡng
  lự: sway; gật đầu: nod. Đồ vật tĩnh: none. Đừng cho mọi lớp cùng cử động.
- Mỗi cảnh 1–2 lớp có data-react gắn với TỪ KHOÁ được nhắc (vật được nói tới bật lên đúng lúc nghe thấy tên nó).
- Thứ tự lớp = thứ tự vẽ chồng (lớp sau đè lớp trước). Mặt đất/bàn trước, nhân vật sau, chữ nhấn cuối.
- Chỉ dùng thẻ: g, path, circle, ellipse, rect, line, polyline, polygon, text, tspan, defs,
  linearGradient, radialGradient, stop, clipPath, use (href="#id" nội bộ). KHÔNG image, filter,
  foreignObject, script, style, liên kết ngoài. {BG_RULE}
- Mọi nét vẽ nằm trong KHU VỰC VẼ đã cho; không viết lại tiêu đề cảnh và không viết phụ đề (máy tự thêm).
- Chữ trong hình (nhãn trên đồ vật, chữ nhấn) tiếng Việt có dấu, ≤ 4 từ, font-size 36–90.
  Bề rộng chữ ≈ số ký tự × font-size × 0,55 — không tràn khỏi khu vực vẽ.
- Hình cụ thể, đúng nội dung lời đọc (vật được nhắc phải nhận ra ngay), bố cục thoáng, 1 hành động chính.
- Dùng HẾT khu vực vẽ: nhân vật chính cao ít nhất 45% chiều cao khu vực, mặt đất gần đáy khu vực,
  chữ nhấn/vật phụ ở phần trên — không dồn hết hình vào nửa trên.
- stroke-linecap="round" stroke-linejoin="round" cho nét người que.
"""

BG_FLAT = "KHÔNG vẽ hình chữ nhật nền cả khung (máy tự vẽ nền)."
BG_FULL = ("LỚP ĐẦU TIÊN là NỀN CẢNH: <g id=\"bg\" data-at=\"0\" data-enter=\"cut\" data-idle=\"none\"> phủ kín "
           "0–1080 × 0–1920 (rect + gradient + chi tiết bối cảnh: tường, cửa sổ, đồ đạc, phố, núi, trời…).")
FULL_RULES = """
CẢNH NỀN PHỦ KÍN (phong cách này là tranh hoạt hình đầy màu, không phải hình trên nền trống):
- Nền cảnh vẽ bằng nhiều mảng màu phẳng + linearGradient/radialGradient cho ánh sáng (trời, đèn, cửa sổ),
  có chiều sâu (tiền cảnh/hậu cảnh), đúng địa điểm của lời đọc. Mỗi cảnh một địa điểm/góc nhìn khác nhau.
- Dải trên y < 330 và dưới y > 1520 là chỗ máy đặt tiêu đề và phụ đề: để nền ở đó đơn giản (trời, tường,
  sàn), không đặt nhân vật/chữ quan trọng ở đó. Nhân vật và hành động chính trong y 420–1480.
- Nhân vật to rõ (cao 500–900 px), nét viền đen dày 5–7, tô màu phẳng có bóng đổ nhẹ (mảng tối hơn).
- KHÔNG dùng data-move cho lớp nền; cử động đặt ở lớp nhân vật / đồ vật.
"""


def common_rules(st):
    return COMMON_RULES.replace("{BG_RULE}", BG_FULL if st.get("full") else BG_FLAT) + (FULL_RULES if st.get("full") else "")


WHITE_CAP = {"font": AVENIR_BOLD, "size": 46, "color": (255, 255, 255), "y": 1640, "upper": False,
             "max_words": 8, "lines": 2, "stroke": ((10, 10, 12), 4)}
WHITE_HEAD = {"font": AVENIR_BOLD, "size": 66, "color": (255, 255, 255), "align": "center", "y": 150,
              "upper": False, "underline": None, "enter": "fade", "stroke": ((10, 10, 12), 5)}

STYLES = {
    "b1": {
        "name": "Nét tối giản (B1 · Minimal Line Art)",
        "desc": "Giấy trắng ấm lưới mờ, người que mảnh biểu cảm mạnh, đồ vật vẽ tay nhấn đỏ/vàng, chữ cảnh to viết tay.",
        "bg": (253, 253, 252), "grid": ((76, 90, 105, 16), 96, 1500),
        "stage": (50, 380, 1030, 1500),
        "heading": {"font": CHALK_BOLD, "size": 84, "color": (28, 28, 30), "align": "left", "x": 70, "y": 120,
                    "upper": True, "underline": (247, 205, 70), "enter": "draw"},
        "caption": {"font": AVENIR_DEMI, "size": 46, "color": (85, 85, 90), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 1},
        "svg_font": "Chalkboard SE",
        "pen": (2.4, 8.0), "rough": 2.2, "rig": "stick",
        "palette": {"mực đen": "#1c1c1e", "đỏ": "#e0393e", "vàng": "#f7cd46", "vàng giấy note": "#fbefc0",
                    "xanh lá": "#4f9a5f", "xanh dương nhạt": "#bcd7ee", "xám": "#9a9a9e", "trắng": "#ffffff"},
        "prompt": """PHONG CÁCH "Nét tối giản" (giấy trắng ấm, nét bút mực đen mảnh hơi run):
- Người que MẢNH: đầu tròn nhỏ (r 45–60, fill trắng, stroke mực đen 5), thân/tay/chân là 1 nét path
  stroke-width 5 (tay, chân gập ở khuỷu/gối), bàn tay/bàn chân là ellipse nhỏ fill trắng viền đen.
  Cao khoảng 4–4,5 lần đầu. KHÔNG đầu to kiểu chibi, KHÔNG thân tam giác/áo tô màu.
- Biểu cảm PHÓNG ĐẠI: mắt = ellipse đen nhỏ, lông mày nhướn/cau rõ, miệng thay đổi theo cảm xúc
  (cười toe, há hốc, mếu, nghiến răng); thêm giọt mồ hôi xanh nhạt, vạch rung khi căng thẳng.
- Diễn bằng cả người: đầu nghiêng, người ngả/cúi, tay chạm đúng đồ vật, chân đứng trên 1 nét đất ngắn.
- Đồ vật vẽ tay chi tiết vừa đủ để nhận ra (bàn, máy tính, giấy note, lịch, điện thoại, sách…), nét đen
  stroke 4–5, mảng màu nhạt. Màu nhấn CHỈ đỏ và vàng; xanh rất ít.
- Có thể thêm 1 chữ nhấn ngắn (mực đen hoặc đỏ) cạnh hình, gạch chân bằng nét đỏ/vàng hơi lượn.
- Mũi tên cong vẽ tay khi cần chỉ quan hệ. Nhiều khoảng trắng.""",
    },
    "classic_light": {
        "name": "Cổ điển nền trắng (A1 · Classic)",
        "desc": "Nền trắng phẳng, người que đầu tròn rỗng nét đen, tối đa 3 màu nhấn — hợp video giải thích nhanh.",
        "bg": (255, 255, 255), "grid": None,
        "stage": (50, 360, 1030, 1500),
        "heading": {"font": HELV_BOLD, "size": 76, "color": (15, 15, 15), "align": "center", "y": 150,
                    "upper": False, "underline": None, "enter": "fade"},
        "caption": {"font": HELV_MED, "size": 50, "color": (20, 20, 20), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 1},
        "svg_font": "Helvetica Neue",
        "rig": "stick",
        "palette": {"đen": "#111111", "đỏ tươi": "#e53935", "xanh điện": "#1e6ef5", "vàng ấm": "#f2b705",
                    "xám nhạt": "#d6d6d6"},
        "prompt": """PHONG CÁCH "Cổ điển" nền trắng phẳng (không vân giấy, không bóng, không gradient):
- Người que: đầu là hình tròn RỖNG (fill none, stroke đen 7), thân và tay chân là các nét thẳng/gập
  stroke đen 7 cùng độ dày, không quần áo, không tô thân. Đúng 2 tay 2 chân, không để lại tay cũ khi đổi tư thế.
- Biểu cảm thỉnh thoảng bằng nét đơn giản (2 chấm mắt, 1 nét miệng) — không vẽ mắt chi tiết.
- Người que luôn màu đen; màu nhấn (tối đa 3: đỏ tươi, xanh điện, vàng ấm) chỉ dùng cho đồ vật,
  mũi tên, hiệu ứng (vệt chuyển động, tia sáng, dấu chấm than).
- Hành động mạnh, rõ: chạy, nhảy, đẩy, kéo, ném, vấp ngã; vệt chuyển động vẽ trên đồ vật hoặc nét rời.
- Đồ vật đơn giản dạng nét, mảng phẳng.""",
    },
    "classic_dark": {
        "name": "Cổ điển nền đen (A1 · Classic)",
        "desc": "Nền đen tuyền, người que nét trắng, màu nhấn tươi tương phản cao — video logic, mô hình tư duy.",
        "bg": (8, 8, 10), "grid": None,
        "stage": (50, 360, 1030, 1500),
        "heading": {"font": HELV_BOLD, "size": 76, "color": (245, 245, 245), "align": "center", "y": 150,
                    "upper": False, "underline": None, "enter": "fade"},
        "caption": {"font": HELV_MED, "size": 50, "color": (235, 235, 235), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 1},
        "svg_font": "Helvetica Neue",
        "palette": {"trắng": "#f5f5f5", "đỏ tươi": "#ff4d4d", "xanh điện": "#3d8bff", "vàng ấm": "#ffc93c",
                    "xám": "#5a5a60"},
        "prompt": """PHONG CÁCH "Cổ điển" nền ĐEN phẳng (máy tự vẽ nền đen):
- Người que: đầu là hình tròn RỖNG (fill none, stroke TRẮNG #f5f5f5 width 7), thân và tay chân là các nét
  stroke trắng 7 cùng độ dày, không quần áo, không tô thân. Đúng 2 tay 2 chân.
- Biểu cảm thỉnh thoảng bằng nét đơn giản (2 chấm mắt, 1 nét miệng) — không vẽ mắt chi tiết.
- Người que luôn màu trắng; màu nhấn (tối đa 3: đỏ tươi, xanh điện, vàng ấm) chỉ cho đồ vật, mũi tên,
  hiệu ứng. KHÔNG dùng màu đen cho nét (sẽ mất trên nền đen); mảng tối dùng xám #5a5a60.
- Hành động mạnh, rõ; vệt chuyển động vẽ trên đồ vật hoặc nét rời. Đồ vật dạng nét trắng, mảng phẳng.""",
    },
    "retro_tv": {
        "name": "TV cổ điển (B3 · Retro TV)",
        "desc": "Nền tối, người que trắng/xám bo tròn đầu trống, chữ in hoa gọn, hiệu ứng TV analog nhẹ — hợp chuyện bí ẩn, tâm lý.",
        "bg": (10, 12, 15), "grid": None,
        "stage": (50, 400, 1030, 1480),
        "heading": {"font": AVENIR_BOLD, "size": 64, "color": (240, 242, 245), "align": "center", "y": 170,
                    "upper": True, "underline": None, "enter": "fade"},
        "caption": {"font": AVENIR_BOLD, "size": 44, "color": (240, 242, 245), "y": 1630, "upper": True,
                    "max_words": 8, "lines": 2},
        "svg_font": "Avenir Next",
        "finish": "crt",
        "palette": {"trắng": "#f2f4f7", "xám sáng": "#c9ced6", "xám": "#8a929e", "xám đậm": "#3a4250",
                    "xanh đêm": "#1b2430", "đỏ cảnh báo": "#e5484d (rất ít)"},
        "prompt": """PHONG CÁCH "TV cổ điển" (nền tối gần đen, máy tự thêm hiệu ứng TV):
- Người: bóng dáng TRẮNG/XÁM SÁNG đặc, bo tròn — đầu là hình tròn đặc trắng KHÔNG mặt (không mắt mũi
  miệng), thân là khối bo tròn (path/rect rx lớn) fill trắng, tay chân là nét dày 22–30 stroke trắng
  stroke-linecap round, có khe hở rõ giữa tay và thân; chi tiết chồng lớp bằng xám (#c9ced6/#8a929e).
  Hướng người thể hiện bằng dáng (nghiêng, cúi, giơ tay), không bằng mũi/tai.
- Động vật (nếu có) được có mặt dễ thương: mắt, mũi nhỏ, tai rõ.
- Đồ vật rõ ràng, phẳng, trắng/xám trên nền tối; khung màn hình/camera giám sát vẽ bằng rect bo góc
  viền xám, có thể có dòng chữ nhỏ kiểu "REC 03:12". Sơ đồ nối bằng đường chấm (stroke-dasharray).
- Nhiều khoảng tối trống. Đỏ cảnh báo chỉ dùng khi lời đọc thật sự cảnh báo.
- Có mặt đất là 1 đường xám mảnh + bóng elip xám đậm dưới chân.""",
    },
    "explainer": {
        "name": "Người dẫn giải thích (B5 · Character Explainer)",
        "desc": "Giấy ấm, người dẫn hoạt hình ở góc dưới phải nói theo giọng đọc, sân khấu người que hành động hài, tiêu đề đậm, phụ đề nhấn đỏ.",
        "bg": (236, 232, 226), "grid": None,
        "stage": (40, 330, 1040, 1230),
        "heading": {"font": HELV_COND_BLACK, "size": 104, "color": (22, 22, 22), "align": "left", "x": 60, "y": 90,
                    "upper": True, "underline": (224, 52, 52), "enter": "pop"},
        "caption": {"font": AVENIR_BOLD, "size": 52, "color": (25, 25, 25), "y": 1330, "x": 60, "w": 560,
                    "upper": False, "max_words": 9, "lines": 3, "mode": "words", "hl": (224, 52, 52)},
        "svg_font": "Helvetica Neue",
        "presenter": True,
        "palette": {"mực đen": "#161616", "đỏ": "#e03434", "trắng": "#ffffff", "be": "#d9cbb4",
                    "nâu hộp": "#c8a274", "xám": "#8c8c8c"},
        "prompt": """PHONG CÁCH "Người dẫn giải thích" (giấy màu be ấm; góc dưới phải đã có người dẫn — đừng vẽ ở đó):
- Sân khấu kể ý bằng HÀNH ĐỘNG VẬT LÝ HÀI HƯỚC của 1–2 người que vô danh: đẩy thùng nặng, bị dây trói,
  bị đống giấy đè, vấp ngã, kéo co, soi gương thấy bóng mình… Mỗi ý: trạng thái trước → lực/cản trở →
  hậu quả phóng đại → hồi phục. Dùng ĐỔI TƯ THẾ (data-out/cut) và data-move cho hành động.
- Người que: đầu tròn fill trắng viền đen 6, mặt biểu cảm đơn giản (mắt chấm, lông mày, miệng rõ),
  thân và tay chân 1 nét đen stroke 7, bàn chân ngắn; mặt đất là 1 nét xám mảnh dài.
- Đồ vật QUÁ KHỔ, đơn giản, nét đen dày, mảng phẳng (hộp nâu, quà đỏ, đống giấy trắng, gương xám nhạt…).
  Màu nhấn chỉ ĐỎ. Vạch tốc độ, dấu va chạm bằng nét ngắn đỏ/xám.""",
    },

    "pop_studio": {
        "name": "Mũ đỏ studio công nghệ (A2 · Modern Pop studio)",
        "desc": "Studio trắng sáng có lưới sàn phối cảnh, bảng kính xanh phát sáng; nhân vật mũ len đỏ áo vàng — hợp công nghệ, AI, phương pháp.",
        "bg": (244, 246, 249), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#ffffff", "#e6eaf0"),
        "heading": {"font": AVENIR_BOLD, "size": 66, "color": (22, 26, 34), "align": "center", "y": 150,
                    "upper": False, "underline": (40, 160, 255), "enter": "pop"},
        "caption": {"font": AVENIR_DEMI, "size": 46, "color": (30, 34, 42), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2, "box": ((255, 255, 255, 215), 18, 16)},
        "svg_font": "Avenir Next",
        "palette": {"trắng studio": "#f7f8fa", "xám sàn": "#d9dee6", "lưới sàn": "#c3cad6", "xanh lơ phát sáng": "#38c8ff",
                    "xanh điện": "#1e6ef5", "kính trong": "#bfe9ff", "đỏ mũ": "#d9342b", "vàng áo": "#f5c518",
                    "mực đen": "#151515"},
        "prompt": """PHONG CÁCH "Mũ đỏ studio công nghệ" (Modern Pop 2A — kiểu buổi ra mắt sản phẩm công nghệ):
- NỀN: studio trắng sáng cao, sàn có lưới phối cảnh xám rất nhạt hội tụ về xa, vài khối hộp trắng/bậc thềm
  bóng nhẹ, khoảng trắng rộng. Bảng kính xanh lơ trong suốt phát sáng (rect bo góc, fill kính trong
  opacity 0.5, viền xanh lơ) làm giao diện/biểu tượng. KHÔNG mạch điện, tường khoa học viễn tưởng, bê tông nứt.
- NHÂN VẬT (giữ y hệt mọi cảnh): người que tối giản đội MŨ LEN ĐỎ trơn tròn (không quả bông), ÁO THUN VÀNG,
  quần short đen, tay chân là nét đen stroke 7, đầu tròn trắng viền đen, mắt 2 chấm đen, miệng 1 nét.
- Hành động vật lý rõ: nhảy, chạm bảng kính để mở khoá, vẽ cầu ánh sáng bằng bút sáng, gõ chân tạo sóng xanh.""",
    },
    "pop_cinema": {
        "name": "Mũ đỏ hành trình điện ảnh (A2 · Modern Pop điện ảnh)",
        "desc": "Cảnh màu điện ảnh (núi, hoàng hôn, sa mạc, phòng đèn ấm), nhân vật mũ đỏ áo vàng đeo balo — hợp truyện cảm hứng, trưởng thành.",
        "bg": (30, 34, 44), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#8fc3e6", "#2c2f3a"),
        "heading": dict(WHITE_HEAD), "caption": dict(WHITE_CAP),
        "svg_font": "Avenir Next",
        "palette": {"trời xanh": "#8fc3e6", "hoàng hôn cam": "#f29a4a", "tím chiều": "#5b4a7a", "đá tối": "#2b2d33",
                    "đá nâu": "#7a5a45", "cỏ xanh": "#5f8f4e", "ánh vàng": "#ffd36b", "đỏ mũ": "#d9342b",
                    "vàng áo": "#f5c518", "mực đen": "#151515"},
        "prompt": """PHONG CÁCH "Mũ đỏ hành trình điện ảnh" (Modern Pop 2B — phim ngắn kiểu Pixar 2D):
- NỀN: môi trường đầy màu có ánh sáng điện ảnh: hẻm núi đá, đỉnh núi trên biển mây, đường sa mạc lúc hoàng
  hôn, phòng ngủ đèn bàn ấm… Trời bằng linearGradient, đá/núi nhiều lớp đậm nhạt tạo chiều sâu, vệt sáng
  (radialGradient vàng, opacity) dẫn mắt tới nhân vật.
- NHÂN VẬT (giữ y hệt mọi cảnh): người que mũ len đỏ trơn, áo thun vàng, balo nâu vàng, tay chân nét đen
  stroke 8, đầu tròn trắng, mắt chấm, đứng nhỏ giữa khung cảnh lớn.
- Hành động: leo, bước lên bậc sáng, nhìn xa, vượt vực; có thể có vòng sáng vàng dưới chân.""",
    },
    "cave": {
        "name": "Hang động hài hước (A3 · Prehistoric Cave)",
        "desc": "Hang đá màu đất, lửa trại, người tiền sử mặt biểu cảm mặc da báo — chuyện châm biếm, ẩn dụ, cú lật cuối.",
        "bg": (120, 80, 40), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#d9a55b", "#6b4422"),
        "heading": {"font": CHALK_BOLD, "size": 62, "color": (255, 246, 225), "align": "left", "x": 60, "y": 120,
                    "upper": False, "underline": None, "enter": "fade", "stroke": ((60, 35, 15), 5)},
        "caption": dict(WHITE_CAP),
        "svg_font": "Chalkboard SE",
        "palette": {"đá hang sáng": "#d9a55b", "đá hang": "#b07a3c", "đá tối": "#6b4422", "cửa hang đen": "#1e130a",
                    "lửa cam": "#ff8a1f", "lửa vàng": "#ffd23f", "rơm": "#e3c26b", "da báo": "#d38a3a",
                    "đốm đen": "#2a1a0e", "da người": "#f1c9a0", "trắng đầu": "#f7f3ea", "mực": "#1b120a"},
        "prompt": """PHONG CÁCH "Hang động hài hước" (tiền sử, hài đen kiểu hoạt hình vẽ tay):
- NỀN: trong hang đá màu đất ấm (mảng vàng nâu nhiều lớp, thạch nhũ treo, cửa hang tối), có lửa trại cam
  vàng, ổ rơm, tảng đá; hoặc ngoài trời đồng cỏ tiền sử, núi lửa xa. Vân giấy nhẹ bằng vài chấm/nét nâu.
- NHÂN VẬT: đầu tròn TRẮNG đặc viền đen dày, tóc rối đen vài lọn, mặt hoạt hình biểu cảm mạnh (mắt to có
  quầng, lông mày cau/nhướn, miệng méo, răng), thân mặc VÁY DA BÁO (cam có đốm đen) xéo vai, tay chân nét
  đen 6–8. Nhân vật phụ có thể là người tiền sử thô kệch da người, râu, cầm giáo/đùi thịt.
- Hài châm biếm: hành động thường ngày hiện đại đặt vào thời tiền sử, có cú lật trớ trêu.""",
    },
    "cozy": {
        "name": "Kể chuyện ấm áp (A4 · Cozy Storytelling)",
        "desc": "Phố, quán cà phê, công viên, văn phòng màu pastel ánh sáng dịu; người que đầu tròn trắng — chuyện đời thường, cảm xúc.",
        "bg": (232, 236, 228), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#eef1ec", "#cdd8cf"),
        "heading": dict(WHITE_HEAD, color=(255, 255, 255), stroke=((48, 58, 70), 5)),
        "caption": dict(WHITE_CAP, stroke=((40, 46, 56), 4)),
        "svg_font": "Avenir Next",
        "palette": {"trời nhạt": "#eef1ec", "tường kem": "#f3e9d8", "gạch phố": "#d9c7ae", "cây xanh": "#8db87a",
                    "lá đậm": "#5f8f57", "bàn xanh ngọc": "#9cc7c0", "gỗ ấm": "#b8875a", "cốc vàng": "#d9a03a",
                    "mái hiên đỏ": "#c8574a", "trắng đầu": "#ffffff", "mực": "#2b2f36"},
        "prompt": """PHONG CÁCH "Kể chuyện ấm áp" (hoạt hình 2D màu dịu, chuyện đời thường):
- NỀN: địa điểm đời thường đầy màu pastel, ánh sáng dịu, có chiều sâu: quán cà phê vỉa hè, phố có cây và
  cột đèn, công viên, văn phòng, sân ga metro, căn bếp… Hậu cảnh nhạt hơn (sương nhẹ), tiền cảnh rõ.
  Mỗi cảnh một địa điểm khác (trừ khi lời đọc quay lại chỗ cũ).
- NHÂN VẬT: đầu tròn TRẮNG đặc to vừa, viền đen 6, thân thon trắng (path bo tròn), tay chân nét đen 7,
  bàn tay nhỏ đen; mặt đơn giản biểu cảm (mắt cong khi cười, nhắm khi thư giãn, miệng nhỏ).
- Diễn chậm rãi: ngồi uống cà phê, viết sổ, nhìn điện thoại, đi bộ; đồ vật chạm đúng tay.""",
    },
    "history": {
        "name": "Hoạt hình lịch sử (A5 · Historical Cartoon)",
        "desc": "Phong cảnh và kiến trúc lịch sử đầy màu (Thăng Long, Edo, La Mã, Ai Cập…), nhân vật đầu trắng mắt bầu dục đen, trang phục đúng thời — giải thích lịch sử.",
        "bg": (200, 180, 140), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#a9d3f0", "#d8c49a"),
        "heading": dict(WHITE_HEAD, stroke=((60, 40, 20), 5)),
        "caption": dict(WHITE_CAP, stroke=((40, 28, 16), 4)),
        "svg_font": "Avenir Next",
        "palette": {"trời xanh": "#a9d3f0", "mây trắng": "#ffffff", "đất vàng": "#d8c49a", "gỗ nâu": "#8a5a34",
                    "ngói xám": "#5d6470", "tường vôi": "#efe6d2", "đá xám": "#9a9a90", "lụa xanh chàm": "#2f4a7a",
                    "lụa đỏ": "#a8322d", "vải nâu": "#9b7a55", "trắng đầu": "#ffffff", "mực": "#141414"},
        "prompt": """PHONG CÁCH "Hoạt hình lịch sử" (tranh hoạt hình cel-shading, bối cảnh lịch sử đầy màu):
- NỀN: phong cảnh / kiến trúc đúng thời đại và nơi chốn trong lời đọc (phố cổ, cung điện, chợ, cổng thành,
  đồng ruộng, bến sông…), trời xanh có mây, nắng; nhiều chi tiết kiến trúc (mái ngói, cột gỗ, đèn lồng).
  Nếu là lịch sử Việt Nam: mái đình cong, áo giao lĩnh/áo tứ thân, nón lá, khăn xếp.
- NHÂN VẬT: đầu tròn TRẮNG đặc nối liền cổ ngắn trắng vào cổ áo, viền đen dày; 2 mắt BẦU DỤC ĐEN đặc
  (không tròng), lông mày, mũi 1 nét cong ngắn, miệng biểu cảm; có tóc/búi/râu theo vai. Trang phục thời đại
  tô màu có bóng nhẹ. Tay chân lộ ra là nét đen mảnh; bàn tay là khối ĐEN bầu dục nhỏ kiểu găng (không ngón).
  Cao khoảng 4 lần đầu, không chibi.
- Chỉ nói đúng sự thật lịch sử trong lời đọc; cảnh minh hoạ không bịa sự kiện.""",
    },
    "amber_noir": {
        "name": "Hổ phách đêm (A6 · Amber Noir)",
        "desc": "Phố đêm bóng tối tím đậm, ánh đèn hổ phách từ cửa kính; nhân vật đầu đen mắt trắng mặc hoodie cam — chuyện tiền bạc, cám dỗ, tâm lý.",
        "bg": (30, 22, 34), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#3a2a44", "#1a1420"),
        "heading": dict(WHITE_HEAD, color=(255, 214, 150), stroke=((20, 12, 18), 5)),
        "caption": dict(WHITE_CAP, stroke=((18, 10, 16), 4)),
        "svg_font": "Avenir Next",
        "palette": {"tím đêm": "#3a2a44", "tím đậm": "#1a1420", "bóng tối": "#120c16", "đèn hổ phách": "#ffb35c",
                    "vàng ấm": "#ffd699", "cam hoodie": "#e2552d", "cam sáng": "#ff7a45", "đỏ xe": "#d63a35",
                    "đen nhân vật": "#0d0d0f", "trắng mắt": "#ffffff"},
        "prompt": """PHONG CÁCH "Hổ phách đêm" (noir ấm: bóng tối sâu + ánh đèn hổ phách):
- NỀN: phố đêm / cửa hàng / căn hộ tối với bóng tím đậm, nguồn sáng hổ phách ấm từ cửa kính, đèn đường,
  màn hình điện thoại (radialGradient vàng cam toả ra, mảng sáng hình thang trên sàn). Tương phản mạnh.
- NHÂN VẬT (giữ y hệt): đầu tròn ĐEN đặc, 2 mắt TRẮNG bầu dục to có con ngươi đen nhỏ, miệng nét trắng
  biểu cảm; mặc ÁO HOODIE CAM có mũ trùm sau đầu và dây rút trắng, viền sáng cam ở cạnh hướng về nguồn sáng
  (rim light); tay chân đen, găng tay đen. Dáng to rõ, cận cảnh nửa người được.
- Đồ vật phát sáng kể chuyện: điện thoại hiện số tiền, ô tô sau kính, biển giá.""",
    },
    "colorful": {
        "name": "Vẽ tay nhiều màu (B2 · Colorful Hand-Drawn)",
        "desc": "Tranh vẽ tay màu dịu: phòng đêm xanh navy, đồ vật màu, người que đầu tròn mắt chấm; chữ viết tay, phụ đề trên nhãn giấy ngà.",
        "bg": (36, 44, 72), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#2c355a", "#4a3f3a"),
        "heading": {"font": NOTE_BOLD, "size": 70, "color": (40, 40, 44), "align": "center", "y": 150,
                    "upper": True, "underline": None, "enter": "fade", "box": ((246, 240, 226, 240), 26, 18)},
        "caption": {"font": AVENIR_MED, "size": 44, "color": (40, 40, 44), "y": 1650, "upper": False,
                    "max_words": 8, "lines": 2, "box": ((246, 240, 226, 240), 18, 16)},
        "svg_font": "Noteworthy",
        "palette": {"navy đêm": "#2c355a", "navy đậm": "#1f2644", "sàn nâu": "#4a3f3a", "giấy ngà": "#f2ebdc",
                    "xanh xám chăn": "#7f97a6", "gỗ ấm": "#c9a47a", "vàng đèn": "#f2c96b", "đỏ đất": "#c4614f",
                    "xanh lá dịu": "#8fae7e", "trắng đầu": "#fbf8f1", "mực": "#2a2a2e"},
        "prompt": """PHONG CÁCH "Vẽ tay nhiều màu" (minh hoạ vẽ tay màu dịu, nét mực mảnh hơi run):
- NỀN: địa điểm đời thường vẽ tay đơn giản có chiều sâu đồ hoạ: phòng ngủ đêm xanh navy có cửa sổ trăng,
  bàn làm việc, xe buýt, cửa hàng, công viên, dòng sông suy nghĩ… màu mảng dịu, nét viền mực mảnh 3–4.
  Có cảnh không người (cận cảnh đồ vật: đồng hồ, gối, điện thoại) khi hợp ý.
- NHÂN VẬT: người que thường, đầu tròn trắng ngà viền mực, mắt 2 chấm, miệng 1 nét ngắn; tay chân nét mực
  4–5; tư thế ổn định, ánh nhìn có chủ ý (nằm, ngồi, cầm điện thoại — tay chạm đúng vật).
- Không bóng bẩy 3D, không bảng số liệu; màu nhấn ít (vàng đèn, đỏ đất).""",
    },
    "thriller": {
        "name": "Sinh tồn kịch tính (B4 · Survival Thriller)",
        "desc": "Cảnh đêm chi tiết u tối (phòng điều phối 3 giờ sáng, sân thượng, phố vắng), ánh đèn bàn ấm, nhãn tín hiệu kiểu HUD — chuyện hồi hộp, sinh tồn.",
        "bg": (14, 20, 28), "grid": None, "full": True,
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#1d2a3a", "#0c1118"),
        "heading": {"font": AVENIR_BOLD, "size": 40, "color": (255, 196, 92), "align": "left", "x": 60, "y": 110,
                    "upper": True, "underline": None, "enter": "draw", "box": ((8, 12, 18, 215), 16, 6),
                    "outline": (255, 196, 92)},
        "caption": dict(WHITE_CAP, size=48, stroke=((0, 0, 0), 5)),
        "svg_font": "Avenir Next",
        "palette": {"xanh đêm": "#1d2a3a", "đen xanh": "#0c1118", "xám thép": "#4b5563", "xanh màn hình": "#5aa9e6",
                    "đèn bàn vàng": "#ffc45c", "cam LED": "#ff8a2a", "đỏ điện thoại": "#c62828", "trắng đầu": "#f5f5f5",
                    "mực": "#0a0a0a"},
        "prompt": """PHONG CÁCH "Sinh tồn kịch tính" (hoạt hình 2D chi tiết, u tối, hồi hộp):
- NỀN: cảnh đêm nhiều chi tiết thật: phòng điều phối với nhiều màn hình xanh, đồng hồ số "03:17", bàn phím,
  điện thoại bàn đỏ, đèn bàn vàng ấm; sân thượng, phòng máy, phố vắng có đèn đường. Tông xanh đen, nguồn sáng
  ấm cục bộ (radialGradient), bóng đổ sâu. Cận cảnh đồ vật để tạo căng thẳng.
- NHÂN VẬT: đầu tròn TRẮNG to viền đen dày, mặt rất đơn giản (mắt chấm) hoặc nhìn nghiêng, có thể đeo
  tai nghe; thân mặc áo tối, tay chân đen; dáng căng thẳng (cúi sát màn hình, cầm ống nghe).
- Có thể thêm 1 nhãn nhỏ kiểu HUD (rect đen viền, chữ in hoa nhỏ "SIGNAL" + đường sóng) trong khu vực vẽ.
  Không máu me, không cảnh bạo lực trực diện.""",
    },
}

# ---------------------------------------------------------------------------------------------------
# v2.4 (Hoang 13/11/2026: "làm toàn bộ các mục" — học phong cách từ github.com/yihui-dev/awesome-opus5-5-videos,
# chỉ học kiểu hình, không chép prompt/asset). Thêm 11 phong cách vẽ + 7 kiểu "Đồ hoạ động" (engine motion:
# Claude chỉ điền dữ liệu, code tự vẽ) + kiểu "Đổi phong cách mỗi cảnh".
#   finish: "paper" (vân giấy) · "glow" (đèn hắt sau màn) · "crt" — áp lên cả khung
#   layer_fx: "pixel" — làm vỡ hạt riêng phần hình (chữ tiêu đề/phụ đề vẫn nét để đọc được dấu)
# ---------------------------------------------------------------------------------------------------
DARK_HEAD = {"font": AVENIR_BOLD, "size": 70, "color": (245, 246, 250), "align": "center", "y": 150,
             "upper": False, "underline": None, "enter": "pop"}
DARK_CAP = {"font": AVENIR_DEMI, "size": 46, "color": (225, 230, 240), "y": 1640, "upper": False,
            "max_words": 8, "lines": 2}

STYLES.update({
    "flat_info": {
        "name": "Infographic phẳng",
        "desc": "Nền xanh đêm, hình khối phẳng không viền, sinh vật tròn dễ thương, số liệu chữ to — kiểu video khoa học vũ trụ, sinh học.",
        "bg": (22, 34, 64), "grid": None,
        "stage": (40, 360, 1040, 1500),
        "heading": dict(DARK_HEAD, underline=(255, 196, 61)),
        "caption": dict(DARK_CAP),
        "svg_font": "Avenir Next",
        "palette": {"xanh đêm đậm": "#16223f", "xanh đêm": "#24365f", "xanh lơ": "#3fc1e8", "vàng nắng": "#ffc43d",
                    "cam": "#ff7a3d", "hồng": "#ff5d8f", "xanh lá": "#57d18c", "tím": "#8a6cf0", "trắng": "#f5f7fb"},
        "prompt": """PHONG CÁCH "Infographic phẳng" (đồ hoạ phẳng khoa học, nền xanh đêm máy tự vẽ):
- Mọi thứ là MẢNG MÀU PHẲNG, KHÔNG nét viền đen. Chiều sâu bằng 2–3 sắc độ cùng màu (mảng tối hơn làm bóng,
  mảng sáng hơn làm điểm sáng), bo tròn mềm. Có thể thêm vài chấm sao nhỏ trắng mờ quanh hình.
- Nhân vật là SINH VẬT TRÒN dễ thương (tế bào, nguyên tử, hành tinh, con chim tròn…) có 2 mắt trắng tròn
  con ngươi đen, miệng nhỏ — không vẽ người que. Vật thể khoa học vẽ đơn giản, đối xứng, gọn.
- MỖI CẢNH có 1 CON SỐ hoặc chữ nhấn TO (font-size 110–180, vàng nắng hoặc trắng, font-weight bold) nếu lời
  đọc có số liệu; mũi tên/đường nối bằng nét màu dày 8 bo tròn.
- Bố cục đối xứng, nhiều khoảng trống, 1 vật chính lớn ở giữa.""",
    },
    "storybook": {
        "name": "Sách tranh bút chì màu",
        "desc": "Giấy kem có vân, nét sáp màu hơi rung, tô bút chì đan nét, một nhân vật dẫn chuyện — kể chuyện khoa học cho mọi lứa tuổi.",
        "bg": (250, 244, 230), "grid": None, "finish": "paper",
        "stage": (50, 380, 1030, 1500),
        "heading": {"font": NOTE_BOLD, "size": 78, "color": (70, 52, 40), "align": "center", "y": 140,
                    "upper": False, "underline": (232, 140, 92), "enter": "draw"},
        "caption": {"font": AVENIR_DEMI, "size": 46, "color": (90, 72, 60), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2},
        "svg_font": "Noteworthy",
        "pen": (2.0, 9.0), "rough": 2.4,
        "palette": {"nâu sáp": "#5a4030", "đỏ son": "#d9574a", "cam đào": "#e88c5c", "vàng nghệ": "#f2c14e",
                    "xanh lá non": "#8cbf5f", "xanh trời": "#7fb5d9", "tím oải hương": "#a58cc9", "kem": "#fbf3e2"},
        "prompt": """PHONG CÁCH "Sách tranh bút chì màu" (tranh thiếu nhi vẽ bằng sáp màu + bút chì trên giấy kem):
- Nét viền màu NÂU SÁP (không đen tuyền), stroke 5–7, HƠI RUNG: dùng path nhiều đoạn cong nhỏ lệch nhau
  thay cho đường thẳng tuyệt đối; có thể vẽ viền 2 lần lệch 2–3 px với opacity 0.6 cho cảm giác sáp màu.
- Tô màu bằng mảng nhạt (opacity 0.55–0.8) cộng NÉT ĐAN bút chì: nhóm 6–14 nét chéo song song mảnh
  (stroke 3, opacity 0.5) bên trong vùng tô. Không gradient bóng bẩy.
- 1 nhân vật dẫn chuyện đơn giản, dễ thương, giữ giống nhau mọi cảnh (vd bạn nhỏ tóc xù áo đỏ son, mắt
  chấm, má hồng), tỉ lệ thiếu nhi (đầu to vừa). Đồ vật, cây, mặt trời có mặt cười khi hợp.
- Hình tròn trịa, đối xứng vừa phải, màu tươi ấm, nhiều khoảng giấy trống.""",
    },
    "isometric": {
        "name": "Quy trình isometric 2.5D",
        "desc": "Khối hộp góc nhìn 30°, băng chuyền và trạm có nhãn số — hợp video “X hoạt động thế nào”, quy trình, hệ thống.",
        "bg": (240, 243, 248), "grid": ((150, 165, 190, 22), 60, 1920),
        "stage": (40, 360, 1040, 1500),
        "heading": {"font": AVENIR_BOLD, "size": 70, "color": (30, 40, 60), "align": "left", "x": 64, "y": 130,
                    "upper": False, "underline": (60, 120, 240), "enter": "draw"},
        "caption": {"font": AVENIR_DEMI, "size": 46, "color": (40, 50, 70), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2, "box": ((255, 255, 255, 230), 18, 14)},
        "svg_font": "Avenir Next",
        "palette": {"mặt trên sáng": "#ffffff", "mặt trái": "#c9d3e3", "mặt phải": "#9fb0c9", "xanh nhấn": "#3c78f0",
                    "xanh nhấn tối": "#2a56b3", "cam": "#ff8a3d", "xanh lá": "#3fbf7f", "mực": "#1e2838"},
        "prompt": """PHONG CÁCH "Quy trình isometric 2.5D" (minh hoạ góc nhìn isometric 30°, sạch như sơ đồ kỹ thuật):
- Mọi vật là KHỐI ISOMETRIC: mỗi khối 3 mặt polygon (trên sáng nhất, trái trung bình, phải tối nhất), cạnh
  theo các hướng 30° (dx 2 : dy 1), viền mảnh mực 2–3. Không phối cảnh hội tụ.
- Thể hiện QUY TRÌNH: các trạm/khối nối nhau bằng băng chuyền hoặc đường ống isometric; vật nhỏ (gói, hạt,
  giọt) đi dọc đường bằng data-move; mỗi trạm có NHÃN SỐ tròn xanh nhấn (1, 2, 3…) và chữ ngắn ≤ 3 từ.
- Người (nếu cần) là người que nhỏ đứng cạnh khối để cho thấy tỉ lệ. Lớp xuất hiện lần lượt theo bước
  trong lời đọc (data-at tăng dần).""",
    },
    "shadow": {
        "name": "Kịch bóng giấy",
        "desc": "Màn sáng cam ấm hắt từ sau, hình nhân và cảnh vật cắt giấy đen có khớp — kể chuyện dân gian, lịch sử, cảm xúc.",
        "bg": (60, 30, 12), "grid": None, "full": True, "finish": "glow",
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#f6b25a", "#b4501e"),
        "heading": {"font": GEORGIA_BOLD, "size": 70, "color": (255, 240, 214), "align": "center", "y": 150,
                    "upper": False, "underline": None, "enter": "fade", "stroke": ((40, 16, 6), 5)},
        "caption": dict(WHITE_CAP, color=(255, 240, 214), stroke=((40, 16, 6), 4)),
        "svg_font": "Georgia",
        "palette": {"màn sáng vàng": "#ffd27a", "màn cam": "#f29a45", "màn đỏ cam": "#c95a24", "bóng đen": "#140b06",
                    "nâu tối": "#3a1e0e", "giấy màu đỏ": "#b8322a", "giấy màu xanh ngọc": "#2f7f7a", "kem": "#fff0d6"},
        "prompt": """PHONG CÁCH "Kịch bóng giấy" (múa rối bóng: hình cắt giấy đặt sau màn được đèn ấm chiếu từ phía sau):
- NỀN: màn vải sáng — radialGradient từ vàng sáng ở giữa ra cam rồi đỏ cam ở mép; mép dưới có dải cảnh
  vật cắt giấy ĐEN (đồi, mái nhà, cây, sóng) làm sân khấu.
- NHÂN VẬT, ĐỒ VẬT: SILHOUETTE ĐEN đặc (bóng đen), nhìn nghiêng, đường viền rõ có răng cưa/hoa văn đục lỗ
  (lỗ nhỏ hình tròn, hình thoi màu kem đục xuyên qua thân); khớp tay chân như con rối (đinh tán tròn nhỏ ở
  khuỷu, gối). Có thể thêm vài mảng GIẤY MÀU trong (đỏ, xanh ngọc, opacity 0.75) như rối bóng màu.
- Không vẽ mặt chi tiết; cảm xúc bằng dáng (cúi, ngẩng, giang tay). Đổi tư thế bằng 2 lớp (data-out + cut).
- Bố cục như sân khấu: nhân vật đứng trên dải cảnh dưới, không gian trống phía trên.""",
    },
    "collage": {
        "name": "Cắt dán giấy",
        "desc": "Mảnh giấy màu xé mép, băng dính, ảnh dán lệch, chữ cắt dán — vui tươi, hợp chủ đề đời sống, tâm lý, ý tưởng.",
        "bg": (238, 230, 214), "grid": None, "finish": "paper",
        "stage": (50, 380, 1030, 1500),
        "heading": {"font": AVENIR_BOLD, "size": 72, "color": (30, 30, 30), "align": "center", "y": 140,
                    "upper": True, "underline": None, "enter": "pop", "box": ((255, 214, 92, 255), 22, 4)},
        "caption": {"font": AVENIR_DEMI, "size": 44, "color": (30, 30, 30), "y": 1650, "upper": False,
                    "max_words": 8, "lines": 2, "box": ((255, 255, 255, 240), 18, 2)},
        "svg_font": "Avenir Next",
        "palette": {"giấy đỏ": "#e2483d", "giấy vàng": "#ffd65c", "giấy xanh": "#3d7be2", "giấy xanh lá": "#5bb56a",
                    "giấy hồng": "#f59bb5", "giấy kraft": "#c99a63", "trắng": "#ffffff", "mực": "#1e1e1e",
                    "băng dính": "#f3ead0"},
        "prompt": """PHONG CÁCH "Cắt dán giấy" (collage thủ công trên nền giấy báo be):
- Mọi hình là MẢNH GIẤY MÀU cắt/xé: polygon có mép răng cưa nhỏ không đều (mép xé), hơi xoay lệch 2–8°
  (transform rotate), có BÓNG ĐỔ nhẹ (cùng hình, fill đen opacity 0.15, lệch 6px xuống phải, vẽ trước).
- Thêm BĂNG DÍNH (rect nhỏ màu băng dính opacity 0.8, xoay chéo) ghim ở góc vài mảnh; nét bút mực vẽ thêm
  (mắt, mũi tên, gạch chân) stroke 5 như vẽ tay lên giấy.
- Nhân vật: người cắt từ giấy (đầu tròn giấy trắng, thân là mảnh giấy màu), mặt vẽ mực đơn giản.
- Chữ nhấn kiểu cắt từ báo: mỗi chữ trên 1 ô giấy màu khác nhau (rect + text), lệch nhẹ.""",
    },
    "comic": {
        "name": "Truyện tranh chia khung",
        "desc": "2–3 khung truyện viền đen dày, đen trắng có chấm lưới, một màu đỏ nhấn, bóng thoại và vạch tốc độ — kể tình huống có cú chốt.",
        "bg": (250, 250, 248), "grid": None,
        "stage": (40, 360, 1040, 1500),
        "heading": {"font": HELV_COND_BLACK, "size": 96, "color": (15, 15, 15), "align": "left", "x": 56, "y": 110,
                    "upper": True, "underline": (226, 40, 40), "enter": "pop"},
        "caption": {"font": AVENIR_BOLD, "size": 46, "color": (15, 15, 15), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2, "box": ((255, 246, 170, 255), 18, 2), "outline": (15, 15, 15)},
        "svg_font": "Avenir Next",
        "palette": {"mực": "#111111", "trắng": "#ffffff", "xám chấm": "#bdbdbd", "xám đậm": "#5a5a5a", "đỏ nhấn": "#e02828",
                    "vàng hộp thoại": "#fff6aa"},
        "prompt": """PHONG CÁCH "Truyện tranh chia khung" (manga/comic đen trắng, một màu đỏ nhấn):
- Khu vực vẽ chia 2–3 KHUNG TRUYỆN (rect viền mực stroke 9, nền trắng, khe hở trắng 24px giữa các khung),
  có thể cắt chéo. MỖI KHUNG LÀ MỘT LỚP, xuất hiện lần lượt theo lời đọc (data-at 0, ~0.35, ~0.7, enter pop/cut).
  Dùng clipPath để hình không tràn khỏi khung.
- Trong khung: người que kiểu manga (đầu tròn viền đen, mắt to biểu cảm, tóc nhọn đen), VẠCH TỐC ĐỘ
  (nhiều line mảnh tỏa từ tâm hoặc song song), CHẤM LƯỚI giả bằng hàng circle nhỏ xám r 4 cách đều làm bóng.
- BÓNG THOẠI trắng viền đen (ellipse + đuôi nhọn) với 1–4 từ tiếng Việt, hoặc chữ tượng thanh to (RẦM! VÚT!)
  màu đỏ nhấn có viền đen. Màu đỏ chỉ dùng cho 1 điểm nhấn mỗi khung.
- Khung cuối là cú chốt (to hơn hoặc phóng cận mặt nhân vật).""",
    },
    "ink": {
        "name": "Tranh thuỷ mặc",
        "desc": "Giấy xuyến chỉ, mực đen loang đậm nhạt, núi sông nét bút lông, dấu triện đỏ — lịch sử, văn hoá, triết lý phương Đông.",
        "bg": (243, 236, 220), "grid": None, "finish": "paper",
        "stage": (50, 380, 1030, 1500),
        "heading": {"font": GEORGIA_BOLD, "size": 74, "color": (28, 24, 20), "align": "center", "y": 140,
                    "upper": False, "underline": (178, 40, 32), "enter": "draw"},
        "caption": {"font": GEORGIA_BOLD, "size": 44, "color": (60, 52, 44), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2},
        "svg_font": "Georgia",
        "palette": {"mực đậm": "#1a1714", "mực vừa": "#4a443d", "mực nhạt": "#8f877c", "mực loang": "#c9c0b1",
                    "son đỏ triện": "#b2281f", "chàm nhạt": "#6f8796", "giấy": "#f3ecdc"},
        "prompt": """PHONG CÁCH "Tranh thuỷ mặc" (tranh mực tàu bút lông trên giấy xuyến chỉ):
- Chỉ dùng MỰC đen ở nhiều độ đậm nhạt (opacity 0.25–1) và 1 màu son đỏ cho DẤU TRIỆN vuông nhỏ ở góc
  (rect son + 1–2 chữ trắng) và điểm nhấn rất ít. Không màu khác (trừ chàm nhạt rất ít cho nước/xa).
- NÉT BÚT LÔNG: path dạng mảng (fill mực, không stroke) phình to ở giữa, thon nhọn 2 đầu; núi xa là mảng
  mực loang nhạt chồng lớp, núi gần đậm hơn; nước là vài nét ngang mảnh; cây trúc, tùng, mây xoắn.
- Người: dáng nhỏ trong cảnh lớn, vẽ vài nét bút lông (áo dài tay rộng, nón), không vẽ mặt chi tiết.
- Nhiều KHOẢNG TRỐNG giấy (bố cục bất đối xứng, 1/3 khung để trống). Chữ trong hình rất ít.""",
    },
    "pixel": {
        "name": "Pixel 16-bit",
        "desc": "Hoạt cảnh điểm ảnh kiểu máy chơi game cổ, màu rực trên nền tối, nhân vật khối vuông — vui, trẻ, hợp công nghệ và lịch sử nhanh.",
        "bg": (18, 18, 32), "grid": None, "layer_fx": "pixel",
        "stage": (40, 360, 1040, 1500),
        "heading": {"font": MENLO_BOLD, "size": 64, "color": (255, 236, 120), "align": "center", "y": 150,
                    "upper": True, "underline": None, "enter": "pop", "stroke": ((60, 30, 90), 6)},
        "caption": {"font": MENLO_BOLD, "size": 40, "color": (240, 240, 255), "y": 1640, "upper": False,
                    "max_words": 7, "lines": 2, "box": ((40, 36, 78, 235), 18, 0), "outline": (240, 240, 255)},
        "svg_font": "Menlo",
        "palette": {"đen tím": "#12121f", "tím": "#3c2a6e", "xanh lơ": "#3ad1ff", "xanh lá": "#5ee36a",
                    "vàng": "#ffe878", "cam": "#ff9a3c", "đỏ": "#ff4a5a", "da": "#f4c39a", "trắng": "#f0f0ff",
                    "nâu": "#7a4a2a"},
        "prompt": """PHONG CÁCH "Pixel 16-bit" (hoạt cảnh game cổ, máy tự làm vỡ hạt điểm ảnh):
- VẼ MỌI THỨ BẰNG Ô VUÔNG trên lưới 20 px: chỉ dùng <rect> có x, y, width, height là bội số của 20 (không
  circle, không đường cong, không nét stroke mảnh). Hình tròn = bậc thang ô vuông. Gom ô cùng màu thành
  rect dài để SVG gọn (ví dụ 1 rect 200×20 thay vì 10 rect).
- Nhân vật cao 12–20 ô: đầu vuông có tóc, mắt 1 ô đen, áo màu, tay chân 1–2 ô; có viền ô tối quanh hình.
- Cảnh kiểu game: mặt đất gạch, mây khối, trời sao, vật phẩm phát sáng (ô vàng + ô trắng nhỏ lấp lánh).
- Chữ trong hình rất ít, font-family Menlo đậm, ≤ 3 từ.""",
    },
    "oldmap": {
        "name": "Bản đồ cổ",
        "desc": "Giấy da cũ, núi sông nét mực nhạt, đường đi đỏ son vẽ dần, la bàn và dấu đóng — hành trình, địa lý, lịch sử khám phá.",
        "bg": (214, 190, 146), "grid": None, "full": True, "finish": "paper",
        "stage": (40, 380, 1040, 1500), "scene_bg": ("#e8d4a6", "#c9a66b"),
        "heading": {"font": GEORGIA_BOLD, "size": 70, "color": (60, 34, 18), "align": "center", "y": 140,
                    "upper": False, "underline": (168, 40, 30), "enter": "draw", "box": ((243, 228, 196, 225), 22, 10)},
        "caption": {"font": GEORGIA_BOLD, "size": 44, "color": (60, 34, 18), "y": 1650, "upper": False,
                    "max_words": 8, "lines": 2, "box": ((243, 228, 196, 230), 18, 10)},
        "svg_font": "Georgia",
        "palette": {"giấy da sáng": "#ecdcb4", "giấy da": "#d8bd8a", "giấy da tối": "#a9844e", "mực nâu": "#4a2e18",
                    "mực nhạt": "#8a6a44", "đỏ son": "#a8281e", "xanh biển cổ": "#7d9c9a", "xanh rừng": "#6f8a52"},
        "prompt": """PHONG CÁCH "Bản đồ cổ" (bản đồ giấy da cũ vẽ tay):
- NỀN (lớp bg phủ kín): giấy da — gradient vàng nâu, viền mép tối hơn, vài vết ố tròn opacity thấp, khung
  viền đôi mảnh mực nâu cách mép 30px.
- ĐỊA HÌNH vẽ kiểu bản đồ cổ: núi là hàng hình chóp nét mực có gạch bóng một bên, sông là nét cong xanh
  biển cổ, biển có sóng nét ngắn, rừng là cụm cây tròn nhỏ, thành phố là cụm nhà nhỏ có tên chữ nghiêng.
- ĐƯỜNG ĐI đỏ son nét đứt (stroke-dasharray) — lớp riêng data-enter="draw" để máy vẽ dần từ trái sang;
  điểm đến có dấu X hoặc cờ đỏ; ghi số dặm/km ngắn cạnh đường. Có LA BÀN hoa gió ở góc.
- Nhân vật (nếu cần) nhỏ, kiểu tranh khắc (người que mặc áo choàng, đội mũ), đứng tại điểm trên đường.""",
    },
    "blueprint": {
        "name": "Bản vẽ kỹ thuật tách lớp",
        "desc": "Nền xanh bản vẽ, nét trắng mảnh, vật được tách thành từng lớp với đường dẫn chú thích — cấu tạo máy móc, cơ thể, công nghệ.",
        "bg": (18, 58, 108), "grid": ((255, 255, 255, 18), 54, 1920),
        "stage": (40, 360, 1040, 1500),
        "heading": {"font": COURIER_BOLD, "size": 64, "color": (240, 248, 255), "align": "left", "x": 60, "y": 130,
                    "upper": True, "underline": (255, 210, 80), "enter": "draw"},
        "caption": {"font": AVENIR_DEMI, "size": 44, "color": (220, 235, 250), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2},
        "svg_font": "Courier New",
        "palette": {"trắng bản vẽ": "#f0f8ff", "xanh nhạt": "#9cc6ee", "xanh bản vẽ": "#1d4f8f", "xanh tối": "#123a6c",
                    "vàng chú thích": "#ffd250", "cam cảnh báo": "#ff8a4a"},
        "prompt": """PHONG CÁCH "Bản vẽ kỹ thuật tách lớp" (blueprint, hình nổ — exploded view):
- Nét TRẮNG mảnh stroke 3–4 trên nền xanh bản vẽ (máy tự vẽ nền + lưới), mảng tô rất nhạt (trắng opacity
  0.08–0.15) hoặc xanh nhạt. Có đường tâm gạch-chấm, đường kích thước có mũi tên 2 đầu.
- VẬT ĐƯỢC TÁCH LỚP: vẽ vật thành 3–6 bộ phận xếp theo trục dọc, mỗi bộ phận 1 lớp xuất hiện lần lượt
  (data-at tăng dần) và tách ra bằng data-move (vd "0,-60" bộ phận trên dịch lên, "0,60" bộ phận dưới dịch
  xuống). Mỗi bộ phận có ĐƯỜNG DẪN CHÚ THÍCH (line đứt mảnh vàng) ra mép với nhãn ≤ 3 từ font Courier New.
- Người que kỹ sư nhỏ (nét trắng) có thể chỉ tay vào bộ phận. Không bóng đổ, không màu mè.""",
    },
    "cream_ink": {
        "name": "Mực đen giấy kem nhấn đỏ",
        "desc": "Người que nét đơn mực đen trên giấy kem, chỉ một màu đỏ làm “phản diện” hoặc điểm nhấn — tối giản, điện ảnh.",
        "bg": (246, 240, 226), "grid": None, "finish": "paper",
        "stage": (50, 380, 1030, 1500),
        "heading": {"font": AVENIR_BOLD, "size": 72, "color": (22, 22, 22), "align": "center", "y": 150,
                    "upper": False, "underline": (214, 40, 40), "enter": "draw"},
        "caption": {"font": AVENIR_DEMI, "size": 46, "color": (50, 46, 42), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2},
        "svg_font": "Avenir Next",
        "pen": (2.4, 9.0), "rough": 1.8, "rig": "stick",
        "palette": {"mực đen": "#161616", "đỏ": "#d62828", "xám mực": "#7a746c", "kem": "#f6f0e2"},
        "prompt": """PHONG CÁCH "Mực đen giấy kem nhấn đỏ" (tối giản điện ảnh):
- CHỈ 2 MÀU: mực đen cho mọi thứ, ĐỎ cho đúng 1 thứ quan trọng nhất của cảnh (mối nguy, vấn đề, "phản diện",
  hoặc điều cần nhớ). Không tô mảng màu khác; mảng tối dùng nét đan mực.
- Người que nét đơn đều stroke 6 (đầu là vòng tròn rỗng, không mặt hoặc mặt 2 chấm), dáng diễn mạnh.
- Đồ vật và giao diện vẽ bằng nét mảnh như phác thảo; khoảng trống rộng; bố cục điện ảnh (đường chân trời
  thấp, nhân vật nhỏ đối diện vật đỏ lớn).""",
    },
    # v2.9 — học theo github.com/JDhruv14/line-art-animation (references/style.md, MIT): chỉ học quy tắc nét,
    # không dùng hình của repo. Khung dọc, nhân vật to hơn, có chữ nhấn tiếng Việt.
    "line_ink": {
        "name": "Nét mực",
        "desc": "Một cây bút mực mảnh trên giấy ấm, người không mặt tay chân hai nét hở, nhà cửa đồ vật chi tiết, "
                "chỉ 1–2 màu nhấn phẳng — như tranh minh hoạ sổ tay.",
        "bg": (253, 252, 248), "grid": None, "finish": "paper",
        "stage": (50, 380, 1030, 1500),
        "heading": {"font": GEORGIA_BOLD, "size": 74, "color": (28, 28, 28), "align": "center", "y": 150,
                    "upper": False, "underline": (179, 65, 45), "enter": "draw"},
        "caption": {"font": AVENIR_DEMI, "size": 46, "color": (40, 40, 40), "y": 1640, "upper": False,
                    "max_words": 8, "lines": 2, "hl": (240, 214, 170)},
        "svg_font": "Georgia",
        "pen": (1.8, 6.0), "rough": 2.0, "rig": "ink",
        "palette": {"mực": "#1c1c1c", "đỏ gạch": "#b3412d", "chàm": "#3a4a7a", "vàng rơm": "#e3b23c",
                    "nâu gỗ": "#6b4a32", "xám mực nhạt": "#8a857c", "giấy": "#fdfcf8"},
        "prompt": """PHONG CÁCH "Nét mực" (tranh minh hoạ sổ tay: một cây bút mực mảnh trên giấy ấm):
- MỘT cây bút cho cả cảnh: nét chính stroke 4, nét chi tiết (vân gỗ, ngói, nan cửa, gạch, bóng đan) stroke 2.
  Mực #1c1c1c, không đen tuyền. Nét bo tròn, cạnh hơi võng — không có đường thẳng như kẻ thước.
- NGƯỜI: đầu oval nhỏ KHÔNG VẼ MẶT (tính cách nằm ở tóc, mũ, khăn, túi), cổ ngắn. Thân là áo/váy hình khối
  đơn giản tô màu giấy hoặc 1 màu nhấn. TAY CHÂN LÀ HAI NÉT HỞ: hai path song song cách nhau 18–22 px đi
  theo đường cong qua vai–khuỷu–tay (hông–gối–cổ chân), hai đầu nét dừng sớm không khép lại, khoảng giữa
  tô màu giấy #fdfcf8 (vẽ 1 path tô giấy không viền nằm dưới). Giày là khối mực đặc nhỏ. Tay dài ≈ 0,44
  chiều cao: cầm túi thì túi ở ngang đùi. Dáng diễn bằng cả thân: nghiêng, cúi, bước, chỉ tay.
- Con vật: nét lưng và nét bụng tách rời, chân là 1 nét kết thúc bằng chấm mực.
- NHÀ CỬA, ĐỒ VẬT vẽ chính diện (không phối cảnh), nhiều chi tiết để mắt dạo: ngói, nan cửa có nhịp,
  biển chữ tiếng Việt, đồ đạc kể chuyện ai ở đó. Mật độ dồn vào chủ thể, nền giấy để trống rộng.
- Mảng tô: màu giấy (để che vật phía sau), mực đặc cho chi tiết nhỏ tối, hoặc 1 màu phẳng — CHỈ 1–2 màu
  nhấn trong bảng màu, dùng ở diện tích nhỏ. Không gradient trên đồ vật.""",
    },
})

# ---- Đồ hoạ động (engine "motion", render/stickman/motion.py): Claude điền DỮ LIỆU, code vẽ ----
MOTION_PALETTE = {"vàng": "#ffcc33", "xanh lơ": "#4cc3ff", "hồng": "#ff5c8a", "xanh lá": "#5fd38d",
                  "cam": "#ff8c42", "tím": "#a07cff", "trắng": "#f4f5fa", "xám": "#7d8496"}
_MOTION_BASE = {
    "bg": (17, 19, 28), "grid": ((255, 255, 255, 10), 60, 1920), "engine": "motion",
    "stage": (60, 380, 1020, 1480),
    "heading": dict(DARK_HEAD, underline=(255, 204, 51)),
    "caption": dict(DARK_CAP),
    "svg_font": "Avenir Next",
    "palette": MOTION_PALETTE,
    "prompt": "",
}
MOTION_KINDS = {
    "auto": ("Đồ hoạ động — tự chọn mỗi cảnh",
             "Mỗi cảnh Claude chọn kiểu hợp nhất trong 13 kiểu: chữ động, dòng thời gian, tỉ lệ, biểu đồ, viên bi, biến hình, bản đồ, quy trình, so sánh, zoom, số lớn, trích dẫn, mô phỏng hạt."),
    "kinetic": ("Chữ động theo nhịp", "Từng cụm chữ đập vào màn hình theo lời đọc, câu chốt to màu nhấn — tóm tắt, mở đầu, kết luận."),
    "timeline": ("Dòng thời gian", "Trục năm chạy dọc màn hình, nút sáng dần, năm chữ to kèm một câu sự kiện — lịch sử khoa học, phát minh."),
    "scale": ("So sánh tỉ lệ", "Đặt vật theo kích thước thật cạnh nhau, camera lùi xa dần, chốt bằng một con số — vũ trụ, sinh học, địa lý."),
    "chart": ("Biểu đồ số liệu", "Thanh số liệu mọc dần, số đếm chạy, thanh quan trọng màu nhấn — so sánh số liệu thật."),
    "units": ("Đếm bằng viên bi", "Mỗi viên bi là một đơn vị, rơi và xếp chồng theo nhóm có tiếng lách cách — cảm nhận độ lớn của con số."),
    "morph": ("Hình học biến hình", "Hình trên nền tối biến đổi thật (cắt, ghép, xoay, co giãn), công thức hiện dần — toán, vật lý, hình học."),
    # v2.6
    "map": ("Bản đồ lộ trình", "Bản đồ thế giới thật, đường đi vẽ dần giữa các điểm, máy tự tính km — hành trình, địa lý, khám phá."),
    "flow": ("Sơ đồ quy trình", "Các bước nối nhau bằng mũi tên, có hạt chạy dọc đường, vòng lặp nếu là chu trình — cơ chế, quy trình."),
    "versus": ("So sánh hai bên", "Hai cột đối đầu (hiểu lầm / sự thật, trước / sau), ý bật ra xen kẽ, kết luận cuối — phá hiểu lầm."),
    "zoom": ("Zoom xuyên tỉ lệ", "Camera lao vào (hoặc lùi ra) qua từng tầng kích thước: cơ thể → tế bào → nguyên tử — cảm nhận tỉ lệ."),
    "counter": ("Số lớn đếm chạy", "Một con số khổng lồ đếm lên với vòng tiến độ, chú thích bên dưới — con số gây sốc."),
    "quote": ("Thẻ trích dẫn", "Câu nói nổi tiếng hiện từng chữ đúng lúc giọng đọc tới, tên người nói ở cuối."),
    "particles": ("Mô phỏng hạt", "Mô phỏng thật: hạt đi ngẫu nhiên, khuếch tán, chuyển động Brown — vật lý, hoá học."),
}
for _k, (_n, _d) in MOTION_KINDS.items():
    STYLES["m_" + _k] = dict(_MOTION_BASE, name=_n, desc=_d, motion_kind=_k, group="motion")

# ---- Ảnh thật (engine "photo", render/stickman/photo.py, v3.3): Claude tra web, máy lấy ảnh giấy phép tự do ----
_PHOTO_BASE = {"engine": "photo", "group": "photo", "prompt": "", "svg_font": "Avenir Next",
               "palette": MOTION_PALETTE, "stage": (40, 380, 1040, 1500)}
STYLES.update({
    "p_doc": dict(_PHOTO_BASE,
        name="Tư liệu ảnh thật",
        desc="AI tra cứu trên mạng rồi lấy ảnh thật (Wikimedia Commons, Openverse, NASA — giấy phép tự do) phủ kín khung, zoom chậm kiểu phim tài liệu, nhãn tên/năm, ghi nguồn ảnh.",
        photo_layout="doc", own_cam=True, full=True, bg=(10, 10, 12), grid=None, accent=(255, 196, 61),
        heading=dict(WHITE_HEAD, size=70), caption=dict(WHITE_CAP)),
    "p_scrap": dict(_PHOTO_BASE,
        name="Sổ tay ảnh thật",
        desc="Ảnh thật AI tìm trên mạng in kiểu polaroid, rơi xuống trang giấy và chồng lên nhau theo lời đọc, chú thích viết tay — kể chuyện lịch sử, khám phá.",
        photo_layout="scrap", bg=(246, 240, 226), grid=None, finish="paper", accent=(214, 96, 70),
        heading={"font": NOTE_BOLD, "size": 76, "color": (62, 48, 38), "align": "center", "y": 140,
                 "upper": False, "underline": (214, 96, 70), "enter": "draw"},
        caption={"font": AVENIR_DEMI, "size": 46, "color": (80, 64, 52), "y": 1640, "upper": False,
                 "max_words": 8, "lines": 2}),
    "p_card": dict(_PHOTO_BASE,
        name="Thẻ ảnh bản tin",
        desc="Ảnh thật trong thẻ bo góc trên nền tối, trượt sang ảnh mới khi lời đọc nhắc tới, nhãn màu nhấn — kiểu bản tin khoa học.",
        photo_layout="card", own_cam=True, bg=(15, 20, 34), grid=None, accent=(255, 196, 61),
        heading=dict(DARK_HEAD, underline=(255, 196, 61)), caption=dict(DARK_CAP)),
})

STYLES["mix"] = {
    "name": "Kết hợp nhiều phong cách",
    "desc": "Trộn các phong cách bạn chọn (hoặc bộ mặc định): cảnh số liệu dùng đồ hoạ, cảnh kể chuyện dùng tranh, cảnh liền nhau không trùng.",
    "engine": "mix", "group": "mix",
    # các khoá dưới chỉ để hàm chung không lỗi; từng cảnh dùng phong cách thật của cảnh đó
    "bg": (253, 253, 252), "grid": None, "stage": (50, 380, 1030, 1500),
    "heading": STYLES["b1"]["heading"], "caption": STYLES["b1"]["caption"],
    "svg_font": "Avenir Next", "palette": STYLES["b1"]["palette"], "prompt": "",
}
# Phong cách được bốc cho "Đổi phong cách mỗi cảnh" (bỏ bớt kiểu quá tối/đặc thù để video vẫn liền mạch)
MIX_POOL = ["b1", "flat_info", "storybook", "collage", "comic", "cream_ink", "cozy", "colorful", "m_auto",
            "isometric", "classic_dark", "pixel", "line_ink"]

for _sid, _st in STYLES.items():
    _st.setdefault("group", "stick")
DEFAULT_STYLE = "b1"


def has_rig(sid):
    """Phong cách có nhân vật xương do máy diễn (v3.1, render/stickman/rig.py): "stick" | "ink" | None."""
    return STYLES.get(sid, {}).get("rig")


def actor_box(st):
    """Chỗ đứng của nhân vật xương trong khu vực vẽ: mặt đất, chiều cao (≈ 52 % khu vực), x trái/phải."""
    x0, y0, x1, y1 = st["stage"]
    h = int(0.52 * (y1 - y0))
    return {"ground": y1 - 50, "h": h, "left": x0 + 210, "right": x1 - 210, "half": 150}


def is_motion(sid):
    return STYLES.get(sid, {}).get("engine") == "motion"


def is_photo(sid):
    """Ảnh thật (v3.3): Claude tra web, máy lấy ảnh giấy phép tự do — render/stickman/photo.py."""
    return STYLES.get(sid, {}).get("engine") == "photo"


def parse_pool(raw):
    """Build key `stick_mix` "a,b,c" → danh sách mã hợp lệ (bỏ trùng, bỏ "mix")."""
    out = []
    for x in str(raw or "").replace(";", ",").split(","):
        x = x.strip()
        if x in STYLES and x != "mix" and x not in out:
            out.append(x)
    return out


def parse_scene_map(raw):
    """Build key `scene_styles` "2=m_chart;4=comic" → {2: "m_chart", 4: "comic"} (số cảnh bắt đầu từ 1)."""
    out = {}
    for part in str(raw or "").split(";"):
        if "=" in part:
            n, s = part.split("=", 1)
            n, s = n.strip(), s.strip()
            if n.isdigit() and s in STYLES and s != "mix":
                out[int(n)] = s
    return out


DATA_KINDS = {"timeline", "scale", "chart", "units", "map", "flow", "versus", "zoom", "counter", "particles", "morph"}


def scene_styles(scenes, sid, seed="", pool=None, scene_map=None):
    """Phong cách thật của từng cảnh, theo thứ tự ưu tiên:
    1. scene_map {số cảnh: mã} — người dùng chỉ định ở dàn ý (build key `scene_styles`);
    2. trường `style` của cảnh (Hỏi AI đặt);
    3. kiểu "mix" (Kết hợp nhiều): chia trong `pool` (build key `stick_mix`, trống = MIX_POOL) theo NỘI DUNG —
       cảnh biên kịch gợi ý số liệu (visual_kind) → kiểu đồ hoạ trong pool (đúng kiểu nếu có, không thì m_auto /
       kiểu đồ hoạ đầu tiên); cảnh còn lại → các phong cách vẽ trong pool, lần lượt, 2 cảnh liền nhau không trùng;
    4. còn lại: sid."""
    import hashlib
    sid = sid if sid in STYLES else DEFAULT_STYLE
    scene_map = scene_map or {}
    if sid != "mix":
        base = [sid] * len(scenes)
    else:
        pool = [p for p in (pool or []) if p in STYLES and p != "mix"] or list(MIX_POOL)
        h = int(hashlib.sha1(str(seed).encode()).hexdigest()[:8], 16)
        draw = [p for p in pool if not is_motion(p)]
        data = [p for p in pool if is_motion(p)]
        if draw:
            k = h % len(draw)
            draw = draw[k:] + draw[:k]
        base, di, last = [], 0, None
        for sc in scenes:
            vk = (sc or {}).get("visual_kind")
            pick = None
            if data and (vk in DATA_KINDS or (vk == "kinetic" and not draw)):
                pick = ("m_" + vk) if ("m_" + vk) in data else ("m_auto" if "m_auto" in data else data[0])
            elif draw:
                pick = draw[di % len(draw)]
                if pick == last and len(draw) > 1:
                    di += 1
                    pick = draw[di % len(draw)]
                di += 1
            else:   # pool chỉ có đồ hoạ
                pick = data[len(base) % len(data)]
            base.append(pick)
            last = pick
    out = []
    for i, (sc, b) in enumerate(zip(scenes, base)):
        own = (sc or {}).get("style")
        if scene_map.get(i + 1):
            out.append(scene_map[i + 1])
        elif own in STYLES and own != "mix":
            out.append(own)
        else:
            out.append(b)
    return out


def get(sid):
    return STYLES.get(sid) or STYLES[DEFAULT_STYLE]


def choices():
    return [(k, f"{v['name']} — {v['desc']}") for k, v in STYLES.items()]


def palette_text(st):
    return ", ".join(f"{k} {v}" for k, v in st["palette"].items())
