"""Write the JSON fixtures the app's browser tests read (tests/app/fixtures/, not committed).

The tables of a fixture are the expected Parquet files of the analysis cases, so the app is
tested on the proved tables, plus a few made-up ones: a large case (a cohort of 100,000 rows of
which 500 are given, a graph of 100,009 nodes of which 300 are drawn), a note whose spans
overlap and run past its text, and a note that arrives cut. Dev tooling only.

    uv run python tools/make_app_fixtures.py
"""

from __future__ import annotations

import datetime as dt
import json
import tomllib
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "tests" / "app" / "fixtures"
RAN_AT = "2025-01-15T10:00:00Z"
NEWER = "2025-01-15T11:30:00Z"

# the case behind each fixture that is made of a case's tables
CASES = {
    "default": "drug_interaction_warfarin_nsaid",
    "statin": "drug_interaction_statin_several",
    "empty": "drug_interaction_empty_cohort",
}


def jsonable(value: Any) -> Any:
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    return value


def manifest() -> dict[str, Any]:
    with (REPO / "facthory.toml").open("rb") as handle:
        return tomllib.load(handle)


def declared(m: dict[str, Any]) -> tuple[dict[str, list[dict[str, str]]], dict[str, str]]:
    """The columns and the key of each app table, as the manifest declares them."""
    queries = {q["name"]: q for q in m["query"]}
    analysis = m["analysis"][0]
    keeps = {s["keep"]: queries[s["query"]]["columns"] for s in analysis["step"]}
    columns = {t["name"]: keeps[t["result"]] for t in m["app"]["table"]}
    keys = {t["name"]: t["key"] for t in m["app"]["table"] if "key" in t}
    return columns, keys


def from_case(m: dict[str, Any], case_name: str) -> dict[str, Any]:
    case = next(c for c in m["case"] if c["name"] == case_name)
    columns, _ = declared(m)
    tables = {}
    for table in m["app"]["table"]:
        rows = pq.read_table(REPO / case["expected"][table["result"]]).to_pylist()
        names = [c["name"] for c in columns[table["name"]]]
        tables[table["name"]] = {
            "columns": columns[table["name"]],
            "rows": [[jsonable(r[n]) for n in names] for r in rows],
            "total": len(rows),
        }
    return {"criteria": case["criteria"], "tables": tables}


def evidence_row(
    subject: str, note: str, day: str, fact: str, kind: str, start: int | None, end: int | None,
    text: Any,
) -> list[Any]:  # fmt: skip
    return [subject, note, day, fact, kind, start, end, text]


def edge_case(default: dict[str, Any]) -> dict[str, Any]:
    """The default tables, with the evidence of two patients replaced by awkward notes."""
    fixture = json.loads(json.dumps(default))
    cohort = fixture["tables"]["cohort"]["rows"]
    first, second = sorted({r[0] for r in cohort})[:2]  # by subject, whatever the rows' order
    text = "Takes coumadin 3 mg daily. Also ibuprofen 600 mg."
    astral = "\U0001f48a coumadin 3 mg"
    rows = [
        # spans that overlap, run past the end, lie wholly outside, or are missing
        evidence_row(first, "note-overlap", "2024-01-05", "warfarin", "primary_drug", 6, 14, text),
        evidence_row(
            first,
            "note-overlap",
            "2024-01-05",
            "warfarin: 3 mg",
            "primary_drug_strength",
            9,
            19,
            text,
        ),
        evidence_row(
            first, "note-overlap", "2024-01-05", "ibuprofen", "interacting_drug", 31, 40, text
        ),
        evidence_row(
            first,
            "note-overlap",
            "2024-01-05",
            "ibuprofen: 600 mg",
            "interacting_drug_strength",
            31,
            400,
            text,
        ),
        evidence_row(
            first,
            "note-overlap",
            "2024-01-05",
            "ibuprofen: 600 mg",
            "interacting_drug_strength",
            60,
            70,
            text,
        ),
        evidence_row(
            first, "note-overlap", "2024-01-05", "warfarin", "primary_drug", None, None, text
        ),
        # a character outside the basic plane counts as one character
        evidence_row(first, "note-astral", "2024-02-01", "warfarin", "primary_drug", 2, 10, astral),
        evidence_row(
            first,
            "note-astral",
            "2024-02-01",
            "warfarin: 3 mg",
            "primary_drug_strength",
            11,
            15,
            astral,
        ),
    ]
    cut_text = {"cut": True, "text": "Takes coumadin 3 mg daily. Also ibuprofen 600 mg and more t"}
    rows += [
        evidence_row(second, "note-cut", "2024-03-01", "warfarin", "primary_drug", 6, 14, cut_text),
        evidence_row(
            second,
            "note-cut",
            "2024-03-01",
            "ibuprofen: 600 mg",
            "interacting_drug_strength",
            40,
            70,
            cut_text,
        ),
        evidence_row(
            second, "note-cut", "2024-03-01", "ibuprofen", "interacting_drug", 80, 90, cut_text
        ),
    ]
    fixture["tables"]["evidence"]["rows"] = rows
    fixture["tables"]["evidence"]["total"] = len(rows)
    return fixture


