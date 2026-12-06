"""The manifest rules of solution formats 1 and 2 (docs/solution-format.md) that need no engine.

`check_manifest` takes a parsed `facthory.toml` and raises `FormatError` (an `AssertionError`)
at the first rule it breaks. It checks what separates format 2 from format 1 and everything format
2 adds: the format-1 reserved names, table lineage, reads that resolve inside an analysis,
criteria, analysis cases, and the app. Rules that need DuckDB (a file's SQL, the cases run over
the samples) are checked in `test_format.py`. The helpers for parameters are shared with it.
"""

from __future__ import annotations

import datetime as dt
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent

NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
PARAM_NAME = NAME
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

MAX_QUERIES = 32
MAX_PARAMS = 16
MAX_READS = 16
MAX_TEXT_BYTES = 1024
MAX_ANALYSES = 8
MAX_ANALYSIS_STEPS = 16
MAX_APP_TABLES = 16
MAX_APP_SECTIONS = 16
MAX_APP_ACTIONS = 16
MAX_FILES = 128
MAX_APP_PAGE_BYTES = 512 * 1024
APP_LIBS = ("/lib/react.js", "/lib/charts.js")
APP_FORBIDDEN = (
    "fetch", "XMLHttpRequest", "WebSocket", "EventSource", "Worker", "localStorage",
    "sessionStorage", "indexedDB", "document.cookie", "eval", "new Function",
)  # fmt: skip
ACTION = re.compile(r"^[a-z][a-z0-9-]{0,63}$")

COLUMN_TYPES = {
    "VARCHAR", "BIGINT", "INTEGER", "DOUBLE", "DATE", "TIMESTAMP", "BOOLEAN", "VARCHAR[]",
}  # fmt: skip
PARAM_TYPES = {"text", "integer", "number", "date", "boolean"}
# in this order: a table is built from tables of its own stage or an earlier one
STAGES = ("raw", "extracted", "curated")
STEP_STAGES = ("curated", "result")
KEY_TYPES = {"VARCHAR", "BIGINT", "DATE"}

TOP_LEVEL_1 = {"solution", "offer", "guide", "table", "query", "story", "case", "job"}
TOP_LEVEL_2 = TOP_LEVEL_1 | {"app", "analysis"}
RESERVED_IN_1 = {"app", "analysis"}


class FormatError(AssertionError):
    """A rule of the format is broken."""


def require(condition: object, message: str) -> None:
    if not condition:
        raise FormatError(message)


def only_keys(entry: dict, required: set[str], optional: set[str], where: str) -> None:
    require(isinstance(entry, dict), f"{where}: must be a table")
    keys = set(entry)
    require(required <= keys, f"{where}: missing {sorted(required - keys)}")
    require(keys <= required | optional, f"{where}: unknown {sorted(keys - required - optional)}")


def inside_repo(relative: str, where: str, repo: Path = REPO) -> Path:
    """A manifest path is relative, forward-slashed and stays inside the repository."""
    require(isinstance(relative, str) and relative, where)
    require(not relative.startswith("/") and "\\" not in relative, f"{where}: {relative}")
    require(".." not in relative.split("/"), f"{where}: {relative}")
    path = repo / relative
    require(path.is_file(), f"{where}: {relative} does not exist")
    return path


# --- parameters ----------------------------------------------------------------------------


def check_value(param: dict, value: Any, where: str) -> None:
    """A value of a parameter obeys its type, `max` and `nonempty`."""
    kind = param["type"]
    if kind == "text":
        require(isinstance(value, str), f"{where}: must be a text")
        require(len(value.encode()) <= param["max"], f"{where}: longer than max")
        require(not (param.get("nonempty") and value.strip() == ""), f"{where}: blank")
    elif kind == "integer":
        require(
            isinstance(value, int) and not isinstance(value, bool), f"{where}: must be an integer"
        )
        require("max" not in param or value <= param["max"], f"{where}: above max")
    elif kind == "number":
        require(
            isinstance(value, int | float) and not isinstance(value, bool),
            f"{where}: must be a number",
        )
        require("max" not in param or value <= param["max"], f"{where}: above max")
    elif kind == "date":
        require(isinstance(value, str) and ISO_DATE.match(value), f"{where}: must be a date")
        dt.date.fromisoformat(value)
    else:
        require(isinstance(value, bool), f"{where}: must be true or false")


