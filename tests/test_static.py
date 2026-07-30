from __future__ import annotations

import unittest
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.references: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        values = dict(attrs)
        if values.get("id"):
            self.ids.append(str(values["id"]))
        for attribute in ("href", "src"):
            value = values.get(attribute)
            if value and value.startswith("/"):
                self.references.append(value)


class StaticPageTests(unittest.TestCase):
    def test_page_ids_are_unique_and_local_assets_exist(self) -> None:
        parser = PageParser()
        parser.feed((ROOT / "public" / "index.html").read_text())

        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertIn("/styles.css", parser.references)
        self.assertIn("/app.js", parser.references)
        for reference in parser.references:
            if reference == "/" or reference.startswith("/api/"):
                continue
            self.assertTrue((ROOT / "public" / reference.lstrip("/")).is_file())

    def test_responsive_breakpoints_cover_tablet_and_mobile(self) -> None:
        stylesheet = (ROOT / "public" / "styles.css").read_text()
        self.assertIn("@media (max-width: 1000px)", stylesheet)
        self.assertIn("@media (max-width: 720px)", stylesheet)
        self.assertIn("grid-template-columns: 1fr;", stylesheet)
        self.assertIn("@media (prefers-reduced-motion: reduce)", stylesheet)

    def test_interactive_controls_have_model_bindings(self) -> None:
        markup = (ROOT / "public" / "index.html").read_text()
        script = (ROOT / "public" / "app.js").read_text()
        for field in ("families", "variants", "replicas", "conflictPct"):
            self.assertIn(f'id="{field}"', markup)
            self.assertIn(f"{field}:", script)


if __name__ == "__main__":
    unittest.main()
