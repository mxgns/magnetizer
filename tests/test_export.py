"""Tests for magnetizer/export.py and the build.py --export full-contents export."""

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

from magnetizer.builder import build
from magnetizer.content import Image
from magnetizer.export import export_filename, render_export
from conftest import make_post, make_project

BUILD_SCRIPT = Path(__file__).parent.parent / "build.py"
MINIMAL_MD_TITLED = "---\ndate: 2026-05-24\ntitle: Hi\n---\n\nHello\n"

CONFIG = {"site_name": "My Blog", "site_url": "https://example.github.io"}


def parse(posts=(), pages=(), config=CONFIG, generated=date(2026, 12, 7)):
    return ET.fromstring(render_export(list(posts), list(pages), config, generated))


# ---------------------------------------------------------------------------
# render_export()
# ---------------------------------------------------------------------------

class TestRenderExport:

    def test_root_carries_site_and_generated_date(self):
        root = parse()
        assert root.tag == "export"
        assert root.get("site_name") == "My Blog"
        assert root.get("site_url") == "https://example.github.io"
        assert root.get("generated") == "2026-12-07"

    def test_output_starts_with_xml_declaration(self):
        xml = render_export([], [], CONFIG, date(2026, 12, 7))
        assert xml.startswith('<?xml version="1.0" encoding="UTF-8"?>')

    def test_one_post_element_per_post(self):
        root = parse(posts=[make_post(post_id=2), make_post(post_id=1)])
        assert [p.get("id") for p in root.findall("post")] == ["2", "1"]

    def test_post_attributes(self):
        post = make_post(post_id=5, date="2026-05-24", updated="2026-06-01", category="travel")
        el = parse(posts=[post]).find("post")
        assert el.get("url") == "https://example.github.io/5.html"
        assert el.get("date") == "2026-05-24"
        assert el.get("updated") == "2026-06-01"
        assert el.get("category") == "travel"
        assert el.get("type") == "full"

    def test_unset_optional_attributes_are_omitted(self):
        el = parse(posts=[make_post(updated=None, category=None)]).find("post")
        assert "updated" not in el.attrib
        assert "category" not in el.attrib
        assert "draft" not in el.attrib

    def test_draft_post_is_flagged(self):
        el = parse(posts=[make_post(is_draft=True)]).find("post")
        assert el.get("draft") == "true"

    def test_title_and_name(self):
        post = make_post(title="Hello & goodbye")
        post.name = "Nickname"
        el = parse(posts=[post]).find("post")
        assert el.findtext("title") == "Hello & goodbye"
        assert el.findtext("name") == "Nickname"

    def test_untitled_post_has_no_title_element(self):
        el = parse(posts=[make_post(title=None)]).find("post")
        assert el.find("title") is None

    def test_content_is_full_body_not_excerpt(self):
        post = make_post(body_html="<p>Intro</p><p>The rest</p>", excerpt_html="<p>Intro</p>")
        el = parse(posts=[post]).find("post")
        assert el.findtext("content") == "<p>Intro</p><p>The rest</p>"

    def test_images_listed_with_alt_text(self):
        post = make_post(images=[Image(filename="1-image-01.jpg", alt='A "cat"')])
        imgs = parse(posts=[post]).find("post").findall("images/image")
        assert [(i.get("src"), i.get("alt")) for i in imgs] == [
            ("https://example.github.io/1-image-01-resized.jpg", 'A "cat"'),
        ]

    def test_special_pages_are_page_elements(self):
        page = make_post(post_id="about", title="About", body_html="<p>Me</p>")
        page.url = "about.html"
        el = parse(pages=[page]).find("page")
        assert el.get("name") == "about"
        assert el.get("url") == "https://example.github.io/about.html"
        assert el.findtext("title") == "About"
        assert el.findtext("content") == "<p>Me</p>"

    def test_content_with_cdata_terminator_round_trips(self):
        post = make_post(body_html="<p>a ]]> b</p>")
        assert parse(posts=[post]).find("post").findtext("content") == "<p>a ]]> b</p>"


class TestExportFilename:

    def test_uses_iso_date(self):
        assert export_filename(date(2026, 12, 7)) == "full-contents-2026-12-07.xml"


# ---------------------------------------------------------------------------
# build(export=True)
# ---------------------------------------------------------------------------

SPECIAL_CONFIG = (
    "site_name: Test Blog\nsite_url: https://example.github.io\n"
    "posts_per_page: 2\nspecial_pages:\n  - about\n"
)


def _project(tmp_path):
    make_project(tmp_path, config=SPECIAL_CONFIG, posts={
        1: "---\ndate: 2026-05-24\ntitle: First\n---\n\nIntro\n\n<!-- more -->\n\nRest of it\n",
        2: "---\ndate: 2026-05-25\ndraft: true\n---\n\nA draft\n",
    })
    (tmp_path / "content" / "about.md").write_text(
        "---\ntitle: About\n---\n\nThere are {{ post_count }} posts.\n"
    )
    return tmp_path


def _export_path(tmp_path):
    return tmp_path / "export" / f"full-contents-{date.today().isoformat()}.xml"