def check_param_entry(param: dict, where: str) -> None:
    where = f"{where} parameter {param.get('name')}"
    only_keys(param, {"name", "type"}, {"default", "optional", "nonempty", "max"}, where)
    require(PARAM_NAME.match(param["name"]) and param["type"] in PARAM_TYPES, where)
    optional = param.get("optional", False)
    require(isinstance(optional, bool) and isinstance(param.get("nonempty", False), bool), where)
    require("default" in param or optional, f"{where}: a default is required unless optional")
    if param.get("nonempty"):
        require(param["type"] == "text", f"{where}: nonempty is for text")
    if param["type"] == "text":
        require(0 < param["max"] <= MAX_TEXT_BYTES, f"{where}: a text needs max, at most 1024")
    elif param["type"] in ("integer", "number"):
        require(
            "max" not in param
            or (isinstance(param["max"], int | float) and not isinstance(param["max"], bool)),
            where,
        )
    else:
        require("max" not in param, f"{where}: max is for text, integer and number")
    if "default" in param:
        check_value(param, param["default"], where)


def bind(query: dict, given: dict[str, Any], where: str) -> dict[str, Any]:
    """The values to bind: defaults, then the given ones, each checked and typed for DuckDB."""
    declared = {p["name"]: p for p in query["params"]}
    unknown = set(given) - set(declared)
    require(not unknown, f"{where}: parameters {sorted(unknown)} are not declared")
    values: dict[str, Any] = {}
    for name, param in declared.items():
        if name in given:
            value = given[name]
        else:
            require("default" in param or param.get("optional"), f"{where}: {name} has no value")
            value = param.get("default")
        if value is not None:
            check_value(param, value, f"{where}.{name}")
            if param["type"] == "date":
                value = dt.date.fromisoformat(value)
            elif param["type"] == "number":
                value = float(value)
        else:
            require(param.get("optional"), f"{where}.{name} is null but not optional")
        values[name] = value
    return values


def declaration(param: dict) -> tuple:
    """A parameter's declaration, for comparing two: type, max, nonempty, optional, default."""
    return (
        param["type"],
        param.get("max"),
        param.get("nonempty", False),
        param.get("optional", False),
        param.get("default"),
    )


# --- analyses: criteria, steps and what they read --------------------------------------------


def question_step(analysis: dict) -> dict:
    return next(s for s in analysis["step"] if s["keep"] == analysis["question"])


def criteria_params(manifest: dict, analysis: dict) -> list[dict]:
    """The analysis's criteria: the declared parameters of the question's query."""
    queries = {q["name"]: q for q in manifest["query"]}
    return queries[question_step(analysis)["query"]]["params"]


def full_criteria(manifest: dict, analysis: dict, given: dict[str, Any]) -> dict[str, Any]:
    """The criteria with the question's defaults filled in for those a case does not give."""
    values = {p["name"]: p.get("default") for p in criteria_params(manifest, analysis)}
    return values | given


def step_given(manifest: dict, analysis: dict, step: dict, criteria: dict[str, Any]) -> dict:
    """The values a step's query is given: the criterion of the same name, else the step's own."""
    queries = {q["name"]: q for q in manifest["query"]}
    wanted = {p["name"] for p in queries[step["query"]]["params"]}
    given = {n: v for n, v in criteria.items() if n in wanted}
    return given | step.get("params", {})


def resolved_reads(analysis: dict, index: int, query: dict, table_names: set[str]) -> dict:
    """Each name a step's query reads: the keep of an earlier step if one has it, else a table."""
    earlier = {s["keep"] for s in analysis["step"][:index]}
    where = f"analysis {analysis['name']} step {index + 1} ({query['name']})"
    resolved = {}
    for name in query["reads"]:
        if name in earlier:
            resolved[name] = "keep"
        elif name in table_names:
            resolved[name] = "table"
        else:
            raise FormatError(f"{where}: read {name!r} resolves to no earlier step and no table")
    return resolved


