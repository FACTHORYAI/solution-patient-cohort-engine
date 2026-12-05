"""Write the expected tables of the `[[case]]` entries in facthory.toml.

Every expected table is computed here, in plain Python, from the sample tables and from the
rule each query states in its own comment. The SQL under test is never run by this script, and
no table is read from DuckDB: the sample Parquet files go straight into Python rows through
PyArrow. Output is deterministic: the same samples and cases always give the same rows.

Run from the repository root:

    uv run python tools/make_cases.py
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

REPO = Path(__file__).resolve().parent.parent

ARROW_TYPES: dict[str, pa.DataType] = {
    "VARCHAR": pa.string(),
    "BIGINT": pa.int64(),
    "INTEGER": pa.int32(),
    "DOUBLE": pa.float64(),
    "DATE": pa.date32(),
    "BOOLEAN": pa.bool_(),
    "TIMESTAMP": pa.timestamp("us"),
    "VARCHAR[]": pa.list_(pa.string()),
}

Row = dict[str, Any]
Tables = dict[str, list[Row]]


def read_tables(manifest: dict[str, Any]) -> Tables:
    """Read every declared sample table into a list of row dictionaries."""
    return {
        table["name"]: pq.read_table(REPO / table["sample"]).to_pylist()
        for table in manifest["table"]
    }


# --- small helpers shared by the cohort rules ---------------------------------------------


def terms(text: str) -> list[str]:
    """Split a comma-separated list; empty items are dropped, spaces are kept, case is ignored."""
    return [t.lower() for t in text.split(",") if t != ""]


def matches_any(value: str, wanted: list[str]) -> bool:
    """True when the value contains one of the terms, ignoring case."""
    lowered = value.lower()
    return any(t in lowered for t in wanted)


def drug_key(row: Row) -> str:
    """The resolved drug name as the graph spells it: trimmed and lower-cased."""
    return (row["drug_resolution"] or "").strip(" ").lower()


def blank(value: str | None) -> bool:
    return value is None or value == ""


def by_note(tables: Tables) -> dict[str, str]:
    return {n["note_id"]: n["text"] for n in tables["notes"]}


# --- the medication path, derived from the posology rows ----------------------------------
# A prescription is a posology row with an RxNorm code. A drug in a note is a posology row with
# a code and a resolved drug name. A detail is a posology row whose second entity and second
# chunk are both filled in; it belongs to the drug of its own row. All three are joined by note.


def drug_uses(tables: Tables) -> list[tuple[str, dt.date, str, str, str]]:
    """(subject_id, event_date, drug, rxnorm_code, note_id) for each prescribed drug in a note."""
    patients = {n["subject_id"] for n in tables["notes"]}
    drugs_by_code: dict[tuple[str, str], set[str]] = {}
    for r in tables["posology"]:
        if not blank(r["rxnorm_code"]) and drug_key(r) != "":
            drugs_by_code.setdefault((r["note_id"], r["rxnorm_code"]), set()).add(drug_key(r))
    uses = set()
    for r in tables["posology"]:
        if blank(r["rxnorm_code"]) or r["subject_id"] not in patients:
            continue
        for drug in drugs_by_code.get((r["note_id"], r["rxnorm_code"]), ()):
            uses.add((r["subject_id"], r["event_date"], drug, r["rxnorm_code"], r["note_id"]))
    return sorted(uses)


def details(tables: Tables) -> dict[tuple[str, str], set[tuple[str, str]]]:
    """(note_id, drug) to the set of (RELATION, text) details of that drug in that note."""
    found: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for r in tables["posology"]:
        if drug_key(r) != "" and not blank(r["entity2"]) and not blank(r["chunk2"]):
            found.setdefault((r["note_id"], drug_key(r)), set()).add(
                (r["entity2"].upper(), r["chunk2"])
            )
    return found


def parse_date(text: str) -> dt.date | None:
    """An empty text means unbounded; anything else is an ISO date."""
    return dt.date.fromisoformat(text) if text else None


# --- the queries ---------------------------------------------------------------------------


def cohort_by_drug(tables: Tables, p: Row) -> list[tuple]:
    start, end = parse_date(p["start_date"]), parse_date(p["end_date"])
    wanted = p["drug_name"].lower()
    detail = details(tables)
    rows = set()
    for subject, date, drug, code, note in drug_uses(tables):
        if wanted not in drug:
            continue
        if (start and date < start) or (end and date >= end):
            continue
        for relation, text in detail.get((note, drug), ()):
            rows.add((subject, date, drug, code, f"{relation} ({text})"))
    return sorted(rows)


def cohort_drug_strength(tables: Tables, p: Row) -> list[tuple]:
    wanted = p["drug_name"].lower()
    detail = details(tables)
    rows = set()
    for subject, date, drug, code, note in drug_uses(tables):
        if wanted not in drug:
            continue
        for relation, text in detail.get((note, drug), ()):
            number = re.search(r"[0-9]+(?:\.[0-9]+)?", text)
            if relation == "STRENGTH" and number and float(number.group()) >= p["min_strength_mg"]:
                rows.add((subject, date, drug, code, text))
    return sorted(rows)


def cohort_drug_interaction(tables: Tables, p: Row) -> list[tuple]:
    uses = drug_uses(tables)
    wanted = terms(p["interacting_terms"])
    interacting: dict[str, set[str]] = {}
    for subject, _date, drug, _code, _note in uses:
        if matches_any(drug, wanted):
            interacting.setdefault(subject, set()).add(drug)
    primary = {
        (subject, date, drug)
        for subject, date, drug, _code, _note in uses
        if p["primary_drug"].lower() in drug
    }
    return sorted(
        (subject, date, drug, sorted(interacting[subject]))
        for subject, date, drug in primary
        if subject in interacting
    )


def entity_chunks(tables: Tables, label: str, wanted: list[str]) -> set[tuple[str, dt.date, str]]:
    """Distinct (subject_id, event_date, lower-cased chunk) of a label that match a term."""
    return {
        (r["subject_id"], r["event_date"], r["chunk"].lower())
        for r in tables["clinical_entities"]
        if r["ner_label"] == label and not blank(r["chunk"]) and matches_any(r["chunk"], wanted)
    }


def cohort_by_procedure(tables: Tables, p: Row) -> list[tuple]:
    found: dict[str, set[str]] = {}
    for subject, _date, chunk in entity_chunks(tables, "Procedure", terms(p["procedure_terms"])):
        found.setdefault(subject, set()).add(chunk)
    return sorted((subject, sorted(chunks)) for subject, chunks in found.items())


def cohort_by_symptoms(tables: Tables, p: Row) -> list[tuple]:
    found: dict[tuple[str, dt.date], set[str]] = {}
    for subject, date, chunk in entity_chunks(tables, "Symptom", terms(p["symptom_terms"])):
        found.setdefault((subject, date), set()).add(chunk)
    return sorted(
        (subject, date, sorted(chunks))
        for (subject, date), chunks in found.items()
        if len(chunks) >= p["min_symptoms"]
    )


def cohort_by_condition(tables: Tables, p: Row) -> list[tuple]:
    conditions = entity_chunks(tables, "Disease_Syndrome_Disorder", terms(p["condition_terms"]))
    symptoms = entity_chunks(tables, "Symptom", terms(p["symptom_term"]))
    return sorted(
        {
            (subject, date, condition, symptom)
            for subject, date, condition in conditions
            for s_subject, s_date, symptom in symptoms
            if (s_subject, s_date) == (subject, date)
        }
    )


# --- the knowledge graph -------------------------------------------------------------------

FINDING_RELATIONSHIPS = {
    "Symptom": "IS_SYMPTOM",
    "Disease_Syndrome_Disorder": "IS_DSD",
    "Test": "IS_TEST",
    "Procedure": "IS_PROCEDURE",
    "Body_Part": "IS_BODYPART",
}


def build_graph_nodes(tables: Tables, p: Row) -> list[tuple]:
    nodes: dict[tuple[str, str], tuple[list[str], list[str]]] = {}

    def add(node_type: str, key: str, label: str, properties: str | None = None) -> None:
        labels, props = nodes.setdefault((node_type, key), ([], []))
        labels.append(label)
        if properties is not None:
            props.append(properties)

    by_subject: dict[str, list[Row]] = {}
    for n in tables["notes"]:
        by_subject.setdefault(n["subject_id"], []).append(n)
    for subject, notes in by_subject.items():
        genders = [n["gender"] for n in notes if n["gender"] is not None]
        births = [n["date_of_birth"] for n in notes if n["date_of_birth"] is not None]
        properties = json.dumps(
            {
                "gender": max(genders) if genders else None,
                "date_of_birth": max(births).isoformat() if births else None,
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )
        add("Patient", subject, subject, properties)
    for r in tables["posology"]:
        if not blank(r["rxnorm_code"]):
            add("RxNorm", f"rxnorm:{r['rxnorm_code']}", r["rxnorm_code"])
        if not blank(r["drug_resolution"]):
            add("Drug", drug_key(r), drug_key(r))
    for e in tables["clinical_entities"]:
        if not blank(e["chunk"]) and e["chunk"].strip(" ") != "":
            add(e["ner_label"], e["chunk"].strip(" ").lower(), e["chunk"].strip(" "))
    return sorted(
        (
            f"{node_type}:{key}",
            node_type,
            key,
            min(labels),
            max(props) if props else None,
        )
        for (node_type, key), (labels, props) in nodes.items()
    )


def span_in(text: str | None, needle: str | None) -> int | None:
    """0-based start of the first occurrence, -1 when absent, None when either is unknown."""
    if text is None or needle is None:
        return None
    return text.find(needle)


def span_of_detail(text: str | None, chunk1: str | None, chunk2: str | None) -> int | None:
    """Start of the detail, searched from the drug mention onwards when that is found."""
    if text is None or chunk2 is None:
        return None
    first = None if chunk1 is None else text.find(chunk1)
    if first is not None and first >= 0:
        later = text[first:].find(chunk2)
        if later >= 0:
            return first + later
    return text.find(chunk2)


def build_graph_edges(tables: Tables, p: Row) -> list[tuple]:
    notes = by_note(tables)
    facts: list[Row] = []

    def fact(source, target, relationship, value, date, note, start, length, confidence):
        found = start is not None and start >= 0
        facts.append(
            {
                "source_id": source,
                "target_id": target,
                "relationship": relationship,
                "value": value,
                "valid_from": date,
                "evidence_document_id": note,
                "evidence_start": start if found else None,
                "evidence_end": start + length if found else None,
                "confidence": confidence,
            }
        )

    for r in tables["posology"]:
        text = notes.get(r["note_id"])
        start1 = span_in(text, r["chunk1"])
        length1 = len(r["chunk1"] or "")
        key = drug_key(r)
        coded = not blank(r["rxnorm_code"])
        common = (r["event_date"], r["note_id"])
        if coded:
            fact(f"Patient:{r['subject_id']}", f"RxNorm:rxnorm:{r['rxnorm_code']}",
                 "RXNORM_CODE", None, *common, start1, length1, r["confidence"])  # fmt: skip
        if coded and key != "":
            fact(f"RxNorm:rxnorm:{r['rxnorm_code']}", f"Drug:{key}",
                 "DRUG_GENERIC", None, *common, start1, length1, r["confidence"])  # fmt: skip
        if key != "" and not blank(r["entity2"]) and not blank(r["chunk2"]):
            start2 = span_of_detail(text, r["chunk1"], r["chunk2"])
            fact(f"Drug:{key}", None, r["entity2"].upper(), r["chunk2"], *common,
                 start2, len(r["chunk2"]), r["confidence"])  # fmt: skip
    for e in tables["clinical_entities"]:
        if blank(e["chunk"]) or e["chunk"].strip(" ") == "":
            continue
        relationship = FINDING_RELATIONSHIPS.get(e["ner_label"], f"IS_{e['ner_label'].upper()}")
        start = span_in(notes.get(e["note_id"]), e["chunk"])
        fact(f"Patient:{e['subject_id']}", f"{e['ner_label']}:{e['chunk'].strip(' ').lower()}",
             relationship, None, e["event_date"], e["note_id"], start, len(e["chunk"]),
             None)  # fmt: skip

    edges: dict[str, list[Row]] = {}
    for f in facts:
        identity = "|".join(
            [
                f["source_id"],
                f["relationship"],
                f["target_id"] or "",
                f["value"] or "",
                f["evidence_document_id"],
                str(-1 if f["evidence_start"] is None else f["evidence_start"]),
            ]
        )
        edges.setdefault(hashlib.md5(identity.encode()).hexdigest(), []).append(f)

    rows = []
    for edge_id, same in edges.items():
        first = same[0]
        for other in same[1:]:  # the query keeps any one of them, so they must agree
            for column in ("valid_from", "evidence_end"):
                assert other[column] == first[column], (edge_id, column)
        scores = [f["confidence"] for f in same if f["confidence"] is not None]
        rows.append(
            (
                edge_id,
                first["source_id"],
                first["target_id"],
                first["relationship"],
                first["value"],
                first["valid_from"],
                None,
                first["evidence_document_id"],
                first["evidence_start"],
                first["evidence_end"],
                max(scores) if scores else None,
                None,
            )
        )

    def last_if_null(value):
        return (value is None, value if value is not None else "")

    return sorted(
        rows,
        key=lambda r: (
            last_if_null(r[7]),
            last_if_null(r[1]),
            last_if_null(r[3]),
            last_if_null(r[2]),
            last_if_null(r[4]),
            (r[8] is None, r[8] if r[8] is not None else 0),
        ),
    )


# --- measures ------------------------------------------------------------------------------


def drug_exposures(tables: Tables, p: Row) -> list[tuple]:
    """One exposure per patient, note and RxNorm code."""
    return [
        (len({(r["subject_id"], r["note_id"], r["rxnorm_code"]) for r in tables["posology"]
              if not blank(r["rxnorm_code"])}),)
    ]  # fmt: skip


def patients_by_drug(tables: Tables) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for subject, _date, drug, _code, _note in drug_uses(tables):
        found.setdefault(drug, set()).add(subject)
    return found


def drug_patient_counts(tables: Tables, p: Row) -> list[tuple]:
    counts = [
        (d, len(s)) for d, s in patients_by_drug(tables).items() if len(s) >= p["min_patients"]
    ]
    return sorted(counts, key=lambda row: (-row[1], row[0]))


def drug_patients_by_month(tables: Tables, p: Row) -> list[tuple]:
    months: dict[dt.date, set[str]] = {}
    for subject, date, drug, _code, _note in drug_uses(tables):
        if p["drug_name"].lower() in drug:
            months.setdefault(date.replace(day=1), set()).add(subject)
    return sorted((month, len(subjects)) for month, subjects in months.items())


RULES: dict[str, Callable[[Tables, Row], list[tuple]]] = {
    "cohort_by_drug": cohort_by_drug,
    "cohort_drug_strength": cohort_drug_strength,
    "cohort_drug_interaction": cohort_drug_interaction,
    "cohort_by_procedure": cohort_by_procedure,
    "cohort_by_symptoms": cohort_by_symptoms,
    "cohort_by_condition": cohort_by_condition,
    "build_graph_nodes": build_graph_nodes,
    "build_graph_edges": build_graph_edges,
    "drug_exposures": drug_exposures,
    "drug_patient_counts": drug_patient_counts,
    "drug_patients_by_month": drug_patients_by_month,
}


# --- writing -------------------------------------------------------------------------------


def with_defaults(query: dict[str, Any], given: dict[str, Any]) -> Row:
    values = {p["name"]: p.get("default") for p in query["params"]}
    values.update(given)
    return values


def expected_table(query: dict[str, Any], rows: list[tuple]) -> pa.Table:
    schema = pa.schema([pa.field(c["name"], ARROW_TYPES[c["type"]]) for c in query["columns"]])
    arrays = [pa.array([row[i] for row in rows], type=field.type) for i, field in enumerate(schema)]
    return pa.Table.from_arrays(arrays, schema=schema)


def main() -> int:
    with (REPO / "facthory.toml").open("rb") as handle:
        manifest = tomllib.load(handle)
    tables = read_tables(manifest)
    queries = {q["name"]: q for q in manifest["query"]}
    for case in manifest["case"]:
        query = queries[case["query"]]
        rows = RULES[case["query"]](tables, with_defaults(query, case["params"]))
        path = REPO / case["expected"]
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(expected_table(query, rows), path, compression="snappy")
        print(f"{case['name']}: {len(rows)} rows -> {path.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