class TestBuildExport:

    def test_no_export_by_default(self, tmp_path):
        build(_project(tmp_path))
        assert not (tmp_path / "export").exists()

    def test_export_written_with_todays_date(self, tmp_path):
        build(_project(tmp_path), export=True)
        assert _export_path(tmp_path).exists()

    def test_export_dir_ignores_itself_in_git(self, tmp_path):
        build(_project(tmp_path), export=True)
        assert (tmp_path / "export" / ".gitignore").read_text() == "*\n"

    def test_export_contains_every_post_including_drafts(self, tmp_path):
        build(_project(tmp_path), export=True)
        root = ET.parse(_export_path(tmp_path)).getroot()
        assert sorted(p.get("id") for p in root.findall("post")) == ["1", "2"]

    def test_export_post_has_full_content(self, tmp_path):
        build(_project(tmp_path), export=True)
        root = ET.parse(_export_path(tmp_path)).getroot()
        content = root.find("post[@id='1']").findtext("content")
        assert "Intro" in content and "Rest of it" in content

    def test_export_special_page_has_expanded_shortcodes(self, tmp_path):
        build(_project(tmp_path), export=True)
        root = ET.parse(_export_path(tmp_path)).getroot()
        content = root.find("page[@name='about']").findtext("content")
        assert "{{" not in content
        assert "1" in content

    def test_export_written_even_when_nothing_changed(self, tmp_path):
        build(_project(tmp_path))
        build(tmp_path, export=True)
        assert _export_path(tmp_path).exists()

    def test_export_not_in_build_log(self, tmp_path):
        outcome = build(_project(tmp_path), export=True)
        assert not any("full-contents" in e[1] for e in outcome["log"])


class TestBuildCliExport:

    def _run(self, args, cwd):
        return subprocess.run(
            [sys.executable, str(BUILD_SCRIPT)] + args,
            cwd=str(cwd), capture_output=True, text=True,
        )

    def test_help_describes_export(self, tmp_path):
        assert "--export" in self._run(["--help"], tmp_path).stdout

    def test_export_flag_writes_export(self, tmp_path):
        result = self._run(["--export"], _project(tmp_path))
        assert _export_path(tmp_path).exists(), result.stderr
        assert f"export/{_export_path(tmp_path).name}" in result.stdout

    def test_no_flag_no_export(self, tmp_path):
        self._run([], _project(tmp_path))
        assert not (tmp_path / "export").exists()


NOT_FOUND_CONFIG = (
    "site_name: Test Blog\nsite_url: https://example.github.io\nposts_per_page: 2\n"
    "404-page-input-filename: error-404.md\n404-page-output-filename: 404.html\n"
)


class TestBuildExportReviewFixes:

    def test_404_page_url_is_configured_output_filename(self, tmp_path):
        make_project(tmp_path, config=NOT_FOUND_CONFIG, posts={1: MINIMAL_MD_TITLED})
        (tmp_path / "content" / "error-404.md").write_text("---\ntitle: Not found\n---\n\nGone\n")
        build(tmp_path, export=True)
        root = ET.parse(_export_path(tmp_path)).getroot()
        assert root.find("page[@name='error-404']").get("url") == "https://example.github.io/404.html"

    def test_shortcodes_expanded_once_whether_or_not_post_was_rebuilt(self, tmp_path):
        # Post 1's title is a literal shortcode; post 2 lists it via
        # {{ favourite_post_list }}. Expanding post 2's body twice would turn
        # that listed title into a number.
        make_project(tmp_path, posts={
            1: "---\ndate: 2026-05-24\ntitle: \"{{ post_count }}\"\nfavourite: true\n---\n\nHi\n",
            2: "---\ndate: 2026-05-25\ntitle: Favs\n---\n\n{{ favourite_post_list }}\n",
        })
        build(tmp_path, export=True)
        rebuilt = _export_path(tmp_path).read_text(encoding="utf-8")
        build(tmp_path, export=True)
        unchanged = _export_path(tmp_path).read_text(encoding="utf-8")
        assert rebuilt == unchanged

    def test_export_is_utf8_regardless_of_locale(self, tmp_path):
        # Runs just the export writer under a Latin-1 locale (the rest of the
        # build isn't locale-proof), so the default text encoding isn't UTF-8.
        script = (
            "import sys, datetime; from pathlib import Path\n"
            f"sys.path.insert(0, {str(BUILD_SCRIPT.parent)!r})\n"
            "from magnetizer.builder import _write_export\n"
            "from magnetizer.content import parse_post\n"
            "post = parse_post('---\\ndate: 2026-05-24\\ntitle: Caf\\u00e9 \\u2192\\n---\\n\\nHi\\n', 1, [])\n"
            "_write_export(Path(sys.argv[1]), [post], [], None,"
            " {'site_name': 'B', 'site_url': 'https://e.io', '404-page-output-filename': None}, {},"
            " datetime.date(2026, 12, 7))\n"
        )
        env = {**os.environ, "LC_ALL": "en_US.ISO8859-1", "LANG": "en_US.ISO8859-1", "PYTHONUTF8": "0"}
        result = subprocess.run([sys.executable, "-c", script, str(tmp_path / "export")],
                                capture_output=True, env=env)
        path = tmp_path / "export" / "full-contents-2026-12-07.xml"
        assert path.exists(), result.stderr
        assert ET.parse(path).getroot().find("post").findtext("title") == "Café →"