def check_analyses(manifest: dict) -> None:
    analyses = manifest.get("analysis", [])
    require(len(analyses) <= MAX_ANALYSES, f"at most {MAX_ANALYSES} analyses")
    names = [a.get("name") for a in analyses]
    require(len(set(names)) == len(names), "analysis names are unique")
    tables = {t["name"]: t for t in manifest["table"]}
    queries = {q["name"]: q for q in manifest["query"]}
    for analysis in analyses:
        where = f"[[analysis]] {analysis.get('name')}"
        only_keys(analysis, {"name", "title", "question", "step"}, {"title_de"}, where)
        require(NAME.match(analysis["name"]), where)
        require(
            isinstance(analysis["title"], str) and analysis["title"].strip(),
            f"{where}: title must not be blank",
        )
        require(
            "title_de" not in analysis
            or (isinstance(analysis["title_de"], str) and analysis["title_de"].strip()),
            f"{where}: title_de must not be blank",
        )
        steps = analysis["step"]
        require(
            isinstance(steps, list) and 1 <= len(steps) <= MAX_ANALYSIS_STEPS,
            f"{where}: 1 to {MAX_ANALYSIS_STEPS} steps",
        )
        keeps: list[str] = []
        for number, step in enumerate(steps, start=1):
            at = f"{where} step {number}"
            only_keys(step, {"query", "keep", "stage"}, {"params"}, at)
            require(step["query"] in queries, f"{at}: query {step['query']!r} is not declared")
            require(
                isinstance(step["keep"], str) and NAME.match(step["keep"]),
                f"{at}: keep is not a valid name",
            )
            require(step["keep"] not in keeps, f"{at}: keep {step['keep']!r} is not unique")
            require(step["stage"] in STEP_STAGES, f"{at}: stage must be curated or result")
            require(isinstance(step.get("params", {}), dict), f"{at}: params")
            keeps.append(step["keep"])
            query = queries[step["query"]]
            if step["keep"] in tables:  # a kept table with a table's name has that table's columns
                want = [(c["name"], c["type"]) for c in tables[step["keep"]]["columns"]]
                got = [(c["name"], c["type"]) for c in query["columns"]]
                require(got == want, f"{at}: keep {step['keep']!r} must have the table's columns")
        require(analysis["question"] in keeps, f"{where}: question names no step's keep")
        criteria = {p["name"]: p for p in criteria_params(manifest, analysis)}
        for index, step in enumerate(steps):
            at = f"{where} step {index + 1}"
            query = queries[step["query"]]
            resolved_reads(analysis, index, query, set(tables))
            declared = {p["name"]: p for p in query["params"]}
            for name, param in declared.items():
                if name in criteria:
                    require(
                        declaration(param) == declaration(criteria[name]),
                        f"{at}: criterion {name!r} is declared differently in {query['name']}",
                    )
            for name, value in step.get("params", {}).items():
                require(name in declared, f"{at}: parameter {name!r} is not declared")
                require(
                    name not in criteria,
                    f"{at}: a step may not give a value for criterion {name!r}",
                )
                check_value(declared[name], value, f"{at}.{name}")


def analysis_uses(manifest: dict, query_name: str) -> list[dict]:
    return [
        a for a in manifest.get("analysis", []) if any(s["query"] == query_name for s in a["step"])
    ]


# --- lineage ---------------------------------------------------------------------------------


