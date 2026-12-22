"""The app's spec (`app/spec.json`, solution format 3) and the Python port that checks it.

`tests/formatcheck.py` ports the platform's reader: the binding grammar (`parse_binding`,
`resolve_binding`) and the spec's rules (`check_spec`), with the manifest's `[app]` checks. Four
things hold the port to the reader:

- the grammar's own conformance vectors, `tests/fixtures/binding.json`, copied unmodified and
  pinned by hash, every `accepted` and `refused` entry run with the same refusal path and code;
- the reader's verdicts on every mutated copy of this solution in
  `tests/fixtures/spec_verdicts.json` (built by `tests/spec_corpus.py`): each must get the same
  verdict from the port, accepted or refused at the same key;
- the reader's float spellings and the size of a block, `tests/fixtures/float_spellings.json` and
  `tests/fixtures/repro_1e21.json`;
- the cases of this file, each shown to be refused at its key on this solution's spec.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import tomllib
from pathlib import Path
from typing import Any

import formatcheck
import pytest
import spec_corpus
from formatcheck import (
    BindingRefusal,
    FormatError,
    SpecError,
    check_manifest,
    check_spec,
    compact_size,
    load_json,
    parse_binding,
    parse_binding_text,
    read_spec,
    resolve_binding,
)

REPO = Path(__file__).resolve().parent.parent
VECTORS = REPO / "tests" / "fixtures" / "binding.json"
SPEC_PATH = REPO / "app" / "spec.json"

# The platform's binding grammar conformance vectors, version 1, unmodified. A change to the grammar
# is a new file here, with its hash, and a port that passes it.
VECTORS_SHA256 = "bb8de43a265652357d2a7e4e776f7221ae07e12fc0c770fab31bed5069689b36"
# The platform's conformance vectors of a live block's whole spec, version 1, unmodified.
LIVE_VECTORS = REPO / "tests" / "fixtures" / "live_spec.json"
LIVE_VECTORS_SHA256 = "96ef6cc8a23691df6998fdee9b990c27cd2d37fefba52fc1c2f36e41af2955ef"

with (REPO / "facthory.toml").open("rb") as handle:
    MANIFEST: dict[str, Any] = tomllib.load(handle)

SPEC_TEXT = SPEC_PATH.read_text(encoding="utf-8")


def spec() -> dict[str, Any]:
    return load_json(SPEC_TEXT, unique_keys=True)


def refused(value: Any, key: str, fragment: str) -> None:
    with pytest.raises(SpecError) as info:
        check_spec(MANIFEST, value)
    assert info.value.key == key, info.value
    assert fragment in info.value.reason, info.value


def refused_file(data: bytes, key: str, fragment: str) -> None:
    with pytest.raises(SpecError) as info:
        read_spec(MANIFEST, {"app/spec.json": data})
    assert info.value.key == key, info.value
    assert fragment in info.value.reason, info.value


def block_index(node: str, section: str, nth: int = 0) -> int:
    found = [
        i
        for i, entry in enumerate(spec()["blocks"])
        if entry["section"] == section and entry["block"]["node"] == node
    ]
    return found[nth]


# Where this solution's blocks are, by what they are.
CRITERIA = block_index("criteria", "criteria")
X_ORDER = block_index("datachart", "who", 2)
NARROWING = block_index("datachart", "narrows")
DRUGS = block_index("datachart", "who", 0)
COHORT = block_index("table", "who")
NETWORK = block_index("network", "connections")
EVIDENCE = block_index("passages", "evidence")
TEXT = block_index("text", "who")


# --- the vectors -----------------------------------------------------------------------------


def vectors() -> dict[str, Any]:
    return load_json(VECTORS.read_text(encoding="utf-8"))


def test_the_vectors_are_the_platforms_file_unmodified() -> None:
    assert hashlib.sha256(VECTORS.read_bytes()).hexdigest() == VECTORS_SHA256


def test_the_limits_the_vectors_state_are_the_ports() -> None:
    limits = vectors()["limits"]
    assert limits["bytes"] == formatcheck.BINDING_MAX_BYTES
    assert limits["raw_bytes"] == formatcheck.BINDING_MAX_RAW_BYTES
    assert limits["columns"] == formatcheck.BINDING_MAX_COLUMNS
    assert limits["conditions"] == formatcheck.BINDING_MAX_CONDITIONS
    assert limits["in"] == formatcheck.BINDING_MAX_IN
    assert limits["text"] == formatcheck.BINDING_MAX_TEXT
    assert limits["measures"] == formatcheck.BINDING_MAX_MEASURES
    assert limits["groups"] == formatcheck.BINDING_MAX_GROUPS
    assert limits["rows"] == formatcheck.BINDING_MAX_ROWS
    assert limits["cells"] == formatcheck.BINDING_MAX_CELLS
    assert limits["database_rows"] == formatcheck.BINDING_MAX_DATABASE_ROWS
    assert limits["sort"] == formatcheck.BINDING_MAX_SORT
    assert limits["wildcards"] == formatcheck.BINDING_MAX_WILDCARDS
    assert limits["exact"] == formatcheck.BINDING_MAX_EXACT
    assert limits["number_chars"] == formatcheck.BINDING_MAX_NUMBER_CHARS


def source_columns(name: str) -> list[tuple[str, str]]:
    return [(c["name"], c["kind"]) for c in vectors()["sources"][name]]


def run(entry: dict[str, Any]) -> dict[str, Any]:
    """An entry through the shape check and the resolution, as the Rust tests run it."""
    if "text" in entry:
        binding = parse_binding_text(entry["text"])
    else:
        binding = parse_binding(entry["binding"])
    return resolve_binding(binding, source_columns(entry["source"]))


ACCEPTED = vectors()["accepted"]
REFUSED = vectors()["refused"]


@pytest.mark.parametrize("entry", ACCEPTED, ids=[e["name"] for e in ACCEPTED])
def test_an_accepted_vector_resolves_to_its_columns_param_and_limit(entry: dict[str, Any]) -> None:
    resolved = run(entry)
    assert resolved["outputs"] == [(c["name"], c["kind"]) for c in entry["columns"]]
    assert resolved["limit"] == entry["limit"]
    assert resolved["param"] == entry["param"]


@pytest.mark.parametrize("entry", REFUSED, ids=[e["name"] for e in REFUSED])
def test_a_refused_vector_is_refused_at_its_path_with_its_code(entry: dict[str, Any]) -> None:
    with pytest.raises(BindingRefusal) as info:
        run(entry)
    assert (info.value.path, info.value.code) == (entry["path"], entry["code"])


def test_the_vectors_the_port_covers_are_all_of_accepted_and_refused() -> None:
    # What the port leaves out is the statement's text (`compile`: each accepted entry's `sql` and
    # `relation`) and the reader's value typing (`bind_param`: the `params` list and each accepted
    # entry's `param_value`). The spec check needs neither.
    assert len(ACCEPTED) == 102 and len(REFUSED) == 156
    assert len(vectors()["params"]) == 22
    assert sum("param_value" in e for e in ACCEPTED) == 8


# --- the live block's spec vectors ----------------------------------------------------------


def live_vectors() -> dict[str, Any]:
    return load_json(LIVE_VECTORS.read_text(encoding="utf-8"))


def test_the_live_spec_vectors_are_the_platforms_file_unmodified() -> None:
    assert hashlib.sha256(LIVE_VECTORS.read_bytes()).hexdigest() == LIVE_VECTORS_SHA256


def live_run(entry: dict[str, Any]) -> Any:
    columns = [(c["name"], c["kind"]) for c in live_vectors()["sources"][entry["source"]]]
    if "text" in entry:
        return formatcheck.live_check_text(entry["text"], columns)
    return formatcheck.live_check(entry["spec"], columns)


LIVE_ACCEPTED = live_vectors()["accepted"]
LIVE_REFUSED = live_vectors()["refused"]


def test_the_live_spec_limits_are_the_vectors_count() -> None:
    assert len(LIVE_ACCEPTED) == 41 and len(LIVE_REFUSED) == 180


@pytest.mark.parametrize("entry", LIVE_ACCEPTED, ids=[e["name"] for e in LIVE_ACCEPTED])
def test_an_accepted_live_spec_vector_passes(entry: dict[str, Any]) -> None:
    live_run(entry)


@pytest.mark.parametrize("entry", LIVE_REFUSED, ids=[e["name"] for e in LIVE_REFUSED])
def test_a_refused_live_spec_vector_is_refused_at_its_path_with_its_code(
    entry: dict[str, Any],
) -> None:
    with pytest.raises(BindingRefusal) as info:
        live_run(entry)
    assert (info.value.path, info.value.code) == (entry["path"], entry["code"])


# --- the real spec ---------------------------------------------------------------------------


def test_the_spec_passes_the_reader_s_rules_against_the_manifest() -> None:
    check_manifest(MANIFEST, REPO)
    blocks = read_spec(MANIFEST, {"app/spec.json": SPEC_PATH.read_bytes()})
    assert blocks is not None and len(blocks) == 12


def test_the_spec_is_within_the_caps_and_written_as_plain_utf_8() -> None:
    data = SPEC_PATH.read_bytes()
    assert len(data) <= formatcheck.MAX_APP_SPEC_BYTES
    value = spec()
    assert value["v"] == 1 and len(value["blocks"]) <= formatcheck.MAX_APP_SPEC_BLOCKS
    for entry in value["blocks"]:
        assert compact_size(entry["block"]) <= formatcheck.MAX_APP_BLOCK_BYTES
    assert "\\u" not in SPEC_TEXT, "umlauts are written as they are"


def test_every_section_has_a_block_and_the_blocks_follow_the_section_order() -> None:
    sections = [s["name"] for s in MANIFEST["app"]["section"]]
    order = [entry["section"] for entry in spec()["blocks"]]
    assert set(order) == set(sections)
    assert order == sorted(order, key=sections.index), "the blocks are written in section order"
    assert {s: order.count(s) for s in sections} == {
        "criteria": 1,
        "narrows": 2,
        "who": 5,
        "connections": 2,
        "evidence": 2,
    }


def test_the_criteria_block_shows_the_run_s_arguments_with_the_terms_widget() -> None:
    block = spec()["blocks"][CRITERIA]["block"]
    assert block["node"] == "criteria"
    assert block["widget"] == {"interacting_terms": "terms"}
    assert "binding" not in block
    question = next(
        s
        for s in MANIFEST["analysis"][0]["step"]
        if s["keep"] == MANIFEST["analysis"][0]["question"]
    )
    declared = {
        p["name"] for q in MANIFEST["query"] if q["name"] == question["query"] for p in q["params"]
    }
    assert set(block["labels"]) == declared == {"primary_drug", "interacting_terms"}


def test_the_network_is_bound_to_the_edge_table_connections() -> None:
    block = spec()["blocks"][NETWORK]["block"]
    assert block["node"] == "network"
    assert block["binding"]["source"] == {"kind": "table", "id": "connections"}


def test_who_sets_the_page_s_subject_and_evidence_filters_on_it() -> None:
    blocks = spec()["blocks"]
    assert blocks[COHORT]["block"]["select"] == {"param": "subject", "column": "subject_id"}
    where = blocks[EVIDENCE]["block"]["binding"]["where"]
    assert where == [{"column": "subject_id", "op": "=", "value": {"param": "subject"}}]


def pairs(value: Any) -> list[dict[str, Any]]:
    """Every `{"en": …}` object in a block, which is a text in two languages."""
    found: list[dict[str, Any]] = []
    if isinstance(value, dict):
        if "en" in value:
            found.append(value)
        for item in value.values():
            found += pairs(item)
    elif isinstance(value, list):
        for item in value:
            found += pairs(item)
    return found


def test_every_text_is_given_in_english_and_german_and_names_only_declared_criteria() -> None:
    declared = {
        p["name"]
        for q in MANIFEST["query"]
        if q["name"] == "cohort_drug_interaction"
        for p in q["params"]
    }
    seen = 0
    for entry in spec()["blocks"]:
        for pair in pairs(entry["block"]):
            seen += 1
            assert set(pair) == {"en", "de"}, pair
            assert all(isinstance(t, str) and t.strip() for t in pair.values()), pair
            for text in pair.values():
                for part in text.split("{")[1:]:
                    name = part.split("}")[0]
                    assert name.startswith("criteria.") and name[9:] in declared, (name, text)
    assert seen > 30


# --- the reader's cases for the spec, on this spec -------------------------------------------


def test_the_file_rules_the_size_and_the_json() -> None:
    data = SPEC_PATH.read_bytes()
    padded = data + b" " * (formatcheck.MAX_APP_SPEC_BYTES - len(data))
    read_spec(MANIFEST, {"app/spec.json": padded})  # exactly 512 KiB passes
    refused_file(padded + b" ", "app.spec", "512 KiB")
    refused_file(b"{ not json", "app.spec", "not valid JSON")
    refused_file(b"\xff\xfe", "app.spec", "not valid JSON")
    refused_file(b"[]", "app.spec", "a spec is a JSON object")
    with pytest.raises(SpecError, match="not among the files"):
        read_spec(MANIFEST, {})


@pytest.mark.parametrize(
    "text",
    [
        '{"v": 1, "v": 2, "blocks": []}',
        '{"v": 1, "blocks": [], "blocks": []}',
        '{"v": 1, "blocks": [{"section": "who", "section": "evidence", "block": {"node": "a"}}]}',
        '{"v": 1, "blocks": [{"section": "who", "block": {"node": "a", "node": "b"}}]}',
        '{"v": 1, "blocks": [{"section": "who", "block": {"node": "a", "x": {"y": 1, "y": 2}}}]}',
    ],
)
def test_a_key_given_twice_is_refused_at_any_depth(text: str) -> None:
    refused_file(text.encode(), "app.spec", "given twice")


def test_the_same_key_in_different_objects_is_no_repeat() -> None:
    # `primary_drug` is a key of the labels and of the widget: two objects, one key each.
    text = (
        '{"v": 1, "blocks": [{"section": "criteria", "block": {"v": 1, "node": "criteria", '
        '"labels": {"primary_drug": "Drug"}, "widget": {"primary_drug": "terms"}}}]}'
    )
    assert read_spec(MANIFEST, {"app/spec.json": text.encode()}) is not None


def test_a_large_integer_of_a_spec_is_a_number() -> None:
    # An `x_order` takes numbers: one past 64 bits is read as a float, as the reader reads it.
    value = spec()
    value["blocks"][X_ORDER]["block"]["x_order"] = ["BIG", 7, 1.5]
    text = json.dumps(value).replace('"BIG"', "123456789012345678901234567890")
    blocks = read_spec(MANIFEST, {"app/spec.json": text.encode()})
    assert blocks is not None
    assert all(isinstance(n, int | float) for n in blocks[X_ORDER]["block"]["x_order"])


def changed(change: Any) -> dict[str, Any]:
    value = spec()
    change(value)
    return value


def test_the_top_of_the_spec() -> None:
    refused(changed(lambda s: s.update(v=2)), "app.spec.v", "version 1")
    refused(changed(lambda s: s.update(v=1.0)), "app.spec.v", "version 1")
    refused(changed(lambda s: s.pop("v")), "app.spec.v", "missing")
    refused(changed(lambda s: s.update(extra=1)), "app.spec.extra", "takes v, blocks")
    refused(changed(lambda s: s.pop("blocks")), "app.spec.blocks", "missing")
    refused(changed(lambda s: s.update(blocks={"0": 1})), "app.spec.blocks", "is not an array")


def test_a_spec_with_no_block_is_accepted() -> None:
    assert check_spec(MANIFEST, {"v": 1, "blocks": []}) == []


def test_33_blocks_are_refused_and_32_pass() -> None:
    block = {"section": "who", "block": {"v": 1, "node": "text", "text": "x"}}
    assert len(check_spec(MANIFEST, {"v": 1, "blocks": [block] * 32})) == 32
    refused({"v": 1, "blocks": [block] * 33}, "app.spec.blocks", "33 blocks")


def test_a_block_of_exactly_64_kib_of_compact_json_passes_and_one_byte_more_is_refused() -> None:
    def padded(target: int, unit: str) -> dict[str, Any]:
        def change(s: dict[str, Any]) -> None:
            edit = spec_corpus.padded_block(target, unit)
            s["blocks"][edit[1][1]]["block"]["value_labels"] = spec_corpus._value(edit[2])

        return changed(change)

    for unit in ("x", "é"):
        exact = padded(65_536, unit)
        assert compact_size(exact["blocks"][X_ORDER]["block"]) == 65_536
        check_spec(MANIFEST, exact)
        refused(padded(65_537, unit), f"app.spec.blocks[{X_ORDER}]", "64 KiB")


FLOATS = json.loads((REPO / "tests" / "fixtures" / "float_spellings.json").read_text("utf-8"))


@pytest.mark.parametrize("pair", FLOATS["pairs"], ids=[p["value"] for p in FLOATS["pairs"]])
def test_a_float_is_spelled_as_the_reader_spells_it(pair: dict[str, str]) -> None:
    assert formatcheck._compact(float(pair["value"])) == pair["spelling"]


@pytest.mark.parametrize(
    ("value", "shown"), [(5.0, "5"), (0.5, "0.5"), (-2.5, "-2.5"), (1e-5, "0.00001")]
)
def test_a_number_in_a_refusal_is_written_as_the_reader_writes_it(value: float, shown: str) -> None:
    # The reader writes an integral number without its point and any other in the shortest
    # digits, so a `5.0` in the spec reads `5` in the refusal.
    changed = spec()
    changed["blocks"][EVIDENCE]["block"]["binding"]["where"] = [
        {"column": "subject_id", "op": "=", "value": value}
    ]
    refused(
        changed,
        f"app.spec.blocks[{EVIDENCE}].binding.where[0].value",
        f"; {shown} does not fit it",
    )


def test_a_block_whose_floats_are_spelled_long_is_refused_at_its_index() -> None:
    # The reader counts 1e21 as `1e+21` (five bytes), so this block is 64 KiB and one byte over
    # with its 100 numbers: the port counted four bytes each and let it pass.
    repro = load_json((REPO / "tests" / "fixtures" / "repro_1e21.json").read_text("utf-8"))
    assert compact_size(repro["blocks"][3]["block"]) == 65_636
    refused(repro, "app.spec.blocks[3]", "64 KiB")


def test_the_blocks_and_their_sections() -> None:
    refused(
        changed(lambda s: s["blocks"][2].update(section="elsewhere")),
        "app.spec.blocks[2].section",
        "no [[app.section]]",
    )
    refused(
        changed(lambda s: s["blocks"][2].update(title="x")),
        "app.spec.blocks[2].title",
        "takes section, block",
    )
    refused(
        changed(lambda s: s["blocks"][TEXT]["block"].pop("node")),
        f"app.spec.blocks[{TEXT}].node",
        "missing",
    )
    refused(
        changed(lambda s: s["blocks"][TEXT]["block"].update(node="")),
        f"app.spec.blocks[{TEXT}].node",
        "empty",
    )
    refused(
        changed(lambda s: s["blocks"][TEXT]["block"].update(node=3)),
        f"app.spec.blocks[{TEXT}].node",
        "not a string",
    )
    refused(
        changed(lambda s: s["blocks"][TEXT].update(block="text")),
        f"app.spec.blocks[{TEXT}].block",
        "JSON object",
    )
    refused(
        changed(lambda s: s["blocks"][TEXT].pop("block")),
        f"app.spec.blocks[{TEXT}].block",
        "missing",
    )
    refused(changed(lambda s: s["blocks"].__setitem__(2, 3)), "app.spec.blocks[2]", "block entry")


def test_a_block_s_other_keys_are_refused_by_the_blocks_own_rules() -> None:
    value = changed(lambda s: s["blocks"][NARROWING]["block"].update(anything={"at": ["all", 1]}))
    refused(value, f"app.spec.blocks[{NARROWING}].anything", "is not a field here")


# The binding.


def test_a_column_the_step_does_not_declare_is_refused_at_the_column() -> None:
    refused(
        changed(
            lambda s: s["blocks"][NARROWING]["block"]["binding"]["columns"].__setitem__(1, "nope")
        ),
        f"app.spec.blocks[{NARROWING}].binding.columns[1]",
        "not a column of the source",
    )


def test_a_condition_on_an_unknown_column_is_refused_at_its_column() -> None:
    refused(
        changed(
            lambda s: s["blocks"][EVIDENCE]["block"]["binding"]["where"][0].update(column="nope")
        ),
        f"app.spec.blocks[{EVIDENCE}].binding.where[0].column",
        "not a column of the source",
    )


def test_a_table_the_section_does_not_read_is_refused_at_the_source() -> None:
    refused(
        changed(lambda s: s["blocks"][NARROWING]["block"]["binding"]["source"].update(id="cohort")),
        f"app.spec.blocks[{NARROWING}].binding.source.id",
        "not among the reads",
    )


def test_a_section_that_reads_nothing_holds_no_bound_block() -> None:
    def bind(s: dict[str, Any]) -> None:
        s["blocks"][CRITERIA]["block"]["binding"] = {
            "v": 1,
            "source": {"kind": "table", "id": "narrowing"},
            "columns": ["step"],
        }

    refused(changed(bind), f"app.spec.blocks[{CRITERIA}].binding.source.id", "reads []")


def test_a_source_that_is_no_app_table_a_view_or_a_database_is_refused() -> None:
    refused(
        changed(
            lambda s: s["blocks"][NARROWING]["block"]["binding"]["source"].update(id="graph_nodes")
        ),
        f"app.spec.blocks[{NARROWING}].binding.source.id",
        "no [[app.table]]",
    )
    refused(
        changed(lambda s: s["blocks"][NARROWING]["block"]["binding"]["source"].update(kind="view")),
        f"app.spec.blocks[{NARROWING}].binding.source.kind",
        "[[app.table]]",
    )

    def database(s: dict[str, Any]) -> None:
        s["blocks"][NARROWING]["block"]["binding"]["source"] = {
            "kind": "database",
            "workspace": "w",
            "page": "p",
            "block": "b",
        }

    refused(changed(database), f"app.spec.blocks[{NARROWING}].binding.source.kind", "[[app.table]]")


def test_a_binding_the_grammar_refuses_is_refused_at_its_key() -> None:
    at = f"app.spec.blocks[{NARROWING}].binding"
    refused(
        changed(lambda s: s["blocks"][NARROWING]["block"]["binding"].update(v=2)),
        f"{at}.v",
        "version",
    )
    refused(
        changed(lambda s: s["blocks"][NARROWING]["block"]["binding"].update(surprise=1)),
        f"{at}.surprise",
        "is not a field here",
    )
    refused(
        changed(lambda s: s["blocks"][NARROWING]["block"].update(binding=3)),
        at,
        "a binding is an object",
    )
    refused(
        changed(lambda s: s["blocks"][NARROWING]["block"]["binding"].update(sort=[{"by": "nope"}])),
        f"{at}.sort[0].by",
        "not a column of the answer",
    )
    refused(
        changed(lambda s: s["blocks"][NARROWING]["block"]["binding"].update(limit=0)),
        f"{at}.limit",
        "whole number from 1",
    )


def test_a_list_column_takes_no_comparison_and_a_date_column_takes_a_date() -> None:
    def compare(s: dict[str, Any]) -> None:
        s["blocks"][COHORT]["block"]["binding"]["where"] = [
            {"column": "interacting_drugs", "op": "=", "value": "x"}
        ]

    refused(changed(compare), f"app.spec.blocks[{COHORT}].binding.where[0].op", "does not fit")

    def dated(value: Any) -> Any:
        def change(s: dict[str, Any]) -> None:
            s["blocks"][COHORT]["block"]["binding"]["where"] = [
                {"column": "event_date", "op": ">=", "value": value}
            ]

        return changed(change)

    check_spec(MANIFEST, dated("2024-01-01"))
    refused(dated(3), f"app.spec.blocks[{COHORT}].binding.where[0].value", "does not fit")
    refused(
        dated("2024-13-01"), f"app.spec.blocks[{COHORT}].binding.where[0].value", "does not fit"
    )


# `select` and the page's parameters.


def test_a_param_no_block_selects_is_refused_at_its_use() -> None:
    refused(
        changed(lambda s: s["blocks"][COHORT]["block"]["select"].update(param="other")),
        f"app.spec.blocks[{EVIDENCE}].binding.where[0].value",
        "no block's select sets",
    )
    refused(
        changed(lambda s: s["blocks"][COHORT]["block"].pop("select")),
        f"app.spec.blocks[{EVIDENCE}].binding.where[0].value",
        "no block's select sets",
    )


def second_table(s: dict[str, Any], **keys: Any) -> int:
    """Appends a table over the evidence to the evidence section (a passages node takes no `select`,
    so the tests of the page's parameters use a table for the second block) and gives its index."""
    block = {
        "v": 1,
        "node": "table",
        "binding": {
            "v": 1,
            "source": {"kind": "table", "id": "evidence"},
            "columns": ["note_id"],
        },
    }
    block["binding"].update(keys.pop("binding", {}))
    block.update(keys)
    s["blocks"].append({"section": "evidence", "block": block})
    return len(s["blocks"]) - 1


def test_two_blocks_may_not_set_the_same_param() -> None:
    value = changed(lambda s: second_table(s, select={"param": "subject", "column": "note_id"}))
    last = len(value["blocks"]) - 1
    refused(
        value,
        f"app.spec.blocks[{last}].select.param",
        f"already set by blocks[{COHORT}]",
    )


def test_a_select_is_refused_where_it_cannot_be_taken() -> None:
    at = f"app.spec.blocks[{COHORT}].select"
    refused(
        changed(lambda s: s["blocks"][COHORT]["block"]["select"].update(column="primary_drug2")),
        f"{at}.column",
        "not a column of the block's binding",
    )
    refused(
        changed(
            lambda s: s["blocks"][COHORT]["block"]["select"].update(column="interacting_drugs")
        ),
        f"{at}.column",
        "kind other",
    )
    refused(
        changed(lambda s: s["blocks"][COHORT]["block"]["select"].update(param="Subject")),
        f"{at}.param",
        "parameter name",
    )
    refused(
        changed(lambda s: s["blocks"][COHORT]["block"]["select"].update(more=1)),
        f"{at}.more",
        "takes param, column",
    )
    refused(
        changed(lambda s: s["blocks"][COHORT]["block"]["select"].pop("column")),
        f"{at}.column",
        "missing",
    )
    refused(
        changed(
            lambda s: s["blocks"][TEXT]["block"].update(
                select={"param": "x", "column": "subject_id"}
            )
        ),
        f"app.spec.blocks[{TEXT}].select",
        "goes with a binding",
    )


def test_a_select_taken_from_a_measures_answer_is_a_column_of_the_answer() -> None:
    def measured(column: str) -> dict[str, Any]:
        def change(s: dict[str, Any]) -> None:
            s["blocks"][NARROWING]["block"]["binding"] = {
                "v": 1,
                "source": {"kind": "table", "id": "narrowing"},
                "measures": [{"fn": "sum", "column": "patients", "as": "total"}],
                "group": ["key"],
            }
            s["blocks"][NARROWING]["block"]["select"] = {"param": "picked", "column": column}
            # the chart's own columns are the plain answer's: it draws the measure's
            block = s["blocks"][NARROWING]["block"]
            block["encode"] = {"x": "key", "y": [{"field": "total", "aggregate": "sum"}]}
            del block["value_labels"]

        return changed(change)

    check_spec(MANIFEST, measured("key"))
    check_spec(MANIFEST, measured("total"))
    refused(measured("patients"), f"app.spec.blocks[{NARROWING}].select.column", "not a column")


def test_a_selected_param_that_no_binding_uses_passes() -> None:
    value = changed(lambda s: s["blocks"].pop(EVIDENCE))
    check_spec(MANIFEST, value)


def use_subject_in(column: str, op: str) -> dict[str, Any]:
    def change(s: dict[str, Any]) -> None:
        s["blocks"][EVIDENCE]["block"]["binding"]["where"] = [
            {"column": column, "op": op, "value": {"param": "subject"}}
        ]

    return changed(change)


def test_a_parameter_is_taken_from_a_column_of_a_kind_its_slot_takes() -> None:
    use = f"app.spec.blocks[{EVIDENCE}].binding.where[0].value"
    # subject comes from a text column (subject_id); evidence's text columns take it
    check_spec(MANIFEST, use_subject_in("note_id", "="))
    refused(use_subject_in("start", ">="), use, "a text value is not one the number slot takes")
    refused(use_subject_in("event_date", ">="), use, "a text value is not one the date slot takes")

    def set_from(column: str) -> dict[str, Any]:
        def change(s: dict[str, Any]) -> None:
            s["blocks"][COHORT]["block"]["select"]["column"] = column

        return changed(change)

    check_spec(MANIFEST, set_from("event_date"))  # a date feeds a text slot
    assert set_from("event_date") != spec()


def test_a_number_does_not_feed_a_text_slot_and_a_date_feeds_a_time_slot() -> None:
    def number_to_text(s: dict[str, Any]) -> None:
        # block NARROWING lists `patients` (a number); evidence's subject_id is a text slot
        s["blocks"][NARROWING]["block"]["select"] = {"param": "n", "column": "patients"}
        s["blocks"][EVIDENCE]["block"]["binding"]["where"] = [
            {"column": "subject_id", "op": "=", "value": {"param": "n"}}
        ]

    refused(
        changed(number_to_text),
        f"app.spec.blocks[{EVIDENCE}].binding.where[0].value",
        "a number value is not one the text slot takes",
    )
    assert ("date", "timestamp") in formatcheck.FEEDS
    assert ("text", "date") not in formatcheck.FEEDS and (
        "timestamp",
        "date",
    ) not in formatcheck.FEEDS


def test_a_block_that_uses_a_parameter_it_sets_itself_is_refused_at_the_use() -> None:
    def itself(s: dict[str, Any]) -> None:
        second_table(
            s,
            select={"param": "me", "column": "note_id"},
            binding={"where": [{"column": "note_id", "op": "=", "value": {"param": "me"}}]},
        )

    value = changed(itself)
    last = len(value["blocks"]) - 1
    refused(
        value,
        f"app.spec.blocks[{last}].binding.where[0].value",
        "depends on itself: the block uses the page's parameter it sets itself",
    )


def test_two_blocks_that_set_each_others_parameters_are_refused_at_the_first_use() -> None:
    def around(s: dict[str, Any]) -> None:
        s["blocks"][COHORT]["block"]["binding"]["where"] = [
            {"column": "subject_id", "op": "=", "value": {"param": "q"}}
        ]
        second_table(
            s,
            select={"param": "q", "column": "note_id"},
            binding={"where": [{"column": "subject_id", "op": "=", "value": {"param": "subject"}}]},
        )

    value = changed(around)
    last = len(value["blocks"]) - 1
    refused(
        value,
        f"app.spec.blocks[{COHORT}].binding.where[0].value",
        f"depends on itself: blocks[{last}] sets it",
    )


def test_a_chain_of_parameters_that_ends_is_no_cycle() -> None:
    def chain(s: dict[str, Any]) -> None:
        second_table(s, select={"param": "q", "column": "note_id"})
        s["blocks"].append(
            {
                "section": "evidence",
                "block": {
                    "v": 1,
                    "node": "table",
                    "binding": {
                        "v": 1,
                        "source": {"kind": "table", "id": "evidence"},
                        "columns": ["note_id"],
                        "where": [{"column": "note_id", "op": "=", "value": {"param": "q"}}],
                    },
                },
            }
        )

    check_spec(MANIFEST, changed(chain))


# The manifest's side of the spec.


def manifest_with(change: Any) -> dict[str, Any]:
    value = copy.deepcopy(MANIFEST)
    change(value)
    return value


def test_a_manifest_that_says_format_3_passes_and_names_its_spec() -> None:
    assert MANIFEST["solution"]["contract"] == "3"
    assert MANIFEST["app"]["spec"] == "app/spec.json" and "entry" not in MANIFEST["app"]
    check_manifest(MANIFEST, REPO)


def test_a_spec_beside_an_entry_is_refused_at_the_spec() -> None:
    both = manifest_with(lambda m: m["app"].update(entry="app/index.html"))
    with pytest.raises(SpecError, match="exclusive") as info:
        check_manifest(both, REPO)
    assert info.value.key == "app.spec"


def test_a_spec_beside_an_entry_that_is_not_a_path_is_refused_at_the_entry() -> None:
    # The reader reads the entry before the exclusivity: an entry that is no path is its refusal.
    bad = manifest_with(lambda m: m["app"].update(entry="../index.html"))
    with pytest.raises(SpecError) as info:
        check_manifest(bad, REPO)
    assert info.value.key == "app.entry"


def test_a_spec_in_a_format_2_manifest_is_refused_naming_the_key() -> None:
    two = manifest_with(lambda m: m["solution"].update(contract="2"))
    with pytest.raises(SpecError, match="format 3") as info:
        check_manifest(two, REPO)
    assert info.value.key == "app.spec"


def test_an_unknown_contract_is_refused_at_the_contract_and_names_the_three_formats() -> None:
    four = manifest_with(lambda m: m["solution"].update(contract="4"))
    with pytest.raises(FormatError, match="reads formats") as info:
        check_manifest(four, REPO)
    assert info.value.key == "solution.contract"


def spec_repo(root: Path, path: str, data: str | bytes) -> None:
    """A repository holding one file, `path`, which is all `check_app_spec` reads."""
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)


