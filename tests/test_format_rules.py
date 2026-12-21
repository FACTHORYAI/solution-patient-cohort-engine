"""Rules of formats 1 and 2 that need no engine, each shown to fail on a broken manifest.

`formatcheck.check_manifest` is run on this repository's manifest (format 3) and on the same
manifest as format 2, on a format-1 fixture (a format-1 platform must still read it), and on
copies with one thing broken. Every broken copy must be refused for the reason the rule gives.
The rules for format 3's spec are in `test_spec.py`; the manifest of this repository is format 3
and these tests derive its format-2 form (the spec taken out), so the format-2 rules stay proved.
"""

from __future__ import annotations

import copy
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import formatcheck
import pyarrow.parquet as pq
import pytest
from formatcheck import FormatError, check_manifest

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "format1_facthory.toml"

with (REPO / "facthory.toml").open("rb") as handle:
    FORMAT3: dict[str, Any] = tomllib.load(handle)
# The same solution read as format 2: its app has no spec, which format 2 does not have.
FORMAT2: dict[str, Any] = copy.deepcopy(FORMAT3)
FORMAT2["solution"]["contract"] = "2"
del FORMAT2["app"]["spec"]
with FIXTURE.open("rb") as handle:
    FORMAT1: dict[str, Any] = tomllib.load(handle)

Mutation = Callable[[dict[str, Any]], None]


def table(m: dict, name: str) -> dict:
    return next(t for t in m["table"] if t["name"] == name)


def query(m: dict, name: str) -> dict:
    return next(q for q in m["query"] if q["name"] == name)


def analysis(m: dict) -> dict:
    return m["analysis"][0]


def step(m: dict, keep: str) -> dict:
    return next(s for s in analysis(m)["step"] if s["keep"] == keep)


def case(m: dict, name: str) -> dict:
    return next(c for c in m["case"] if c["name"] == name)


def app_table(m: dict, name: str) -> dict:
    return next(t for t in m["app"]["table"] if t["name"] == name)


# --- the two manifests that must pass ----------------------------------------------------------


def test_this_repository_is_a_format_3_manifest_and_its_format_2_form_is_valid() -> None:
    assert FORMAT3["solution"]["contract"] == "3"
    check_manifest(FORMAT3, REPO)
    assert FORMAT2["solution"]["contract"] == "2" and "spec" not in FORMAT2["app"]
    check_manifest(FORMAT2, REPO)


def test_a_format_1_manifest_is_still_valid_format_1() -> None:
    assert FORMAT1["solution"]["contract"] == "1"
    assert not {"app", "analysis"} & set(FORMAT1)
    assert all("stage" not in t for t in FORMAT1["table"])
    check_manifest(FORMAT1, REPO)


def test_the_format_1_fixture_runs_its_cases_over_the_samples() -> None:
    """The fixture is not only well-formed: its SQL and expected files still agree."""
    con = duckdb.connect()
    for t in FORMAT1["table"]:
        con.register("_s", pq.read_table(REPO / t["sample"]))
        con.execute(f'CREATE TABLE "{t["name"]}" AS SELECT * FROM _s')
        con.unregister("_s")
    queries = {q["name"]: q for q in FORMAT1["query"]}
    assert FORMAT1["case"]
    for c in FORMAT1["case"]:
        q = queries[c["query"]]
        values = formatcheck.bind(q, c["params"], c["name"])
        relation = con.sql((REPO / q["sql"]).read_text(encoding="utf-8"), params=values)
        assert [str(t) for t in relation.types] == [col["type"] for col in q["columns"]], c["name"]
        want = duckdb.sql(f"SELECT * FROM read_parquet('{REPO / c['expected']}')").fetchall()
        got = relation.fetchall()
        if q["ordered"]:
            assert got == want, c["name"]
        else:
            assert sorted(map(repr, got)) == sorted(map(repr, want)), c["name"]