def check_lineage(manifest: dict) -> None:
    tables = {t["name"]: t for t in manifest["table"]}
    queries = {q["name"]: q for q in manifest["query"]}
    for table in tables.values():
        where = f"[[table]] {table['name']}"
        require(table["stage"] in STAGES, f"{where}: stage must be raw, extracted or curated")
        if table["stage"] == "raw":
            require("built_from" not in table, f"{where}: a raw table has no built_from")
            require("built_by" not in table, f"{where}: a raw table has no built_by")
            continue
        sources = table.get("built_from")
        require(isinstance(sources, list) and sources, f"{where}: built_from is required")
        require(all(isinstance(n, str) for n in sources), f"{where}: built_from holds names")
        require(len(set(sources)) == len(sources), f"{where}: built_from names a table twice")
        for source in sources:
            require(source in tables, f"{where}: built_from names {source!r}, which is no table")
            require(source != table["name"], f"{where}: built from itself")
            require(
                STAGES.index(tables[source]["stage"]) <= STAGES.index(table["stage"]),
                f"{where}: built_from names {source!r}, a {tables[source]['stage']} table, "
                f"which is a later stage than {table['stage']}",
            )
        if "built_by" in table:
            query = queries.get(table["built_by"])
            require(query is not None, f"{where}: built_by names no query")
            want = [(c["name"], c["type"]) for c in table["columns"]]
            got = [(c["name"], c["type"]) for c in query["columns"]]
            require(got == want, f"{where}: built_by {query['name']} answers other columns")
            require(
                set(query["reads"]) <= set(sources),
                f"{where}: built_by {query['name']} reads tables outside built_from",
            )
    state: dict[str, int] = {}

    def visit(name: str, path: list[str]) -> None:
        if state.get(name) == 2:
            return
        require(state.get(name) != 1, f"built_from has a cycle: {' -> '.join([*path, name])}")
        state[name] = 1
        for source in tables[name].get("built_from", []):
            visit(source, [*path, name])
        state[name] = 2

    for name in tables:
        visit(name, [])


# --- the app ---------------------------------------------------------------------------------


def keep_columns(manifest: dict, analysis: dict, keep: str) -> list[tuple[str, str]] | None:
    queries = {q["name"]: q for q in manifest["query"]}
    for step in analysis["step"]:
        if step["keep"] == keep:
            return [(c["name"], c["type"]) for c in queries[step["query"]]["columns"]]
    return None


def check_app(manifest: dict, repo: Path = REPO) -> None:
    app = manifest.get("app")
    if app is None:
        return
    only_keys(
        app, {"title", "analyses"}, {"title_de", "entry", "actions", "table", "section"}, "[app]"
    )
    require(isinstance(app["title"], str) and app["title"].strip(), "[app]: title")
    require(
        "title_de" not in app or (isinstance(app["title_de"], str) and app["title_de"].strip()),
        "[app]: title_de must not be blank",
    )
    analyses = {a["name"]: a for a in manifest.get("analysis", [])}
    listed = app["analyses"]
    require(isinstance(listed, list) and listed, "[app]: analyses needs at least one")
    require(len(set(listed)) == len(listed), "[app]: analyses names one twice")
    for name in listed:
        require(name in analyses, f"[app]: analysis {name!r} is not declared")
    if "entry" in app:
        check_app_files(app["entry"], repo)
    if "actions" in app:
        actions = app["actions"]
        require(isinstance(actions, list), "[app].actions must be a list")
        require(len(actions) <= MAX_APP_ACTIONS, f"[app].actions: at most {MAX_APP_ACTIONS} names")
        require(
            all(isinstance(a, str) and ACTION.match(a) for a in actions),
            f"[app].actions: each name matches {ACTION.pattern}",
        )
        require(len(set(actions)) == len(actions), "[app].actions names one twice")
    tables = app.get("table", [])
    require(len(tables) <= MAX_APP_TABLES, f"[app]: at most {MAX_APP_TABLES} tables")
    table_names = [t.get("name") for t in tables]
    require(len(set(table_names)) == len(table_names), "[[app.table]] names are unique")
    for table in tables:
        where = f"[[app.table]] {table.get('name')}"
        only_keys(table, {"name", "result"}, {"key"}, where)
        require(NAME.match(table["name"]), where)
        for n in listed:
            steps = [st for st in analyses[n]["step"] if st["keep"] == table["result"]]
            require(
                not steps or steps[0]["stage"] == "result",
                f"{where}: result {table['result']!r} must be kept by a step whose stage is "
                f"'result', not {steps[0]['stage'] if steps else None!r}",
            )
        shapes = {n: keep_columns(manifest, analyses[n], table["result"]) for n in listed}
        missing = [n for n, shape in shapes.items() if shape is None]
        require(not missing, f"{where}: result {table['result']!r} is kept by no step of {missing}")
        require(
            len({tuple(shape) for shape in shapes.values() if shape is not None}) == 1,
            f"{where}: analyses keep {table['result']!r} with different columns",
        )
        if "key" in table:
            columns = dict(shapes[listed[0]] or [])
            require(table["key"] in columns, f"{where}: key {table['key']!r} is no column")
            require(
                columns[table["key"]] in KEY_TYPES, f"{where}: key must be VARCHAR, BIGINT or DATE"
            )
    sections = app.get("section", [])
    require(len(sections) <= MAX_APP_SECTIONS, f"[app]: at most {MAX_APP_SECTIONS} sections")
    section_names = [s.get("name") for s in sections]
    require(len(set(section_names)) == len(section_names), "[[app.section]] names are unique")
    for section in sections:
        where = f"[[app.section]] {section.get('name')}"
        only_keys(section, {"name", "title", "reads"}, {"title_de"}, where)
        require(NAME.match(section["name"]), where)
        require(isinstance(section["title"], str) and section["title"].strip(), where)
        require(
            "title_de" not in section
            or (isinstance(section["title_de"], str) and section["title_de"].strip()),
            f"{where}: title_de must not be blank",
        )
        require(isinstance(section["reads"], list), f"{where}: reads")
        require(len(set(section["reads"])) == len(section["reads"]), f"{where}: reads one twice")
        for name in section["reads"]:
            require(name in table_names, f"{where}: reads {name!r}, which is no [[app.table]]")


