"""Self-check: facthory.toml against solution format 1 (docs/solution-format.md).

Reads the manifest and checks every rule of the specification that can be checked here:
patterns and caps, every path, each query's parameters against the `$names` in its file, each
file as one SELECT over only its declared tables, every case run in DuckDB over the sample
tables against its expected Parquet file, and the story's steps and charts.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import itertools
import re
import sys
import tomllib
from pathlib import Path
from typing import Any, NamedTuple

import duckdb
import formatcheck
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from formatcheck import (
    NAME,
    PARAM_NAME,
    bind,
    check_manifest,
    check_param_entry,
    inside_repo,
    only_keys,
)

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

MAX_ID = 128
MAX_OFFER_LINE = 300
MAX_GUIDE_CHARS = 20_000
MAX_SQL_BYTES = 64 * 1024
MAX_FILES = formatcheck.MAX_FILES
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_QUERIES = 32
MAX_PARAMS = 16
MAX_READS = 16
MAX_TABLES = 16
MAX_TEXT_BYTES = 1024
MAX_ANALYSES = 8
MAX_ANALYSIS_STEPS = 16
MAX_APP_TABLES = 16
MAX_APP_SECTIONS = 16
MAX_STORY_STEPS = 16
MAX_STORY_CHARTS = 16
MAX_CHART_ROWS = 1000

COLUMN_TYPES = {
    "VARCHAR", "BIGINT", "INTEGER", "DOUBLE", "DATE", "TIMESTAMP", "BOOLEAN", "VARCHAR[]",
}  # fmt: skip
NUMERIC_TYPES = {"BIGINT", "INTEGER", "DOUBLE"}
PARAM_TYPES = {"text", "integer", "number", "date", "boolean"}
CHART_KINDS = {"bar", "line", "table"}

TOP_LEVEL = {
    "solution",
    "offer",
    "guide",
    "table",
    "query",
    "story",
    "case",
    "job",
    "app",
    "analysis",
}

with (REPO / "facthory.toml").open("rb") as handle:
    MANIFEST: dict[str, Any] = tomllib.load(handle)

TABLES: list[dict] = MANIFEST.get("table", [])
QUERIES: list[dict] = MANIFEST.get("query", [])
CASES: list[dict] = MANIFEST.get("case", [])
ANALYSES: list[dict] = MANIFEST.get("analysis", [])
QUERY_CASES = [c for c in CASES if "query" in c]
ANALYSIS_CASES = [c for c in CASES if "analysis" in c]
TABLE_BY_NAME = {t["name"]: t for t in TABLES}
QUERY_BY_NAME = {q["name"]: q for q in QUERIES}
ANALYSIS_BY_NAME = {a["name"]: a for a in ANALYSES}
# A query that reads only sample tables can be run on its own; one that reads a kept result
# (a name that is no [[table]]) runs only inside an analysis.
STANDALONE = [q for q in QUERIES if set(q["reads"]) <= set(TABLE_BY_NAME)]


def referenced_paths() -> list[str]:
    paths = ["facthory.toml", MANIFEST["guide"]["instructions"]]
    paths += [t["sample"] for t in TABLES]
    paths += [q["sql"] for q in QUERIES]
    for case in CASES:
        expected = case["expected"]
        paths += list(expected.values()) if isinstance(expected, dict) else [expected]
    story = MANIFEST.get("story", {})
    paths += [story[k] for k in ("page", "page_de") if k in story]
    app = MANIFEST.get("app", {})
    if "entry" in app:
        paths += formatcheck.app_files(app["entry"], REPO)  # the entry and its files
    if "spec" in app:
        paths.append(app["spec"])  # format 3: the spec is one file, and names no other
    return list(dict.fromkeys(paths))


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
    assert {"solution", "offer", "guide", "app", "analysis"} <= set(MANIFEST)


def test_manifest_obeys_the_rules_that_need_no_engine() -> None:
    """Formats 2 and 3: lineage, analyses, criteria, reads, analysis cases, the app and its spec."""
    check_manifest(MANIFEST, REPO)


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
    assert s["contract"] == "3"
    packs = s["packs"]
    assert isinstance(packs, list) and 1 <= len(packs) <= MAX_PACKS
    assert all(isinstance(p, str) and PACK.match(p) for p in packs)
    assert packs == sorted(set(packs)), "packs are in ascending order, none twice"
    assert SCHEMA.match(s["schema"])
    assert isinstance(s["licence"], str) and s["licence"].strip()
    assert isinstance(s["health_related"], bool)


def test_version_follows_the_conversion() -> None:
    assert MANIFEST["solution"]["version"] == "0.7.0"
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
    for tool in (
        "describe_solution",
        "open_solution_app",
        "run_solution_sample",
        "run_solution",
        "map_solution_tables",
    ):
        assert tool in text
    assert "uv run" not in text and "python -m" not in text


# --- files and caps ------------------------------------------------------------------------


def test_the_file_cap_is_128_and_a_129th_file_is_refused() -> None:
    assert MAX_FILES == 128
    formatcheck.check_file_count([f"app/f{n}.js" for n in range(128)])
    with pytest.raises(formatcheck.FormatError, match="over 128"):
        formatcheck.check_file_count([f"app/f{n}.js" for n in range(129)])
    formatcheck.check_file_count(["a", "a"] * 100)  # the same file twice is one file


def test_every_path_exists_and_is_inside_the_caps() -> None:
    paths = referenced_paths()
    sizes = [inside_repo(p, p).stat().st_size for p in paths]
    formatcheck.check_file_count(paths)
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
            {"name", "sample", "synthetic", "licence", "columns", "stage"},
            {"built_from", "built_by"},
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
    """A query that reads the table, run on its own over the samples or as a step of an analysis
    (where the table may be an earlier step's kept table), fails without a `required` column."""
    standalone = [q for q in STANDALONE if table["name"] in q["reads"]]
    steps = [
        (analysis, index)
        for analysis in ANALYSES
        for index, step in enumerate(analysis["step"])
        if table["name"] in QUERY_BY_NAME[step["query"]]["reads"]
    ]
    assert standalone or steps, f"no query reads {table['name']}"
    kept = {a["name"]: run_analysis(a, {}) for a in ANALYSES}
    for column in table["columns"]:
        con = connect(drop=(table["name"], column["name"]))
        broken = False
        for query in standalone:
            try:
                run(query, bind(query, {}, query["name"]), con)
            except duckdb.BinderException:
                broken = True
        for analysis, index in steps:
            step = analysis["step"][index]
            earlier = {
                s["keep"]: kept[analysis["name"]][s["keep"]].table for s in analysis["step"][:index]
            }
            criteria = formatcheck.full_criteria(MANIFEST, analysis, {})
            query = QUERY_BY_NAME[step["query"]]
            values = bind(query, formatcheck.step_given(MANIFEST, analysis, step, criteria), "step")
            dropped = step_connection(
                analysis, index, earlier, drop=(table["name"], column["name"])
            )
            try:
                dropped.sql(sql_of(query), params=values).fetchall()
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
    assert all(NAME.match(name) for name in query["reads"]), where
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


@pytest.mark.parametrize("query", QUERIES, ids=lambda q: q["name"])
def test_declared_parameters_equal_the_names_in_the_file(query: dict) -> None:
    statements = duckdb.extract_statements(sql_of(query))
    assert len(statements) == 1, "a SQL file holds exactly one statement"
    assert statements[0].type == duckdb.StatementType.SELECT
    used = set(statements[0].named_parameters)
    assert all(PARAM_NAME.match(n) for n in used), f"only $name parameters: {sorted(used)}"
    assert used == {p["name"] for p in query["params"]}


@pytest.mark.parametrize("query", STANDALONE, ids=lambda q: q["name"])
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


@pytest.mark.parametrize("query", STANDALONE, ids=lambda q: q["name"])
def test_file_is_deterministic_and_declares_its_answer(query: dict) -> None:
    values = bind(query, {}, query["name"])
    names, types, rows = run(query, values)
    assert (names, types) == declared_columns(query)
    # The same answer from the same tables in the opposite row order: with ordered = true the
    # ORDER BY must fix the row order, with ordered = false only the set of rows must agree.
    _, _, reversed_rows = run(query, values, connect(reverse=True))
    assert same_rows(query["ordered"], reversed_rows, rows)


# --- [[case]] -----------------------------------------------------------------------------


def test_every_standalone_query_has_a_case_and_the_date_window_stays() -> None:
    assert {c["query"] for c in QUERY_CASES} == {q["name"] for q in STANDALONE}
    window = [
        c
        for c in QUERY_CASES
        if c["query"] == "cohort_by_drug"
        and c["params"].get("start_date")
        and c["params"].get("end_date")
    ]
    assert window


def compare_with_expected(
    query: dict, got: tuple[list, list, list], path: Path, where: str
) -> None:
    """The answer equals the expected Parquet file: columns, types, rows (order if ordered)."""
    names, types, rows = got
    expected = duckdb.sql(f"SELECT * FROM read_parquet('{path}')")
    assert (list(expected.columns), [str(t) for t in expected.types]) == declared_columns(query), (
        where
    )
    assert (names, types) == declared_columns(query), where
    want = expected.fetchall()
    assert same_rows(query["ordered"], rows, want), f"{where}: {len(rows)} vs {len(want)} rows"


@pytest.mark.parametrize("case", QUERY_CASES, ids=lambda c: c["name"])
def test_case_returns_exactly_its_expected_table(case: dict) -> None:
    only_keys(case, {"name", "query", "params", "expected"}, set(), f"[[case]] {case['name']}")
    assert NAME.match(case["name"])
    assert case["expected"].startswith("cases/") and case["expected"].endswith(".parquet")
    expected_path = inside_repo(case["expected"], case["name"])
    query = QUERY_BY_NAME[case["query"]]
    values = bind(query, case["params"], case["name"])
    compare_with_expected(query, run(query, values), expected_path, case["name"])


def test_case_names_are_unique() -> None:
    names = [c["name"] for c in CASES]
    assert len(set(names)) == len(names)


# --- [[analysis]] --------------------------------------------------------------------------


class Answer(NamedTuple):
    """What a step kept: DuckDB column names and types, the rows, and the table itself."""

    columns: list[str]
    types: list[str]
    rows: list[tuple]
    table: pa.Table


def step_connection(
    analysis: dict,
    index: int,
    kept: dict[str, pa.Table],
    hide: str | None = None,
    reverse: bool = False,
    drop: tuple[str, str] | None = None,
) -> duckdb.DuckDBPyConnection:
    """What a step can see: only the tables its query reads. A name resolves to the keep of an
    earlier step if one has it, else to the sample table. No file, URL or catalog is reachable."""
    query = QUERY_BY_NAME[analysis["step"][index]["query"]]
    con = duckdb.connect()
    for name in query["reads"]:
        if name == hide:
            continue
        arrow = kept[name] if name in kept else pq.read_table(REPO / TABLE_BY_NAME[name]["sample"])
        if drop and drop[0] == name:
            arrow = arrow.drop_columns([drop[1]])
        if reverse:
            arrow = arrow.take(list(range(arrow.num_rows - 1, -1, -1)))
        con.register("_input", arrow)
        con.execute(f'CREATE TABLE "{name}" AS SELECT * FROM _input')
        con.unregister("_input")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def run_analysis(
    analysis: dict,
    criteria: dict[str, Any],
    overrides: dict[str, Any] | None = None,
    reverse: bool = False,
    replace: dict[str, pa.Table] | None = None,
) -> dict[str, Answer]:
    """Run the steps in order over the samples, binding parameters as values; each kept result
    feeds the next. `overrides` replaces a non-criterion value, `replace` a kept table after
    its step (both for tests). Returns the Answer of every keep."""
    criteria = formatcheck.full_criteria(MANIFEST, analysis, criteria)
    kept: dict[str, pa.Table] = {}
    answers: dict[str, Answer] = {}
    for index, step in enumerate(analysis["step"]):
        query = QUERY_BY_NAME[step["query"]]
        given = formatcheck.step_given(MANIFEST, analysis, step, criteria)
        given |= {
            k: v for k, v in (overrides or {}).items() if k in {p["name"] for p in query["params"]}
        }
        values = bind(query, given, f"{analysis['name']}.{step['keep']}")
        relation = step_connection(analysis, index, kept, reverse=reverse).sql(
            sql_of(query), params=values
        )
        table = relation.to_arrow_table()
        answers[step["keep"]] = Answer(
            list(relation.columns),
            [str(t) for t in relation.types],
            [tuple(row.values()) for row in table.to_pylist()],
            table,
        )
        kept[step["keep"]] = (replace or {}).get(step["keep"], table)
    return answers


@pytest.mark.parametrize("case", ANALYSIS_CASES, ids=lambda c: c["name"])
def test_analysis_case_returns_exactly_its_expected_tables(case: dict) -> None:
    analysis = ANALYSIS_BY_NAME[case["analysis"]]
    answers = run_analysis(analysis, case["criteria"])
    for step in analysis["step"]:
        query, where = QUERY_BY_NAME[step["query"]], f"{case['name']}.{step['keep']}"
        answer = answers[step["keep"]]
        assert (answer.columns, answer.types) == declared_columns(query), where  # every keep
        if step["stage"] == "result":
            path = inside_repo(case["expected"][step["keep"]], where)
            compare_with_expected(query, (answer.columns, answer.types, answer.rows), path, where)


def cohort_sizes(analysis: dict, cases: list[dict]) -> list[int]:
    """The size of the question's answer in each case; an empty cohort must still leave every
    table well-formed, in its declared columns."""
    sizes = []
    for case in cases:
        answers = run_analysis(analysis, case["criteria"])
        sizes.append(len(answers[analysis["question"]].rows))
        if sizes[-1] == 0:
            for step in analysis["step"]:
                answer = answers[step["keep"]]
                declared = declared_columns(QUERY_BY_NAME[step["query"]])
                assert (answer.columns, answer.types) == declared
    return sizes


@pytest.mark.parametrize("analysis", ANALYSES, ids=lambda a: a["name"])
def test_analysis_has_cases_with_people_and_with_an_empty_cohort(analysis: dict) -> None:
    sizes = cohort_sizes(analysis, [c for c in ANALYSIS_CASES if c["analysis"] == analysis["name"]])
    assert 0 in sizes and any(sizes), sizes


def test_the_empty_cohort_check_can_fail() -> None:
    """The same cases with the criteria of the empty one replaced by non-empty ones."""
    analysis = ANALYSIS_BY_NAME["drug_interaction"]
    cases = [dict(c, criteria={}) for c in ANALYSIS_CASES if c["analysis"] == analysis["name"]]
    assert 0 not in cohort_sizes(analysis, cases)


@pytest.mark.parametrize("analysis", ANALYSES, ids=lambda a: a["name"])
def test_each_step_reads_exactly_its_declared_names_and_is_deterministic(analysis: dict) -> None:
    criteria = formatcheck.full_criteria(MANIFEST, analysis, {})
    reference = run_analysis(analysis, {})
    opposite = run_analysis(analysis, {}, reverse=True)
    kept: dict[str, pa.Table] = {}
    for index, step in enumerate(analysis["step"]):
        query = QUERY_BY_NAME[step["query"]]
        given = formatcheck.step_given(MANIFEST, analysis, step, criteria)
        values = bind(query, given, step["keep"])
        for name in query["reads"]:  # every declared read is needed
            absent = step_connection(analysis, index, kept, hide=name)
            with pytest.raises(duckdb.CatalogException):
                absent.sql(sql_of(query), params=values).fetchall()
        # the same answer from the same inputs in the opposite row order
        assert same_rows(
            query["ordered"], opposite[step["keep"]].rows, reference[step["keep"]].rows
        )
        kept[step["keep"]] = reference[step["keep"]].table


def kept_rows(answers: dict[str, Answer], keep: str) -> list[dict]:
    answer = answers[keep]
    return [dict(zip(answer.columns, row, strict=True)) for row in answer.rows]


CRITERIA_FOR_INVARIANTS = [
    {},
    {"primary_drug": "warfarin", "interacting_terms": "no such drug"},
    {"primary_drug": "no such drug"},
    {"primary_drug": "statin", "interacting_terms": "warfarin,amlodipine,levothyroxine"},
    {"primary_drug": "ASPIRIN", "interacting_terms": "aspirin,apixaban"},
    {"primary_drug": "o", "interacting_terms": "a,e"},
]


@pytest.mark.parametrize("criteria", CRITERIA_FOR_INVARIANTS, ids=lambda c: str(sorted(c.values())))
def test_narrowing_never_rises_and_ends_at_the_cohort(criteria: dict) -> None:
    answers = run_analysis(ANALYSIS_BY_NAME["drug_interaction"], criteria)
    narrowing = kept_rows(answers, "narrowing")
    assert [r["step"] for r in narrowing] == list(range(1, len(narrowing) + 1))
    assert [r["key"] for r in narrowing] == [
        "all_patients",
        "on_primary_drug",
        "with_interacting_drug",
    ]
    patients = [r["patients"] for r in narrowing]
    assert all(later <= earlier for earlier, later in itertools.pairwise(patients))
    cohort_patients = {r["subject_id"] for r in kept_rows(answers, "cohort")}
    assert patients[-1] == len(cohort_patients)
    # the other tables are about the people of the cohort, and add up to it
    assert {r["subject_id"] for r in kept_rows(answers, "evidence")} <= cohort_patients
    makeup = kept_rows(answers, "makeup")
    for dimension in ("age_band", "first_event_month"):
        total = sum(r["patients"] for r in makeup if r["dimension"] == dimension)
        assert total == len(cohort_patients), dimension
    if not cohort_patients:
        assert not makeup and not kept_rows(answers, "connections")


def test_connections_keep_the_busiest_nodes_and_say_how_many_there_are() -> None:
    analysis = ANALYSIS_BY_NAME["drug_interaction"]
    everything = kept_rows(run_analysis(analysis, {}), "connections")
    nodes = {r["source_id"] for r in everything} | {r["target_id"] for r in everything}
    assert everything and {r["nodes_total"] for r in everything} == {len(nodes)}
    degree: dict[str, int] = {}
    for r in everything:
        degree[r["source_id"]] = r["source_connections"]
        degree[r["target_id"]] = r["target_connections"]
    for limit in (1, 2, 3, 4, 5, len(nodes)):
        shown = kept_rows(run_analysis(analysis, {}, overrides={"max_nodes": limit}), "connections")
        top = set(sorted(degree, key=lambda node: (-degree[node], node))[:limit])
        assert shown == [r for r in everything if r["source_id"] in top and r["target_id"] in top]
        assert all(r["nodes_total"] == len(nodes) for r in shown)
    only_one = run_analysis(analysis, {}, overrides={"max_nodes": 1})
    assert kept_rows(only_one, "connections") == []


def test_evidence_keeps_an_edge_that_has_no_span() -> None:
    """The sample has no edge without a span, so one edge of a copy of the graph loses its."""
    analysis = ANALYSIS_BY_NAME["drug_interaction"]
    base = run_analysis(analysis, {})
    edges = base["graph_edges"].table.to_pylist()
    hit = next(
        r for r in edges if r["relationship"] == "RXNORM_CODE" and r["source_id"] == "Patient:10001"
    )
    hit["evidence_start"] = hit["evidence_end"] = None
    changed = pa.Table.from_pylist(edges, schema=base["graph_edges"].table.schema)
    answers = run_analysis(analysis, {}, replace={"graph_edges": changed})
    before, after = kept_rows(base, "evidence"), kept_rows(answers, "evidence")
    assert len(after) == len(before)  # the row stays, with its text
    lost = [r for r in after if r["start"] is None]
    assert len(lost) == 1 and lost[0]["end"] is None and lost[0]["text"]
    assert lost[0]["note_id"] == hit["evidence_document_id"]
    same_note = [r for r in after if r["note_id"] == hit["evidence_document_id"]]
    starts = [r["start"] for r in same_note if r["kind"] == lost[0]["kind"]]
    assert starts == sorted(starts, key=lambda v: (v is None, v or 0))  # a null span sorts last


def independent_rules():
    """tools/make_cases.py: the expected-table logic, written in Python from the sample tables."""
    spec = importlib.util.spec_from_file_location("make_cases", REPO / "tools" / "make_cases.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_cases"] = module
    spec.loader.exec_module(module)
    return module


DIFFERENTIAL = [
    ({}, None),
    ({"primary_drug": "%", "interacting_terms": "%"}, None),
    ({"primary_drug": "warf_rin", "interacting_terms": "ibu%"}, None),
    ({"primary_drug": "warf_rin"}, None),
    ({"interacting_terms": "ibu%,napro_en"}, None),
    ({"primary_drug": "aspirin", "interacting_terms": "aspirin"}, None),  # primary is interacting
    ({"primary_drug": "ASPIRIN", "interacting_terms": "Aspirin,apixaban,"}, None),
    ({"primary_drug": "statin", "interacting_terms": "warfarin,amlodipine,levothyroxine"}, None),
    ({"primary_drug": "o", "interacting_terms": "a,e"}, 3),
    ({"primary_drug": "o", "interacting_terms": "a,e"}, 1),
    ({"primary_drug": "warfarin"}, 2),
    ({"primary_drug": "no such drug"}, None),
]


@pytest.mark.parametrize(("criteria", "max_nodes"), DIFFERENTIAL, ids=lambda v: str(v))
def test_every_result_table_equals_the_independent_python_logic(
    criteria: dict, max_nodes: int | None
) -> None:
    """The SQL over the built graph against the Python rules, for criteria no case uses: plain
    contains (a % or _ is an ordinary character), a drug that is primary and interacting, and a
    max_nodes below the number of nodes."""
    rules = independent_rules()
    analysis = ANALYSIS_BY_NAME["drug_interaction"]
    overrides = {} if max_nodes is None else {"max_nodes": max_nodes}
    got = run_analysis(analysis, criteria, overrides=overrides)
    want = rules.run_analysis(
        MANIFEST, rules.read_tables(MANIFEST), analysis, criteria, overrides or None
    )
    for step in analysis["step"]:
        query = QUERY_BY_NAME[step["query"]]
        assert same_rows(query["ordered"], got[step["keep"]].rows, want[step["keep"]]), step["keep"]


NOTE_COLUMNS = [c["name"] for c in TABLE_BY_NAME["notes"]["columns"]]


def test_age_bands_at_their_edges() -> None:
    """Birth dates the sample lacks: under 18, the 18/40/65/80 edges, a 29 February birthday
    before and after the birthday, no date of birth, a birth date after the event, no gender."""
    rules = independent_rules()
    d = dt.date
    people = {  # subject: (date_of_birth, first event, gender)
        "a": (d(2000, 1, 1), d(1999, 6, 1), "F"),  # born after the event
        "b": (d(2010, 6, 15), d(2020, 1, 1), "M"),
        "c": (d(1990, 3, 1), d(2020, 2, 29), "F"),
        "d": (None, d(2020, 1, 1), None),
        "e": (d(2000, 2, 29), d(2018, 2, 28), "M"),  # birthday not yet reached
        "f": (d(2000, 2, 29), d(2018, 3, 1), "M"),  # reached
        "g": (d(1960, 1, 1), d(2025, 1, 1), "F"),  # exactly 65
        "h": (d(1945, 1, 1), d(2025, 1, 1), "F"),  # exactly 80
        "i": (d(1960, 1, 2), d(2025, 1, 1), "F"),  # one day short of 65
        "j": (d(1975, 5, 5), d(2030, 5, 5), "F"),  # exactly 55, on a later event too
    }
    cohort = [
        {
            "subject_id": s,
            "event_date": ev,
            "primary_drug": "x",
            "interacting_drugs": ["y", "z"][: 1 + i % 2],
        }
        for i, (s, (_dob, ev, _g)) in enumerate(people.items())
    ]
    cohort.append(
        {
            "subject_id": "j",
            "event_date": d(2031, 1, 1),
            "primary_drug": "x",
            "interacting_drugs": ["y"],
        }
    )
    notes = [
        dict(zip(NOTE_COLUMNS, (f"n{s}", s, ev, "t", g, dob), strict=True))
        for s, (dob, ev, g) in people.items()
    ]
    schema = pa.schema(
        [
            ("subject_id", pa.string()),
            ("event_date", pa.date32()),
            ("primary_drug", pa.string()),
            ("interacting_drugs", pa.list_(pa.string())),
        ]
    )
    con = duckdb.connect()
    con.register("_c", pa.Table.from_pylist(cohort, schema=schema))
    con.execute("CREATE TABLE cohort AS SELECT * FROM _c")
    con.register("_n", pq.read_table(REPO / TABLE_BY_NAME["notes"]["sample"]).schema.empty_table())
    con.execute("CREATE TABLE notes AS SELECT * FROM _n")
    for note in notes:
        con.execute("INSERT INTO notes VALUES (?, ?, ?, ?, ?, ?)", list(note.values()))
    got = con.sql(sql_of(QUERY_BY_NAME["cohort_makeup"])).fetchall()
    want = rules.cohort_makeup({"cohort": cohort, "notes": notes}, {})
    assert got == want
    bands: dict[str, int] = {}
    genders: dict[str, int] = {}
    for dimension, value, patients, series in got:
        if dimension == "age_band":
            bands[value] = bands.get(value, 0) + patients
            genders[series] = genders.get(series, 0) + patients
    assert bands == {"unknown": 2, "under_18": 2, "18_39": 2, "40_64": 2, "65_79": 1, "80_plus": 1}
    assert genders == {"F": 6, "M": 3, "unknown": 1}
    months = [(value, patients) for dimension, value, patients, _s in got
              if dimension == "first_event_month"]  # fmt: skip
    first_months = sorted(f"{ev:%Y-%m}" for _dob, ev, _g in people.values())
    assert months == [(m, first_months.count(m)) for m in sorted(set(first_months))]
    assert [m for m, _n in months] == sorted(m for m, _n in months)  # month ascending
    assert ("2030-05", 1) in months and not any(m.startswith("2031") for m, _n in months)


MAKEUP_DIMENSIONS = ["age_band", "first_event_month", "interacting_drug"]
MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def makeup_order(row: dict) -> tuple:
    """The documented order: dimension; a month ascending; the others by patients descending,
    then value, then series (a null last)."""
    by_month = row["dimension"] == "first_event_month"
    series = row["series"]
    return (
        row["dimension"],
        0 if by_month else -row["patients"],
        row["value"],
        series is None,
        series or "",
    )


@pytest.mark.parametrize("criteria", CRITERIA_FOR_INVARIANTS, ids=lambda c: str(sorted(c.values())))
def test_makeup_holds_exactly_what_the_app_draws(criteria: dict) -> None:
    """Three dimensions; a series only on the age bands (the gender); a month as YYYY-MM; the
    documented order; an empty cohort gives a well-formed table with no rows."""
    answers = run_analysis(ANALYSIS_BY_NAME["drug_interaction"], criteria)
    assert answers["makeup"].columns == ["dimension", "value", "patients", "series"]
    assert answers["makeup"].table.schema.field("series").type == pa.string()
    makeup = kept_rows(answers, "makeup")
    cohort = kept_rows(answers, "cohort")
    assert {r["dimension"] for r in makeup} <= set(MAKEUP_DIMENSIONS)
    assert makeup == sorted(makeup, key=makeup_order)
    for r in makeup:
        assert (r["series"] is not None) == (r["dimension"] == "age_band"), r
        if r["dimension"] == "first_event_month":
            assert MONTH.match(r["value"]), r
        if r["dimension"] == "age_band":
            assert r["series"] in {"F", "M", "unknown"}, r
    first: dict[str, dt.date] = {}
    for r in cohort:
        first[r["subject_id"]] = min(first.get(r["subject_id"], r["event_date"]), r["event_date"])
    months: dict[str, int] = {}
    for date in first.values():
        months[f"{date:%Y-%m}"] = months.get(f"{date:%Y-%m}", 0) + 1
    assert {r["value"]: r["patients"] for r in makeup if r["dimension"] == "first_event_month"} == (
        months
    )
    drugs = {(r["subject_id"], d) for r in cohort for d in r["interacting_drugs"]}
    assert sum(r["patients"] for r in makeup if r["dimension"] == "interacting_drug") == len(drugs)
    if not cohort:
        assert makeup == []


@pytest.mark.parametrize("criteria", CRITERIA_FOR_INVARIANTS, ids=lambda c: str(sorted(c.values())))
def test_cohort_is_ordered_oldest_first(criteria: dict) -> None:
    """The app's cohort table is sorted by date, oldest first, and shows the first 500 of a
    large one: the kept table must come in that order, and the order must be total."""
    cohort = kept_rows(run_analysis(ANALYSIS_BY_NAME["drug_interaction"], criteria), "cohort")
    keys = [(r["event_date"], r["subject_id"], r["primary_drug"]) for r in cohort]
    assert keys == sorted(keys), "oldest first, then subject, then primary drug"
    assert len(keys) == len(set(keys)), "a row is one subject, date and drug"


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
