"""The cases of `tests/fixtures/spec_verdicts.json`: a whole solution's manifest and spec, mutated
from this repository's own, each with the verdict of the platform's reader.

A case says what it changes and no more: `manifest` is a list of `[old, new]` replacements in the
repository's `facthory.toml` (each `old` occurs once), `spec` a list of edits to its
`app/spec.json` (`["set", path, value]` and `["delete", path]`, a `value` of `{"repeat": [unit,
count], "tail": text}` standing for a long string, `{"padded": [bytes, unit]}` for the
`value_labels` that make a block exactly that many bytes), `spec_text` or `spec_hex` a spec that
is not JSON built from edits, and `spec_pad_to` the byte size a spec is padded to with spaces.
The spec's bytes are put at the manifest's `app.spec` path, unless `no_file` says there is no such
file. `realize` turns a case into the bytes the reader and the port both judge, the same way for
both.

Regenerating: `python3 tests/spec_corpus.py cases` prints the cases with their files for the
platform's reader, which judges each one through its own `format::parse` and
`Manifest::check_files` over this repository's tree. That reader is the platform's test
`crates/fh-solutions/tests/spec_verdicts.rs` (FACTHORYAI/data-plane):
`FH_SPEC_VERDICTS=<this repository>/tests/fixtures/spec_verdicts.json cargo nextest run
-p fh-solutions --test spec_verdicts --run-ignored all` checks every case against the fixture, and
with `UPDATE_SPEC_VERDICTS=1` it runs `cases`, judges each one and writes the fixture through
`python3 tests/spec_corpus.py fixture <verdicts.json>`, which writes the fixture from the cases and
those verdicts. The fixture is read by `tests/test_spec.py`.
"""

from __future__ import annotations

import copy
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "spec_verdicts.json"
BASE_TOML = (REPO / "facthory.toml").read_text(encoding="utf-8")
BASE_SPEC = (REPO / "app" / "spec.json").read_bytes()
BASE_SPEC_OBJ = json.loads(BASE_SPEC.decode("utf-8"))

TYPES = ["VARCHAR", "BIGINT", "INTEGER", "DOUBLE", "DATE", "TIMESTAMP", "BOOLEAN", "VARCHAR[]"]
OPS = ["=", ">=", "like", "!="]
DRUG_EVENT = '  { name = "event_date", type = "DATE" },\n  { name = "primary_drug"'
EVIDENCE_EVENT = '  { name = "event_date", type = "DATE" },\n  { name = "fact"'


# --- the edits ------------------------------------------------------------------------------


def _value(value: Any) -> Any:
    if isinstance(value, dict) and "repeat" in value:
        unit, count = value["repeat"]
        return unit * count + value.get("tail", "")
    if isinstance(value, dict) and "padded" in value:
        return _padded_value_labels(*value["padded"])
    return value


def _apply(obj: Any, path: list, value: Any) -> None:
    for step in path[:-1]:
        obj = obj[step]
    if value is _DELETE:
        del obj[path[-1]]
    else:
        obj[path[-1]] = _value(value)


_DELETE = object()


def _escape_toml(text: str) -> str:
    out = []
    for ch in text:
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ord(ch) < 0x20 or ord(ch) == 0x7F or 0x80 <= ord(ch) < 0xA0:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def realize(case: dict[str, Any]) -> tuple[str, str | None, bytes]:
    """The manifest text, the spec's path and the spec's bytes of a case."""
    manifest = BASE_TOML
    for old, new in case.get("manifest", []):
        assert manifest.count(old) == 1, (case["name"], old)
        manifest = manifest.replace(old, new, 1)
    if "spec_hex" in case:
        raw = bytes.fromhex(case["spec_hex"])
    elif "spec_text" in case:
        raw = case["spec_text"].encode("utf-8")
    elif case.get("spec"):
        obj = copy.deepcopy(BASE_SPEC_OBJ)
        for op in case["spec"]:
            if op[0] == "set":
                _apply(obj, op[1], copy.deepcopy(op[2]))
            else:
                _apply(obj, op[1], _DELETE)
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    else:
        raw = BASE_SPEC
    if "spec_pad_to" in case:
        assert len(raw) <= case["spec_pad_to"], case["name"]
        raw += b" " * (case["spec_pad_to"] - len(raw))
    app = tomllib.loads(manifest).get("app", {})
    path = app.get("spec") if isinstance(app, dict) else None
    return manifest, path if isinstance(path, str) else None, raw


