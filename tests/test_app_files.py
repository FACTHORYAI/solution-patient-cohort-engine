"""The rules for `[app].entry` and the files it names ("The app" in docs/solution-format.md),
each shown to fail on a broken copy of a small valid app, and the static checks on the real app.
"""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import formatcheck
import pytest
from formatcheck import MAX_APP_PAGE_BYTES, FormatError, check_app_files

REPO = Path(__file__).resolve().parent.parent
APP = REPO / "app"

with (REPO / "facthory.toml").open("rb") as handle:
    MANIFEST = tomllib.load(handle)

INDEX = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>T</title>
<link rel="stylesheet" href="app.css"></head>
<body><div id="root"></div>
<script src="/lib/react.js"></script><script src="/lib/charts.js"></script>
<script src="main.js"></script></body></html>
"""
FILES = {
    "app/index.html": INDEX,
    "app/app.css": "body { margin: 0; }\n",
    "app/main.js": "var x = 1;\n",
}


def make_app(root: Path, **changes: str | None) -> str:
    """Write the small valid app under `root` with some files changed (None removes one)."""
    files = {**FILES, **changes}
    for relative, text in files.items():
        path = root / relative
        if text is None:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return "app/index.html"


def test_the_small_valid_app_passes(tmp_path: Path) -> None:
    entry = make_app(tmp_path)
    check_app_files(entry, tmp_path)
    assert formatcheck.app_files(entry, tmp_path) == [
        "app/index.html",
        "app/app.css",
        "app/main.js",
    ]


def test_the_inlined_page_has_the_files_written_in_and_the_libs_left_as_references(
    tmp_path: Path,
) -> None:
    module = INDEX.replace('<script src="main.js">', '<script type="module" src="main.js">')
    entry = make_app(tmp_path, **{"app/index.html": module})
    page = formatcheck.inline_app(entry, tmp_path)
    assert "<style>body { margin: 0; }\n</style>" in page
    assert '<script type="module">var x = 1;\n</script>' in page
    assert 'src="main.js"' not in page and 'href="app.css"' not in page
    assert '<script src="/lib/react.js"></script>' in page
    assert '<script src="/lib/charts.js"></script>' in page


BREAKS = {
    "entry outside app/": (
        {"web/index.html": INDEX, "app/index.html": None},
        "web/index.html",
        "an .html file in app/",
    ),
    "entry is not html": ({"app/index.htm": INDEX}, "app/index.htm", "an .html file in app/"),
    "script file missing": ({"app/main.js": None}, None, "does not exist"),
    "stylesheet file missing": ({"app/app.css": None}, None, "does not exist"),
    "absolute script URL": (
        {"app/index.html": INDEX.replace("main.js", "https://example.org/x.js")},
        None,
        "relative path",
    ),
    "a /lib/ script that is neither of the two": (
        {"app/index.html": INDEX.replace("main.js", "/lib/other.js")},
        None,
        "relative path",
    ),
    "protocol-relative script": (
        {"app/index.html": INDEX.replace("main.js", "//cdn.example/x.js")},
        None,
        "relative path",
    ),
    "script leaves app/": (
        {"app/index.html": INDEX.replace("main.js", "../main.js"), "main.js": "var y;"},
        None,
        "inside app/",
    ),
    "script is not .js": (
        {"app/index.html": INDEX.replace("main.js", "main.txt"), "app/main.txt": "var y;"},
        None,
        "must be a .js file",
    ),
    "import map": (
        {"app/index.html": INDEX.replace("</body>", '<script type="importmap">{}</script></body>')},
        None,
        "import map",
    ),
    "script of another type": (
        {"app/index.html": INDEX.replace("</body>", '<script type="text/babel">1</script></body>')},
        None,
        "is not allowed",
    ),
    "import of a package": (
        {"app/main.js": 'import React from "react";\n'},
        None,
        "an import is not followed",
    ),
    "side-effect import": ({"app/main.js": 'import "./other.js";\n'}, None, "an import"),
    "dynamic import": ({"app/main.js": 'var m = import("./a.js");\n'}, None, "an import"),
    "re-export": ({"app/main.js": 'export * from "./a.js";\n'}, None, "an import"),
    "@import in the stylesheet": (
        {"app/app.css": '@import url("other.css");\n'},
        None,
        "@import is not allowed",
    ),
    "font from an address": (
        {"app/app.css": '@font-face { src: url("https://fonts.example/f.woff2"); }\n'},
        None,
        "must be a data: URL",
    ),
    "image file in the stylesheet": (
        {"app/app.css": "body { background: url(img/bg.png); }\n"},
        None,
        "must be a data: URL",
    ),
    "image from an address": (
        {"app/index.html": INDEX.replace("<div", '<img src="https://x.example/a.png"><div')},
        None,
        "must be a data: URL or a #fragment",
    ),
    "image file": (
        {"app/index.html": INDEX.replace("<div", '<img src="a.png"><div')},
        None,
        "must be a data: URL or a #fragment",
    ),
    "frame": (
        {"app/index.html": INDEX.replace("<div", '<iframe src="https://x.example"></iframe><div')},
        None,
        "must be a data: URL or a #fragment",
    ),
    "link that is no stylesheet": (
        {"app/index.html": INDEX.replace("</head>", '<link rel="icon" href="a.ico"></head>')},
        None,
        "must use a data: URL",
    ),
    "event attribute": (
        {"app/index.html": INDEX.replace("<div", '<div onclick="go()"')},
        None,
        "event attribute onclick",
    ),
    "style attribute with an address": (
        {
            "app/index.html": INDEX.replace(
                "<div", '<div style="background:url(https://x.example/a.png)"'
            )
        },
        None,
        "must be a data: URL",
    ),
    "style attribute with @import": (
        {"app/index.html": INDEX.replace("<div", '<div style="@import url(a.css)"')},
        None,
        "@import is not allowed",
    ),
    "meta refresh": (
        {
            "app/index.html": INDEX.replace(
                "<title>", '<meta http-equiv="refresh" content="0;url=https://x.example"><title>'
            )
        },
        None,
        "http-equiv=refresh",
    ),
    "</script in a file": ({"app/main.js": 'var s = "</script>";\n'}, None, "holds </script"),
    "</style in the stylesheet": ({"app/app.css": "/* </style> */\n"}, None, "holds </style"),
    "forbidden name in an inline script": (
        {"app/index.html": INDEX.replace("</body>", "<script>fetch('/x')</script></body>")},
        None,
        "uses fetch",
    ),
}


@pytest.mark.parametrize(("files", "entry", "message"), BREAKS.values(), ids=list(BREAKS))
def test_an_app_with_a_broken_rule_is_refused(
    tmp_path: Path, files: dict, entry: str | None, message: str
) -> None:
    make_app(tmp_path, **files)
    with pytest.raises(FormatError, match=re.escape(message)):
        check_app_files(entry or "app/index.html", tmp_path)


FORBIDDEN = {
    "fetch": "fetch('/x');",
    "XMLHttpRequest": "new XMLHttpRequest();",
    "WebSocket": "new WebSocket('wss://x');",
    "EventSource": "new EventSource('/x');",
    "Worker": "new Worker('w.js');",
    "localStorage": "localStorage.setItem('a', 'b');",
    "sessionStorage": "var s = sessionStorage;",
    "indexedDB": "indexedDB.open('x');",
    "document.cookie": "document.cookie = 'a=b';",
    "eval": "eval('1');",
    "new Function": "var f = new Function('return 1');",
}

GLOBAL_MEMBERS = {
    "fetch": "window.fetch('/x');",
    "localStorage": "self.localStorage.getItem('a');",
    "eval": "globalThis . eval('1');",
    "Worker": "var w = new window.Worker('w.js');",
    "indexedDB": "top.indexedDB.open('x');",
    "document.cookie": "window.document.cookie = 'a';",
}


def test_every_forbidden_name_is_on_the_list_the_format_gives() -> None:
    assert set(FORBIDDEN) == set(formatcheck.APP_FORBIDDEN)


@pytest.mark.parametrize("name", FORBIDDEN)
def test_a_script_that_uses_a_forbidden_name_is_refused(tmp_path: Path, name: str) -> None:
    make_app(tmp_path, **{"app/main.js": FORBIDDEN[name] + "\n"})
    with pytest.raises(FormatError, match=f"uses {re.escape(name)}"):
        check_app_files("app/index.html", tmp_path)


@pytest.mark.parametrize("name", GLOBAL_MEMBERS)
def test_a_forbidden_name_as_a_member_of_the_global_object_is_refused(
    tmp_path: Path, name: str
) -> None:
    make_app(tmp_path, **{"app/main.js": GLOBAL_MEMBERS[name] + "\n"})
    with pytest.raises(FormatError, match=f"uses {re.escape(name)}"):
        check_app_files("app/index.html", tmp_path)


def test_a_forbidden_name_is_found_however_it_is_spaced_and_not_inside_another_word(
    tmp_path: Path,
) -> None:
    make_app(tmp_path, **{"app/main.js": "var f = new   Function('x');\n"})
    with pytest.raises(FormatError, match="new Function"):
        check_app_files("app/index.html", tmp_path)
    make_app(tmp_path, **{"app/main.js": "document . cookie;\n"})
    with pytest.raises(FormatError, match=r"document\.cookie"):
        check_app_files("app/index.html", tmp_path)
    near = "var prefetch = evaluate; var myWorker; var fetched; var Functions; x.evalue = 1;\n"
    make_app(tmp_path, **{"app/main.js": near})
    check_app_files("app/index.html", tmp_path)


@pytest.mark.parametrize("end", ["</script\t\n bar>", "</SCRIPT >", "</script/>"])
def test_an_inline_script_is_checked_however_its_end_tag_is_written(
    tmp_path: Path, end: str
) -> None:
    page = INDEX.replace("</body>", f"<script>fetch('x');{end}</body>")
    make_app(tmp_path, **{"app/index.html": page})
    with pytest.raises(FormatError, match="an inline script: uses fetch"):
        check_app_files("app/index.html", tmp_path)


@pytest.mark.parametrize("end", ["</style\t\n bar>", "</STYLE >"])
def test_an_inline_style_is_checked_however_its_end_tag_is_written(
    tmp_path: Path, end: str
) -> None:
    page = INDEX.replace(
        "</head>", f"<style>body {{ background: url(https://x.example/a.png); }}{end}</head>"
    )
    make_app(tmp_path, **{"app/index.html": page})
    with pytest.raises(FormatError, match="a <style>"):
        check_app_files("app/index.html", tmp_path)


def test_a_data_url_and_a_fragment_are_allowed(tmp_path: Path) -> None:
    page = INDEX.replace(
        '<div id="root">', '<a href="#top">x</a><img src="data:image/gif;base64,R0">'
    )
    css = '@font-face { src: url("data:font/woff2;base64,AAAA"); } .a { fill: url(#g); }\n'
    make_app(tmp_path, **{"app/index.html": page, "app/app.css": css})
    check_app_files("app/index.html", tmp_path)


def test_the_inlined_page_is_at_most_512_kib_and_the_libraries_do_not_count(
    tmp_path: Path,
) -> None:
    entry = make_app(tmp_path)
    base = len(formatcheck.inline_app(entry, tmp_path).encode())
    room = MAX_APP_PAGE_BYTES - base
    # two bytes a letter: the bound is on bytes, not characters
    pad = "//" + "é" * ((room - 2) // 2) + "a" * ((room - 2) % 2)
    make_app(tmp_path, **{"app/main.js": FILES["app/main.js"] + pad})
    assert len(formatcheck.inline_app(entry, tmp_path).encode()) == MAX_APP_PAGE_BYTES
    check_app_files(entry, tmp_path)  # exactly 512 KiB passes
    make_app(tmp_path, **{"app/main.js": FILES["app/main.js"] + pad + "a"})
    with pytest.raises(FormatError, match="over 512 KiB"):
        check_app_files(entry, tmp_path)  # one byte more is refused


# --- the real app --------------------------------------------------------------------------


def sources() -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(APP.iterdir()) if p.is_file()}


def test_the_real_app_follows_the_rules_and_is_small() -> None:
    entry = MANIFEST["app"]["entry"]
    check_app_files(entry, REPO)
    size = len(formatcheck.inline_app(entry, REPO).encode())
    assert size < 150 * 1024, size  # the target for the page without the libraries


def test_the_app_builds_no_html_from_data_and_uses_no_viewport_height() -> None:
    for name, text in sources().items():
        assert "innerHTML" not in text and "outerHTML" not in text, name
        assert "dangerouslySetInnerHTML" not in text and "insertAdjacentHTML" not in text, name
        assert "document.write" not in text, name
        assert not re.search(r"\b\d*\.?\d+(vh|dvh|svh|lvh)\b", text), name


def test_the_app_uses_only_the_theme_properties_the_frame_sets_each_with_a_fallback() -> None:
    allowed = {
        "--fh-bg", "--fh-bg-secondary", "--fh-border", "--fh-divider", "--fh-text",
        "--fh-text-secondary", "--fh-primary", "--fh-error", "--fh-blue", "--fh-green",
        "--fh-grey", "--fh-orange", "--fh-red", "--fh-yellow", "--fh-font", "--fh-font-mono",
        "--fh-shadow",
    }  # fmt: skip
    seen = 0
    for name, text in sources().items():
        if name.endswith(".js"):  # a script reads each as v("--fh-x", "fallback")
            for m in re.finditer(r"""["'](--fh-[a-z-]+)["']""", text):
                seen += 1
                assert m.group(1) in allowed, (name, m.group(1))
                after = text[m.end() : m.end() + 80]
                assert re.match(r"""\s*,\s*["'][^"']+["']\s*\)""", after), (name, m.group(1))
        else:
            for m in re.finditer(r"var\((--fh-[a-z-]+)\s*([,)])", text):
                seen += 1
                assert m.group(1) in allowed, (name, m.group(1))
                assert m.group(2) == ",", f"{name}: var({m.group(1)}) has no fallback"
    assert seen > 20
    css = sources()["app.css"]
    own = set(re.findall(r"(?<![\w-])var\((--(?!fh-)[a-z0-9-]+)", css))
    defined = set(re.findall(r"^\s*(--(?!fh-)[a-z0-9-]+):", css, re.MULTILINE))
    assert own <= defined, own - defined


def test_the_limits_the_app_keeps_equal_the_declarations_of_the_manifest() -> None:
    queries = {q["name"]: q for q in MANIFEST["query"]}
    analysis = MANIFEST["analysis"][0]
    question = next(s for s in analysis["step"] if s["keep"] == analysis["question"])
    declared = {p["name"]: p for p in queries[question["query"]]["params"]}
    text = sources()["limits.js"]
    table = json.loads(re.search(r"PCA\.LIMITS = (\{.*?\n\});", text, re.DOTALL).group(1))
    assert set(table) == set(declared)
    for name, limit in table.items():
        assert declared[name]["type"] == "text"
        assert limit == {"max": declared[name]["max"], "nonempty": declared[name]["nonempty"]}


def test_the_actions_the_app_offers_are_declared() -> None:
    offered = set(re.findall(r'action\("([a-z0-9-]+)"', sources()["app.js"]))
    offered |= set(re.findall(r'indexOf\("([a-z0-9-]+)"\)', sources()["app.js"]))
    assert offered == {"open-investigation"}
    assert offered <= set(MANIFEST["app"]["actions"])