@pytest.mark.parametrize(
    ("path", "fragment"),
    [
        ("web/spec.json", "is not a .json file in app/"),
        ("app/spec.txt", "does not end with .json"),
    ],
)
def test_the_spec_is_a_json_file_in_app(tmp_path: Path, path: str, fragment: str) -> None:
    spec_repo(tmp_path, path, SPEC_TEXT)
    moved = manifest_with(lambda m: m["app"].update(spec=path))
    with pytest.raises(SpecError, match=fragment) as info:
        formatcheck.check_app_spec(moved, tmp_path)
    assert info.value.key == "app.spec"


@pytest.mark.parametrize(
    ("path", "key", "fragment"),
    [
        ("../spec.json", "app.spec", 'has the segment ".."'),
        ("/spec.json", "app.spec", "starts with '/'"),
        ("app\\spec.json", "app.spec", "has a backslash"),
        ("app/missing.json", "facthory.toml", "app/missing.json, which is not among the files"),
    ],
)
def test_the_spec_names_a_file_inside_the_repository_that_exists(
    tmp_path: Path, path: str, key: str, fragment: str
) -> None:
    moved = manifest_with(lambda m: m["app"].update(spec=path))
    with pytest.raises(FormatError, match=re.escape(fragment)) as info:
        formatcheck.check_app_spec(moved, tmp_path)
    assert info.value.key == key


