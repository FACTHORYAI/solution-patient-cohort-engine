"""The cases of `tests/fixtures/spec_verdicts.json`: a whole solution's manifest and spec, mutated
from this repository's own, each with the verdict of the platform's reader.

A case says what it changes and no more: `manifest` is a list of `[old, new]` replacements in the
repository's `facthory.toml` (each `old` occurs once), `spec` a list of edits to its
`app/spec.json` (`["set", path, value]` and `["delete", path]`, a `value` of `{"repeat": [unit,
count], "tail": text}` standing for a long string), `spec_text` or `spec_hex` a spec that is not
JSON built from edits, and `spec_pad_to` the byte size a spec is padded to with spaces. The spec's
bytes are put at the manifest's `app.spec` path, unless `no_file` says there is no such file.
`realize`
turns a case into the bytes the reader and the port both judge, the same way for both.

Regenerating: `python3 tests/spec_corpus.py cases` prints the cases with their files for the
platform's reader, which judges each one through its own `format::parse` and `Manifest::check_files`
over this repository's tree in a scratch test of its own (not kept); `python3 tests/spec_corpus.py
fixture <verdicts.json>` writes the fixture from the cases and those verdicts. The fixture is
read by `tests/test_spec.py`.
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
                _apply(obj, op[1], op[2])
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


def _binding(block: int, value: dict[str, Any]) -> list:
    return ["set", ["blocks", block, "block", "binding"], value]


def _select(block: int, value: dict[str, Any]) -> list:
    return ["set", ["blocks", block, "block", "select"], value]


def _where(block: int, conditions: list) -> list:
    return ["set", ["blocks", block, "block", "binding", "where"], conditions]


def _block_text(index: int, value: dict[str, Any]) -> list:
    return ["set", ["blocks", index, "block", "text", "en"], value]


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
                        _binding(
                            11,
                            {
                                "v": 1,
                                "source": {"kind": "table", "id": "evidence"},
                                "measures": [{"fn": fn, "column": "event_date", "as": "m"}],
                            },
                        ),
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
                    _binding(
                        11,
                        {
                            "v": 1,
                            "source": {"kind": "table", "id": "evidence"},
                            "measures": [{"fn": "count"}],
                            "grain": {"column": "event_date", "by": "month"},
                        },
                    ),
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
            "spec": [_where(11, [{"column": "event_date", "op": "=", "value": "1900-02-29"}])],
        },
        {
            "name": "date 2000-02-29 in a condition",
            "spec": [_where(11, [{"column": "event_date", "op": "=", "value": "2000-02-29"}])],
        },
        {
            "name": "date 2001-02-29 in a condition",
            "spec": [_where(11, [{"column": "event_date", "op": "=", "value": "2001-02-29"}])],
        },
    ]
    # the block of exactly 64 KiB of bytes, with two-byte characters, and one byte more
    overhead = _compact_bytes(_with_text_en("", 3))
    for name, target in (("exact", 65_536), ("one over", 65_537)):
        need = target - overhead
        cases.append(
            {
                "name": f"non-ASCII block of 64 KiB {name}",
                "spec": [_block_text(3, {"repeat": ["é", need // 2], "tail": "a" * (need % 2)})],
            }
        )
    return cases


def _with_text_en(text: str, index: int) -> dict[str, Any]:
    block = copy.deepcopy(BASE_SPEC_OBJ["blocks"][index]["block"])
    block["text"]["en"] = text
    return block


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
            "spec": [
                [
                    "set",
                    ["blocks", 3, "block", "text", "en"],
                    {"repeat": ["x", 65_536 - _compact_bytes(_with_text_en("", 3))], "tail": ""},
                ]
            ],
        },
        {
            "name": "spec one block of 64 KiB, ASCII, one over",
            "spec": [
                [
                    "set",
                    ["blocks", 3, "block", "text", "en"],
                    {"repeat": ["x", 65_537 - _compact_bytes(_with_text_en("", 3))], "tail": ""},
                ]
            ],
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
                "spec": [_where(11, [{"column": "subject_id", "op": "=", "value": value}])],
            }
        )
    cases.append(
        {
            "name": "value 1.5 in a date column",
            "spec": [_where(11, [{"column": "event_date", "op": "=", "value": 1.5}])],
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
                _select(7, {"param": "subject", "column": "event_date"}),
                _where(11, [{"column": "subject_id", "op": "=", "value": {"param": "subject"}}]),
            ],
        },
        {
            "name": "select of a text feeding a date slot",
            "spec": [
                _select(7, {"param": "subject", "column": "subject_id"}),
                _where(11, [{"column": "event_date", "op": "=", "value": {"param": "subject"}}]),
            ],
        },
    ]


def build() -> list[dict[str, Any]]:
    cases = kind_matrix() + mutants() + paths() + spec_structure() + contract_cases()
    cases += binding_caps() + selects() + values()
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