# A block that reads a measures' answer names none of the plain table's columns in its labels.
# Version 0.5.0 showed the evidence as a table; 0.6.0's block 11 is a passages node. The matrix of
# kinds below is about the binding grammar over the evidence table's columns, which a passages node
# cannot take (it has no `select` and names its columns in `encode`), so each of its cases starts
# from that table block.
_EVIDENCE_TABLE = {
    "v": 1,
    "node": "table",
    "title": {
        "en": "Where the notes support the cohort",
        "de": "Wo die Notizen die Kohorte belegen",
    },
    "binding": {
        "v": 1,
        "source": {"kind": "table", "id": "evidence"},
        "columns": ["note_id", "event_date", "fact", "kind", "start", "end", "text"],
        "where": [{"column": "subject_id", "op": "=", "value": {"param": "subject"}}],
        "sort": [{"by": "event_date"}, {"by": "note_id"}, {"by": "start"}],
        "limit": 500,
    },
    "labels": {
        "note_id": {"en": "Note", "de": "Notiz"},
        "event_date": {"en": "Date", "de": "Datum"},
        "fact": {"en": "Fact", "de": "Aussage"},
        "kind": {"en": "Kind", "de": "Art"},
        "start": {"en": "From character", "de": "Von Zeichen"},
        "end": {"en": "To character", "de": "Bis Zeichen"},
        "text": {"en": "Note text", "de": "Text der Notiz"},
    },
}
_AS_TABLE = ["set", ["blocks", 11, "block"], _EVIDENCE_TABLE]
_NO_LABELS = ["delete", ["blocks", 11, "block", "labels"]]


def padded_block(target: int, unit: str) -> list:
    """An edit that makes block 6 (a datachart, its `value_labels` the one place a block may hold
    this much) exactly `target` bytes of compact JSON: 200 labels and their raw values filled with
    `unit` characters (two-byte ones, and a tail of one-byte ones). The value is written as
    `{"padded": [target, unit]}` and made when the case is realized."""
    return ["set", ["blocks", 6, "block", "value_labels"], {"padded": [target, unit]}]