def test_a_broken_spec_file_is_refused_at_the_key_of_its_fault(tmp_path: Path) -> None:
    broken = spec()
    broken["blocks"][NARROWING]["block"]["binding"]["columns"][1] = "nope"
    spec_repo(tmp_path, "app/spec.json", json.dumps(broken, ensure_ascii=False))
    with pytest.raises(SpecError) as info:
        formatcheck.check_app_spec(MANIFEST, tmp_path)
    assert info.value.key == f"app.spec.blocks[{NARROWING}].binding.columns[1]"
    spec_repo(tmp_path, "app/spec.json", SPEC_TEXT)
    formatcheck.check_app_spec(MANIFEST, tmp_path)


# --- the reader's verdicts over mutated solutions ------------------------------------------------

CORPUS_FILE = REPO / "tests" / "fixtures" / "spec_verdicts.json"
CORPUS: list[dict[str, Any]] = json.loads(CORPUS_FILE.read_text(encoding="utf-8"))["cases"]


def _writable(path: str) -> bool:
    """A path the reader's check would take as a file of the solution (never one it refuses)."""
    segments = path.split("/")
    return (
        not path.startswith("/")
        and "\\" not in path
        and not path.endswith("/")
        and all(seg not in ("", ".", "..") for seg in segments)
    )