# --- the app's files -------------------------------------------------------------------------


def app_path(entry: str, relative: str, where: str) -> str:
    """A path the entry names (relative, inside `app/`), returned as a path from the root."""
    require(isinstance(relative, str) and relative, where)
    require(
        not relative.startswith(("/", "#", "?")) and "\\" not in relative and "://" not in relative,
        f"{where}: {relative!r} must be a relative path inside app/",
    )
    require(not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", relative), f"{where}: {relative!r} is a URL")
    parts: list[str] = []
    for part in [*entry.split("/")[:-1], *relative.split("?")[0].split("#")[0].split("/")]:
        if part == "..":
            require(parts, f"{where}: {relative!r} leaves app/")
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    resolved = "/".join(parts)
    require(resolved.startswith("app/"), f"{where}: {relative!r} must stay inside app/")
    return resolved


class _Page(HTMLParser):
    """The tags of the entry document, with their attributes."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.tags: list[tuple[str, dict[str, str | None]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    handle_startendtag = handle_starttag


# An end tag as a browser reads it: the name, then white space or "/" and anything up to ">".
# A narrower pattern would leave a script the browser runs unchecked.
_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script(?:[\s/][^>]*)?>", re.IGNORECASE | re.DOTALL)
_LINK = re.compile(r"<link\b([^>]*?)/?>", re.IGNORECASE)
_STYLE = re.compile(r"<style\b[^>]*>(.*?)</style(?:[\s/][^>]*)?>", re.IGNORECASE | re.DOTALL)
_ATTR = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)))?""")
_IMPORT = (
    re.compile(r"(?<![\w$.])import\s*\("),
    re.compile(r"""(?<![\w$.])import\s*["']"""),
    re.compile(r"""(?<![\w$.])import\s*[\w${*][^;"'\n]*?from\s*["']"""),
    re.compile(r"""(?<![\w$.])export\s*[{*][^;"'\n]*?from\s*["']"""),
)
_CSS_URL = re.compile(r"""url\(\s*(["']?)(.*?)\1\s*\)""", re.IGNORECASE)


def _attrs(text: str) -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for m in _ATTR.finditer(text):
        found[m.group(1).lower()] = next((g for g in m.groups()[1:] if g is not None), None)
    return found


