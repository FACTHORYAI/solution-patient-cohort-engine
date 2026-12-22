"""The manifest rules of solution formats 1, 2 and 3 (docs/solution-format.md) that need no engine.

`check_manifest` takes a parsed `facthory.toml` and raises `FormatError` (an `AssertionError`)
at the first rule it breaks. It checks what separates format 2 from format 1 and everything format
2 adds: the format-1 reserved names, table lineage, reads that resolve inside an analysis,
criteria, analysis cases, and the app. Format 3 is format 2 plus the app's spec (`[app].spec`):
the second half of this module ports the platform's reader of it, the binding grammar
(`parse_binding`, `resolve_binding`) and the spec's rules (`check_spec`), and `tests/test_spec.py`
holds both to the grammar's shared vectors and to the reader's verdicts in
`tests/fixtures/spec_verdicts.json`. Rules that need DuckDB (a file's
SQL, the cases run over the samples) are checked in `test_format.py`. The helpers for parameters
are shared with it.
"""

from __future__ import annotations

import datetime as dt
import decimal
import json
import math
import re
import unicodedata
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
    """A rule of the format is broken. `key` names the key the reader refuses at, as the reader
    names it (`app.spec.blocks[3]`), where the port knows it; `reason` is the message alone."""

    def __init__(self, message: str, key: str | None = None) -> None:
        super().__init__(message if key is None else f"{key}: {message}")
        self.key = key
        self.reason = message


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


MAX_DECLARED_PATH = 256  # bytes: `declared::MAX_PATH`


def check_declared_path(text: Any, key: str, suffix: str, folder_kind: str) -> None:
    """A path a manifest names, as the reader checks it (`declared::check_path`, then the suffix
    and the folder `app/`): relative, written with `/`, no empty, `.` or `..` segment, at most 256
    bytes, no control character. The first rule it breaks is the refusal."""
    if not isinstance(text, str):
        raise _spec_error(key, "is not a string")
    if text == "":
        raise _spec_error(key, "is empty")
    if len(text.encode("utf-8")) > MAX_DECLARED_PATH:
        raise _spec_error(key, f"is longer than {MAX_DECLARED_PATH} bytes")
    if text.startswith("/"):
        raise _spec_error(key, f"{_debug(text)} starts with '/'")
    if "\\" in text:
        raise _spec_error(key, f"{_debug(text)} has a backslash: paths use '/'")
    if any(unicodedata.category(ch) == "Cc" for ch in text):
        raise _spec_error(key, f"{_debug(text)} has a control character")
    for segment in text.split("/"):
        if segment in ("", ".", ".."):
            raise _spec_error(
                key,
                f"{_debug(text)} has the segment {_debug(segment)}: no empty, '.' or '..' segments",
            )
    if not text.endswith(suffix):
        raise _spec_error(key, f"{_debug(text)} does not end with {suffix}")
    if not text.startswith("app/"):
        raise _spec_error(key, f"{_debug(text)} is not {folder_kind} file in app/")


def check_app_paths(app: dict) -> None:
    """`[app].entry` and `[app].spec` as the reader reads them (its `app()`): the entry first,
    then the spec's type, then the exclusivity, then the spec's path."""
    if "entry" in app:
        check_declared_path(app["entry"], "app.entry", ".html", "an .html")
    if "spec" in app:
        if not isinstance(app["spec"], str):
            raise _spec_error("app.spec", "is not a string")
        if "entry" in app:
            raise _spec_error(
                "app.spec", "a spec and an entry are exclusive: an app is one or the other"
            )
        check_declared_path(app["spec"], "app.spec", ".json", "a .json")