def _padded_value_labels(target: int, unit: str) -> dict[str, Any]:
    block = copy.deepcopy(BASE_SPEC_OBJ["blocks"][6]["block"])
    column = next(iter(block["value_labels"]))
    block["value_labels"] = {column: {f"{i:03d}": "a" for i in range(200)}}
    need = target - _compact_bytes(block)
    width = len(unit.encode("utf-8"))
    filler = unit * (need // width) + "a" * (need % width)
    assert 0 <= len(filler) <= 400 * 190, need
    pieces = [filler[k * 190 : (k + 1) * 190] for k in range(400)]
    labels = {f"{i:03d}" + pieces[200 + i]: "a" + pieces[i] for i in range(200)}
    return {column: labels}


def _binding(block: int, value: dict[str, Any]) -> list:
    return ["set", ["blocks", block, "block", "binding"], value]


def _select(block: int, value: dict[str, Any]) -> list:
    return ["set", ["blocks", block, "block", "select"], value]


def _where(block: int, conditions: list) -> list:
    return ["set", ["blocks", block, "block", "binding", "where"], conditions]


def _bytes_of(text: str) -> int:
    return len(text.encode("utf-8"))


def _compact_bytes(value: Any) -> int:
    import formatcheck

    return formatcheck.compact_size(value)


# --- the cases ------------------------------------------------------------------------------


def kind_matrix() -> list[dict[str, Any]]:
    """Each declared type retyped onto the query column that feeds a parameter, crossed with the
    slots that use it, and the column that sets it, and the measures and grains that carry it."""
    cases: list[dict[str, Any]] = []
    for feed in TYPES:
        for used in TYPES:
            for op in OPS:
                cases.append(
                    {
                        "name": f"kind feed {feed} used {used} op {op}",
                        "manifest": [
                            [DRUG_EVENT, DRUG_EVENT.replace('"DATE"', f'"{feed}"')],
                            [EVIDENCE_EVENT, EVIDENCE_EVENT.replace('"DATE"', f'"{used}"')],
                        ],
                        "spec": [
                            _AS_TABLE,
                            _select(7, {"param": "subject", "column": "event_date"}),
                            _where(
                                11,
                                [{"column": "event_date", "op": op, "value": {"param": "subject"}}],
                            ),
                        ],
                    }
                )
    for kind in TYPES:
        for fn in ("min", "max", "count", "count_distinct"):
            cases.append(
                {
                    "name": f"kind measure {fn} of {kind}",
                    "manifest": [[EVIDENCE_EVENT, EVIDENCE_EVENT.replace('"DATE"', f'"{kind}"')]],
                    "spec": [
                        _AS_TABLE,
                        _binding(
                            11,
                            {
                                "v": 1,
                                "source": {"kind": "table", "id": "evidence"},
                                "measures": [{"fn": fn, "column": "event_date", "as": "m"}],
                            },
                        ),
                        _NO_LABELS,
                        _select(11, {"param": "mm", "column": "m"}),
                        _where(2, [{"column": "patients", "op": ">=", "value": {"param": "mm"}}]),
                    ],
                }
            )
        cases.append(
            {
                "name": f"kind grain of {kind}",
                "manifest": [[EVIDENCE_EVENT, EVIDENCE_EVENT.replace('"DATE"', f'"{kind}"')]],
                "spec": [
                    _AS_TABLE,
                    _binding(
                        11,
                        {
                            "v": 1,
                            "source": {"kind": "table", "id": "evidence"},
                            "measures": [{"fn": "count"}],
                            "grain": {"column": "event_date", "by": "month"},
                        },
                    ),
                    _NO_LABELS,
                    _select(11, {"param": "mm", "column": "month"}),
                    _where(2, [{"column": "key", "op": "=", "value": {"param": "mm"}}]),
                ],
            }
        )
    return cases


def mutants() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = [
        {"name": "block v true", "spec": [["set", ["blocks", 3, "block", "v"], True]]},
        {"name": "block v 1", "spec": [["set", ["blocks", 3, "block", "v"], 1]]},
        {
            "name": "binding v true",
            "spec": [["set", ["blocks", 4, "block", "binding", "v"], True]],
        },
        {"name": "block node empty", "spec": [["set", ["blocks", 3, "block", "node"], ""]]},
        {
            "name": "date 1900-02-29 in a condition",
            "spec": [
                _AS_TABLE,
                _where(11, [{"column": "event_date", "op": "=", "value": "1900-02-29"}]),
            ],
        },
        {
            "name": "date 2000-02-29 in a condition",
            "spec": [
                _AS_TABLE,
                _where(11, [{"column": "event_date", "op": "=", "value": "2000-02-29"}]),
            ],
        },
        {
            "name": "date 2001-02-29 in a condition",
            "spec": [
                _AS_TABLE,
                _where(11, [{"column": "event_date", "op": "=", "value": "2001-02-29"}]),
            ],
        },
    ]
    # the block of exactly 64 KiB of bytes, with two-byte characters, and one byte more
    for name, target in (("exact", 65_536), ("one over", 65_537)):
        cases.append(
            {
                "name": f"non-ASCII block of 64 KiB {name}",
                "spec": [padded_block(target, "é")],
            }
        )
    return cases


def paths() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    spec_paths = [
        "app/spec.txt", "web/spec.json", "app/Spec.JSON", "app/spec.json.json", "app/a b.json",
        "app/ spec.json", "app/./spec.json", "app//spec.json", "app/spec.json/",
        "app/../app/spec.json", "app\\spec.json", "/app/spec.json", "", "app/spec.json ",
        "./app/spec.json", "app/spec.json\u0001", "app/spec.json\u007f", "app/spec.json\u0085",
        "app/sp\u00e9c.json", "app/.json", "app/.../spec.json", "app/missing.json",
        "app/spec.json\n", "app/x\tspec.json", "app/spec.json\u2028", "app/spec.json\u00a0",
    ]  # fmt: skip
    for path in spec_paths:
        cases.append(
            {
                "name": f"spec path {path!r}",
                "manifest": [['spec = "app/spec.json"', f"spec = {_escape_toml(path)}"]],
            }
        )
    # the length: 256 bytes is the most, one byte more is refused
    for total in (256, 257):
        path = "app/" + "a" * (total - len("app/") - len(".json")) + ".json"
        assert len(path.encode()) == total
        cases.append(
            {
                "name": f"spec path of {total} bytes",
                "manifest": [['spec = "app/spec.json"', f"spec = {_escape_toml(path)}"]],
            }
        )
    cases.append(
        {
            "name": "spec path of 256 bytes, all multi-byte",
            "manifest": [['spec = "app/spec.json"', 'spec = "app/' + "é" * 120 + '.json"']],
        }
    )
    cases.append(
        {
            "name": "spec path of 257 bytes, all multi-byte",
            "manifest": [['spec = "app/spec.json"', 'spec = "app/' + "é" * 121 + '.json"']],
        }
    )
    cases.append(
        {"name": "manifest spec is a number", "manifest": [['spec = "app/spec.json"', "spec = 5"]]}
    )
    cases.append(
        {
            "name": "manifest spec is an array",
            "manifest": [['spec = "app/spec.json"', 'spec = ["app/spec.json"]']],
        }
    )
    cases.append(
        {"name": "manifest spec is true", "manifest": [['spec = "app/spec.json"', "spec = true"]]}
    )
    cases.append(
        {
            "name": "spec beside a number entry",
            "manifest": [['spec = "app/spec.json"', 'spec = "app/spec.json"\nentry = 5']],
        }
    )
    cases.append(
        {
            "name": "spec beside an entry of a bad path",
            "manifest": [
                ['spec = "app/spec.json"', 'spec = "app/spec.json"\nentry = "../index.html"']
            ],
        }
    )
    cases.append(
        {
            "name": "spec and entry, spec empty",
            "manifest": [['spec = "app/spec.json"', 'spec = ""\nentry = "app/index.html"']],
        }
    )
    cases.append(
        {
            "name": "spec and entry, spec outside app",
            "manifest": [
                ['spec = "app/spec.json"', 'spec = "web/spec.json"\nentry = "app/index.html"']
            ],
        }
    )
    cases.append(
        {
            "name": "spec and entry, both valid",
            "manifest": [
                ['spec = "app/spec.json"', 'spec = "app/spec.json"\nentry = "app/index.html"']
            ],
        }
    )
    cases.append({"name": "neither spec nor entry", "manifest": [['spec = "app/spec.json"\n', ""]]})
    cases.append(
        {"name": "spec not in app", "manifest": [['spec = "app/spec.json"', 'spec = "spec.json"']]}
    )
    cases.append(
        {
            "name": "spec file that is not there",
            "manifest": [['spec = "app/spec.json"', 'spec = "app/missing.json"']],
            "no_file": True,
        }
    )
    return cases


def spec_structure() -> list[dict[str, Any]]:
    base = BASE_SPEC_OBJ
    blk = {"section": "who", "block": {"v": 1, "node": "text", "text": {"en": "x", "de": "y"}}}
    return [
        {"name": "spec v is 2", "spec": [["set", ["v"], 2]]},
        {"name": "spec v is a text", "spec": [["set", ["v"], "1"]]},
        {"name": "spec v missing", "spec": [["delete", ["v"]]]},
        {"name": "spec blocks missing", "spec": [["delete", ["blocks"]]]},
        {"name": "spec blocks not an array", "spec": [["set", ["blocks"], {}]]},
        {"name": "spec has an extra key", "spec": [["set", ["extra"], 1]]},
        {"name": "spec text is an array", "spec_text": "[1]"},
        {"name": "spec text is a number", "spec_text": "7"},
        {"name": "spec blocks empty", "spec": [["set", ["blocks"], []]]},
        {"name": "spec key twice at the top", "spec_text": '{"v":1,"v":1,"blocks":[]}'},
        {
            "name": "spec key twice in a block",
            "spec_text": json.dumps(base, ensure_ascii=False).replace(
                '"node": "text"', '"node": "text", "node": "text"', 1
            ),
        },
        {"name": "spec is not JSON", "spec_text": '{"v":1,'},
        {"name": "spec has a byte that is no UTF-8", "spec_hex": BASE_SPEC.hex()[:-2] + "ff"},
        {"name": "spec block is not an object", "spec": [["set", ["blocks", 0], 5]]},
        {"name": "spec block has no section", "spec": [["delete", ["blocks", 0, "section"]]]},
        {"name": "spec block section unknown", "spec": [["set", ["blocks", 0, "section"], "nope"]]},
        {"name": "spec block section not a text", "spec": [["set", ["blocks", 0, "section"], 3]]},
        {"name": "spec block has no node", "spec": [["delete", ["blocks", 3, "block", "node"]]]},
        {
            "name": "spec block node not a text",
            "spec": [["set", ["blocks", 3, "block", "node"], 4]],
        },
        {"name": "spec block has no block", "spec": [["delete", ["blocks", 3, "block"]]]},
        {
            "name": "spec block order: section before the one before",
            "spec": [["set", ["blocks", 3, "section"], "criteria"]],
        },
        {"name": "spec 32 blocks", "spec": [["set", ["blocks"], [copy.deepcopy(blk)] * 32]]},
        {"name": "spec 33 blocks", "spec": [["set", ["blocks"], [copy.deepcopy(blk)] * 33]]},
        {
            "name": "spec one block of 64 KiB, ASCII, exact",
            "spec": [padded_block(65_536, "x")],
        },
        {
            "name": "spec one block of 64 KiB, ASCII, one over",
            "spec": [padded_block(65_537, "x")],
        },
        {"name": "spec file of 512 KiB exactly", "spec_pad_to": 512 * 1024},
        {"name": "spec file of 512 KiB and one byte", "spec_pad_to": 512 * 1024 + 1},
        {
            "name": "spec of 1 MiB of spaces",
            "spec_text": '{"v":1,"blocks":[]}',
            "spec_pad_to": 1024 * 1024,
        },
        {
            "name": "spec with a surrogate escape",
            "spec_text": (
                '{"v":1,"blocks":[{"section":"who","block":{"node":"text","text":"\\ud800"}}]}'
            ),
        },
    ]


def contract_cases() -> list[dict[str, Any]]:
    return [
        {"name": "contract 2 with a spec", "manifest": [['contract = "3"', 'contract = "2"']]},
        {"name": "contract 1 with a spec", "manifest": [['contract = "3"', 'contract = "1"']]},
        {"name": "contract 4", "manifest": [['contract = "3"', 'contract = "4"']]},
        {"name": "contract 3 with a space", "manifest": [['contract = "3"', 'contract = " 3"']]},
    ]


def binding_caps() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for n in (8, 9):
        cases.append(
            {
                "name": f"{n} conditions",
                "spec": [_where(2, [{"column": "patients", "op": ">=", "value": 0}] * n)],
            }
        )
    for n in (50, 51):
        cases.append(
            {
                "name": f"{n} values in an in list",
                "spec": [
                    _where(2, [{"column": "key", "op": "in", "value": [f"k{i}" for i in range(n)]}])
                ],
            }
        )
    for n in (200, 201):
        cases.append(
            {
                "name": f"a text of {n} characters",
                "spec": [_where(2, [{"column": "key", "op": "=", "value": "t" * n}])],
            }
        )
    for n in (5000, 5001):
        cases.append(
            {"name": f"limit {n}", "spec": [["set", ["blocks", 2, "block", "binding", "limit"], n]]}
        )
    cases.append(
        {"name": "limit 0", "spec": [["set", ["blocks", 2, "block", "binding", "limit"], 0]]}
    )
    # 4096 bytes of compact binding, and one more: the floats of the first condition are spelled
    # as the reader spells them (`0.00001`), so the sizes are measured on that spelling.
    for target in (4096, 4097):
        cases.append({"name": f"binding of {target} bytes", "spec": [_binding_of_size(target)]})
    return cases


def _binding_of_size(target: int) -> list:
    """A binding of exactly `target` compact bytes: fifty numbers spelled as the reader spells
    them (`0.00001`), then the padding in fifty texts of at most 200 characters each."""
    binding = copy.deepcopy(BASE_SPEC_OBJ["blocks"][2]["block"]["binding"])
    binding["where"] = [
        {"column": "patients", "op": "in", "value": [1e-5] * 50},
        {"column": "key", "op": "in", "value": [""] * 50},
    ]
    remaining = target - _compact_bytes(binding)
    assert remaining >= 0, target
    values = binding["where"][1]["value"]
    for i in range(50):
        values[i] = "p" * min(200, remaining)
        remaining -= len(values[i])
    assert remaining == 0, target
    assert _compact_bytes(binding) == target
    return ["set", ["blocks", 2, "block", "binding"], binding]


def values() -> list[dict[str, Any]]:
    """A value that is no kind of its column: each number's spelling is one the refusal writes."""
    cases: list[dict[str, Any]] = []
    for label, value in (
        ("5", 5),
        ("5.0", 5.0),
        ("0.5", 0.5),
        ("-2.5", -2.5),
        ("1e-5", 1e-5),
        ("1e21", 1e21),
        ("true", True),
    ):
        cases.append(
            {
                "name": f"value {label} in a text column",
                "spec": [
                    _AS_TABLE,
                    _where(11, [{"column": "subject_id", "op": "=", "value": value}]),
                ],
            }
        )
    cases.append(
        {
            "name": "value 1.5 in a date column",
            "spec": [_AS_TABLE, _where(11, [{"column": "event_date", "op": "=", "value": 1.5}])],
        }
    )
    return cases


def selects() -> list[dict[str, Any]]:
    return [
        {
            "name": "select of a parameter no block uses",
            "spec": [_select(7, {"param": "unused", "column": "subject_id"})],
        },
        {
            "name": "two blocks set one parameter",
            "spec": [
                _AS_TABLE,
                _select(7, {"param": "subject", "column": "subject_id"}),
                _select(11, {"param": "subject", "column": "note_id"}),
            ],
        },
        {
            "name": "select on a column the binding lacks",
            "spec": [_select(7, {"param": "subject", "column": "nope"})],
        },
        {
            "name": "select of a number feeding a text slot",
            "spec": [
                _AS_TABLE,
                _select(7, {"param": "subject", "column": "event_date"}),
                _where(11, [{"column": "subject_id", "op": "=", "value": {"param": "subject"}}]),
            ],
        },
        {
            "name": "select of a text feeding a date slot",
            "spec": [
                _AS_TABLE,
                _select(7, {"param": "subject", "column": "subject_id"}),
                _where(11, [{"column": "event_date", "op": "=", "value": {"param": "subject"}}]),
            ],
        },
    ]


def _at(block: int, *path: Any) -> list:
    return ["blocks", block, "block", *path]


def _set(block: int, path: list, value: Any) -> list:
    return ["set", _at(block, *path), value]


def _gone(block: int, *path: Any) -> list:
    return ["delete", _at(block, *path)]


def live_rules() -> list[dict[str, Any]]:
    """The rules a block's own spec carries (the live block's: its nodes, keys, texts, placeholders
    and the columns it names), each broken on this solution's own blocks: 0 the criteria node, 2
    the narrowing chart, 3 a text, 6 the chart with `x_order` and `value_labels`, 7 the cohort
    table, 9 the network, 11 the evidence (passages)."""
    figure = {
        "v": 1,
        "node": "figure",
        "title": {"en": "Patients", "de": "Patienten"},
        "binding": {
            "v": 1,
            "source": {"kind": "table", "id": "narrowing"},
            "measures": [{"fn": "sum", "column": "patients", "as": "total"}],
        },
        "unit": "patients",
        "label": {"en": "In all", "de": "Insgesamt"},
    }
    rows: list[tuple[str, list]] = [
        # placeholders
        (
            "placeholder of an unknown criterion in a title",
            [_set(2, ["title", "en"], "x {criteria.nope}")],
        ),
        (
            "placeholder of a declared criterion in a title",
            [_set(2, ["title", "de"], "x {criteria.interacting_terms}")],
        ),
        ("placeholder with a capital", [_set(2, ["title", "en"], "x {criteria.Primary}")]),
        ("placeholder never closed", [_set(2, ["title", "en"], "x {criteria.primary_drug")]),
        ("placeholder with no name", [_set(2, ["title", "en"], "x {criteria.}")]),
        ("placeholder with a digit first", [_set(2, ["title", "en"], "x {criteria.1a}")]),
        (
            "other braces are plain text",
            [_set(2, ["title", "en"], "x {criteria} {not.this} {{criteria.primary_drug}}")],
        ),
        ("eight placeholders", [_set(2, ["title", "en"], "{criteria.primary_drug}" * 8)]),
        ("nine placeholders", [_set(2, ["title", "en"], "{criteria.primary_drug}" * 9)]),
        ("eight placeholders in a text node", [_set(3, ["text"], "{criteria.primary_drug}" * 8)]),
        ("nine placeholders in a text node", [_set(3, ["text"], "{criteria.primary_drug}" * 9)]),
        (
            "placeholder of an unknown criterion in a label",
            [_set(2, ["encode", "y", 0, "label", "en"], "{criteria.nope}")],
        ),
        (
            "placeholder of an unknown criterion in a value label",
            [_set(6, ["value_labels", "value", "unknown", "de"], "{criteria.nope}")],
        ),
        (
            "placeholder of an unknown criterion in a table label",
            [_set(7, ["labels", "subject_id", "en"], "{criteria.nope}")],
        ),
        (
            "placeholder in a text node",
            [_set(3, ["text"], {"en": "{criteria.primary_drug}", "de": "x"})],
        ),
        (
            "placeholder of an unknown criterion in a text node",
            [_set(3, ["text"], {"en": "x", "de": "{criteria.nope}"})],
        ),
        # the criteria node
        ("criteria label of an undeclared parameter", [_set(0, ["labels", "ghost"], "Ghost")]),
        ("criteria widget of an undeclared parameter", [_set(0, ["widget", "ghost"], "terms")]),
        ("criteria widget that is no widget", [_set(0, ["widget", "interacting_terms"], "slider")]),
        ("criteria label that is no parameter name", [_set(0, ["labels", "Bad Name"], "x")]),
        ("criteria node with a binding", [_set(0, ["binding"], {"v": 1})]),
        ("criteria node with a select", [_set(0, ["select"], {"param": "a", "column": "b"})]),
        ("criteria node with no title", [_gone(0, "title")]),
        ("criteria node with 17 labels", [_set(0, ["labels"], {f"p{i}": "x" for i in range(17)})]),
        ("criteria labels not an object", [_set(0, ["labels"], ["a"])]),
        # the text node
        ("text node with a title", [_set(3, ["title"], "x")]),
        ("text node with a binding", [_set(3, ["binding"], {"v": 1})]),
        ("text node with no text", [_gone(3, "text")]),
        ("text of 2000 characters", [_set(3, ["text"], "x" * 2000)]),
        ("text of 2001 characters", [_set(3, ["text"], "x" * 2001)]),
        ("text per language of 2001 characters", [_set(3, ["text"], {"en": "x" * 2001})]),
        ("text of spaces", [_set(3, ["text"], "   ")]),
        ("text of a byte order mark", [_set(3, ["text"], "\ufeff")]),
        ("text of a next line", [_set(3, ["text"], "\u0085")]),
        ("text of a no-break space and an ideographic space", [_set(3, ["text"], "\u00a0\u3000")]),
        ("text of a file separator", [_set(3, ["text"], "\u001f")]),
        ("text of a left-to-right mark", [_set(3, ["text"], "\u200e")]),
        ("text with a NUL", [_set(3, ["text"], "a\u0000b")]),
        ("text with no language", [_set(3, ["text"], {})]),
        ("text in a language the cell does not ship", [_set(3, ["text"], {"fr": "x"})]),
        ("text that is a number", [_set(3, ["text"], 5)]),
        # the version and the node
        ("block v 1.0", [["set", _at(3, "v"), 1.0]]),
        ("block v 2", [["set", _at(3, "v"), 2]]),
        ("block v a text", [["set", _at(3, "v"), "1"]]),
        ("block without a v", [_gone(3, "v")]),
        ("block node unknown", [_set(3, ["node"], "pivot")]),
        ("block node a chart of the old name", [_set(2, ["node"], "chart")]),
        # the datachart
        ("datachart mark unknown", [_set(2, ["mark"], "radar")]),
        ("datachart without a mark", [_gone(2, "mark")]),
        ("datachart height 119", [_set(2, ["height"], 119)]),
        ("datachart height 1200", [_set(2, ["height"], 1200)]),
        ("datachart height 1201", [_set(2, ["height"], 1201)]),
        ("datachart height a text", [_set(2, ["height"], "300")]),
        ("datachart description of 501 characters", [_set(2, ["description"], "d" * 501)]),
        ("datachart with a key it does not take", [_set(2, ["colour"], "red")]),
        ("datachart encode with a key it does not take", [_set(2, ["encode", "z"], "key")]),
        (
            "datachart encode.x a column the answer lacks",
            [_set(2, ["encode", "x"], "nope"), _gone(2, "value_labels")],
        ),
        (
            "datachart encode.y field a column the answer lacks",
            [_set(2, ["encode", "y", 0, "field"], "nope")],
        ),
        (
            "datachart encode.series a column the answer lacks",
            [_set(2, ["encode", "series"], "nope")],
        ),
        ("datachart without encode.y", [_gone(2, "encode", "y")]),
        ("datachart with an empty encode.y", [_set(2, ["encode", "y"], [])]),
        ("datachart with nine measures", [_set(2, ["encode", "y"], [{"aggregate": "count"}] * 9)]),
        ("datachart measure aggregate unknown", [_set(2, ["encode", "y", 0, "aggregate"], "mode")]),
        (
            "datachart measure format decimals 6",
            [_set(2, ["encode", "y", 0, "format"], {"style": "number", "decimals": 6})],
        ),
        (
            "datachart measure format decimals 7",
            [_set(2, ["encode", "y", 0, "format"], {"style": "number", "decimals": 7})],
        ),
        (
            "datachart measure format decimals 2.0",
            [_set(2, ["encode", "y", 0, "format"], {"style": "number", "decimals": 2.0})],
        ),
        (
            "datachart measure format currency of four letters",
            [_set(2, ["encode", "y", 0, "format"], {"style": "currency", "currency": "EURO"})],
        ),
        ("datachart top 50", [_set(2, ["top"], {"count": 50, "rest": True})]),
        ("datachart top 51", [_set(2, ["top"], {"count": 51})]),
        ("datachart top 0", [_set(2, ["top"], {"count": 0})]),
        ("datachart sort order unknown", [_set(2, ["sort"], {"by": "key", "order": "up"})]),
        ("datachart stack a text", [_set(6, ["stack"], "no")]),
        ("datachart orientation unknown", [_set(2, ["orientation"], "diagonal")]),
        # x_order and value_labels
        ("x_order with a sort", [_set(6, ["sort"], {"by": "value", "order": "asc"})]),
        ("x_order with a top", [_set(6, ["top"], {"count": 3})]),
        (
            "x_order with a sort, empty",
            [_set(6, ["sort"], {"by": "value", "order": "asc"}), _set(6, ["x_order"], [])],
        ),
        ("x_order empty", [_set(6, ["x_order"], [])]),
        ("x_order 200 values", [_set(6, ["x_order"], [f"v{i}" for i in range(200)])]),
        ("x_order 201 values", [_set(6, ["x_order"], [f"v{i}" for i in range(201)])]),
        ("x_order twice the same text", [_set(6, ["x_order"], ["a", "b", "a"])]),
        ("x_order a number and its float", [_set(6, ["x_order"], [1, 1.0])]),
        ("x_order zero and minus zero", [_set(6, ["x_order"], [0, -0.0])]),
        ("x_order a number and its text", [_set(6, ["x_order"], [1, "1", True])]),
        ("x_order a null", [_set(6, ["x_order"], [None])]),
        ("x_order a list", [_set(6, ["x_order"], [["a"]])]),
        ("x_order a text of 201 characters", [_set(6, ["x_order"], ["x" * 201])]),
        ("x_order not a list", [_set(6, ["x_order"], "a")]),
        (
            "value_labels of a column that is no encode column",
            [_set(6, ["value_labels", "patients"], {"1": "one"})],
        ),
        ("value_labels of encode.series", [_set(6, ["value_labels", "series"], {"f": "Female"})]),
        (
            "value_labels of the x column and the series column",
            [_set(6, ["value_labels", "series"], {"f": {"en": "F", "de": "W"}})],
        ),
        (
            "value_labels raw value of 201 characters",
            [_set(6, ["value_labels", "value", "r" * 201], "x")],
        ),
        (
            "value_labels with a label that is a number",
            [_set(6, ["value_labels", "value", "unknown"], 5)],
        ),
        ("value_labels not an object", [_set(6, ["value_labels"], [])]),
        # the table
        ("table labels of a column the answer lacks", [_set(7, ["labels", "nope"], "x")]),
        ("table labels of 50 columns", [_set(7, ["labels"], {f"c{i}": "x" for i in range(50)})]),
        ("table with a datachart key", [_set(7, ["mark"], "bar")]),
        ("table without a binding", [_gone(7, "binding")]),
        ("table with a figure key", [_set(7, ["unit"], "x")]),
        ("table with a passages key", [_set(7, ["value_labels"], {"kind": {"a": "b"}})]),
        # the passages node (the evidence block)
        ("passages encode a column the answer lacks", [_set(11, ["encode", "text"], "nope")]),
        ("passages encode without a start", [_gone(11, "encode", "start")]),
        ("passages encode without an end", [_gone(11, "encode", "end")]),
        ("passages encode without a label", [_gone(11, "encode", "label")]),
        (
            "passages encode without the optional keys",
            [_gone(11, "encode", "kind"), _gone(11, "encode", "date"), _gone(11, "value_labels")],
        ),
        ("passages encode key it does not take", [_set(11, ["encode", "colour"], "kind")]),
        ("passages start a text column", [_set(11, ["encode", "start"], "fact")]),
        ("passages end a date column", [_set(11, ["encode", "end"], "event_date")]),
        ("passages note a number column", [_set(11, ["encode", "note"], "start")]),
        ("passages text a number column", [_set(11, ["encode", "text"], "end")]),
        ("passages label a date column", [_set(11, ["encode", "label"], "event_date")]),
        ("passages kind a number column", [_set(11, ["encode", "kind"], "start")]),
        ("passages date a number column", [_set(11, ["encode", "date"], "start")]),
        ("passages date a text column", [_set(11, ["encode", "date"], "fact")]),
        ("passages with a select", [_set(11, ["select"], {"param": "a", "column": "note_id"})]),
        ("passages with a label list", [_set(11, ["labels"], {"fact": "x"})]),
        ("passages without encode", [_gone(11, "encode")]),
        ("passages encode not an object", [_set(11, ["encode"], ["a"])]),
        (
            "passages value_labels of a column that is not encode.kind",
            [_set(11, ["value_labels", "fact"], {"a": "b"})],
        ),
        ("passages value_labels for a missing encode.kind", [_gone(11, "encode", "kind")]),
        (
            "passages value_labels with a placeholder of an unknown criterion",
            [_set(11, ["value_labels", "kind", "primary_drug", "en"], "{criteria.nope}")],
        ),
        (
            "passages value_labels with a placeholder of a declared criterion",
            [
                _set(
                    11,
                    ["value_labels", "kind", "primary_drug", "en"],
                    "{criteria.primary_drug}, asked for",
                )
            ],
        ),
        (
            "passages title with a placeholder of an unknown criterion",
            [_set(11, ["title", "en"], "{criteria.nope}")],
        ),
        ("passages title of 201 characters", [_set(11, ["title"], "t" * 201)]),
        ("passages without a title", [_gone(11, "title")]),
        ("passages without a binding", [_gone(11, "binding")]),
        ("passages with a datachart key", [_set(11, ["mark"], "bar")]),
        # the network
        ("network encode a column the answer lacks", [_set(9, ["encode", "source"], "nope")]),
        ("network encode without a target", [_gone(9, "encode", "target")]),
        ("network encode key it does not take", [_set(9, ["encode", "weight"], "nodes_total")]),
        ("network height 120", [_set(9, ["height"], 120)]),
        ("network height 119", [_set(9, ["height"], 119)]),
        ("network with a select", [_set(9, ["select"], {"param": "a", "column": "source_id"})]),
        ("network with a mark", [_set(9, ["mark"], "bar")]),
        ("network without encode", [_gone(9, "encode")]),
        ("network with a description of 500 characters", [_set(9, ["description"], "d" * 500)]),
        # the figure
        ("a figure", [["set", ["blocks", 2, "block"], figure]]),
        (
            "a figure with a unit of 201 characters",
            [["set", ["blocks", 2, "block"], {**figure, "unit": "u" * 201}]],
        ),
        (
            "a figure with a placeholder of an unknown criterion",
            [["set", ["blocks", 2, "block"], {**figure, "label": "{criteria.nope}"}]],
        ),
        (
            "a figure with a datachart key",
            [["set", ["blocks", 2, "block"], {**figure, "mark": "bar"}]],
        ),
        # titles
        ("title of 200 characters", [_set(2, ["title"], "t" * 200)]),
        ("title of 201 characters", [_set(2, ["title"], "t" * 201)]),
        ("title that is a list", [_set(2, ["title"], ["t"])]),
        ("title with an empty language object", [_set(2, ["title"], {})]),
        (
            "title with a language the cell does not ship",
            [_set(2, ["title"], {"en": "t", "fr": "t"})],
        ),
        ("title of one language", [_set(2, ["title"], {"de": "t"})]),
        ("title blank in a language", [_set(2, ["title"], {"en": "t", "de": " "})]),
        # the select's own rules
        (
            "select param of a capital",
            [_set(7, ["select"], {"param": "Subject", "column": "subject_id"})],
        ),
        ("select with a key it does not take", [_set(7, ["select", "label"], "x")]),
        # the spec's own size
        (
            "block binding missing on a figure",
            [["set", ["blocks", 2, "block"], {k: v for k, v in figure.items() if k != "binding"}]],
        ),
    ]
    return [{"name": f"live {name}", "spec": edits} for name, edits in rows]


def build() -> list[dict[str, Any]]:
    cases = kind_matrix() + mutants() + paths() + spec_structure() + contract_cases()
    cases += binding_caps() + selects() + values() + live_rules()
    names = [c["name"] for c in cases]
    assert len(names) == len(set(names)), "case names are unique"
    return cases


def for_reader() -> list[dict[str, Any]]:
    out = []
    for case in build():
        manifest, path, raw = realize(case)
        item: dict[str, Any] = {"name": case["name"], "manifest": manifest}
        if path is not None and not case.get("no_file"):
            item["files"] = {path: raw.hex()}
        out.append(item)
    return out


def main(argv: list[str]) -> None:
    if argv[1:2] == ["cases"]:
        json.dump(for_reader(), sys.stdout, ensure_ascii=False)
    elif argv[1:2] == ["fixture"]:
        verdicts = {v["name"]: v for v in json.loads(Path(argv[2]).read_text(encoding="utf-8"))}
        entries = []
        for case in build():
            verdict = verdicts[case["name"]]
            entry = dict(case)
            entry["ok"] = verdict["ok"]
            if not verdict["ok"]:
                entry["key"] = verdict["key"]
                entry["message"] = verdict["message"]
            entries.append(entry)
        about = (
            "Cases of the app's spec and of the manifest's [app] table, each with the verdict of "
            "the platform's reader of solution formats 1 to 3 (its parser and file check) "
            "over this "
            "repository's files: accepted, or the key and the message it refuses with. A case is "
            "the change it makes to the repository's facthory.toml (manifest) and app/spec.json "
            "(spec), built and read by tests/spec_corpus.py; tests/test_spec.py judges the port "
            "against each one. Regenerate: see the module's docstring."
        )
        FIXTURE.write_text(
            json.dumps({"about": about, "cases": entries}, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