def forbidden_in(script: str) -> list[str]:
    """The names of APP_FORBIDDEN in a script, as a plain scan of its text: a name counts when it
    stands as a whole identifier or as a member of the global object (`window.fetch`, `self.`,
    `globalThis.`, `top.`, `parent.`), `new Function` with any white space between the words."""
    found = []
    for name in APP_FORBIDDEN:
        words = name.replace(".", r"\.").split(" ")
        pattern = r"\s+".join(words) + r"(?![\w$])"
        if name == "document.cookie":
            pattern = r"document\s*\.\s*cookie(?![\w$])"
        alone = r"(?<![\w$.])" + pattern  # not the end of a longer name or a member of something
        global_ = r"(?<![\w$.])(?:window|self|globalThis|top|parent)\s*\.\s*" + pattern
        if re.search(alone, script) or re.search(global_, script):
            found.append(name)
    return found


def _check_css(css: str, where: str) -> None:
    require(not re.search(r"@import\b", css, re.IGNORECASE), f"{where}: @import is not allowed")
    for m in _CSS_URL.finditer(css):
        target = m.group(2).strip()
        require(
            target.startswith(("data:", "#")),
            f"{where}: url({target!r}) must be a data: URL (no file, no address)",
        )
    require("</style" not in css.lower(), f"{where}: holds </style")


def _check_script(code: str, where: str) -> None:
    require("</script" not in code.lower(), f"{where}: holds </script")
    require(
        not any(pattern.search(code) for pattern in _IMPORT),
        f"{where}: an import is not followed: list every script in the entry",
    )
    names = forbidden_in(code)
    require(not names, f"{where}: uses {', '.join(names)}, which the platform refuses")


def app_files(entry: str, repo: Path = REPO) -> list[str]:
    """The entry and every file it names, as paths from the root, in the order named."""
    path = repo / entry
    html = path.read_text(encoding="utf-8")
    found = [entry]
    for m in _LINK.finditer(html):
        attrs = _attrs(m.group(1))
        href = attrs.get("href")
        if (attrs.get("rel") or "").lower() == "stylesheet" and href:
            found.append(app_path(entry, href, "link href"))
    for m in _SCRIPT.finditer(html):
        src = _attrs(m.group(1)).get("src")
        if src and src not in APP_LIBS:
            found.append(app_path(entry, src, "script src"))
    return list(dict.fromkeys(found))


def inline_app(entry: str, repo: Path = REPO) -> str:
    """The page the platform serves: the entry with each relative stylesheet and script written
    into it. The two `/lib/` scripts stay where they are, as references."""
    html = (repo / entry).read_text(encoding="utf-8")

    def script(m: re.Match[str]) -> str:
        attrs = _attrs(m.group(1))
        src = attrs.get("src")
        if not src or src in APP_LIBS:
            return m.group(0)
        code = (repo / app_path(entry, src, "script src")).read_text(encoding="utf-8")
        kept = " ".join(
            f'{k}="{v}"' if v is not None else k
            for k, v in attrs.items()
            if k not in ("src", "integrity", "crossorigin", "nonce")
        )
        return f"<script{' ' + kept if kept else ''}>{code}</script>"

    def link(m: re.Match[str]) -> str:
        attrs = _attrs(m.group(1))
        href = attrs.get("href")
        if (attrs.get("rel") or "").lower() != "stylesheet" or not href:
            return m.group(0)
        css = (repo / app_path(entry, href, "link href")).read_text(encoding="utf-8")
        return f"<style>{css}</style>"

    return _LINK.sub(link, _SCRIPT.sub(script, html))