# --- format 2 breaks, one rule at a time -----------------------------------------------------


def make_cycle(m: dict) -> None:
    """Two tables of the same stage, each built from the other."""
    table(m, "posology")["built_from"] = ["notes", "clinical_entities"]
    table(m, "clinical_entities")["built_from"] = ["notes", "posology"]


def too_many_analyses(m: dict) -> None:
    for number in range(8):
        extra = copy.deepcopy(analysis(m))
        extra["name"] = f"copy_{number}"
        m["analysis"].append(extra)


def too_many_steps(m: dict) -> None:
    analysis(m)["step"] += [
        {"query": "cohort_narrowing", "keep": f"again_{n}", "stage": "result"} for n in range(10)
    ]


def a_second_analysis_with_other_columns(m: dict) -> None:
    other = copy.deepcopy(analysis(m))
    other["name"] = "other"
    next(s for s in other["step"] if s["keep"] == "narrowing")["query"] = "cohort_makeup"
    m["analysis"].append(other)
    m["app"]["analyses"] = ["drug_interaction", "other"]


def orphan_query(m: dict) -> None:
    extra = copy.deepcopy(query(m, "cohort_makeup"))
    extra.update(name="orphan", reads=["nothing_keeps_this"], answer="orphan")
    m["query"].append(extra)


def query_case_for_a_kept_read(m: dict) -> None:
    m["case"].append(
        {
            "name": "makeup_alone",
            "query": "cohort_makeup",
            "params": {},
            "expected": "cases/cohort_narrowing_default.parquet",
        }
    )


def story_step_on_a_kept_read(m: dict) -> None:
    m["story"]["step"].append({"query": "cohort_makeup", "keep": "makeup_in_story"})


def drop_case(m: dict, name: str) -> None:
    m["case"] = [c for c in m["case"] if c["name"] != name]


def same_criteria(m: dict) -> None:
    first = case(m, "drug_interaction_warfarin_nsaid")["criteria"]
    for name in ("drug_interaction_statin_several", "drug_interaction_empty_cohort"):
        case(m, name)["criteria"] = dict(first)


def swap_steps(m: dict) -> None:
    steps = analysis(m)["step"]
    i, j = [s["keep"] for s in steps].index("cohort"), [s["keep"] for s in steps].index("makeup")
    steps[i], steps[j] = steps[j], steps[i]