@pytest.fixture(scope="module")
def scratch_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of this repository that the corpus's cases are written into and restored from."""
    root = tmp_path_factory.mktemp("solution") / "repo"
    shutil.copytree(REPO, root, ignore=shutil.ignore_patterns(".*", "__pycache__"))
    return root


def port_verdict(case: dict[str, Any], root: Path) -> tuple[bool, str | None, str | None]:
    """The port's verdict on a case: accepted, or the key it refuses at."""
    manifest_text, path, raw = spec_corpus.realize(case)
    manifest = tomllib.loads(manifest_text)
    target = root / path if path and not case.get("no_file") and _writable(path) else None
    original = target.read_bytes() if target is not None and target.exists() else None
    (root / "facthory.toml").write_text(manifest_text, encoding="utf-8")
    if target is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    try:
        formatcheck.check_manifest(manifest, root)
        return True, None, None
    except FormatError as why:
        return False, why.key, why.reason
    finally:
        (root / "facthory.toml").write_text(spec_corpus.BASE_TOML, encoding="utf-8")
        if target is not None:
            if original is None:
                target.unlink()
            else:
                target.write_bytes(original)


def test_the_corpus_is_large_and_covers_the_kinds_and_the_caps() -> None:
    names = [case["name"] for case in CORPUS]
    assert 450 <= len(CORPUS) <= 650
    assert len(names) == len(set(names))
    assert sum(case["ok"] for case in CORPUS) >= 90
    assert sum(not case["ok"] for case in CORPUS) >= 350
    assert len([n for n in names if n.startswith("live ")]) >= 120
    assert len([n for n in names if n.startswith("kind ")]) == 296
    assert CORPUS_FILE.stat().st_size < 1024 * 1024
    for needle in (
        "spec path",
        "non-ASCII block",
        "1900-02-29",
        "binding of 4097",
        "contract 4",
        "live placeholder of an unknown criterion",
        "live x_order with a sort",
    ):
        assert any(needle in name for name in names), needle


@pytest.mark.parametrize("case", CORPUS, ids=[case["name"] for case in CORPUS])
def test_the_port_gives_the_readers_verdict_for_each_case(
    case: dict[str, Any], scratch_repo: Path
) -> None:
    ok, key, reason = port_verdict(case, scratch_repo)
    assert ok == case["ok"], (ok, key)
    if not case["ok"]:
        assert key == case["key"], (key, case.get("message"))
        if key.startswith("app.spec."):
            # the spec's own refusals are worded as the reader words them (a text that is no JSON
            # is the parser's: `app.spec` alone)
            assert reason == case["message"], (reason, case["message"])
    assert (REPO / "facthory.toml").read_text(encoding="utf-8") == spec_corpus.BASE_TOML