def large_case(m: dict[str, Any], default: dict[str, Any]) -> dict[str, Any]:
    """A cohort of 100,000 rows of which the first 500 are given, and a graph of 100,009 nodes of
    which 300 are drawn. The numbers are made up and consistent with each other."""
    columns, _ = declared(m)
    drugs = ["ibuprofen", "naproxen", "diclofenac", "indometacin", "ketorolac", "aspirin",
             "ketoprofen", "dexketoprofen", "meloxicam"]  # fmt: skip
    cohort = []
    for i in range(500):
        subject = f"P{i // 2 + 1:06d}"
        day = dt.date(2023, 1, 1) + dt.timedelta(days=(i * 37) % 1000)
        mine = [drugs[(i + k) % 9] for k in range(1 + i % 3)]
        cohort.append([subject, day.isoformat(), "warfarin", sorted(mine)])
    cohort.sort(key=lambda row: (row[1], row[0], row[2]))  # the query's order: oldest first
    narrowing = [
        [1, "all_patients", 1250000],
        [2, "on_primary_drug", 480213],
        [3, "with_interacting_drug", 100000],
    ]
    makeup = []
    for k, drug in enumerate(sorted(drugs, key=lambda d: (-len(d), d))):
        makeup.append(["interacting_drug", drug, 61000 - k * 6100, None])
    months = [dt.date(2022 + n // 12, n % 12 + 1, 1) for n in range(36)]
    for n, month in enumerate(months):
        makeup.append(["first_event_month", f"{month:%Y-%m}", 2000 + (n * 719) % 3000, None])
    for band, (f, mm, uk) in {
        "under_18": (400, 380, 5), "18_39": (9000, 8100, 40), "40_64": (24000, 21000, 90),
        "65_79": (19000, 16500, 70), "80_plus": (7000, 4800, 20), "unknown": (300, 250, 100),
    }.items():  # fmt: skip
        makeup += [
            ["age_band", band, f, "F"],
            ["age_band", band, mm, "M"],
            ["age_band", band, uk, "unknown"],
        ]
    connections = []
    patients = [f"P{n:06d}" for n in range(1, 292)]
    degree: dict[str, int] = {}
    edges = []
    for n, patient in enumerate(patients):
        for k in range(1 + n % 3):
            drug = drugs[(n + k * 4) % 9]
            edges.append((patient, drug))
            degree[patient] = degree.get(patient, 0) + 1
            degree[drug] = degree.get(drug, 0) + 1
    for patient, drug in sorted(edges):
        connections.append([
            f"Patient:{patient}", patient, "Patient", f"Drug:{drug}", drug, "Drug", "TAKES",
            degree[patient], degree[drug] + 11000, 100009,
        ])  # fmt: skip
    evidence = []
    for row in default["tables"]["evidence"]["rows"]:
        if row[0] == default["tables"]["cohort"]["rows"][0][0]:
            evidence.append(["P000001", *row[1:]])
    shaped = {
        "cohort": (cohort, 100000),
        "narrowing": (narrowing, 3),
        "makeup": (makeup, len(makeup)),
        "connections": (connections, len(connections)),
        "evidence": (evidence, len(evidence)),
    }
    tables = {
        name: {"columns": columns[name], "rows": rows, "total": total}
        for name, (rows, total) in shaped.items()
    }
    return {"criteria": default["criteria"], "tables": tables}


def main() -> int:
    m = manifest()
    _, keys = declared(m)
    OUT.mkdir(parents=True, exist_ok=True)
    fixtures = {name: from_case(m, case) for name, case in CASES.items()}
    fixtures["edge"] = edge_case(fixtures["default"])
    fixtures["large"] = large_case(m, fixtures["default"])
    for name, fixture in fixtures.items():
        declared_tables = [t["name"] for t in m["app"]["table"]]
        fixture |= {"name": name, "ranAt": RAN_AT, "keys": keys, "declared": declared_tables}
        path = OUT / f"{name}.json"
        path.write_text(json.dumps(fixture, ensure_ascii=False, indent=1), encoding="utf-8")
        sizes = {t: len(v["rows"]) for t, v in fixture["tables"].items()}
        print(f"{path.relative_to(REPO)}: {sizes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