FORMAT2_BREAKS: list[tuple[str, Mutation, str]] = [
    # [[table]] lineage
    ("no stage", lambda m: table(m, "notes").pop("stage"), "missing \\['stage'\\]"),
    ("unknown stage", lambda m: table(m, "notes").update(stage="bronze"), "stage must be"),
    (
        "raw with built_from",
        lambda m: table(m, "notes").update(built_from=["posology"]),
        "raw table has no built_from",
    ),
    (
        "raw with built_by",
        lambda m: table(m, "notes").update(built_by="build_graph_nodes"),
        "raw table has no built_by",
    ),
    (
        "extracted without built_from",
        lambda m: table(m, "posology").pop("built_from"),
        "built_from is required",
    ),
    (
        "built_from names no table",
        lambda m: table(m, "posology").update(built_from=["nowhere"]),
        "which is no table",
    ),
    (
        "built_from itself",
        lambda m: table(m, "posology").update(built_from=["posology"]),
        "built from itself",
    ),
    (
        "built_from twice",
        lambda m: table(m, "posology").update(built_from=["notes", "notes"]),
        "a table twice",
    ),
    ("cycle in built_from", make_cycle, "cycle"),
    (
        "built_by names no query",
        lambda m: table(m, "graph_nodes").update(built_by="nothing"),
        "built_by names no query",
    ),
    (
        "built_by columns differ in type",
        lambda m: table(m, "graph_edges")["columns"][8].update(type="BIGINT"),
        "answers other columns",
    ),
    (
        "built_by columns differ in name",
        lambda m: table(m, "graph_nodes")["columns"][3].update(name="title"),
        "answers other columns",
    ),
    (
        "built_by reads outside built_from",
        lambda m: table(m, "graph_nodes").update(built_from=["notes", "posology"]),
        "outside built_from",
    ),
    # reads
    ("query reads a name that is nothing's", orphan_query, "an analysis must use it"),
    ("kept read has a query case", query_case_for_a_kept_read, "so no query case"),
    ("kept read in a story step", story_step_on_a_kept_read, "cannot be a story step"),
    ("read resolves to nothing", swap_steps, "resolves to no earlier step and no table"),
    (
        "read of a name no step keeps yet",
        lambda m: (
            step(m, "cohort").update(keep="cohort_later"),
            analysis(m).update(question="cohort_later"),
        ),
        "resolves to no earlier step and no table",
    ),
    # [[analysis]]
    ("too many analyses", too_many_analyses, "at most 8 analyses"),
    ("too many steps", too_many_steps, "1 to 16 steps"),
    (
        "analysis name twice",
        lambda m: m["analysis"].append(copy.deepcopy(m["analysis"][0])),
        "names are unique",
    ),
    ("analysis without a step", lambda m: analysis(m).update(step=[]), "1 to 16 steps"),
    ("unknown key in analysis", lambda m: analysis(m).update(colour="red"), "unknown"),
    (
        "blank analysis title",
        lambda m: analysis(m).update(title=" "),
        "title must not be blank",
    ),
    (
        "analysis title_de not a text",
        lambda m: analysis(m).update(title_de=5),
        "title_de must not be blank",
    ),
    (
        "built_from holds a non-name",
        lambda m: table(m, "posology").update(built_from=[3]),
        "built_from holds names",
    ),
    (
        "table name twice",
        lambda m: table(m, "posology").update(name="notes"),
        "\\[\\[table\\]\\] names are unique",
    ),
    (
        "query name twice",
        lambda m: query(m, "cohort_makeup").update(name="cohort_narrowing"),
        "\\[\\[query\\]\\] names are unique",
    ),
    (
        "query reads a table twice",
        lambda m: query(m, "cohort_makeup").update(reads=["cohort", "notes", "notes"]),
        "reads one twice",
    ),
    (
        "a kept-read query run only by a curated step",
        lambda m: (
            step(m, "makeup").update(stage="curated"),
            app_table(m, "makeup").update(result="cohort"),  # an app table reads results only
        ),
        "a result step must run it",
    ),
    ("question names no keep", lambda m: analysis(m).update(question="nothing"), "question"),
    (
        "step query not declared",
        lambda m: step(m, "narrowing").update(query="nothing"),
        "is not declared",
    ),
    ("keep twice", lambda m: step(m, "narrowing").update(keep="cohort"), "is not unique"),
    (
        "keep with a bad name",
        lambda m: step(m, "narrowing").update(keep="Narrowing"),
        "keep is not a valid name",
    ),
    ("unknown stage", lambda m: step(m, "narrowing").update(stage="final"), "stage must be"),
    (
        "keep named like a table with other columns",
        lambda m: step(m, "graph_nodes").update(query="build_graph_edges"),
        "must have the table's columns",
    ),
    (
        "step gives a value for a criterion",
        lambda m: step(m, "narrowing").update(params={"primary_drug": "aspirin"}),
        "may not give a value for criterion 'primary_drug'",
    ),
    (
        "question step gives a value for a criterion",
        lambda m: step(m, "cohort").update(params={"interacting_terms": "aspirin"}),
        "may not give a value for criterion",
    ),
    (
        "criterion declared differently (max)",
        lambda m: query(m, "cohort_narrowing")["params"][1].update(max=512),
        "declared differently",
    ),
    (
        "criterion declared differently (default)",
        lambda m: query(m, "cohort_narrowing")["params"][0].update(default="aspirin"),
        "declared differently",
    ),
    (
        "criterion declared differently (type)",
        lambda m: query(m, "cohort_narrowing")["params"][0].update(
            type="date", default="2024-01-01"
        ),
        "declared differently",
    ),
    (
        "criterion declared differently (nonempty)",
        lambda m: query(m, "cohort_narrowing")["params"][0].update(nonempty=False),
        "declared differently",
    ),
    (
        "step param not declared",
        lambda m: step(m, "connections").update(params={"limit": 3}),
        "is not declared",
    ),
    (
        "step param above max",
        lambda m: step(m, "connections").update(params={"max_nodes": 301}),
        "above max",
    ),
    # analysis cases
    (
        "expected misses a result step",
        lambda m: case(m, "drug_interaction_warfarin_nsaid")["expected"].pop("evidence"),
        "exactly the result steps",
    ),
    (
        "expected names a curated step",
        lambda m: case(m, "drug_interaction_warfarin_nsaid")["expected"].update(
            graph_nodes="cases/build_graph_nodes_sample.parquet"
        ),
        "exactly the result steps",
    ),
    (
        "expected file does not exist",
        lambda m: case(m, "drug_interaction_warfarin_nsaid")["expected"].update(
            cohort="cases/not_there.parquet"
        ),
        "does not exist",
    ),
    (
        "expected outside cases/",
        lambda m: case(m, "drug_interaction_warfarin_nsaid")["expected"].update(
            cohort="data/sample/notes.parquet"
        ),
        "Parquet file under cases/",
    ),
    (
        "criteria names a non-criterion",
        lambda m: case(m, "drug_interaction_warfarin_nsaid")["criteria"].update(max_nodes=3),
        "is not a criterion",
    ),
    (
        "criteria value breaks nonempty",
        lambda m: case(m, "drug_interaction_warfarin_nsaid")["criteria"].update(primary_drug=" "),
        "blank",
    ),
    (
        "criteria value of the wrong type",
        lambda m: case(m, "drug_interaction_warfarin_nsaid")["criteria"].update(primary_drug=3),
        "primary_drug: must be a text",
    ),
    (
        "only one analysis case",
        lambda m: (
            drop_case(m, "drug_interaction_empty_cohort")
            or drop_case(m, "drug_interaction_statin_several")
        ),
        "at least two cases",
    ),
    ("analysis cases with the same criteria", same_criteria, "different criteria"),
    (
        "case with a query and an analysis",
        lambda m: case(m, "drug_interaction_empty_cohort").update(query="cohort_by_drug"),
        "unknown",
    ),
    (
        "case with neither",
        lambda m: case(m, "drug_interaction_empty_cohort").pop("analysis"),
        "missing",
    ),
    (
        "case for an analysis that is not declared",
        lambda m: case(m, "drug_interaction_empty_cohort").update(analysis="nothing"),
        "analysis is not declared",
    ),
    (
        "query without a case",
        lambda m: drop_case(m, "cohort_narrowing_default"),
        "cohort_narrowing has no case",
    ),
    (
        "case names twice",
        lambda m: case(m, "drug_interaction_empty_cohort").update(name="cohort_narrowing_default"),
        "unique",
    ),
    # [app]
    ("app without a title", lambda m: m["app"].pop("title"), "missing \\['title'\\]"),
    ("app with an unknown key", lambda m: m["app"].update(theme="dark"), "unknown"),
    ("app without an analysis", lambda m: m["app"].update(analyses=[]), "at least one"),
    (
        "app names an analysis that is not declared",
        lambda m: m["app"].update(analyses=["nothing"]),
        "is not declared",
    ),
    (
        "app names an analysis twice",
        lambda m: m["app"].update(analyses=["drug_interaction", "drug_interaction"]),
        "one twice",
    ),
    (
        "app entry does not exist",
        lambda m: m["app"].update(entry="app/main.html"),
        r"app\.entry: names app/main\.html, which is not among the files",
    ),
    (
        "app entry is not an .html file",
        lambda m: m["app"].update(entry="app/main.js"),
        r"app\.entry: \"app/main\.js\" does not end with \.html",
    ),
    (
        "app table names no result",
        lambda m: app_table(m, "makeup").update(result="nothing"),
        "is kept by no step",
    ),
    ("app table twice", lambda m: app_table(m, "makeup").update(name="cohort"), "names are unique"),
    (
        "app table with an unknown key",
        lambda m: app_table(m, "makeup").update(sort="patients"),
        "unknown",
    ),
    (
        "app table results differ between analyses",
        a_second_analysis_with_other_columns,
        "different columns",
    ),
    (
        "key is no column",
        lambda m: app_table(m, "cohort").update(key="patient"),
        "is no column",
    ),
    (
        "key of a wrong type (list)",
        lambda m: app_table(m, "cohort").update(key="interacting_drugs"),
        "key must be VARCHAR, BIGINT or DATE",
    ),
    (
        "key of a wrong type (integer)",
        lambda m: app_table(m, "narrowing").update(key="step"),
        "key must be VARCHAR, BIGINT or DATE",
    ),
    (
        "too many app tables",
        lambda m: m["app"]["table"].extend(
            {"name": f"extra_{n}", "result": "cohort"} for n in range(12)
        ),
        "at most 16 tables",
    ),
    (
        "section reads no app table",
        lambda m: m["app"]["section"][1].update(reads=["makeup_of_nothing"]),
        "which is no \\[\\[app.table\\]\\]",
    ),
    (
        "section reads a result that is no app table",
        lambda m: m["app"]["section"][1].update(reads=["graph_nodes"]),
        "which is no \\[\\[app.table\\]\\]",
    ),
    (
        "section reads one twice",
        lambda m: m["app"]["section"][2].update(reads=["cohort", "cohort"]),
        "reads one twice",
    ),
    (
        "section name twice",
        lambda m: m["app"]["section"][1].update(name="criteria"),
        "names are unique",
    ),
    (
        "section without a title",
        lambda m: m["app"]["section"][1].pop("title"),
        "missing \\['title'\\]",
    ),
    (
        "too many sections",
        lambda m: m["app"]["section"].extend(
            {"name": f"extra_{n}", "title": "Extra", "reads": []} for n in range(12)
        ),
        "at most 16 sections",
    ),
    (
        "app entry is no .html file in app/",
        lambda m: m["app"].update(entry="README.md"),
        r"app\.entry: \"README\.md\" does not end with \.html",
    ),
    (
        "too many app actions",
        lambda m: m["app"].update(actions=[f"action-{n}" for n in range(17)]),
        "at most 16 names",
    ),
    (
        "app action with an upper-case letter",
        lambda m: m["app"].update(actions=["Open-investigation"]),
        "each name matches",
    ),
    (
        "app action that starts with a digit",
        lambda m: m["app"].update(actions=["1-open"]),
        "each name matches",
    ),
    (
        "app action name of 65 characters",
        lambda m: m["app"].update(actions=["a" + "b" * 64]),
        "each name matches",
    ),
    (
        "app action twice",
        lambda m: m["app"].update(actions=["open-investigation", "open-investigation"]),
        "names one twice",
    ),
    ("app actions not a list", lambda m: m["app"].update(actions="open"), "must be a list"),
    (
        "app table names a curated keep",
        lambda m: app_table(m, "makeup").update(result="graph_nodes"),
        "whose stage is 'result'",
    ),
    (
        "table built from a later stage",
        lambda m: (
            table(m, "posology").update(stage="curated"),
            table(m, "graph_nodes").update(stage="extracted"),
        ),
        "a later stage than",
    ),
    (
        "raw table built from nothing but an extracted one",
        lambda m: table(m, "clinical_entities").update(stage="raw", built_from=None),
        "raw table has no built_from",
    ),
    # [solution]
    (
        "contract not 1, 2 or 3",
        lambda m: m["solution"].update(contract="4"),
        r'solution\.contract: is "4": this reader reads formats "1", "2" and "3"',
    ),
]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [(mutate, message) for _name, mutate, message in FORMAT2_BREAKS],
    ids=[name for name, _m, _msg in FORMAT2_BREAKS],
)
def test_a_format_2_manifest_with_a_broken_rule_is_refused(mutate: Mutation, message: str) -> None:
    broken = copy.deepcopy(FORMAT2)
    mutate(broken)
    with pytest.raises(FormatError, match=message):
        check_manifest(broken, REPO)


