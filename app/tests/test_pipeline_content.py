from __future__ import annotations

import unittest

from app.ai_provider import AIProviderError, MockAIProvider
from app.pipeline.decompose import decompose_request
from app.pipeline.scenes import SVGSecurityError, build_scenes, sanitize_svg
from app.pipeline.script import generate_script, validate_script


def _sample_script() -> dict:
    # 6 scenes, 23 words each = 138 Vietnamese words total (target 130..150, valid 90..190)
    text = (
        "Khi hỏi AI một câu, mô hình tách văn bản thành mảnh nhỏ rồi tính xác suất "
        "mảnh tiếp theo phù hợp nhất."
    )
    return {
        "hook": "AI không thực sự hiểu câu bạn hỏi — nó làm một việc khác.",
        "scenes": [
            {"index": i, "title": f"CẢNH {i}", "text": text, "caption": f"Ý chính cảnh {i}"}
            for i in range(1, 7)
        ],
    }


class TestPipelineContent(unittest.TestCase):
    def test_decompose_single_and_caps_max_videos(self) -> None:
        provider = MockAIProvider(
            responses=[
                {
                    "videos": [
                        {
                            "title": "Video 1",
                            "topic": "Token hóa",
                            "audience": "Người mới",
                            "goal": "Hiểu token",
                        },
                        {
                            "title": "Video 2",
                            "topic": "Attention",
                            "audience": "Người mới",
                            "goal": "Hiểu attention",
                        },
                    ]
                }
            ]
        )
        briefs = decompose_request(
            "Làm 2 video về LLM",
            {"render_mode": "card", "palette": "cream", "voice": "silent", "ai_provider": "mock"},
            provider,
            max_videos=2,
        )
        self.assertEqual(len(briefs), 2)
        self.assertEqual(briefs[0]["palette"], "cream")

        with self.assertRaises(ValueError):
            decompose_request(
                "quá nhiều",
                {"render_mode": "card", "palette": "cream", "voice": "silent", "ai_provider": "mock"},
                provider,
                max_videos=6,
            )

    def test_validate_and_generate_script(self) -> None:
        script = _sample_script()
        self.assertEqual(validate_script(script), [])
        bad = {"hook": "ok", "scenes": [{"index": 1, "title": "A", "text": "ngắn", "caption": "c"}]}
        self.assertTrue(len(validate_script(bad)) >= 2)

        provider = MockAIProvider(responses=[script])
        out = generate_script(
            {"title": "LLM", "topic": "Token", "audience": "Người mới", "goal": "Hiểu nhanh"},
            provider,
        )
        self.assertGreaterEqual(out["word_count"], 90)
        self.assertLessEqual(out["word_count"], 190)

    def test_sanitize_svg_accepts_safe_vector_and_blocks_attacks(self) -> None:
        safe = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920">'
            '<rect x="0" y="0" width="1080" height="1920" fill="#f6f2e8"/>'
            '<circle cx="540" cy="800" r="180" fill="#0e5c3f"/>'
            '<text x="540" y="1200" text-anchor="middle" font-size="48">Xin chào</text>'
            "</svg>"
        )
        cleaned = sanitize_svg(safe)
        self.assertIn("<circle", cleaned)

        safe_defs = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            '<defs><linearGradient id="g"><stop offset="0%" stop-color="#fff"/></linearGradient>'
            '<linearGradient id="g2" href="#g"/></defs>'
            '<rect width="10" height="10" fill="url(#g)"/>'
            "</svg>"
        )
        cleaned_defs = sanitize_svg(safe_defs)
        self.assertIn('fill="url(#g)"', cleaned_defs)
        self.assertIn('href="#g"', cleaned_defs)

        safe_data_text = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">'
            '<text x="10" y="25">Data: 42%</text>'
            "</svg>"
        )
        cleaned_data_text = sanitize_svg(safe_data_text)
        self.assertIn("Data: 42%", cleaned_data_text)

        attacks = [
            '<!DOCTYPE svg [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><svg>&xxe;</svg>',
            '<svg viewBox="0 0 10 10"><script>alert(1)</script></svg>',
            '<svg viewBox="0 0 10 10"><foreignObject><div>x</div></foreignObject></svg>',
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" onclick="evil()"/></svg>',
            '<svg viewBox="0 0 10 10"><image href="https://evil.example/x.png"/></svg>',
            '<svg viewBox="0 0 10 10"><path d="M0 0" fill="url(http://evil.example/g)"/></svg>',
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" style="background:url(data:image/png;base64,AA)"/></svg>',
            '<svg viewBox="0 0 10 10"><path d="M0 0" fill="url(&#x68;ttp://evil.example/g)"/></svg>',
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" style="background:url(java&#x0a;script:alert(1))"/></svg>',
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" style="background:url(//evil.example/x)"/></svg>',
            '<svg xmlns="urn:evil:ns" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>',
            '<svg viewBox="0 0 10 10"><use href="evil.svg#x"/></svg>',
            '<svg viewBox="0 0 10 10"><linearGradient href="evil.svg#x"/></svg>',
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" fill="url(/etc/passwd)"/></svg>',
            '<svg viewBox="0 0 10 10"><rect width="10" height="10" fill="url(other.svg#grad)"/></svg>',
            r'<svg viewBox="0 0 10 10"><rect width="10" height="10" style="fill:url(\68 ttp://evil.example/g)"/></svg>',
        ]
        for payload in attacks:
            with self.subTest(payload=payload):
                with self.assertRaises(SVGSecurityError):
                    sanitize_svg(payload)

    def test_build_scenes_card_and_svg_hard_fail_without_cairo(self) -> None:
        script = generate_script(
            {"title": "T", "topic": "T", "audience": "A", "goal": "G"},
            MockAIProvider(responses=[_sample_script()]),
        )
        card = build_scenes(
            script,
            {"render_mode": "card", "palette": "studio"},
            MockAIProvider(),
            cairo_available=False,
        )
        self.assertEqual(card["render_mode"], "card")
        self.assertEqual(card["palette"], "studio")
        self.assertEqual(len(card["scenes"]), 6)

        with self.assertRaises(AIProviderError) as ctx:
            build_scenes(
                script,
                {"render_mode": "svg", "palette": "cream"},
                MockAIProvider(),
                cairo_available=False,
            )
        self.assertIn("requirements-optional.txt", str(ctx.exception))

        svg_provider = MockAIProvider(
            responses=[
                {
                    "scenes": [
                        {
                            "index": i,
                            "svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920"><rect width="1080" height="1920" fill="#f6f2e8"/></svg>',
                        }
                        for i in range(1, 7)
                    ]
                }
            ]
        )
        svg_plan = build_scenes(
            script,
            {"render_mode": "svg", "palette": "cream"},
            svg_provider,
            cairo_available=True,
        )
        self.assertEqual(svg_plan["render_mode"], "svg")
        self.assertEqual(len(svg_plan["scenes"]), 6)
        self.assertIn("<rect", svg_plan["scenes"][0]["svg"])


if __name__ == "__main__":
    unittest.main()
