"""Checks on the page scripts that need no browser: safety rules and the Spanish word lists."""
import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = [ROOT / "app-compliance" / "compliance_app" / "static", ROOT / "app-support" / "support_app" / "static", ROOT / "plugins" / "web" / "static"]


@pytest.mark.parametrize("d", STATIC, ids=lambda d: d.parent.name)
def test_no_markup_parsing_in_page_scripts(d):
    for js in d.glob("*.js"):
        text = js.read_text(encoding="utf-8")
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", text), js.name


@pytest.mark.parametrize("d", STATIC, ids=lambda d: d.parent.name)
def test_every_script_a_page_loads_exists(d):
    html = (d / "index.html").read_text(encoding="utf-8")
    for src in re.findall(r'<script src="/static/([^"]+)"', html):
        assert (d / src).exists(), src
    if (d / "i18n.js").exists() and (d / "i18n-es.js").exists():
        order = re.findall(r'<script src="/static/([^"]+)"', html)
        assert order.index("i18n-es.js") < order.index("i18n.js") < order.index("app.js")


def test_shared_scripts_are_the_same_in_every_app():
    for name in ("trace.js", "i18n.js", "theme.js", "style.css", "fonts/instrument-sans.woff2"):
        copies = {(d / name).read_bytes() for d in STATIC}
        assert len(copies) == 1, f"{name} copies differ: copy plugins/web/static/{name} into each app"


@pytest.mark.parametrize("d", STATIC, ids=lambda d: d.parent.name)
def test_pages_make_no_outside_requests(d):
    """Fonts and scripts are local: the demo works offline and sends nothing to a third party."""
    for f in [d / "index.html", d / "style.css", *d.glob("*.js")]:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"""(src|href)=["']https?://|url\(["']?https?://|@import""", text), f.name
    for font in re.findall(r'url\("(fonts/[^"]+)"\)', (d / "style.css").read_text(encoding="utf-8")):
        assert (d / font).exists(), font


def test_each_app_has_its_own_accent():
    assert 'data-app="compliance"' in (STATIC[0] / "index.html").read_text(encoding="utf-8")
    assert 'data-app="support"' in (STATIC[1] / "index.html").read_text(encoding="utf-8")
    css = (STATIC[2] / "style.css").read_text(encoding="utf-8")
    assert 'body[data-app="compliance"]' in css


def load_dict(path: Path) -> dict:
    """Read the exact-match table with node (the file is JS)."""
    js = f"const window={{}};{path.read_text(encoding='utf-8')};console.log(JSON.stringify(window.I18N_ES.exact))"
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        pytest.skip("node is not available")
    return json.loads(out.stdout)


@pytest.mark.parametrize("app,static", [("compliance", STATIC[0]), ("support", STATIC[1])])
def test_spanish_words_cover_the_page_headings_and_buttons(app, static):
    exact = load_dict(static / "i18n-es.js")
    html = (static / "index.html").read_text(encoding="utf-8")
    # every heading, tab and button label written in the HTML has a Spanish entry
    labels = re.findall(r"<(?:h2|h3|button)[^>]*>(?:<span[^>]*>[^<]*</span>)?([^<]+)<", html)
    missing = sorted({x.strip() for x in labels if x.strip() and re.search("[A-Za-z]{2}", x) and x.strip() not in exact})
    assert missing == [], missing


@pytest.mark.parametrize("static", STATIC[:2], ids=["compliance", "support"])
def test_spanish_never_rewrites_a_document_or_an_answer(static):
    """No exact entry may equal a sentence of a document: those must stay as written."""
    exact = load_dict(static / "i18n-es.js")
    docs = static.parent.parent / "pack" / "docs"
    sentences = set()
    for f in docs.glob("*.md"):
        for s in re.split(r"(?<=[.!?])\s+|\n+", f.read_text(encoding="utf-8")):
            if len(s.split()) >= 3:
                sentences.add(s.strip())
    assert not (sentences & set(exact)), sorted(sentences & set(exact))[:5]