def check_app(manifest: dict, repo: Path = REPO) -> None:
    app = manifest.get("app")
    if app is None:
        return
    if "spec" in app and manifest["solution"]["contract"] != "3":
        raise SpecError(
            "app.spec", "is reserved for format 3: a format-2 manifest does not contain it"
        )
    only_keys(
        app,
        {"title", "analyses"},
        {"title_de", "entry", "spec", "actions", "table", "section"},
        "[app]",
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
    check_app_paths(app)
    if "entry" in app and "spec" not in app:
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
    if "spec" in app:  # last: the spec is read against the tables and sections checked above
        check_app_spec(manifest, repo)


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
    if entry and not (repo / entry).is_file() and not entry.startswith("/"):
        raise _spec_error("app.entry", f"names {entry}, which is not among the files")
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


# --- JSON as the platform's reader reads it ------------------------------------------------------
#
# The binding grammar and the app's spec below are ports of the platform's Rust reader: its
# binding parser (`parse`, `parse_str`, `resolve`), its spec rules and its app's checks, which
# read JSON through `serde_json`. Python's `json` differs from it in four places, closed here: a
# key given twice (the spec refuses it, a binding keeps the last), a whole number past 64 bits or
# `-0` (a float in `serde_json`), a lone surrogate escape (refused), and nesting (refused from the
# 128th level; Python's own limit is far higher). A number is `int` where `serde_json` has an
# integer of 64 bits and `float` otherwise.


class JsonError(ValueError):
    """A text the reader does not take as JSON."""


MAX_JSON_DEPTH = 127  # serde_json refuses the 128th level of arrays and objects
_NESTING = re.compile(r'"(?:[^"\\]|\\.)*"|[\[\]{}]', re.DOTALL)
_SURROGATE = re.compile("[\ud800-\udfff]")


def _depth_ok(text: str) -> bool:
    depth = 0
    for match in _NESTING.finditer(text):
        token = match.group()
        if token in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                return False
        elif token in "]}":
            depth -= 1
    return True


def _json_int(text: str) -> int | float:
    if text == "-0":
        return -0.0
    if len(text) <= 25:
        value = int(text)
        if -(2**63) <= value <= 2**64 - 1:
            return value
    return _json_float(text)


def _json_float(text: str) -> float:
    value = float(text)
    if math.isinf(value):
        raise JsonError("a number out of range")
    return value


def _json_constant(name: str) -> float:
    raise JsonError(f"{name} is no JSON number")


def _json_unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise JsonError(f"the key {key!r} is given twice in one object")
        out[key] = value
    return out


def _has_surrogate(value: Any) -> bool:
    if isinstance(value, str):
        return bool(_SURROGATE.search(value))
    if isinstance(value, list):
        return any(_has_surrogate(item) for item in value)
    if isinstance(value, dict):
        return any(_has_surrogate(key) or _has_surrogate(item) for key, item in value.items())
    return False


def load_json(text: str, *, unique_keys: bool = False) -> Any:
    """`text` as `serde_json` reads it into a `Value`; with `unique_keys`, as the spec's
    `Strict` does."""
    if not _depth_ok(text):
        raise JsonError("nested deeper than 127 levels")
    decoder = json.JSONDecoder(
        parse_int=_json_int,
        parse_float=_json_float,
        parse_constant=_json_constant,
        object_pairs_hook=_json_unique if unique_keys else None,
    )
    try:
        value = decoder.decode(text)
    except (ValueError, RecursionError) as why:
        raise JsonError(str(why)) from why
    if _has_surrogate(value):
        raise JsonError("a lone surrogate")
    return value


def _float_spelling(number: float) -> str:
    """A float as `serde_json` writes it (the shortest digits that read back): plain decimal with
    a `.0` when the decimal exponent is -5 to 15, else a mantissa, `e`, and the exponent with its
    sign (`1e+21`, `1e-6`). Measured against the reader's own output in
    `tests/fixtures/float_spellings.json`."""
    if number == 0:
        return "-0.0" if math.copysign(1.0, number) < 0 else "0.0"
    shortest = decimal.Decimal(repr(number))
    if -5 <= shortest.adjusted() <= 15:
        plain = format(shortest, "f")
        return plain if "." in plain else plain + ".0"
    return format(shortest, "e")


def _compact(value: Any) -> str:
    """`serde_json::to_vec` as text (a float's spelling differs from ryu's at the far edges)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _float_spelling(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(_compact(item) for item in value) + "]"
    return "{" + ",".join(f"{_compact(k)}:{_compact(v)}" for k, v in value.items()) + "}"


def compact_size(value: Any) -> int:
    return len(_compact(value).encode("utf-8"))


def _debug(text: str) -> str:
    """A text as Rust's `{:?}` writes it, which the refusals quote."""
    out = []
    for ch in text:
        if ch in '"\\':
            out.append("\\" + ch)
        elif ch in "\n\r\t":
            out.append({"\n": "\\n", "\r": "\\r", "\t": "\\t"}[ch])
        elif ch == "\0":
            out.append("\\0")
        elif ch.isprintable() or ch == " ":
            out.append(ch)
        else:
            out.append(f"\\u{{{ord(ch):x}}}")
    return '"' + "".join(out) + '"'


# --- the binding grammar, version 1 (a port of the platform's reader) ---------------------------

BINDING_VERSION = 1
BINDING_MAX_BYTES = 4096
BINDING_MAX_RAW_BYTES = 16 * 1024
BINDING_MAX_COLUMNS = 20
BINDING_MAX_CONDITIONS = 8
BINDING_MAX_IN = 50
BINDING_MAX_TEXT = 200
BINDING_MAX_MEASURES = 8
BINDING_MAX_GROUPS = 8
BINDING_MAX_SORT = 8
BINDING_MAX_WILDCARDS = 8
BINDING_MAX_EXACT = 1 << 53
BINDING_MAX_NUMBER_CHARS = 40
BINDING_MAX_ROWS = 5_000
BINDING_MAX_CELLS = 50_000
BINDING_MAX_DATABASE_ROWS = 2_000

OPS = ("=", "!=", "<", "<=", ">", ">=", "in", "between", "is_null", "like")
FUNCS = ("sum", "avg", "min", "max", "median", "count", "count_distinct")
GRAINS = ("day", "week", "month", "quarter", "year")
KINDS = ("number", "text", "boolean", "date", "timestamp", "other")


class BindingRefusal(Exception):  # noqa: N818 - the Rust type is `Refusal`
    """A refused binding: where (`where[2].value`; empty for the whole), a code and a reason."""

    def __init__(self, path: str, code: str, reason: str) -> None:
        super().__init__(f"{path}: {reason}" if path else reason)
        self.path = path
        self.code = code
        self.reason = reason


def _refuse(path: str, code: str, reason: str) -> BindingRefusal:
    return BindingRefusal(path, code, reason)


def _shown(text: str) -> str:
    out = text[:40] + ("…" if len(text) > 40 else "")
    return _debug(out)


def _join(path: str, key: str) -> str:
    return key if not path else f"{path}.{key}"


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _object(value: Any, path: str, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _refuse(path, "wrong_type", f"{what} is an object")
    return value


def _only(mapping: dict[str, Any], allowed: tuple[str, ...] | list[str], path: str) -> None:
    unknown = sorted(key for key in mapping if key not in allowed)
    if unknown:
        raise _refuse(
            _join(path, unknown[0]),
            "unknown_field",
            f"{_shown(unknown[0])} is not a field here; the fields are {', '.join(allowed)}",
        )


def _text(value: Any, path: str, what: str) -> str:
    if not isinstance(value, str):
        raise _refuse(path, "wrong_type", f"{what} is a text")
    if len(value) > BINDING_MAX_TEXT:
        raise _refuse(path, "too_long", f"{what} is at most {BINDING_MAX_TEXT} characters")
    if "\0" in value:
        raise _refuse(path, "bad_text", f"{what} holds a character a text cannot")
    return value


def _required(mapping: dict[str, Any], key: str, path: str) -> Any:
    if key not in mapping:
        raise _refuse(_join(path, key), "missing_field", f"{key} is missing")
    return mapping[key]


def _names(value: Any, path: str, most: int, what: str, seen: set[str]) -> list[str]:
    if not isinstance(value, list):
        raise _refuse(path, "wrong_type", f"{what} is a list of column names")
    if not value:
        raise _refuse(path, "empty", f"{what} names at least one column")
    if len(value) > most:
        raise _refuse(path, "too_many", f"{what} names at most {most} columns")
    out = []
    for i, item in enumerate(value):
        at = f"{path}[{i}]"
        name = _text(item, at, "a column name")
        if name in seen:
            raise _refuse(at, "duplicate", f"{_shown(name)} is named twice")
        seen.add(name)
        out.append(name)
    return out


def _rust_number(number: float) -> str:
    """A number as the reader writes it in a refusal (`semantic::number`): an integer below 10^15
    with no `.0`, else the shortest digits without an exponent."""
    if number.is_integer() and abs(number) < 1e15:
        return str(int(number))
    return format(decimal.Decimal(repr(number)).normalize(), "f")


def _rust_display(number: float) -> str:
    """`format!("{f}")` of an `f64`: the shortest digits that read back, never an exponent."""
    return format(decimal.Decimal(repr(number)), "f")


def _number_of(number: Any, path: str) -> float:
    def too_big() -> BindingRefusal:
        return _refuse(
            path,
            "value_not_for_kind",
            f"a number is at most {BINDING_MAX_EXACT} in size, either way",
        )

    if isinstance(number, int):
        if abs(number) > BINDING_MAX_EXACT:
            raise too_big()
        return float(number)
    if abs(number) > BINDING_MAX_EXACT:
        raise too_big()
    if number != int(number) and len(_rust_display(number)) > BINDING_MAX_NUMBER_CHARS:
        raise _refuse(
            path,
            "value_not_for_kind",
            f"a number with a fraction is at most {BINDING_MAX_NUMBER_CHARS} characters written "
            "out",
        )
    return 0.0 if number == 0 else number


def _scalar(value: Any, path: str) -> tuple[str, Any]:
    if isinstance(value, bool):
        return ("boolean", value)
    if _is_number(value):
        return ("number", _number_of(value, path))
    if isinstance(value, str):
        return ("text", _text(value, path, "a value"))
    raise _refuse(path, "wrong_type", "a value is a number, a text, true or false")


def _valid_param_name(name: str) -> bool:
    return bool(re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name))


def _condition(index: int, value: Any, param_seen: list[bool]) -> dict[str, Any]:
    path = f"where[{index}]"
    mapping = _object(value, path, "a condition")
    _only(mapping, ["column", "op", "value"], path)
    column = _text(_required(mapping, "column", path), _join(path, "column"), "a column name")
    op_at = _join(path, "op")
    op = _text(_required(mapping, "op", path), op_at, "an operator")
    if op not in OPS:
        raise _refuse(
            op_at,
            "unknown_op",
            f"{_shown(op)} is no operator; they are = != < <= > >= in between is_null like",
        )
    at = _join(path, "value")
    has_value = "value" in mapping
    operand = mapping.get("value")
    if op == "is_null":
        if has_value:
            raise _refuse(at, "value_not_allowed", "is_null takes no value")
        return {"column": column, "op": op, "operand": ("none", None)}
    if not has_value:
        raise _refuse(at, "missing_field", "value is missing")
    if isinstance(operand, dict):
        _only(operand, ["param"], at)
        name = _text(_required(operand, "param", at), _join(at, "param"), "a name")
        if op in ("in", "between"):
            raise _refuse(at, "param_not_allowed", f"{op} takes values, not a reader's parameter")
        if not _valid_param_name(name):
            raise _refuse(
                _join(at, "param"),
                "bad_param_name",
                "a parameter's name is a lowercase letter, then lowercase letters, digits and "
                "underscores",
            )
        if param_seen[0]:
            raise _refuse(
                at,
                "param_twice",
                "one condition of a binding may take the reader's parameter, and an earlier one "
                "does",
            )
        param_seen[0] = True
        return {"column": column, "op": op, "operand": ("param", name)}
    if op == "in":
        if not isinstance(operand, list):
            raise _refuse(at, "wrong_type", "in takes a list of values")
        if not operand:
            raise _refuse(at, "empty", "in takes at least one value")
        if len(operand) > BINDING_MAX_IN:
            raise _refuse(at, "too_many", f"in takes at most {BINDING_MAX_IN} values")
        many = [_scalar(item, f"{at}[{j}]") for j, item in enumerate(operand)]
        return {"column": column, "op": op, "operand": ("many", many)}
    if op == "between":
        if not (isinstance(operand, list) and len(operand) == 2):
            raise _refuse(at, "wrong_type", "between takes a list of two values")
        many = [_scalar(item, f"{at}[{j}]") for j, item in enumerate(operand)]
        return {"column": column, "op": op, "operand": ("many", many)}
    if isinstance(operand, list):
        raise _refuse(at, "wrong_type", f"{op} takes one value")
    return {"column": column, "op": op, "operand": ("one", _scalar(operand, at))}


def _source(value: Any) -> dict[str, str]:
    mapping = _object(value, "source", "source")
    kind = _text(_required(mapping, "kind", "source"), "source.kind", "kind")

    def field(key: str) -> str:
        at = f"source.{key}"
        text = _text(_required(mapping, key, "source"), at, key)
        if not text:
            raise _refuse(at, "empty", f"{key} is not empty")
        return text

    if kind in ("table", "view"):
        _only(mapping, ["kind", "id"], "source")
        return {"kind": kind, "id": field("id")}
    if kind == "database":
        _only(mapping, ["kind", "workspace", "page", "block"], "source")
        return {
            "kind": kind,
            "workspace": field("workspace"),
            "page": field("page"),
            "block": field("block"),
        }
    raise _refuse(
        "source.kind",
        "unknown_kind",
        f"{_shown(kind)} is no kind of source; they are table, view and database",
    )


def _measures_select(mapping: dict[str, Any], measures: Any) -> dict[str, Any]:
    if not isinstance(measures, list):
        raise _refuse("measures", "wrong_type", "measures is a list of measures")
    if not measures:
        raise _refuse("measures", "empty", "a binding has at least one measure")
    if len(measures) > BINDING_MAX_MEASURES:
        raise _refuse(
            "measures", "too_many", f"a binding has at most {BINDING_MAX_MEASURES} measures"
        )
    taken: set[str] = set()
    grain = None
    if "grain" in mapping:
        spec = _object(mapping["grain"], "grain", "grain")
        _only(spec, ["column", "by"], "grain")
        column = _text(_required(spec, "column", "grain"), "grain.column", "a column name")
        by = _text(_required(spec, "by", "grain"), "grain.by", "a grain")
        if by not in GRAINS:
            raise _refuse(
                "grain.by",
                "unknown_grain",
                f"{_shown(by)} is no grain; they are day, week, month, quarter and year",
            )
        taken.add(by)
        grain = {"column": column, "by": by}
    group: list[str] = []
    if "group" in mapping:
        group = _names(mapping["group"], "group", BINDING_MAX_GROUPS, "group", taken)
    out = []
    for i, item in enumerate(measures):
        path = f"measures[{i}]"
        measure = _object(item, path, "a measure")
        _only(measure, ["fn", "column", "as"], path)
        func = _text(_required(measure, "fn", path), _join(path, "fn"), "fn")
        if func not in FUNCS:
            raise _refuse(
                _join(path, "fn"),
                "unknown_measure",
                f"{_shown(func)} is no measure; they are sum, avg, min, max, median, count and "
                "count_distinct",
            )
        column = None
        if "column" in measure:
            column = _text(measure["column"], _join(path, "column"), "a column name")
        elif func != "count":
            raise _refuse(_join(path, "column"), "missing_field", f"{func} needs a column")
        if "as" in measure:
            name_at = _join(path, "as")
            name = _text(measure["as"], name_at, "a name")
            if not name:
                raise _refuse(name_at, "empty", "a name is not empty")
            if any(unicodedata.category(ch) == "Cc" for ch in name):
                raise _refuse(name_at, "bad_text", "a name holds a control character")
        else:
            name_at = path
            name = f"{func}_{column}" if column is not None else func
        if name in taken:
            raise _refuse(name_at, "duplicate", f"{_shown(name)} is already a column of the answer")
        taken.add(name)
        out.append({"fn": func, "column": column, "name": name})
    return {"measures": out, "group": group, "grain": grain}


def parse_binding(value: Any) -> dict[str, Any]:
    """The binding's JSON checked for its shape alone (the reader's `parse`)."""
    if compact_size(value) > BINDING_MAX_BYTES:
        raise _refuse("", "too_large", f"a binding is at most {BINDING_MAX_BYTES} bytes")
    mapping = _object(value, "", "a binding")
    _only(
        mapping,
        ["v", "source", "columns", "measures", "group", "grain", "where", "sort", "limit"],
        "",
    )
    version = _required(mapping, "v", "")
    if _is_number(version):
        if float(version) != float(BINDING_VERSION):
            raise _refuse(
                "v", "unsupported_version", f"this release reads version {BINDING_VERSION}"
            )
    else:
        raise _refuse("v", "wrong_type", "v is a number")
    source = _source(_required(mapping, "source", ""))
    if "columns" in mapping and "measures" in mapping:
        raise _refuse(
            "measures", "columns_or_measures", "a binding has columns or measures, not both"
        )
    if "columns" not in mapping and "measures" not in mapping:
        raise _refuse("", "columns_or_measures", "a binding has columns or measures")
    if "columns" in mapping:
        for key in ("group", "grain"):
            if key in mapping:
                raise _refuse(key, "needs_measures", f"{key} goes with measures")
        select: dict[str, Any] = {
            "columns": _names(mapping["columns"], "columns", BINDING_MAX_COLUMNS, "columns", set())
        }
    else:
        select = _measures_select(mapping, mapping["measures"])
    conditions = []
    if "where" in mapping:
        items = mapping["where"]
        if not isinstance(items, list):
            raise _refuse("where", "wrong_type", "where is a list of conditions")
        if len(items) > BINDING_MAX_CONDITIONS:
            raise _refuse(
                "where", "too_many", f"where has at most {BINDING_MAX_CONDITIONS} conditions"
            )
        param_seen = [False]
        conditions = [_condition(i, item, param_seen) for i, item in enumerate(items)]
    sort = []
    if "sort" in mapping:
        items = mapping["sort"]
        if not isinstance(items, list):
            raise _refuse("sort", "wrong_type", "sort is a list of {by, desc}")
        if len(items) > BINDING_MAX_SORT:
            raise _refuse("sort", "too_many", f"sort has at most {BINDING_MAX_SORT} keys")
        for i, item in enumerate(items):
            path = f"sort[{i}]"
            key = _object(item, path, "a sort key")
            _only(key, ["by", "desc"], path)
            by = _text(_required(key, "by", path), _join(path, "by"), "a column name")
            desc = key.get("desc", False)
            if not isinstance(desc, bool):
                raise _refuse(_join(path, "desc"), "wrong_type", "desc is true or false")
            sort.append({"by": by, "desc": desc})
    if "columns" in select:
        outputs = len(select["columns"])
    else:
        outputs = len(select["measures"]) + len(select["group"]) + (1 if select["grain"] else 0)
    rows_most = BINDING_MAX_DATABASE_ROWS if source["kind"] == "database" else BINDING_MAX_ROWS
    limit = None
    if "limit" in mapping:
        n = mapping["limit"]
        if not (isinstance(n, int) and not isinstance(n, bool) and n >= 1):
            raise _refuse("limit", "wrong_type", "limit is a whole number from 1")
        if n > rows_most:
            raise _refuse("limit", "limit_too_high", f"an answer holds at most {rows_most} rows")
        if n * outputs > BINDING_MAX_CELLS:
            raise _refuse(
                "limit",
                "too_many_cells",
                f"{n} rows of {outputs} columns are over the {BINDING_MAX_CELLS} cells an answer "
                "holds",
            )
        limit = n
    return {
        "source": source,
        "select": select,
        "conditions": conditions,
        "sort": sort,
        "limit": limit,
    }


def parse_binding_text(text: str) -> dict[str, Any]:
    """The reader's `parse_str`: the raw text's size first, then JSON, then the shape."""
    if len(text.encode("utf-8")) > BINDING_MAX_RAW_BYTES:
        raise _refuse("", "too_large", f"a binding's text is at most {BINDING_MAX_RAW_BYTES} bytes")
    try:
        value = load_json(text)
    except JsonError:
        raise _refuse("", "wrong_type", "a binding is JSON") from None
    return parse_binding(value)


# The resolution against a source's columns, each `(name, kind)` with a kind of `KINDS`.


def _kind_word(kind: str) -> str:
    return "time" if kind == "timestamp" else kind


def _ops_of(kind: str) -> str:
    return {
        "number": "= != < <= > >= in between is_null",
        "date": "= != < <= > >= in between is_null",
        "timestamp": "= != < <= > >= in between is_null",
        "text": "= != in like is_null",
        "boolean": "= != is_null",
        "other": "is_null",
    }[kind]


def _op_fits(op: str, kind: str) -> bool:
    if op == "is_null":
        return True
    if op in ("=", "!="):
        return kind != "other"
    if op == "in":
        return kind in ("number", "text", "date", "timestamp")
    if op in ("<", "<=", ">", ">=", "between"):
        return kind in ("number", "date", "timestamp")
    return kind == "text"  # like


def _func_fits(func: str, kind: str) -> bool:
    if func in ("sum", "avg", "median"):
        return kind == "number"
    if func in ("min", "max", "count_distinct"):
        return kind != "other"
    return True


def date_days(text: str) -> bool:
    """Whether `text` is a real date as `YYYY-MM-DD` (years 1 to 9999)."""
    if not (text.isascii() and len(text) == 10 and text[4] == "-" and text[7] == "-"):
        return False
    parts = (text[0:4], text[5:7], text[8:10])
    if not all(part.isdigit() for part in parts):
        return False
    year, month, day = (int(part) for part in parts)
    leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
    longest = {2: 29 if leap else 28, 4: 30, 6: 30, 9: 30, 11: 30}.get(month, 31)
    return year >= 1 and 1 <= month <= 12 and 1 <= day <= longest


def _valid_timestamp(text: str) -> bool:
    if not text.isascii():
        return False
    if len(text) == 10:
        return date_days(text)
    if len(text) != 19 or not date_days(text[:10]):
        return False

    def two(at: int, most: int) -> bool:
        pair = text[at : at + 2]
        return pair.isdigit() and int(pair) <= most

    return (
        text[10] == "T"
        and text[13] == ":"
        and text[16] == ":"
        and two(11, 23)
        and two(14, 59)
        and two(17, 59)
    )


def _lit(value: tuple[str, Any], kind: str, column: str, path: str) -> None:
    """Whether a value (a `_scalar`) fits a column of `kind`, as `lit` has it; else refuses."""
    shape, content = value
    fits = (
        (shape == "number" and kind == "number")
        or (shape == "text" and kind == "text")
        or (shape == "boolean" and kind == "boolean")
        or (
            shape == "text"
            and kind == "date"
            and len(content.encode("utf-8")) == 10
            and date_days(content)
        )
        or (shape == "text" and kind == "timestamp" and _valid_timestamp(content))
    )
    if fits:
        return
    hint = {
        "date": " (a value is a date as YYYY-MM-DD)",
        "timestamp": " (a value is a date or a time as YYYY-MM-DDTHH:MM:SS)",
    }.get(kind, "")
    if shape == "text":
        shown = _shown(content)
    elif shape == "number":
        shown = _rust_number(content)
    else:
        shown = str(content).lower()
    raise _refuse(
        path,
        "value_not_for_kind",
        f"{_shown(column)} is a {_kind_word(kind)} column{hint}; {shown} does not fit it, and is "
        "not turned into one that does",
    )


def _unknown_column(name: str, columns: list[tuple[str, str]], path: str) -> BindingRefusal:
    listed = [_shown(n) for n, _kind in columns[:20]]
    if len(columns) > 20:
        listed.append("…")
    return _refuse(
        path,
        "unknown_column",
        f"{_shown(name)} is not a column of the source; its columns are {', '.join(listed)}",
    )


def resolve_binding(binding: dict[str, Any], columns: list[tuple[str, str]]) -> dict[str, Any]:
    """The reader's `resolve`: the columns, operators, measures, grains and values fit.

    Gives the answer's `outputs` (`(name, kind)` in order), the reader's one `param` (a dict with
    `name`, `column`, `kind` and `op`, or None) and the `limit`.
    """
    kinds = dict(columns)

    def kind_of(name: str, path: str) -> str:
        if name not in kinds:
            raise _unknown_column(name, columns, path)
        return kinds[name]

    outputs: list[tuple[str, str]] = []
    select = binding["select"]
    if "columns" in select:
        for i, name in enumerate(select["columns"]):
            outputs.append((name, kind_of(name, f"columns[{i}]")))
    else:
        grain = select["grain"]
        if grain:
            kind = kind_of(grain["column"], "grain.column")
            if kind not in ("date", "timestamp"):
                raise _refuse(
                    "grain.column",
                    "grain_not_for_kind",
                    f"a grain needs a date or time column; {_shown(grain['column'])} is a "
                    f"{_kind_word(kind)} column",
                )
            outputs.append((grain["by"], "date"))
        for i, name in enumerate(select["group"]):
            outputs.append((name, kind_of(name, f"group[{i}]")))
        for i, measure in enumerate(select["measures"]):
            kind = None
            if measure["column"] is not None:
                at = f"measures[{i}].column"
                kind = kind_of(measure["column"], at)
                if not _func_fits(measure["fn"], kind):
                    raise _refuse(
                        at,
                        "measure_not_for_kind",
                        f"{measure['fn']} does not take a {_kind_word(kind)} column "
                        f"({_shown(measure['column'])})",
                    )
            out = kind if measure["fn"] in ("min", "max") and kind is not None else "number"
            outputs.append((measure["name"], out))
    param = None
    for i, condition in enumerate(binding["conditions"]):
        kind = kind_of(condition["column"], f"where[{i}].column")
        op = condition["op"]
        if not _op_fits(op, kind):
            raise _refuse(
                f"where[{i}].op",
                "op_not_for_kind",
                f"{op} does not fit {_shown(condition['column'])}, a {_kind_word(kind)} column; "
                f"its operators are {_ops_of(kind)}",
            )
        at = f"where[{i}].value"
        shape, operand = condition["operand"]
        if shape == "one":
            _lit(operand, kind, condition["column"], at)
            if (
                op == "like"
                and operand[1].count("%") + operand[1].count("_") > BINDING_MAX_WILDCARDS
            ):
                raise _refuse(
                    at,
                    "too_many_wildcards",
                    f"a like pattern holds at most {BINDING_MAX_WILDCARDS} of % and _",
                )
        elif shape == "many":
            for j, item in enumerate(operand):
                _lit(item, kind, condition["column"], f"{at}[{j}]")
        elif shape == "param":
            param = {"name": operand, "column": condition["column"], "kind": kind, "op": op}
    names = [name for name, _kind in outputs]
    for i, key in enumerate(binding["sort"]):
        if key["by"] not in names:
            listed = ", ".join(_shown(name) for name in names)
            raise _refuse(
                f"sort[{i}].by",
                "unknown_output",
                f"{_shown(key['by'])} is not a column of the answer; its columns are {listed}",
            )
    rows_most = (
        BINDING_MAX_DATABASE_ROWS if binding["source"]["kind"] == "database" else BINDING_MAX_ROWS
    )
    limit = binding["limit"]
    if limit is None:
        limit = min(rows_most, BINDING_MAX_CELLS // max(len(outputs), 1))
    return {"outputs": outputs, "param": param, "limit": limit}


def check_binding(value: Any, columns: list[tuple[str, str]]) -> dict[str, Any]:
    return resolve_binding(parse_binding(value), columns)


# --- the app's spec, contract "3" (a port of the platform's spec rules) ----------------------

MAX_APP_SPEC_BYTES = 512 * 1024
MAX_APP_SPEC_BLOCKS = 32
MAX_APP_BLOCK_BYTES = 64 * 1024

DECLARED_KINDS = {
    "BIGINT": "number",
    "INTEGER": "number",
    "DOUBLE": "number",
    "DATE": "date",
    "TIMESTAMP": "timestamp",
    "BOOLEAN": "boolean",
    "VARCHAR": "text",
}


def declared_kind(declared: str) -> str:
    """A declared column type as a binding's kind: a list, which the grammar has no kind for, is
    "other"."""
    return DECLARED_KINDS.get(declared, "other")


# A value of a column of kind `from`, as an answer writes it, against a slot over a column of kind
# `slot` (`lit`'s rule): a text slot takes any text, so a date and a time feed it; a date feeds a
# time slot; a text feeds neither a date nor a time slot; a number, a boolean and a text are never
# turned into one another; a column of kind other feeds none.
FEEDS = {
    ("number", "number"),
    ("text", "text"),
    ("boolean", "boolean"),
    ("date", "text"),
    ("date", "date"),
    ("date", "timestamp"),
    ("timestamp", "text"),
    ("timestamp", "timestamp"),
}


# --- the live block's spec, version 1 (a port of the platform's reader) -------------------------
#
# What `app/spec.json` holds for each block is one live block's spec (`live_spec` in the platform:
# its `parse`, the shape, and `resolve`, every column the spec names against the binding's answer).
# The platform's vectors for it, `tests/fixtures/live_spec.json`, are copied unmodified; the port
# refuses at the same path with the same code.

LIVE_VERSION = 1
LIVE_MAX_SPEC_BYTES = 64 * 1024
LIVE_MAX_TEXT = 200
LIVE_MAX_DESCRIPTION = 500
LIVE_MAX_TEXT_NODE = 2000
LIVE_MAX_LABELS = 50
LIVE_MAX_CRITERIA = 16
LIVE_MAX_PLACEHOLDERS = 8
LIVE_MAX_VALUES = 200
LIVE_MAX_VALUE_LABEL_COLUMNS = 3
LIVE_MAX_HEIGHT = 1200
LIVE_MAX_MEASURES = 8
LIVE_CHART_KEYS = (
    "description",
    "mark",
    "orientation",
    "stack",
    "encode",
    "sort",
    "top",
    "height",
    "x_order",
    "value_labels",
)
LIVE_NETWORK_KEYS = ("description", "binding", "encode", "height")
LIVE_NETWORK_ENCODE = (
    "source",
    "target",
    "source_label",
    "source_type",
    "target_label",
    "target_type",
    "relationship",
    "total",
)
LIVE_PASSAGES_KEYS = ("title", "binding", "encode", "value_labels")
LIVE_PASSAGES_ENCODE = ("note", "text", "start", "end", "label", "kind", "date")
LIVE_MARKS = ("bar", "line", "area", "pie", "scatter", "heatmap")
LIVE_AGGREGATES = ("sum", "mean", "median", "min", "max", "count", "none")
LIVE_BUCKETS = ("day", "week", "month", "quarter", "year")
LIVE_STYLES = ("number", "percent", "currency")
LIVE_NODES = ("datachart", "table", "figure", "network", "passages", "text", "criteria")

# Unicode `White_Space` (Rust's `char::is_whitespace`) and U+FEFF, which JavaScript's `trim` takes
# for white space: one blank rule in the platform's checkers and its shell. Python's `isspace` also
# takes U+001C to U+001F, so it is not used.
_WHITE_SPACE = frozenset(
    "\t\n\x0b\x0c\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009"
    "\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)


def is_blank(text: str) -> bool:
    return all(ch in _WHITE_SPACE for ch in text)


def _binding_path(path: str) -> str:
    return "binding" if path == "" else f"binding.{path}"


def _live_text(value: Any, path: str, what: str, most: int) -> str:
    if not isinstance(value, str):
        raise _refuse(path, "wrong_type", f"{what} is a text")
    if is_blank(value):
        raise _refuse(path, "empty", f"{what} is not empty")
    if len(value) > most:
        raise _refuse(path, "too_long", f"{what} is at most {most} characters")
    if "\0" in value:
        raise _refuse(path, "bad_text", f"{what} holds a character a text cannot")
    return value


def _live_one_of(value: Any, path: str, what: str, words: tuple[str, ...]) -> None:
    if isinstance(value, str):
        if value not in words:
            raise _refuse(
                path, "unknown_value", f"{_shown(value)} is no {what}; they are {', '.join(words)}"
            )
        return
    raise _refuse(path, "wrong_type", f"{what} is a text")


def _live_boolean(value: Any, path: str, what: str) -> None:
    if not isinstance(value, bool):
        raise _refuse(path, "wrong_type", f"{what} is true or false")


def _live_whole(value: Any, path: str, what: str, least: int, most: int) -> None:
    # `serde_json::Value::as_i64`: an integer of 64 bits, never a float spelled `3.0`.
    if isinstance(value, int) and not isinstance(value, bool) and -(2**63) <= value < 2**63:
        if not least <= value <= most:
            raise _refuse(path, "out_of_range", f"{what} is a whole number from {least} to {most}")
        return
    raise _refuse(path, "wrong_type", f"{what} is a whole number from {least} to {most}")


_PLACEHOLDER_OPEN = "{criteria."


def _placeholder_scan(text: str):
    """Each `{criteria.` of a text as `(name, ok)`: `ok` is whether a `}` and a parameter's name
    follow, and the scan goes on after the name and `}` where it does, after `{criteria.` else."""
    rest = text
    while True:
        at = rest.find(_PLACEHOLDER_OPEN)
        if at < 0:
            return
        after = rest[at + len(_PLACEHOLDER_OPEN) :]
        end = 0
        while end < len(after) and (after[end] in "abcdefghijklmnopqrstuvwxyz0123456789_"):
            end += 1
        name = after[:end]
        ok = after[end:].startswith("}") and _valid_param_name(name)
        yield name, ok
        rest = after[end + 1 :] if ok else after


def placeholder_names(text: str) -> list[str]:
    return [name for name, ok in _placeholder_scan(text) if ok]


def _live_placeholders(text: str, path: str, what: str) -> None:
    count = 0
    for _name, ok in _placeholder_scan(text):
        if not ok:
            raise _refuse(
                path,
                "bad_placeholder",
                f"{what} holds {_PLACEHOLDER_OPEN} that is not a criterion's placeholder: write "
                "{criteria.<name>} with a parameter's name",
            )
        count += 1
    if count > LIVE_MAX_PLACEHOLDERS:
        raise _refuse(
            path, "too_many", f"{what} holds at most {LIVE_MAX_PLACEHOLDERS} placeholders"
        )


def _live_title_text(value: Any, path: str, what: str, most: int) -> str:
    text = _live_text(value, path, what, most)
    _live_placeholders(text, path, what)
    return text


def _live_title(value: Any, path: str, what: str, most: int = LIVE_MAX_TEXT) -> None:
    if isinstance(value, str):
        _live_title_text(value, path, what, most)
    elif isinstance(value, dict):
        _only(value, ["en", "de"], path)
        if not value:
            raise _refuse(path, "empty", f"{what} has a text for a language")
        for key in ("en", "de"):
            if key in value:
                _live_title_text(value[key], _join(path, key), what, most)
    else:
        raise _refuse(path, "wrong_type", f"{what} is a text, or a text for each language")


def _live_height(value: Any) -> None:
    if not _is_number(value):
        raise _refuse("height", "wrong_type", "height is a number from 120 to 1200")
    if not 120.0 <= float(value) <= LIVE_MAX_HEIGHT:
        raise _refuse("height", "out_of_range", "height is a number from 120 to 1200")


def _live_select(value: Any) -> tuple[str, str]:
    mapping = _object(value, "select", "select")
    _only(mapping, ["param", "column"], "select")
    param = _live_text(
        _required(mapping, "param", "select"), "select.param", "a parameter's name", LIVE_MAX_TEXT
    )
    if not _valid_param_name(param):
        raise _refuse(
            "select.param",
            "bad_param_name",
            "a parameter's name is a lowercase letter, then lowercase letters, digits and "
            "underscores",
        )
    column = _live_text(
        _required(mapping, "column", "select"), "select.column", "a column name", LIVE_MAX_TEXT
    )
    return param, column


def _scalar_key(value: Any) -> tuple | None:
    if isinstance(value, str):
        return ("s", value)
    if isinstance(value, bool):
        return ("b", value)
    if _is_number(value):
        number = float(value)
        return ("n", 0.0 if number == 0.0 else number)
    return None


def _live_x_order(value: Any, sorted_: bool) -> None:
    if not isinstance(value, list):
        raise _refuse("x_order", "wrong_type", "x_order is a list of values")
    if not value:
        raise _refuse("x_order", "empty", "x_order has at least one value")
    if len(value) > LIVE_MAX_VALUES:
        raise _refuse("x_order", "too_many", f"x_order has at most {LIVE_MAX_VALUES} values")
    if sorted_:
        raise _refuse(
            "x_order",
            "x_order_with_sort",
            "x_order orders the x categories itself: it goes with no sort and no top",
        )
    seen: set[tuple] = set()
    for index, entry in enumerate(value):
        at = f"x_order[{index}]"
        key = _scalar_key(entry)
        if key is None:
            raise _refuse(at, "wrong_type", "a value is a text, a number or true or false")
        if isinstance(entry, str) and len(entry) > LIVE_MAX_TEXT:
            raise _refuse(at, "too_long", "a value is at most 200 characters")
        if key in seen:
            raise _refuse(at, "duplicate", "x_order names each value once")
        seen.add(key)


def _live_value_labels(
    value: Any,
    named: list[tuple[str, str]],
    paths: tuple[str, ...] = ("encode.x", "encode.series"),
) -> None:
    labels = _object(value, "value_labels", "value_labels")
    if len(labels) > LIVE_MAX_VALUE_LABEL_COLUMNS:
        raise _refuse(
            "value_labels",
            "too_many",
            f"value_labels name at most {LIVE_MAX_VALUE_LABEL_COLUMNS} columns",
        )
    allowed = [column for path, column in named if path in paths]
    for column, values in labels.items():
        at = _join("value_labels", column)
        if column not in allowed:
            raise _refuse(
                at,
                "value_labels_column",
                f"a column of value_labels is the one {' or '.join(paths)} names",
            )
        values = _object(values, at, "a column's labels")
        if len(values) > LIVE_MAX_VALUES:
            raise _refuse(
                at, "too_many", f"a column's labels name at most {LIVE_MAX_VALUES} values"
            )
        for raw, label in values.items():
            place = _join(at, raw)
            if len(raw) > LIVE_MAX_TEXT:
                raise _refuse(place, "too_long", "a value is at most 200 characters")
            _live_title(label, place, "a label")


def _live_datachart(mapping: dict[str, Any]) -> list[tuple[str, str]]:
    named: list[tuple[str, str]] = []
    if "description" in mapping:
        _live_text(mapping["description"], "description", "a description", LIVE_MAX_DESCRIPTION)
    _live_one_of(_required(mapping, "mark", ""), "mark", "mark", LIVE_MARKS)
    if "orientation" in mapping:
        _live_one_of(
            mapping["orientation"], "orientation", "orientation", ("vertical", "horizontal")
        )
    if "stack" in mapping:
        _live_boolean(mapping["stack"], "stack", "stack")
    if "height" in mapping:
        _live_height(mapping["height"])
    encode = _object(_required(mapping, "encode", ""), "encode", "encode")
    _only(encode, ["x", "y", "series", "bucket"], "encode")
    x = _live_text(_required(encode, "x", "encode"), "encode.x", "a column name", LIVE_MAX_TEXT)
    named.append(("encode.x", x))
    if "series" in encode:
        named.append(
            (
                "encode.series",
                _live_text(encode["series"], "encode.series", "a column name", LIVE_MAX_TEXT),
            )
        )
    if "bucket" in encode:
        _live_one_of(encode["bucket"], "encode.bucket", "bucket", LIVE_BUCKETS)
    y = _required(encode, "y", "encode")
    if not isinstance(y, list):
        raise _refuse("encode.y", "wrong_type", "y is a list of measures")
    if not y:
        raise _refuse("encode.y", "empty", "y has at least one measure")
    if len(y) > LIVE_MAX_MEASURES:
        raise _refuse("encode.y", "too_many", f"y has at most {LIVE_MAX_MEASURES} measures")
    for index, measure in enumerate(y):
        at = f"encode.y[{index}]"
        measure = _object(measure, at, "a measure")
        _only(measure, ["field", "aggregate", "label", "format"], at)
        _live_one_of(
            _required(measure, "aggregate", at),
            _join(at, "aggregate"),
            "aggregate",
            LIVE_AGGREGATES,
        )
        if "field" in measure:
            place = _join(at, "field")
            named.append(
                (place, _live_text(measure["field"], place, "a column name", LIVE_MAX_TEXT))
            )
        if "label" in measure:
            _live_title(measure["label"], _join(at, "label"), "a label")
        if "format" in measure:
            place = _join(at, "format")
            fmt = _object(measure["format"], place, "a format")
            _only(fmt, ["style", "currency", "decimals"], place)
            _live_one_of(
                _required(fmt, "style", place), _join(place, "style"), "style", LIVE_STYLES
            )
            if "currency" in fmt:
                _live_text(fmt["currency"], _join(place, "currency"), "a currency's code", 3)
            if "decimals" in fmt:
                _live_whole(fmt["decimals"], _join(place, "decimals"), "decimals", 0, 6)
    if "sort" in mapping:
        sort = _object(mapping["sort"], "sort", "sort")
        _only(sort, ["by", "order"], "sort")
        _live_text(_required(sort, "by", "sort"), "sort.by", "sort.by", LIVE_MAX_TEXT)
        _live_one_of(_required(sort, "order", "sort"), "sort.order", "order", ("asc", "desc"))
    if "top" in mapping:
        top = _object(mapping["top"], "top", "top")
        _only(top, ["count", "rest"], "top")
        _live_whole(_required(top, "count", "top"), "top.count", "count", 1, 50)
        if "rest" in top:
            _live_boolean(top["rest"], "top.rest", "rest")
    if "x_order" in mapping:
        _live_x_order(mapping["x_order"], "sort" in mapping or "top" in mapping)
    if "value_labels" in mapping:
        _live_value_labels(mapping["value_labels"], named)
    return named


def _live_network(mapping: dict[str, Any]) -> list[tuple[str, str]]:
    named: list[tuple[str, str]] = []
    if "description" in mapping:
        _live_text(mapping["description"], "description", "a description", LIVE_MAX_DESCRIPTION)
    if "height" in mapping:
        _live_height(mapping["height"])
    encode = _object(_required(mapping, "encode", ""), "encode", "encode")
    _only(encode, LIVE_NETWORK_ENCODE, "encode")
    for key in ("source", "target"):
        _required(encode, key, "encode")
    for key in LIVE_NETWORK_ENCODE:
        if key in encode:
            place = _join("encode", key)
            named.append((place, _live_text(encode[key], place, "a column name", LIVE_MAX_TEXT)))
    return named


def _live_passages_kinds(key: str) -> tuple[str, ...]:
    """What kinds of column a passages node's `encode` key takes."""
    if key in ("start", "end"):
        return ("number",)
    if key == "date":
        return ("date", "timestamp", "text")
    return ("text",)


def _live_passages(
    mapping: dict[str, Any],
) -> tuple[list[tuple[str, str]], list[tuple[str, tuple[str, ...]]]]:
    """A passages node's own keys: `encode` and `value_labels`. Gives the columns `encode` names
    and the kinds they must have."""
    named: list[tuple[str, str]] = []
    kinds: list[tuple[str, tuple[str, ...]]] = []
    encode = _object(_required(mapping, "encode", ""), "encode", "encode")
    _only(encode, LIVE_PASSAGES_ENCODE, "encode")
    for key in LIVE_PASSAGES_ENCODE[:5]:
        _required(encode, key, "encode")
    for key in LIVE_PASSAGES_ENCODE:
        if key in encode:
            place = _join("encode", key)
            named.append((place, _live_text(encode[key], place, "a column name", LIVE_MAX_TEXT)))
            kinds.append((place, _live_passages_kinds(key)))
    if "value_labels" in mapping:
        _live_value_labels(mapping["value_labels"], named, ("encode.kind",))
    return named, kinds


def _live_criteria(mapping: dict[str, Any]) -> None:
    for key in ("labels", "widget"):
        if key not in mapping:
            continue
        entries = _object(mapping[key], key, key)
        if len(entries) > LIVE_MAX_CRITERIA:
            raise _refuse(key, "too_many", f"{key} name at most {LIVE_MAX_CRITERIA} parameters")
        for name, entry in entries.items():
            at = _join(key, name)
            if not _valid_param_name(name):
                raise _refuse(
                    at,
                    "bad_param_name",
                    "a parameter's name is a lowercase letter, then lowercase letters, digits "
                    "and underscores",
                )
            if key == "labels":
                _live_title(entry, at, "a label")
            else:
                _live_one_of(entry, at, "widget", ("terms",))


def live_parse(value: Any) -> dict[str, Any]:
    """`live_spec::parse`: the shape of a block's spec. Gives `node`, whether it has a `binding`
    (and the binding as parsed) and the columns the spec names beyond it, `named`, as
    `(path, column)`."""
    if compact_size(value) > LIVE_MAX_SPEC_BYTES:
        raise _refuse("", "too_large", f"a block's spec is at most {LIVE_MAX_SPEC_BYTES} bytes")
    mapping = _object(value, "", "a spec")
    word = _required(mapping, "node", "")
    if not isinstance(word, str):
        raise _refuse("node", "wrong_type", "node is a text")
    if word not in LIVE_NODES:
        raise _refuse(
            "node",
            "unknown_node",
            f"{_shown(word)} is no node a live block draws; they are datachart, table, figure, "
            "network, passages, text and criteria",
        )
    allowed = ["v", "node"]
    if word == "datachart":
        allowed += ["title", "binding", "select", *LIVE_CHART_KEYS]
    elif word == "table":
        allowed += ["title", "binding", "select", "labels"]
    elif word == "figure":
        allowed += ["title", "binding", "select", "unit", "label"]
    elif word == "network":
        allowed += ["title", *LIVE_NETWORK_KEYS]
    elif word == "passages":
        allowed += [*LIVE_PASSAGES_KEYS]
    elif word == "text":
        allowed += ["text"]
    else:
        allowed += ["title", "labels", "widget"]
    _only(mapping, allowed, "")
    version = _required(mapping, "v", "")
    if not _is_number(version):
        raise _refuse("v", "wrong_type", "v is a number")
    if float(version) != float(LIVE_VERSION):
        raise _refuse("v", "unsupported_version", f"this release reads version {LIVE_VERSION}")
    out: dict[str, Any] = {"node": word, "binding": None, "named": [], "kinds": []}
    if word == "text":
        _live_title(_required(mapping, "text", ""), "text", "a text", LIVE_MAX_TEXT_NODE)
        return out
    if "title" in mapping:
        _live_title(mapping["title"], "title", "a title")
    if word == "criteria":
        _live_criteria(mapping)
        return out
    binding = _required(mapping, "binding", "")
    try:
        out["binding"] = parse_binding(binding)
    except BindingRefusal as why:
        raise _refuse(_binding_path(why.path), why.code, why.reason) from None
    named: list[tuple[str, str]] = out["named"]
    if "select" in mapping:
        _param, column = _live_select(mapping["select"])
        named.append(("select.column", column))
    if word == "datachart":
        named.extend(_live_datachart(mapping))
    elif word == "network":
        named.extend(_live_network(mapping))
    elif word == "passages":
        columns, expected = _live_passages(mapping)
        named.extend(columns)
        out["kinds"].extend(expected)
    elif word == "table":
        if "labels" in mapping:
            labels = _object(mapping["labels"], "labels", "labels")
            if len(labels) > LIVE_MAX_LABELS:
                raise _refuse(
                    "labels", "too_many", f"labels name at most {LIVE_MAX_LABELS} columns"
                )
            for column, label in labels.items():
                at = _join("labels", column)
                if len(column) > LIVE_MAX_TEXT:
                    raise _refuse(at, "too_long", "a column's name is at most 200 characters")
                _live_title(label, at, "a label")
                named.append((at, column))
    else:  # figure
        for key in ("unit", "label"):
            if key in mapping:
                _live_title(mapping[key], key, key)
    return out


def live_resolve(parsed: dict[str, Any], outputs: list[tuple[str, str]]) -> None:
    """`live_spec::resolve`'s second half: every column the spec names is a column of the
    binding's answer (`outputs`, as `(name, kind)`)."""
    names = {name for name, _kind in outputs}
    for path, column in parsed["named"]:
        if column not in names:
            listed = ", ".join(_shown(name) for name, _kind in outputs[:20])
            raise _refuse(
                path,
                "unknown_output",
                f"{_shown(column)} is not a column of the block's answer; its columns are {listed}",
            )
    # The kinds a passages node's columns must have, once they are columns of the answer.
    kinds = dict(outputs)
    for path, allowed in parsed["kinds"]:
        column = next(column for place, column in parsed["named"] if place == path)
        kind = kinds[column]
        if kind not in allowed:
            key = path.rsplit(".", 1)[-1]
            raise _refuse(
                path,
                "wrong_kind",
                f"{_shown(column)} is a column of kind {kind}, and a passage's {key} is a "
                f"column of kind {' or '.join(allowed)}",
            )


def live_check(value: Any, columns: list[tuple[str, str]]) -> list[tuple[str, str]] | None:
    """`live_spec::check`: the shape, then the resolution against a source's columns. Gives the
    binding's answer columns, `None` for a `text` or a `criteria`."""
    parsed = live_parse(value)
    if parsed["binding"] is None:
        return None
    try:
        resolved = resolve_binding(parsed["binding"], columns)
    except BindingRefusal as why:
        raise _refuse(_binding_path(why.path), why.code, why.reason) from None
    live_resolve(parsed, resolved["outputs"])
    return resolved["outputs"]


def live_check_text(text: str, columns: list[tuple[str, str]]) -> list[tuple[str, str]] | None:
    """`live_spec::parse_str` then the resolution: a spec's raw text, its size first."""
    if len(text.encode("utf-8")) > LIVE_MAX_SPEC_BYTES:
        raise _refuse("", "too_large", f"a block's spec is at most {LIVE_MAX_SPEC_BYTES} bytes")
    try:
        value = load_json(text)
    except JsonError:
        raise _refuse("", "wrong_type", "a spec is JSON") from None
    return live_check(value, columns)


class SpecError(FormatError):
    """A refusal of the app (its entry or its spec), with the key as the Rust reader names it."""

    def __init__(self, key: str, message: str) -> None:
        super().__init__(f"{key}: {message}")
        self.key = key
        self.reason = message


def _spec_error(key: str, message: str) -> SpecError:
    return SpecError(key, message)


def _spec_only(mapping: dict[str, Any], key: str, allowed: list[str]) -> None:
    for name in mapping:
        if name not in allowed:
            raise _spec_error(
                f"{key}.{name}", f"is not a key of {key}: it takes {', '.join(allowed)}"
            )


def _spec_object(value: Any, key: str, what: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _spec_error(key, f"{what} is a JSON object")
    return value


def _spec_string(mapping: dict[str, Any], key: str) -> str:
    name = key.rsplit(".", 1)[-1]
    if name not in mapping:
        raise _spec_error(key, "is missing")
    if not isinstance(mapping[name], str):
        raise _spec_error(key, "is not a string")
    return mapping[name]


def _under(base: str, path: str) -> str:
    if path == "":
        return base
    if path.startswith("["):
        return f"{base}{path}"
    return f"{base}.{path}"


def _kept_columns(manifest: dict, table: dict) -> list[tuple[str, str]] | None:
    analyses = {a["name"]: a for a in manifest.get("analysis", [])}
    for name in manifest["app"]["analyses"]:
        columns = keep_columns(manifest, analyses[name], table["result"])
        if columns is not None:
            return columns
    return None


def _spec_binding(
    manifest: dict,
    at: str,
    index: int,
    value: Any,
    reads: list[str],
    used: list[dict[str, Any]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    base = f"{at}.binding"
    try:
        parsed = parse_binding(value)
    except BindingRefusal as why:
        raise _spec_error(_under(base, why.path), why.reason) from None
    source = parsed["source"]
    if source["kind"] != "table":
        raise _spec_error(
            f"{base}.source.kind",
            'a block reads an [[app.table]]: its source is {"kind": "table", "id": <the table\'s '
            "name>}",
        )
    table = next((t for t in manifest["app"].get("table", []) if t["name"] == source["id"]), None)
    if table is None:
        raise _spec_error(f"{base}.source.id", f"{_debug(source['id'])} is no [[app.table]]")
    if table["name"] not in reads:
        raise _spec_error(
            f"{base}.source.id",
            f"{_debug(table['name'])} is not among the reads of the block's section, which reads "
            f"{_debug_list(reads)}",
        )
    columns = _kept_columns(manifest, table)
    if columns is None:
        raise _spec_error(f"{base}.source.id", f"{_debug(table['result'])} is kept by no step")
    kinds = [(name, declared_kind(declared)) for name, declared in columns]
    try:
        resolved = resolve_binding(parsed, kinds)
    except BindingRefusal as why:
        raise _spec_error(_under(base, why.path), why.reason) from None
    slot = resolved["param"]
    if slot is not None:
        place = f"{base}.where"
        for position, condition in enumerate(value.get("where", [])):
            operand = condition.get("value") if isinstance(condition, dict) else None
            if isinstance(operand, dict) and operand.get("param") == slot["name"]:
                place = f"{base}.where[{position}].value"
                break
        used.append(
            {
                "block": index,
                "param": slot["name"],
                "key": place,
                "column": slot["column"],
                "kind": slot["kind"],
                "op": slot["op"],
            }
        )
    return resolved["outputs"], kinds


def _debug_list(items: list[str]) -> str:
    return "[" + ", ".join(_debug(item) for item in items) + "]"


def _titles_of(block: dict[str, Any]) -> list[tuple[str, Any]]:
    """Where a block's titles stand, each with its path in the block: the block's `title`, a
    table's `labels`, a figure's `unit` and `label`, a datachart's measure labels and
    `value_labels`, a text's `text` and a criteria node's `labels`."""
    out: list[tuple[str, Any]] = []
    for key in ("title", "unit", "label", "text"):
        if key in block:
            out.append((key, block[key]))
    if isinstance(block.get("labels"), dict):
        out.extend((f"labels.{name}", value) for name, value in block["labels"].items())
    encode = block.get("encode")
    measures = encode.get("y") if isinstance(encode, dict) else None
    if isinstance(measures, list):
        for index, measure in enumerate(measures):
            if isinstance(measure, dict) and "label" in measure:
                out.append((f"encode.y[{index}].label", measure["label"]))
    if isinstance(block.get("value_labels"), dict):
        for column, values in block["value_labels"].items():
            if isinstance(values, dict):
                out.extend((f"value_labels.{column}.{raw}", v) for raw, v in values.items())
    return out


def _declared_criteria(manifest: dict) -> set[str]:
    analyses = {a["name"]: a for a in manifest.get("analysis", [])}
    return {
        param["name"]
        for name in manifest["app"]["analyses"]
        if name in analyses
        for param in criteria_params(manifest, analyses[name])
    }


def _check_criteria(manifest: dict, block: dict[str, Any], at: str) -> None:
    """Every criterion a block names, a placeholder in a title or a key of a criteria node's
    `labels` or `widget`, is one the app declares (`unknown_criterion`, at the name's place)."""
    declared = _declared_criteria(manifest)

    def unknown(key: str, name: str) -> SpecError:
        return _spec_error(
            key,
            f"unknown_criterion: {_debug(name)} is no criterion of the app's analyses; they are "
            f"{_debug_list(sorted(declared))}",
        )

    for path, title in _titles_of(block):
        if isinstance(title, str):
            texts = [(path, title)]
        elif isinstance(title, dict):
            texts = [(f"{path}.{lang}", v) for lang, v in title.items() if isinstance(v, str)]
        else:
            texts = []
        for place, text in texts:
            for name in placeholder_names(text):
                if name not in declared:
                    raise unknown(f"{at}.{place}", name)
    if block.get("node") == "criteria":
        for key in ("labels", "widget"):
            entries = block.get(key)
            if isinstance(entries, dict):
                for name in entries:
                    if name not in declared:
                        raise unknown(f"{at}.{key}.{name}", name)


def check_spec(manifest: dict, spec: Any) -> list[dict[str, Any]]:
    """The app's spec, parsed JSON, against the manifest. Gives the blocks as
    `{"section", "block"}`; raises `SpecError` at the key the Rust reader refuses it at."""
    app = manifest["app"]
    top = _spec_object(spec, "app.spec", "a spec")
    _spec_only(top, "app.spec", ["v", "blocks"])
    if "v" not in top:
        raise _spec_error("app.spec.v", "is missing")
    version = top["v"]
    if not (isinstance(version, int) and not isinstance(version, bool) and version == 1):
        raise _spec_error("app.spec.v", "is not 1: this reader reads version 1")
    if "blocks" not in top:
        raise _spec_error("app.spec.blocks", "is missing")
    blocks = top["blocks"]
    if not isinstance(blocks, list):
        raise _spec_error("app.spec.blocks", "is not an array")
    if len(blocks) > MAX_APP_SPEC_BLOCKS:
        raise _spec_error("app.spec.blocks", f"{len(blocks)} blocks: at most {MAX_APP_SPEC_BLOCKS}")
    sections = {s["name"]: s for s in app.get("section", [])}
    out: list[dict[str, Any]] = []
    # each page parameter by the block that sets it and the (name, kind) it is set from
    setters: dict[str, tuple[int, tuple[str, str]]] = {}
    used: list[dict[str, Any]] = []
    for index, entry in enumerate(blocks):
        at = f"app.spec.blocks[{index}]"
        item = _spec_object(entry, at, "a block entry")
        _spec_only(item, at, ["section", "block"])
        name = _spec_string(item, f"{at}.section")
        if name not in sections:
            raise _spec_error(f"{at}.section", f"{_debug(name)} is no [[app.section]]")
        section = sections[name]
        if "block" not in item:
            raise _spec_error(f"{at}.block", "is missing")
        block = item["block"]
        if compact_size(block) > MAX_APP_BLOCK_BYTES:
            raise _spec_error(at, f"the block is over 64 KiB ({MAX_APP_BLOCK_BYTES} bytes)")
        mapping = _spec_object(block, f"{at}.block", "a block")
        if _spec_string(mapping, f"{at}.node") == "":
            raise _spec_error(f"{at}.node", "is empty")
        outputs = None
        source_kinds = None
        if "binding" in mapping:
            outputs, source_kinds = _spec_binding(
                manifest, at, index, mapping["binding"], section["reads"], used
            )
        if "select" in mapping:
            key = f"{at}.select"
            if outputs is None:
                raise _spec_error(key, "goes with a binding: a block without one has no columns")
            select = _spec_object(mapping["select"], key, "select")
            _spec_only(select, key, ["param", "column"])
            param = _spec_string(select, f"{key}.param")
            if not _valid_param_name(param):
                raise _spec_error(
                    f"{key}.param",
                    f"{_debug(param)} is no parameter name: a lowercase letter, then lowercase "
                    "letters, digits and '_'",
                )
            column = _spec_string(select, f"{key}.column")
            source = next((c for c in outputs if c[0] == column), None)
            if source is None:
                names = _debug_list([c[0] for c in outputs])
                raise _spec_error(
                    f"{key}.column",
                    f"{_debug(column)} is not a column of the block's binding; its columns are "
                    f"{names}",
                )
            if source[1] == "other":
                raise _spec_error(
                    f"{key}.column",
                    f"{_debug(column)} is a column of kind other (a list or a structure): no "
                    "parameter takes its value",
                )
            if param in setters:
                raise _spec_error(
                    f"{key}.param",
                    f"the page's parameter {_debug(param)} is already set by "
                    f"blocks[{setters[param][0]}]",
                )
            setters[param] = (index, source)
        # The block as the live block reads it: its node, its keys and their limits, and every
        # column it names a column of its binding's answer. A block with no binding (a `text`, a
        # `criteria`) has no source to resolve against.
        try:
            if source_kinds is not None:
                live_check(block, source_kinds)
            else:
                live_parse(block)
        except BindingRefusal as why:
            raise _spec_error(at if why.path == "" else f"{at}.{why.path}", why.reason) from None
        _check_criteria(manifest, mapping, at)
        out.append({"section": section["name"], "block": block})
    for use in used:
        if use["param"] not in setters:
            raise _spec_error(
                use["key"],
                f"uses the page's parameter {_debug(use['param'])}, which no block's select sets",
            )
        setter, (from_name, from_kind) = setters[use["param"]]
        if (from_kind, use["kind"]) not in FEEDS:
            raise _spec_error(
                use["key"],
                f"the page's parameter {_debug(use['param'])} is set by blocks[{setter}] from "
                f"{_debug(from_name)}, a {from_kind} column, and is used here against "
                f"{_debug(use['column'])}, a {use['kind']} column with {use['op']}: a {from_kind} "
                f"value is not one the {use['kind']} slot takes",
            )
    # The blocks over their parameters: the block that sets one, then each block that uses it.
    edges: list[set[int]] = [set() for _ in blocks]
    for use in used:
        edges[setters[use["param"]][0]].add(use["block"])
    for use in used:
        setter = setters[use["param"]][0]
        if _reaches(edges, use["block"], use["block"]):
            how = (
                "the block uses the page's parameter it sets itself"
                if setter == use["block"]
                else f"blocks[{setter}] sets it, and depends in turn on a parameter this block sets"
            )
            raise _spec_error(
                use["key"],
                f"the page's parameter {_debug(use['param'])} depends on itself: {how}",
            )
    return out


def _reaches(edges: list[set[int]], start: int, goal: int) -> bool:
    seen: set[int] = set()
    stack = list(edges[start])
    while stack:
        node = stack.pop()
        if node == goal:
            return True
        if node not in seen:
            seen.add(node)
            stack.extend(edges[node])
    return False


def read_spec(manifest: dict, files: dict[str, bytes]) -> list[dict[str, Any]] | None:
    """`Manifest::app_spec`: the spec of an app that has one, read from `files` (path to bytes)."""
    app = manifest.get("app")
    if not app or "spec" not in app:
        return None
    path = app["spec"]
    if path not in files:
        raise _spec_error("app.spec", f"{path} is not among the files")
    data = files[path]
    if len(data) > MAX_APP_SPEC_BYTES:
        raise _spec_error(
            "app.spec", f"{path} is {len(data)} bytes, over 512 KiB ({MAX_APP_SPEC_BYTES})"
        )
    try:
        value = load_json(data.decode("utf-8"), unique_keys=True)
    except (UnicodeDecodeError, JsonError) as why:
        raise _spec_error("app.spec", f"{path} is not valid JSON: {why}") from None
    return check_spec(manifest, value)


def check_app_spec(manifest: dict, repo: Path = REPO) -> None:
    """The `[app].spec` rules of format 3: the path, the file and the spec in it."""
    app = manifest["app"]
    check_app_paths(app)
    path = app["spec"]
    if not (repo / path).is_file():  # the reader's check of the declared files names it so
        raise FormatError(f"declares {path}, which is not among the files", "facthory.toml")
    read_spec(manifest, {path: (repo / path).read_bytes()})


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
            require(fmt >= 2, f"{where}: an analysis case is format 2")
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
            if fmt >= 2:
                outside = [n for n in query["reads"] if n not in tables]
                require(not outside, f"{where}: {query['name']} reads {outside}, so no query case")
            bind(query, case["params"], where)
            proved.add(case["query"])
    for name, criteria_seen in seen.items():
        require(len(criteria_seen) >= 2, f"analysis {name}: at least two cases are needed")
        require(len(set(criteria_seen)) >= 2, f"analysis {name}: cases need different criteria")
    for query in queries.values():
        if fmt >= 2 and any(n not in tables for n in query["reads"]):
            continue  # proved by the analysis cases that run it
        require(query["name"] in proved, f"query {query['name']} has no case")


# --- the whole manifest ----------------------------------------------------------------------


def check_manifest(manifest: dict, repo: Path = REPO) -> None:
    contract = manifest["solution"]["contract"]
    if contract not in ("1", "2", "3"):
        raise FormatError(
            f'is {_debug(contract)}: this reader reads formats "1", "2" and "3"',
            "solution.contract",
        )
    fmt = int(contract)
    if fmt == 1:
        reserved = [name for name in manifest if name in RESERVED_IN_1]  # document order
        if reserved:
            raise FormatError(
                "is reserved for format 2: a format-1 manifest does not contain it", reserved[0]
            )
    unknown = set(manifest) - (TOP_LEVEL_2 if fmt >= 2 else TOP_LEVEL_1)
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
        only_keys(table, required | ({"stage"} if fmt >= 2 else set()),
                  {"built_from", "built_by"} if fmt >= 2 else set(), where)  # fmt: skip
    for query in queries:
        require(0 < len(query["reads"]) <= MAX_READS, f"{query['name']}: reads")
        require(
            len(set(query["reads"])) == len(query["reads"]), f"{query['name']}: reads one twice"
        )
        for name in query["reads"]:
            require(NAME.match(name), f"{query['name']}: read {name!r}")
            if fmt == 1:
                require(name in tables, f"{query['name']} reads {name!r}, which is no table")
    if fmt >= 2:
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
