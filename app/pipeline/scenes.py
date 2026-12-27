"""Step 2: build card palettes or sanitized AI-generated SVG scene plans."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from app.ai_provider import AIProvider, AIProviderError, generate_validated_json

PALETTES: dict[str, dict[str, str]] = {
    "cream": {
        "name": "Giấy kem tối giản",
        "background": "#f6f2e8",
        "ink": "#1f1d18",
        "accent": "#0e5c3f",
    },
    "chalkboard": {
        "name": "Bảng đen",
        "background": "#1d2421",
        "ink": "#f5f4ef",
        "accent": "#e5b84b",
    },
    "studio": {
        "name": "Xanh studio",
        "background": "#edf2f4",
        "ink": "#1c2d3a",
        "accent": "#2b59c3",
    },
}

SVG_ALLOWED_TAGS = frozenset(
    {
        "svg",
        "g",
        "rect",
        "circle",
        "ellipse",
        "line",
        "polyline",
        "polygon",
        "path",
        "text",
        "tspan",
        "defs",
        "linearGradient",
        "stop",
    }
)

_FORBIDDEN_ENTITY_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_FORBIDDEN_EXTERNAL_URL_RE = re.compile(
    r"(?:https?://|file://|javascript:|vbscript:|url\(\s*['\"]?\s*//)",
    re.IGNORECASE,
)
_FORBIDDEN_ATTR_URL_RE = re.compile(
    r"(?:https?://|file://|javascript:|vbscript:|data:|url\(\s*['\"]?\s*//)",
    re.IGNORECASE,
)
_URL_FUNC_RE = re.compile(r"url\s*\(([^)]*)\)", re.IGNORECASE)
_URL_CSS_ESCAPE_RE = re.compile(r"url\s*\([^)]*\\", re.IGNORECASE)
_FRAGMENT_REF_RE = re.compile(r"^#[A-Za-z_][A-Za-z0-9_.:-]*$")
_SAFE_XMLNS_RE = re.compile(
    r"""\bxmlns(?::xlink)?\s*=\s*(?:"http://www\.w3\.org/(?:2000/svg|1999/xlink)"|'http://www\.w3\.org/(?:2000/svg|1999/xlink)')"""
)
_SVG_NS = "http://www.w3.org/2000/svg"
_ALLOWED_NAMESPACES = frozenset({"", _SVG_NS})

ET.register_namespace("", _SVG_NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


class SVGSecurityError(ValueError):
    """Raised when an SVG payload contains unsafe constructs or disallowed elements."""


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _namespace(tag: str) -> str:
    if tag.startswith("{") and "}" in tag:
        return tag[1:].split("}", 1)[0]
    return ""


def sanitize_svg(svg_text: str) -> str:
    """Strictly validate flat SVG markup to prevent XXE, XSS, and SSRF."""
    raw = str(svg_text or "").strip()
    if not raw:
        raise SVGSecurityError("SVG rỗng.")
    if _FORBIDDEN_ENTITY_RE.search(raw):
        raise SVGSecurityError("Từ chối SVG chứa <!DOCTYPE hoặc <!ENTITY.")
    raw_without_safe_ns = _SAFE_XMLNS_RE.sub("", raw)
    if _FORBIDDEN_EXTERNAL_URL_RE.search(raw_without_safe_ns):
        raise SVGSecurityError("Từ chối SVG chứa tham chiếu ngoài (http/https/file/javascript/vbscript).")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise SVGSecurityError(f"SVG không phải XML hợp lệ: {exc}") from exc
    if _local_name(root.tag) != "svg":
        raise SVGSecurityError("Thẻ gốc phải là <svg>.")
    for elem in root.iter():
        if _namespace(elem.tag) not in _ALLOWED_NAMESPACES:
            raise SVGSecurityError(f"Namespace SVG không được phép: {_namespace(elem.tag)}.")
        tag = _local_name(elem.tag)
        if tag not in SVG_ALLOWED_TAGS:
            raise SVGSecurityError(f"Thẻ SVG không được phép: <{tag}>.")
        for attr_name, attr_val in elem.attrib.items():
            clean_attr = _local_name(attr_name).lower()
            if clean_attr.startswith("on"):
                raise SVGSecurityError(f"Thuộc tính sự kiện bị cấm: {clean_attr}.")
            val_str = str(attr_val)
            compact_val = re.sub(r"[\s\x00-\x1f]+", "", val_str)
            if _FORBIDDEN_ATTR_URL_RE.search(val_str) or _FORBIDDEN_ATTR_URL_RE.search(compact_val):
                raise SVGSecurityError(f"Giá trị thuộc tính '{clean_attr}' chứa URL/scheme bị cấm.")
            for candidate in (val_str, compact_val):
                if _URL_CSS_ESCAPE_RE.search(candidate):
                    raise SVGSecurityError(f"Giá trị thuộc tính '{clean_attr}' chứa ký tự thoát CSS bị cấm trong url(...).")
                for url_match in _URL_FUNC_RE.finditer(candidate):
                    raw_target = url_match.group(1)
                    if "\\" in raw_target:
                        raise SVGSecurityError(f"Giá trị thuộc tính '{clean_attr}' chứa ký tự thoát CSS bị cấm trong url(...).")
                    target = raw_target.strip()
                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ("'", '"'):
                        target = target[1:-1].strip()
                    if not _FRAGMENT_REF_RE.match(target):
                        raise SVGSecurityError(
                            f"Giá trị url(...) trong '{clean_attr}' chỉ được phép tham chiếu nội bộ (#id)."
                        )
            if clean_attr == "href" and val_str.strip() and not _FRAGMENT_REF_RE.match(val_str.strip()):
                raise SVGSecurityError("Thuộc tính href chỉ được phép tham chiếu nội bộ (#id).")
    return ET.tostring(root, encoding="unicode")


SVG_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["scenes"],
    "additionalProperties": False,
    "properties": {
        "scenes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["index", "svg"],
                "additionalProperties": False,
                "properties": {
                    "index": {"type": "integer"},
                    "svg": {"type": "string"},
                },
            },
        }
    },
}

_SVG_SYSTEM_PROMPT = (
    "Bạn là họa sĩ vector tối giản cho video dọc 9:16 (viewBox='0 0 1080 1920'). "
    "Hãy tạo 1 chuỗi SVG phẳng hợp lệ cho mỗi cảnh. Chỉ dùng các thẻ: "
    "svg, g, rect, circle, ellipse, line, polyline, polygon, path, text, tspan, defs, linearGradient, stop. "
    "Cấm tuyệt đối script, foreignObject, image, DOCTYPE, URL ngoài và thuộc tính sự kiện on*."
)


def build_card_scenes(script: dict[str, Any], palette: str) -> dict[str, Any]:
    if palette not in PALETTES:
        raise ValueError(f"Bảng màu không hợp lệ: {palette}")
    colors = PALETTES[palette]
    scenes_list = script.get("scenes") or []
    total = len(scenes_list)
    built: list[dict[str, Any]] = []
    for idx, scene in enumerate(scenes_list, start=1):
        built.append(
            {
                "index": idx,
                "title": str(scene["title"]).strip(),
                "caption": str(scene["caption"]).strip(),
                "accent_label": f"{idx:02d} / {total:02d}",
                "background": colors["background"],
                "ink": colors["ink"],
                "accent": colors["accent"],
            }
        )
    return {"render_mode": "card", "palette": palette, "scenes": built}


def build_scenes(
    script: dict[str, Any],
    brief: dict[str, Any],
    provider: AIProvider,
    *,
    cairo_available: bool,
) -> dict[str, Any]:
    render_mode = str(brief.get("render_mode") or "card")
    palette = str(brief.get("palette") or "cream")
    if render_mode == "card":
        return build_card_scenes(script, palette)
    if render_mode != "svg":
        raise ValueError(f"render_mode không hợp lệ: {render_mode}")
    if not cairo_available:
        raise AIProviderError(
            "Chế độ render 'svg' cần thư viện CairoSVG nhưng máy chưa cài. "
            "Hãy chạy `pip install -r requirements-optional.txt` hoặc dùng `docker compose up` "
            "(hệ thống không tự hạ cấp sang chế độ card).",
            code="missing_cairosvg",
        )
    if palette not in PALETTES:
        raise ValueError(f"Bảng màu không hợp lệ: {palette}")
    colors = PALETTES[palette]
    expected_count = len(script["scenes"])
    prompt_lines = [
        f"Bảng màu: nền={colors['background']}, chữ={colors['ink']}, nhấn={colors['accent']}",
        f"Số cảnh cần sinh SVG: {expected_count}",
    ]
    for scene in script["scenes"]:
        prompt_lines.append(
            f"Cảnh {scene['index']}: tiêu đề='{scene['title']}', caption='{scene['caption']}', lời đọc='{scene['text']}'"
        )

    def _validate_svg_payload(payload: dict[str, Any]) -> list[str]:
        errs: list[str] = []
        items = payload.get("scenes")
        if not isinstance(items, list) or len(items) != expected_count:
            return [f"Cần đúng {expected_count} phần tử SVG."]
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict) or not isinstance(item.get("svg"), str):
                errs.append(f"Cảnh {idx} thiếu trường svg.")
                continue
            try:
                sanitize_svg(item["svg"])
            except SVGSecurityError as exc:
                errs.append(f"Cảnh {idx} SVG không an toàn/hợp lệ: {exc}")
        return errs

    parsed, _ = generate_validated_json(
        provider,
        _SVG_SYSTEM_PROMPT,
        "\n".join(prompt_lines),
        SVG_SCHEMA,
        _validate_svg_payload,
        max_retries=2,
    )
    built = []
    for idx, (sc, svg_item) in enumerate(zip(script["scenes"], parsed["scenes"]), start=1):
        built.append(
            {
                "index": idx,
                "title": str(sc["title"]).strip(),
                "caption": str(sc["caption"]).strip(),
                "accent_label": f"{idx:02d} / {expected_count:02d}",
                "background": colors["background"],
                "ink": colors["ink"],
                "accent": colors["accent"],
                "svg": sanitize_svg(svg_item["svg"]),
            }
        )
    return {"render_mode": "svg", "palette": palette, "scenes": built}
