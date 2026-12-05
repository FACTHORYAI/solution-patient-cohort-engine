"""Self-check: facthory.toml against solution format 1 (docs/solution-format.md).

Reads the manifest and checks every rule of the specification that can be checked here:
patterns and caps, every path, each query's parameters against the `$names` in its file, each
file as one SELECT over only its declared tables, every case run in DuckDB over the sample
tables against its expected Parquet file, and the story's steps and charts.
"""

from __future__ import annotations

import datetime as dt
import re
import tomllib
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from patient_cohort_engine import schemas
from patient_cohort_engine.jobs import REGISTRY

REPO = Path(__file__).resolve().parent.parent

# --- the format's patterns and caps (docs/solution-format.md) ------------------------------

SOLUTION_ID = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
SEMVER = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?(\+[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?$"
)
PACK = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
MAX_PACKS = 16
SCHEMA = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
PARAM_NAME = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

MAX_ID = 128
MAX_OFFER_LINE = 300
MAX_GUIDE_CHARS = 20_000
MAX_SQL_BYTES = 64 * 1024
MAX_FILES = 64
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_QUERIES = 32
MAX_PARAMS = 16
MAX_READS = 16
MAX_TABLES = 16
MAX_TEXT_BYTES = 1024
MAX_STORY_STEPS = 16
MAX_STORY_CHARTS = 16
MAX_CHART_ROWS = 1000

COLUMN_TYPES = {
    "VARCHAR", "BIGINT", "INTEGER", "DOUBLE", "DATE", "TIMESTAMP", "BOOLEAN", "VARCHAR[]",
}  # fmt: skip
NUMERIC_TYPES = {"BIGINT", "INTEGER", "DOUBLE"}
PARAM_TYPES = {"text", "integer", "number", "date", "boolean"}
CHART_KINDS = {"bar", "line", "table"}

TOP_LEVEL = {"solution", "offer", "guide", "table", "query", "story", "case", "job"}
RESERVED = {"app", "analysis"}

with (REPO / "facthory.toml").open("rb") as handle:
    MANIFEST: dict[str, Any] = tomllib.load(handle)

TABLES: list[dict] = MANIFEST.get("table", [])
QUERIES: list[dict] = MANIFEST.get("query", [])
CASES: list[dict] = MANIFEST.get("case", [])
TABLE_BY_NAME = {t["name"]: t for t in TABLES}
QUERY_BY_NAME = {q["name"]: q for q in QUERIES}


def only_keys(entry: dict, required: set[str], optional: set[str], where: str) -> None:
    keys = set(entry)
    assert required <= keys, f"{where}: missing {sorted(required - keys)}"
    assert keys <= required | optional, f"{where}: unknown {sorted(keys - required - optional)}"


def inside_repo(relative: str, where: str) -> Path:
    """A manifest path is relative, forward-slashed and stays inside the repository."""
    assert isinstance(relative, str) and relative, where
    assert not relative.startswith("/") and "\\" not in relative, f"{where}: {relative}"
    assert ".." not in relative.split("/"), f"{where}: {relative}"
    path = REPO / relative
    assert path.is_file(), f"{where}: {relative} does not exist"
    return path


def referenced_paths() -> list[str]:
    paths = ["facthory.toml", MANIFEST["guide"]["instructions"]]
    paths += [t["sample"] for t in TABLES]
    paths += [q["sql"] for q in QUERIES]
    paths += [c["expected"] for c in CASES]
    story = MANIFEST.get("story", {})
    paths += [story[k] for k in ("page", "page_de") if k in story]
    return list(dict.fromkeys(paths))


# --- parameters ----------------------------------------------------------------------------


def check_value(param: dict, value: Any, where: str) -> None:
    """A value of a parameter obeys its type, `max` and `nonempty`."""
    kind = param["type"]
    if kind == "text":
        assert isinstance(value, str), where
        assert len(value.encode()) <= param["max"], f"{where}: longer than max"
        assert not (param.get("nonempty") and value.strip() == ""), f"{where}: blank"
    elif kind == "integer":
        assert isinstance(value, int) and not isinstance(value, bool), where
        assert "max" not in param or value <= param["max"], f"{where}: above max"
    elif kind == "number":
        assert isinstance(value, int | float) and not isinstance(value, bool), where
        assert "max" not in param or value <= param["max"], f"{where}: above max"
    elif kind == "date":
        assert isinstance(value, str) and ISO_DATE.match(value), where
        dt.date.fromisoformat(value)
    else:
        assert isinstance(value, bool), where


def bind(query: dict, given: dict[str, Any], where: str) -> dict[str, Any]:
    """The values to bind: defaults, then the given ones, each checked and typed for DuckDB."""
    declared = {p["name"]: p for p in query["params"]}
    unknown = set(given) - set(declared)
    assert not unknown, f"{where}: parameters {sorted(unknown)} are not declared"
    values: dict[str, Any] = {}
    for name, param in declared.items():
        if name in given:
            value = given[name]
        else:
            assert "default" in param or param.get("optional"), f"{where}: {name} has no value"
            value = param.get("default")
        if value is not None:
            check_value(param, value, f"{where}.{name}")
            if param["type"] == "date":
                value = dt.date.fromisoformat(value)
            elif param["type"] == "number":
                value = float(value)
        else:
            assert param.get("optional"), f"{where}.{name} is null but not optional"
        values[name] = value
    return values


# --- DuckDB over the samples ---------------------------------------------------------------


def connect(
    hide: str | None = None, drop: tuple[str, str] | None = None, reverse: bool = False
) -> duckdb.DuckDBPyConnection:
    """The sample tables as real tables, with no way to reach a file, a URL or another catalog."""
    con = duckdb.connect()
    for table in TABLES:
        if table["name"] == hide:
            continue
        arrow = pq.read_table(REPO / table["sample"])
        if drop and drop[0] == table["name"]:
            arrow = arrow.drop_columns([drop[1]])
        if reverse:
            arrow = arrow.take(list(range(arrow.num_rows - 1, -1, -1)))
        con.register("_sample", arrow)
        con.execute(f'CREATE TABLE "{table["name"]}" AS SELECT * FROM _sample')
        con.unregister("_sample")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def sql_of(query: dict) -> str:
    return (REPO / query["sql"]).read_text(encoding="utf-8")


def run(query: dict, values: dict[str, Any], con: duckdb.DuckDBPyConnection | None = None):
    """Run the query's file as written; return (column names, DuckDB type names, rows)."""
    relation = (con or connect()).sql(sql_of(query), params=values)
    return list(relation.columns), [str(t) for t in relation.types], relation.fetchall()


def same_rows(ordered: bool, got: list, want: list) -> bool:
    if ordered:
        return got == want
    return sorted(map(repr, got)) == sorted(map(repr, want))


def declared_columns(query: dict) -> tuple[list[str], list[str]]:
    return [c["name"] for c in query["columns"]], [c["type"] for c in query["columns"]]


# --- [solution], [offer], [guide], the reserved names --------------------------------------


def test_top_level_tables() -> None:
    assert set(MANIFEST) <= TOP_LEVEL, f"unknown tables: {sorted(set(MANIFEST) - TOP_LEVEL)}"
    assert not RESERVED & set(MANIFEST), "[app] and [[analysis]] are reserved for a later version"
    assert {"solution", "offer", "guide"} <= set(MANIFEST)


def test_solution_table() -> None:
    s = MANIFEST["solution"]
    only_keys(
        s,
        {"id", "title", "version", "contract", "packs", "schema", "licence", "health_related"},
        {"title_de"},
        "[solution]",
    )
    assert SOLUTION_ID.match(s["id"]) and len(s["id"]) <= MAX_ID
    assert isinstance(s["title"], str) and s["title"].strip()
    assert "title_de" not in s or (isinstance(s["title_de"], str) and s["title_de"].strip())
    assert SEMVER.match(s["version"])
    assert s["contract"] == "1"
    packs = s["packs"]
    assert isinstance(packs, list) and 1 <= len(packs) <= MAX_PACKS
    assert all(isinstance(p, str) and PACK.match(p) for p in packs)
    assert packs == sorted(set(packs)), "packs are in ascending order, none twice"
    assert SCHEMA.match(s["schema"])
    assert isinstance(s["licence"], str) and s["licence"].strip()
    assert isinstance(s["health_related"], bool)


def test_version_follows_the_conversion() -> None:
    assert MANIFEST["solution"]["version"] == "0.2.0"
    assert MANIFEST["solution"]["packs"] == ["healthcare"]
    assert MANIFEST["solution"]["schema"] == "patient_cohort_engine"


def test_offer_table() -> None:
    offer = MANIFEST["offer"]
    only_keys(offer, {"question", "data"}, {"question_de", "data_de"}, "[offer]")
    for key, line in offer.items():
        assert isinstance(line, str) and line.strip(), key
        assert len(line) <= MAX_OFFER_LINE, f"{key} has {len(line)} characters"


def test_guide_table() -> None:
    guide = MANIFEST["guide"]
    only_keys(guide, {"instructions"}, set(), "[guide]")
    text = inside_repo(guide["instructions"], "[guide].instructions").read_text(encoding="utf-8")
    assert guide["instructions"].endswith(".md")
    assert 0 < len(text) <= MAX_GUIDE_CHARS


def test_guide_speaks_the_platform_tools() -> None:
    text = (REPO / MANIFEST["guide"]["instructions"]).read_text(encoding="utf-8")
    for tool in ("describe_solution", "run_solution_sample", "run_solution"):
        assert tool in text
    assert "uv run" not in text and "python -m" not in text


# --- files and caps ------------------------------------------------------------------------


def test_every_path_exists_and_is_inside_the_caps() -> None:
    paths = referenced_paths()
    sizes = [inside_repo(p, p).stat().st_size for p in paths]
    assert len(paths) <= MAX_FILES
    assert sum(sizes) <= MAX_TOTAL_BYTES
    assert max(sizes) <= MAX_FILE_BYTES


# --- [[table]] -----------------------------------------------------------------------------

ARROW_TO_DUCK = {
    pa.string(): "VARCHAR",
    pa.date32(): "DATE",
    pa.float64(): "DOUBLE",
    pa.int32(): "INTEGER",
}


def duck_name(arrow_type: pa.DataType) -> str:
    if pa.types.is_list(arrow_type):
        return duck_name(arrow_type.value_type) + "[]"
    return ARROW_TO_DUCK[arrow_type]


def test_table_caps_and_names() -> None:
    assert 0 < len(TABLES) <= MAX_TABLES
    names = [t["name"] for t in TABLES]
    assert len(set(names)) == len(names)
    for table in TABLES:
        only_keys(
            table,
            {"name", "sample", "synthetic", "licence", "columns"},
            set(),
            f"[[table]] {table.get('name')}",
        )
        assert NAME.match(table["name"])
        assert table["sample"].endswith(".parquet")
        inside_repo(table["sample"], table["name"])
        assert isinstance(table["synthetic"], bool)
        assert isinstance(table["licence"], str) and table["licence"].strip()


@pytest.mark.parametrize("table", TABLES, ids=lambda t: t["name"])
def test_table_columns_match_schema_and_sample(table: dict) -> None:
    columns = table["columns"]
    for column in columns:
        only_keys(column, {"name", "type", "required"}, set(), f"{table['name']} column")
        assert NAME.match(column["name"]) and column["type"] in COLUMN_TYPES
        assert isinstance(column["required"], bool)
    names = [c["name"] for c in columns]
    assert len(set(names)) == len(names)
    # taken from schemas.py ...
    schema = getattr(schemas, table["name"].upper())
    assert names == schema.names
    assert [c["type"] for c in columns] == [duck_name(f.type) for f in schema]
    # ... and true of the sample file
    relation = duckdb.sql(f"SELECT * FROM read_parquet('{REPO / table['sample']}')")
    assert list(relation.columns) == names
    assert [str(t) for t in relation.types] == [c["type"] for c in columns]


@pytest.mark.parametrize("table", TABLES, ids=lambda t: t["name"])
def test_required_columns_are_the_ones_a_query_cannot_do_without(table: dict) -> None:
    readers = [q for q in QUERIES if table["name"] in q["reads"]]
    assert readers, f"no query reads {table['name']}"
    for column in table["columns"]:
        con = connect(drop=(table["name"], column["name"]))
        broken = False
        for query in readers:
            try:
                run(query, bind(query, {}, query["name"]), con)
            except duckdb.BinderException:
                broken = True
        assert broken == column["required"], f"{table['name']}.{column['name']}"


# --- [[query]] -----------------------------------------------------------------------------


def test_query_caps_and_names() -> None:
    assert 0 < len(QUERIES) <= MAX_QUERIES
    names = [q["name"] for q in QUERIES]
    assert len(set(names)) == len(names)


@pytest.mark.parametrize("query", QUERIES, ids=lambda q: q["name"])
def test_query_entry(query: dict) -> None:
    where = f"[[query]] {query['name']}"
    only_keys(
        query,
        {"name", "title", "sql", "reads", "answer", "ordered", "columns", "params"},
        {"title_de", "aggregated"},
        where,
    )
    assert NAME.match(query["name"]) and NAME.match(query["answer"])
    assert isinstance(query["title"], str) and query["title"].strip()
    assert "title_de" not in query or query["title_de"].strip()
    assert isinstance(query["ordered"], bool) and isinstance(query.get("aggregated", False), bool)
    size = inside_repo(query["sql"], where).stat().st_size
    assert query["sql"].endswith(".sql") and size <= MAX_SQL_BYTES
    assert 0 < len(query["reads"]) <= MAX_READS
    assert len(set(query["reads"])) == len(query["reads"])
    assert set(query["reads"]) <= set(TABLE_BY_NAME), f"{where} reads an undeclared table"
    names, types = declared_columns(query)
    assert names and len(set(names)) == len(names)
    assert all(NAME.match(n) for n in names) and set(types) <= COLUMN_TYPES
    for column in query["columns"]:
        only_keys(column, {"name", "type"}, set(), f"{where} column")
    assert len(query["params"]) <= MAX_PARAMS
    param_names = [p["name"] for p in query["params"]]
    assert len(set(param_names)) == len(param_names)
    for param in query["params"]:
        check_param_entry(param, where)


def check_param_entry(param: dict, where: str) -> None:
    where = f"{where} parameter {param.get('name')}"
    only_keys(param, {"name", "type"}, {"default", "optional", "nonempty", "max"}, where)
    assert PARAM_NAME.match(param["name"]) and param["type"] in PARAM_TYPES
    optional = param.get("optional", False)
    assert isinstance(optional, bool) and isinstance(param.get("nonempty", False), bool)
    assert "default" in param or optional, f"{where}: a default is required unless optional"
    if param.get("nonempty"):
        assert param["type"] == "text", f"{where}: nonempty is for text"
    if param["type"] == "text":
        assert 0 < param["max"] <= MAX_TEXT_BYTES, f"{where}: a text needs max, at most 1024"
    elif param["type"] in ("integer", "number"):
        assert "max" not in param or (
            isinstance(param["max"], int | float) and not isinstance(param["max"], bool)
        )
    else:
        assert "max" not in param, f"{where}: max is for text, integer and number"
    if "default" in param:
        check_value(param, param["default"], where)


@pytest.mark.parametrize("query", QUERIES, ids=lambda q: q["name"])
def test_declared_parameters_equal_the_names_in_the_file(query: dict) -> None:
    statements = duckdb.extract_statements(sql_of(query))
    assert len(statements) == 1, "a SQL file holds exactly one statement"
    assert statements[0].type == duckdb.StatementType.SELECT
    used = set(statements[0].named_parameters)
    assert all(PARAM_NAME.match(n) for n in used), f"only $name parameters: {sorted(used)}"
    assert used == {p["name"] for p in query["params"]}


@pytest.mark.parametrize("query", QUERIES, ids=lambda q: q["name"])
def test_file_reads_exactly_its_declared_tables(query: dict) -> None:
    values = bind(query, {}, query["name"])
    run(query, values)  # runs with nothing but the sample tables: no file, URL or catalog
    for table in TABLES:
        absent = connect(hide=table["name"])
        if table["name"] in query["reads"]:
            with pytest.raises(duckdb.CatalogException):
                run(query, values, absent)
        else:
            run(query, values, absent)  # a table it does not declare is never needed


@pytest.mark.parametrize("query", QUERIES, ids=lambda q: q["name"])
def test_file_is_deterministic_and_declares_its_answer(query: dict) -> None:
    values = bind(query, {}, query["name"])
    names, types, rows = run(query, values)
    assert (names, types) == declared_columns(query)
    # The same answer from the same tables in the opposite row order: with ordered = true the
    # ORDER BY must fix the row order, with ordered = false only the set of rows must agree.
    _, _, reversed_rows = run(query, values, connect(reverse=True))
    assert same_rows(query["ordered"], reversed_rows, rows)


# --- [[case]] ------------------------------------------------------------------------------


def test_every_query_has_a_case_and_the_date_window_stays() -> None:
    assert {c["query"] for c in CASES} == set(QUERY_BY_NAME)
    window = [
        c
        for c in CASES
        if c["query"] == "cohort_by_drug"
        and c["params"].get("start_date")
        and c["params"].get("end_date")
    ]
    assert window


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_case_returns_exactly_its_expected_table(case: dict) -> None:
    only_keys(case, {"name", "query", "params", "expected"}, set(), f"[[case]] {case['name']}")
    assert NAME.match(case["name"])
    assert case["expected"].startswith("cases/") and case["expected"].endswith(".parquet")
    expected_path = inside_repo(case["expected"], case["name"])
    query = QUERY_BY_NAME[case["query"]]
    values = bind(query, case["params"], case["name"])
    names, types, got = run(query, values)

    expected = duckdb.sql(f"SELECT * FROM read_parquet('{expected_path}')")
    assert (list(expected.columns), [str(t) for t in expected.types]) == declared_columns(query)
    assert (names, types) == declared_columns(query)
    want = expected.fetchall()
    assert same_rows(query["ordered"], got, want), f"{case['name']}: {len(got)} vs {len(want)} rows"


def test_case_names_are_unique() -> None:
    names = [c["name"] for c in CASES]
    assert len(set(names)) == len(names)


# --- [story] -------------------------------------------------------------------------------


def test_story_steps_and_charts_refer_to_things_that_exist() -> None:
    story = MANIFEST["story"]
    only_keys(story, {"page"}, {"page_de", "step", "chart"}, "[story]")
    for key in ("page", "page_de"):
        if key in story:
            inside_repo(story[key], f"[story].{key}")
    steps, charts = story.get("step", []), story.get("chart", [])
    assert 0 < len(steps) <= MAX_STORY_STEPS and len(charts) <= MAX_STORY_CHARTS
    kept: dict[str, dict] = {}
    for step in steps:
        only_keys(step, {"query", "keep"}, {"params"}, f"[[story.step]] {step.get('query')}")
        assert step["query"] in QUERY_BY_NAME
        assert NAME.match(step["keep"]) and step["keep"] not in kept
        query = QUERY_BY_NAME[step["query"]]
        values = bind(query, step.get("params", {}), f"step {step['keep']}")
        _, _, rows = run(query, values)  # the step runs on the samples
        kept[step["keep"]] = {"query": query, "rows": rows}
    for chart in charts:
        where = f"[[story.chart]] {chart.get('title')}"
        only_keys(chart, {"title", "from", "kind"}, {"title_de", "x", "y"}, where)
        assert chart["title"].strip() and chart["kind"] in CHART_KINDS
        assert chart["from"] in kept, f"{where} reads {chart['from']!r}, which no step keeps"
        query, rows = kept[chart["from"]]["query"], kept[chart["from"]]["rows"]
        assert query.get("aggregated"), f"{where}: a chart reads an aggregated result"
        assert len(rows) <= MAX_CHART_ROWS
        column_types = {c["name"]: c["type"] for c in query["columns"]}
        if chart["kind"] == "table":
            assert "x" not in chart and "y" not in chart
        else:
            assert chart["x"] in column_types and chart["y"] in column_types
            assert column_types[chart["y"]] in NUMERIC_TYPES
            assert column_types[chart["x"]] != "VARCHAR[]"


# --- [[job]] stays as it was ---------------------------------------------------------------


def test_jobs_are_still_declared_for_the_python_package() -> None:
    jobs = {j["name"]: j for j in MANIFEST["job"]}
    assert set(jobs) == set(REGISTRY)
    for name, spec in REGISTRY.items():
        assert tuple(jobs[name]["inputs"]) == spec.inputs
        assert tuple(jobs[name]["outputs"]) == spec.outputs