def check_app_files(entry: str, repo: Path = REPO) -> None:
    """The rules for `[app].entry` and what it may reference (solution-format.md, "The app")."""
    where = "[app].entry"
    inside_repo(entry, where, repo)
    require(entry.startswith("app/") and entry.endswith(".html"), f"{where}: an .html file in app/")
    html = (repo / entry).read_text(encoding="utf-8")
    page = _Page()
    page.feed(html)
    for tag, attrs in page.tags:
        for name in attrs:
            require(not name.startswith("on"), f"{where}: <{tag}> has the event attribute {name}")
        if "style" in attrs:
            _check_css(attrs["style"] or "", f"{where}: a style attribute")
        if tag == "meta":
            require(
                (attrs.get("http-equiv") or "").lower() != "refresh",
                f"{where}: <meta http-equiv=refresh> is not allowed",
            )
        if tag == "script":
            kind = (attrs.get("type") or "").lower()
            require(kind != "importmap", f"{where}: an import map is not allowed")
            require(
                kind in ("", "text/javascript", "module"),
                f"{where}: script type {kind!r} is not allowed",
            )
            src = attrs.get("src")
            if src and src not in APP_LIBS:
                require(
                    src.endswith((".js", ".mjs")), f"{where}: script {src!r} must be a .js file"
                )
                path = app_path(entry, src, f"{where}: script src")
                inside_repo(path, f"{where}: script src", repo)
        elif tag == "link":
            href = attrs.get("href")
            if (attrs.get("rel") or "").lower() == "stylesheet":
                require(bool(href) and href.endswith(".css"), f"{where}: stylesheet is a .css file")
                path = app_path(entry, href, f"{where}: link href")
                inside_repo(path, f"{where}: link href", repo)
            else:
                require(
                    href is None or href.startswith("data:"),
                    f"{where}: a <link> that is no stylesheet must use a data: URL",
                )
        else:
            for name in ("src", "srcset", "poster", "action", "formaction", "href", "data"):
                value = attrs.get(name)
                require(
                    value is None or value.startswith(("data:", "#")),
                    f"{where}: <{tag} {name}> must be a data: URL or a #fragment, not {value!r}",
                )
    for m in _SCRIPT.finditer(html):
        attrs = _attrs(m.group(1))
        if attrs.get("src"):
            continue
        _check_script(m.group(2), f"{where}: an inline script")
    for m in _STYLE.finditer(html):
        _check_css(m.group(1), f"{where}: a <style>")
    for path in app_files(entry, repo)[1:]:
        text = (repo / path).read_text(encoding="utf-8")
        if path.endswith(".css"):
            _check_css(text, path)
        else:
            _check_script(text, path)
    size = len(inline_app(entry, repo).encode("utf-8"))
    require(size <= MAX_APP_PAGE_BYTES, f"{where}: the inlined page is {size} bytes, over 512 KiB")


def check_file_count(paths: list[str]) -> None:
    """A version has at most 128 files (the caps table)."""
    require(
        len(set(paths)) <= MAX_FILES, f"a version has {len(set(paths))} files, over {MAX_FILES}"
    )


# --- cases -----------------------------------------------------------------------------------


def check_cases(manifest: dict, fmt: int, repo: Path = REPO) -> None:
    queries = {q["name"]: q for q in manifest["query"]}
    analyses = {a["name"]: a for a in manifest.get("analysis", [])}
    tables = {t["name"] for t in manifest["table"]}
    cases = manifest.get("case", [])
    names = [c.get("name") for c in cases]
    require(len(set(names)) == len(names), "case names are unique")
    proved: set[str] = set()
    seen: dict[str, list[tuple]] = {name: [] for name in analyses}
    for case in cases:
        where = f"[[case]] {case.get('name')}"
        if "analysis" in case:
            require(fmt == 2, f"{where}: an analysis case is format 2")
            only_keys(case, {"name", "analysis", "criteria", "expected"}, set(), where)
            require("query" not in case and "params" not in case, where)
            require(case["analysis"] in analyses, f"{where}: analysis is not declared")
            analysis = analyses[case["analysis"]]
            criteria = {p["name"]: p for p in criteria_params(manifest, analysis)}
            require(isinstance(case["criteria"], dict), f"{where}: criteria must be a table")
            for name, value in case["criteria"].items():
                require(name in criteria, f"{where}: {name!r} is not a criterion")
                check_value(criteria[name], value, f"{where}.{name}")
            results = {s["keep"] for s in analysis["step"] if s["stage"] == "result"}
            require(isinstance(case["expected"], dict), f"{where}: expected must be a table")
            require(
                set(case["expected"]) == results,
                f"{where}: expected must name exactly the result steps {sorted(results)}",
            )
            for keep, path in case["expected"].items():
                require(
                    str(path).startswith("cases/") and str(path).endswith(".parquet"),
                    f"{where}.{keep}: expected must be a Parquet file under cases/",
                )
                inside_repo(path, f"{where}.{keep}", repo)
            effective = full_criteria(manifest, analysis, case["criteria"])
            seen[case["analysis"]].append(tuple(sorted(effective.items())))
        else:
            only_keys(case, {"name", "query", "params", "expected"}, set(), where)
            require(case["query"] in queries, f"{where}: query is not declared")
            require(
                str(case["expected"]).startswith("cases/")
                and str(case["expected"]).endswith(".parquet"),
                f"{where}: expected must be a Parquet file under cases/",
            )
            inside_repo(case["expected"], where, repo)
            query = queries[case["query"]]
            if fmt == 2:
                outside = [n for n in query["reads"] if n not in tables]
                require(not outside, f"{where}: {query['name']} reads {outside}, so no query case")
            bind(query, case["params"], where)
            proved.add(case["query"])
    for name, criteria_seen in seen.items():
        require(len(criteria_seen) >= 2, f"analysis {name}: at least two cases are needed")
        require(len(set(criteria_seen)) >= 2, f"analysis {name}: cases need different criteria")
    for query in queries.values():
        if fmt == 2 and any(n not in tables for n in query["reads"]):
            continue  # proved by the analysis cases that run it
        require(query["name"] in proved, f"query {query['name']} has no case")