def test_app_actions_are_optional_and_the_stage_order_allows_the_same_stage() -> None:
    plain = copy.deepcopy(FORMAT2)
    plain["app"].pop("actions")
    check_manifest(plain, REPO)
    same = copy.deepcopy(FORMAT2)  # an extracted table may be built from another extracted one
    table(same, "clinical_entities")["built_from"] = ["notes", "posology"]
    check_manifest(same, REPO)


def test_every_break_changes_the_manifest() -> None:
    """A mutation that changes nothing would prove nothing."""
    for name, mutate, _message in FORMAT2_BREAKS:
        broken = copy.deepcopy(FORMAT2)
        mutate(broken)
        assert broken != FORMAT2, name


# --- format 1 stays format 1 -----------------------------------------------------------------


def with_app(m: dict) -> None:
    m["app"] = {"title": "App", "analyses": ["x"]}


def with_analysis(m: dict) -> None:
    m["analysis"] = [{"name": "x"}]


def with_kept_read(m: dict) -> None:
    query(m, "drug_exposures")["reads"] = ["cohort"]


def with_analysis_case(m: dict) -> None:
    m["case"].append(
        {"name": "a", "analysis": "x", "criteria": {}, "expected": {"cohort": "cases/x.parquet"}}
    )


FORMAT1_BREAKS: list[tuple[str, Mutation, str]] = [
    ("[app] is reserved", with_app, "reserved"),
    ("[[analysis]] is reserved", with_analysis, "reserved"),
    (
        "a table has no stage",
        lambda m: table(m, "notes").update(stage="raw"),
        "unknown \\['stage'\\]",
    ),
    (
        "a table has no built_from",
        lambda m: table(m, "posology").update(built_from=["notes"]),
        "unknown \\['built_from'\\]",
    ),
    ("a read must be a table", with_kept_read, "which is no table"),
    ("no analysis case", with_analysis_case, "format 2"),
    (
        "a query without a case",
        lambda m: drop_case(m, "cohort_by_procedure_surgery"),
        "cohort_by_procedure has no case",
    ),
    ("another top-level table", lambda m: m.update(extra={}), "unknown tables"),
]


@pytest.mark.parametrize(
    ("mutate", "message"),
    [(mutate, message) for _name, mutate, message in FORMAT1_BREAKS],
    ids=[name for name, _m, _msg in FORMAT1_BREAKS],
)
def test_a_format_1_manifest_with_a_format_2_feature_is_refused(
    mutate: Mutation, message: str
) -> None:
    broken = copy.deepcopy(FORMAT1)
    mutate(broken)
    with pytest.raises(FormatError, match=message):
        check_manifest(broken, REPO)


def test_a_manifest_that_says_format_2_needs_format_2_tables() -> None:
    claims_two = copy.deepcopy(FORMAT1)
    claims_two["solution"]["contract"] = "2"
    with pytest.raises(FormatError, match="missing \\['stage'\\]"):
        check_manifest(claims_two, REPO)


def test_a_manifest_that_says_format_3_needs_format_2_tables_too() -> None:
    claims_three = copy.deepcopy(FORMAT1)
    claims_three["solution"]["contract"] = "3"
    with pytest.raises(FormatError, match="missing \\['stage'\\]"):
        check_manifest(claims_three, REPO)
