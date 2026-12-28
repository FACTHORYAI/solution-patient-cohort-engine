"""A second hospital's layout of the same kind of data, and what the queries must answer on it.

The tables hold what the solution's three tables hold, as another system might keep it: other
table and column names, patient numbers as integers, dates as German or slash-separated text,
a drug code as a number, a confidence as a decimal, and a column the solution does not read.
`mapping.json` says which column each of the solution's columns is read from. Nothing else is
adapted: the platform reads the tables through the mapping and runs the solution's SQL as
written.

The expected rows are computed here, in plain Python, from the files just written: each column
is converted back by this script's own code and each query's rule is the one in
`make_cases.py`. No SQL runs.

Everything is invented. Run from the repository root:

    uv run python tools/second_hospital.py --out <directory>

`--patients` sets the size; `--no-expected` writes the tables and the mapping only, for
measuring on a large set.
"""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import json
import sys
import tomllib
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "data"), str(REPO / "tools")]

import generate_sample  # noqa: E402
import make_cases  # noqa: E402

SEED = 20270315
GERMAN = "%d.%m.%Y"
SLASHES = "%Y/%m/%d"

# The queries the second layout is proved on, each with its default parameters.
QUERIES = [
    "cohort_by_drug",
    "cohort_drug_strength",
    "cohort_drug_interaction",
    "cohort_by_procedure",
    "cohort_by_symptoms",
    "cohort_by_condition",
]

# solution table -> (its name here, solution column -> (column here, type here, date pattern))
LAYOUT: dict[str, tuple[str, dict[str, tuple[str, pa.DataType, str | None]]]] = {
    "notes": (
        "arztbriefe",
        {
            "note_id": ("brief_id", pa.string(), None),
            "subject_id": ("patientennummer", pa.int64(), None),
            "event_date": ("aufnahmetag", pa.string(), GERMAN),
            "text": ("brieftext", pa.string(), None),
            "gender": ("sex", pa.string(), None),
            "date_of_birth": ("geboren_am", pa.string(), GERMAN),
        },
    ),
    "posology": (
        "medikationsangaben",
        {
            "note_id": ("dokument", pa.string(), None),
            "subject_id": ("patientennummer", pa.int64(), None),
            "event_date": ("tag", pa.date32(), None),
            "relation": ("beziehungstyp", pa.string(), None),
            "entity1": ("entitaet", pa.string(), None),
            "chunk1": ("praeparat", pa.string(), None),
            "entity2": ("merkmalsart", pa.string(), None),
            "chunk2": ("merkmal", pa.string(), None),
            "confidence": ("trefferquote", pa.decimal128(4, 2), None),
            "rxnorm_code": ("rx_nummer", pa.int64(), None),
            "drug_resolution": ("wirkstoff", pa.string(), None),
        },
    ),
    "clinical_entities": (
        "befundliste",
        {
            "note_id": ("dokument", pa.string(), None),
            "subject_id": ("patientennummer", pa.int64(), None),
            "event_date": ("datum_text", pa.string(), SLASHES),
            "sentence_id": ("satznummer", pa.int64(), None),
            "chunk": ("befund", pa.string(), None),
            "ner_label": ("art", pa.string(), None),
        },
    ),
}
# A column of the hospital's that the solution does not read.
EXTRA = {"notes": ("station", ["Kardiologie", "Innere", "Orthopädie"])}


def there(value: object, kind: pa.DataType, pattern: str | None) -> object:
    """One value as the hospital keeps it."""
    if value is None:
        return None
    if pattern is not None:
        return value.strftime(pattern)
    if pa.types.is_int64(kind):
        return int(value)
    if pa.types.is_decimal(kind):
        return decimal.Decimal(f"{value:.2f}")
    return value


def back(value: object, column: str, pattern: str | None) -> object:
    """One value of the hospital's as the solution's layout types it."""
    if value is None:
        return None
    if pattern is not None:
        return dt.datetime.strptime(value, pattern).date()
    if column in ("subject_id", "rxnorm_code"):
        return str(value)
    if column == "confidence":
        return float(value)
    return value


def write_tables(data: dict[str, list[dict]], out: Path) -> None:
    for declared, (name, columns) in LAYOUT.items():
        fields = [pa.field(here, kind) for here, kind, _ in columns.values()]
        rows = data[declared]
        arrays = [
            pa.array([there(row[column], kind, pattern) for row in rows], type=kind)
            for column, (_, kind, pattern) in columns.items()
        ]
        if declared in EXTRA:
            extra, values = EXTRA[declared]
            fields.append(pa.field(extra, pa.string()))
            arrays.append(pa.array([values[i % len(values)] for i in range(len(rows))]))
        table = pa.Table.from_arrays(arrays, schema=pa.schema(fields))
        pq.write_table(table, out / f"{name}.parquet", compression="snappy")
        print(f"{name}: {table.num_rows} rows")


def mapping() -> dict[str, dict]:
    """The mapping a member accepts: for each table, the column each declared one is read from."""
    out = {}
    for declared, (name, columns) in LAYOUT.items():
        read = {}
        for column, (here, _, pattern) in columns.items():
            read[column] = {"from": here} | ({"format": pattern} if pattern else {})
        out[declared] = {"table": name, "columns": read}
    return out


def read_back(out: Path) -> make_cases.Tables:
    """The hospital's files as the solution's tables, converted by this script."""
    tables = {}
    for declared, (name, columns) in LAYOUT.items():
        rows = pq.read_table(out / f"{name}.parquet").to_pylist()
        tables[declared] = [
            {
                column: back(row[here], column, pattern)
                for column, (here, _, pattern) in columns.items()
            }
            for row in rows
        ]
    return tables


def write_expected(out: Path) -> None:
    with (REPO / "facthory.toml").open("rb") as handle:
        manifest = tomllib.load(handle)
    queries = {q["name"]: q for q in manifest["query"]}
    tables = read_back(out)
    for graph in ("build_graph_nodes", "build_graph_edges"):
        query = queries[graph]
        rows = make_cases.RULES[graph](tables, make_cases.with_defaults(query, {}))
        tables[graph.removeprefix("build_")] = make_cases.as_rows(query, rows)
    expected = out / "expected"
    expected.mkdir(exist_ok=True)
    for name in QUERIES:
        query = queries[name]
        rows = make_cases.RULES[name](tables, make_cases.with_defaults(query, {}))
        pq.write_table(
            make_cases.expected_table(query, rows),
            expected / f"{name}.parquet",
            compression="snappy",
        )
        print(f"{name}: {len(rows)} rows expected")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--patients", type=int, default=generate_sample.N_PATIENTS)
    parser.add_argument("--no-expected", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    write_tables(generate_sample.generate(SEED, args.patients), args.out)
    (args.out / "mapping.json").write_text(json.dumps(mapping(), indent=2) + "\n", encoding="utf-8")
    if not args.no_expected:
        write_expected(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