# --- the whole manifest ----------------------------------------------------------------------


def check_manifest(manifest: dict, repo: Path = REPO) -> None:
    contract = manifest["solution"]["contract"]
    require(contract in ("1", "2"), f"contract must be '1' or '2', not {contract!r}")
    fmt = int(contract)
    if fmt == 1:
        reserved = RESERVED_IN_1 & set(manifest)
        require(not reserved, f"{sorted(reserved)} are reserved: a format-1 manifest has none")
    unknown = set(manifest) - (TOP_LEVEL_2 if fmt == 2 else TOP_LEVEL_1)
    require(not unknown, f"unknown tables {sorted(unknown)}")
    table_names = [t.get("name") for t in manifest["table"]]
    require(len(set(table_names)) == len(table_names), "[[table]] names are unique")
    query_names = [q.get("name") for q in manifest["query"]]
    require(len(set(query_names)) == len(query_names), "[[query]] names are unique")
    require(len(manifest["query"]) <= MAX_QUERIES, f"at most {MAX_QUERIES} queries")
    tables = {t["name"]: t for t in manifest["table"]}
    queries = manifest["query"]
    for table in tables.values():
        where = f"[[table]] {table['name']}"
        required = {"name", "sample", "synthetic", "licence", "columns"}
        only_keys(table, required | ({"stage"} if fmt == 2 else set()),
                  {"built_from", "built_by"} if fmt == 2 else set(), where)  # fmt: skip
    for query in queries:
        require(0 < len(query["reads"]) <= MAX_READS, f"{query['name']}: reads")
        require(
            len(set(query["reads"])) == len(query["reads"]), f"{query['name']}: reads one twice"
        )
        for name in query["reads"]:
            require(NAME.match(name), f"{query['name']}: read {name!r}")
            if fmt == 1:
                require(name in tables, f"{query['name']} reads {name!r}, which is no table")
    if fmt == 2:
        check_lineage(manifest)
        check_analyses(manifest)
        check_app(manifest, repo)
        for query in queries:
            outside = [n for n in query["reads"] if n not in tables]
            if not outside:
                continue
            require(
                analysis_uses(manifest, query["name"]),
                f"{query['name']} reads {outside}, so an analysis must use it",
            )
            require(
                any(
                    s["query"] == query["name"] and s["stage"] == "result"
                    for a in manifest["analysis"]
                    for s in a["step"]
                ),
                f"{query['name']} reads {outside}, so a result step must run it to be compared",
            )
            story = manifest.get("story", {})
            require(
                all(s["query"] != query["name"] for s in story.get("step", [])),
                f"{query['name']} reads {outside}, so it cannot be a story step",
            )
    check_cases(manifest, fmt, repo)
