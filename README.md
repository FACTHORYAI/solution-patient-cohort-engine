<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/FACTHORYAI/.github/main/brand/word-mark-only-mono.svg">
    <img alt="Facthory" src="https://raw.githubusercontent.com/FACTHORYAI/.github/main/brand/word-mark-only.svg" width="360">
  </picture>
</p>

# Patient Cohort Engine

Build and compare patient cohorts from records and clinical notes, with inclusion and exclusion criteria, as tables in Facthory.

![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue) ![Runs on Facthory](https://img.shields.io/badge/runs%20on-Facthory-1f6feb) ![Status: on request](https://img.shields.io/badge/status-on%20request-1f6feb)

> **Ready in Facthory, on request.** This is a Facthory solution: its data, verified queries, agent guide and starting page load into a Facthory workspace as a ready project. We switch it on for an organization on request: [book a demo](https://facthory.com/resource/request-a-demo/). It cannot be installed from this page. In Facthory it works on medicines and findings already taken from your texts; it does not read raw notes.

## What it does

Patient Cohort Engine turns free-text clinical notes into a patient knowledge graph and answers cohort questions on it, as tables.

1. **Extract.** Two jobs read each note through a text model and return structured rows: drug usage (drug, dose, frequency, RxNorm code) and clinical entities (symptoms, procedures, tests, body parts, conditions). Answers that fail validation go to `rejected_*` tables with the reason.
2. **Build the graph.** One SQL job turns the extracted rows into two tables, `graph_nodes` and `graph_edges`: patient, RxNorm code, drug, and the drug's strength and frequency, plus the patient's symptoms, procedures, tests and conditions. Every edge records the note and text span it came from.
3. **Ask cohort questions.** Six SQL jobs return the patients that match, with the evidence rows behind each match:
   - who is prescribed a drug, optionally within a date window;
   - who takes a drug at or above a dose;
   - who takes a drug together with another drug from an interacting family (for example warfarin with an NSAID);
   - who had a named procedure;
   - who had several named symptoms on the same day;
   - who has a condition and a named symptom on the same day.

Step 1 needs a text model. Steps 2 and 3 are plain SQL on DuckDB and need none.

## How it works in Facthory

- Jobs read tables and write tables. They draw no screens and own no storage; querying, charting, joining with your own data, permissions and audit belong to the platform.
- The knowledge graph is two tables, not a graph database. See "Graph tables" below. Any graph view can be drawn from them.
- The manifest `facthory.toml` declares the offer, the tables, the verified SQL queries (run as written, with parameters filled in), a sample story and the cases that prove them. From version 0.3.0 it is solution format 2: it also declares the table lineage, an analysis (`drug_interaction`: the tables an app needs to show a patient cohort) and the app that reads them. From version 0.5.0 it is solution format 3: the app is a spec. Version 0.6.0 makes the app read for a clinician: the evidence is the live block's `passages` node (each note once, its text with the passages marked and what each shows), the cohort table says it lists events, the kinds of evidence have plain words in both languages, and the starting page (`pages/overview.md`, with a German page) is written for the person who reads the app, not the developer, so the query and file names stay in this README. Version 0.7.0 says what to load for your own data: the three tables, their columns and where they usually come from, in the guide and on the starting page; no query, table or case changes. Formats 1 and 2 stay valid; see [docs/solution-format.md](docs/solution-format.md).
- The app is `app/spec.json`, named by `[app].spec`: twelve blocks in five sections (the criteria of the run; how the cohort narrows; who is in it; connections; evidence, one `passages` block that marks each supporting passage in its note) over the kept tables of the `drug_interaction` analysis, with every title and label in English and German. It holds no code: the platform writes each block into an app page and fills it from the tables a run keeps. Picking a patient in the cohort table sets a page parameter that the evidence block filters on. What a spec may hold and how it is checked is in [docs/solution-format.md](docs/solution-format.md) ("Format 3: the app as a spec"); `tests/formatcheck.py` is a Python port of the platform's checker, held to the platform's conformance vectors for the binding grammar and for a block's spec by `tests/test_spec.py`. Version 0.4.0 had a code app with browser tests; it is gone, and nothing in a cell serves one.
- The agent guide in `skills/` describes how to work with the tables and the queries. The starting page in `pages/` (English and German) is for the person who reads the app: it says what the app answers, what data it reads and where its limits are, and names no table, query or file.
- Sample data in this repository is synthetic. No real patient data.

## The design in two pictures

These diagrams show the concept. The workflow diagram is wider than this repository: the jobs here cover the extraction, graph and cohort steps, not the whole platform.

**Workflow.** Unstructured medical sources are prepared, entities and relationships are extracted from them, the curated data is held in a catalog, a knowledge graph is built from it, and the result is a report: a patient journey and a cohort overview.

![Medical knowledge graph workflow: source storage (medical literature, patient records, search logs, product labels, social media, FDA's FAERS database) flows through data curation, NLP engine, data catalog and graph engine to a medical report with patient journey and cohort overview.](docs/images/knowledge-graph-workflow.png)

**Graph schema.** The patient is the hub. Each patient connects to clinical entities (disease, syndrome or disorder; symptom; body part; test; procedure) and to a medication path: patient, RxNorm code, drug, and the extracted details of the drug (route, form, strength, frequency, dosage, duration).

![Patient knowledge graph schema: a Patient hub node linked by IS_DSD, IS_SYMPTOM, IS_BODYPART, IS_TEST and IS_PROCEDURE to clinical entities, and by RXNORM_CODE to an RxNorm node, then DRUG_GENERIC to a Drug node, then DRUG, ROUTE, FORM, STRENGTH, FREQUENCY, DOSAGE and DURATION to an extracted-entity (NER) node.](docs/images/patient-graph-schema.png)

In this repository the knowledge graph is kept as tables: one table of nodes and one of relations (edges), produced by jobs. It is not a graph database.

## Jobs

| Job | What it does | Inputs | Outputs |
| --- | --- | --- | --- |
| `extract_posology` | Extracts drug-usage relations (dose, frequency and more) with RxNorm codes from notes | `notes` | `posology`, `rejected_posology` |
| `extract_entities` | Extracts symptoms, procedures, tests, body parts and conditions from notes | `notes` | `clinical_entities`, `rejected_entities` |
| `build_knowledge_graph` | Builds the clinical knowledge graph as node and edge tables | `notes`, `posology`, `clinical_entities` | `graph_nodes`, `graph_edges` |
| `cohort_by_drug` | Patients prescribed a drug, optionally within a date window | `graph_nodes`, `graph_edges` | `cohort` |
| `cohort_drug_strength` | Patients whose drug has a strength relation at or above a dose in mg | `graph_nodes`, `graph_edges` | `cohort` |
| `cohort_drug_interaction` | Patients on a primary drug who also take one of a family of interacting drugs | `graph_nodes`, `graph_edges` | `cohort` |
| `cohort_by_procedure` | Patients who had a named procedure | `clinical_entities` | `cohort` |
| `cohort_by_symptoms` | Patients with several named symptoms on the same date | `clinical_entities` | `cohort` |
| `cohort_by_condition` | Patients with a condition and a named symptom on the same date | `clinical_entities` | `cohort` |

The two extraction jobs take a `TextModel` (see `src/patient_cohort_engine/text/interface.py`) as a third argument; Facthory provides model access. Named measures live in `metrics/`.

The SQL behind the graph and cohort jobs, and three measures in `metrics/` (`drug_exposures`, `drug_patient_counts`, `drug_patients_by_month`), are also declared as `[[query]]` entries in `facthory.toml`, each proved by cases under `cases/`. Four more queries (`cohort_narrowing`, `cohort_makeup`, `cohort_connections`, `cohort_evidence`) make the tables of the `drug_interaction` analysis; the last three read a kept `cohort`, so analysis cases prove them. `metrics/cohort_size.sql` measures a kept cohort table, not a sample table, so it is not a format-1 query.

### Graph tables

The graph follows the "graph tables, draft 0" shape that all Facthory solutions share.

- `graph_nodes`: `node_id` (stable across runs, `<node_type>:<key>`), `node_type`, `key` (the natural key, with its code system where there is one, for example `rxnorm:11289`), `label`, `properties` (JSON text).
- `graph_edges`: `edge_id` (stable hash of source, relationship, target and evidence), `source_id`, `target_id` (null when the fact is a literal), `relationship`, `value` (the literal, else null), `valid_from` and `valid_to` (dates the fact held; `valid_to` is null when unknown), `evidence_document_id`, `evidence_start`, `evidence_end` (character offsets in that note; null when the text was not found), `confidence` (null when not scored), `properties`.

Every node an edge names exists in `graph_nodes`. The medication path is `Patient -RXNORM_CODE-> RxNorm -DRUG_GENERIC-> Drug`, and the drug's strength, frequency and so on are literal edges from the drug (`STRENGTH`, `FREQUENCY`, with the text in `value`). Findings are `Patient -IS_SYMPTOM | IS_DSD | IS_TEST | IS_PROCEDURE | IS_BODYPART-> finding`. A drug node is shared by all patients; the note in `evidence_document_id` says which patient and note a fact belongs to.

## Data

The sample tables in `data/sample/` are synthetic and CC0-1.0: `notes`, `posology`, `clinical_entities`, `graph_nodes` and `graph_edges`. They hold 139 invented notes for 48 patients (2023 to 2025), 165 graph nodes and 2,158 edges, made by `data/generate_sample.py`. See [data/README.md](data/README.md) for origin and licence per file. No real patient data.

## Run it locally

```
uv sync
uv run python -m patient_cohort_engine cohort_drug_strength --drug-name warfarin --min-strength-mg 2
uv run pytest
```

`uv run pytest` also runs `tests/test_format.py`, which checks `facthory.toml` against the format and runs every case in `cases/` over the sample tables. `uv run python tools/make_cases.py` regenerates the expected tables of the cases from independent Python logic.

`uv run python -m patient_cohort_engine --help` lists every job; each job has its own `--help`. The extraction jobs additionally take `--model-answers <file>` with a recorded-answers JSON (see `tests/recorded_answers.json`), since they need a model behind `text.interface`. The jobs are verified on the synthetic sample data only.

## Open points

- **No clinical text model ships.** `extract_posology` and `extract_entities` run through the `TextModel` interface. The only implementation is `text/recorded.py`, which replays recorded answers for the sample notes. A model must be plugged in behind `text/interface.py` before new notes can be processed. A rules-based stand-in for clinical extraction is deliberately not provided.
- **RxNorm resolution** happens inside the extraction prompt. There is no vocabulary lookup, and the codes in the sample are illustrative.
- **Evidence spans are found by text search**, not reported by the model: `evidence_start` and `evidence_end` mark the first occurrence of the extracted text in the note, and are null when it is not found (for example a word the model normalised). `valid_to` is always null.
- **Patient gender and date of birth** are in `graph_nodes.properties` as JSON text, as the contract asks; filter them with `json_extract_string`.
- **A query that reads `graph_edges` several times** (the drug cohorts do) counts it as one dataset in the analytics engine, from reading the engine's request format; this has not been run against the engine.
- **No graph algorithms** are included. Paths, similarity and communities would be added as jobs over the edge tables.
- **There is no install from this repository.** Facthory switches the solution on for an organization on request. The code is verified on the sample data.
- **The sample is invented and small.** It is generated from templates, so its notes are cleaner than real clinical text, and it shows the shape of the tables, not realistic volumes or accuracy. The extracted rows are exact by construction, not model output.
- **The Dockerfile has not been built or verified.**
- **DuckDB 2.x only.** The code uses the DuckDB 2.0 Arrow API (`to_arrow_table`).
- No orchestrator or DAG files: Facthory, or a scheduler, calls the jobs.

## Not for clinical use

This is software for research and analytics. It is not a medical device and must not be used to diagnose or treat a patient. Results can be wrong; a qualified person reviews them.

## Disclaimers

Bandpey GmbH (“Facthory”) does not dispense medical, diagnosis, or treatment advice. This Solution (“tool”) is for informational purposes only and may not be used as a substitute for professional medical advice, treatment, or diagnosis. This tool may not be used within Facthory to process Protected Health Information (“PHI”) as defined in the Health Insurance Portability and Accountability Act of 1996, unless you have executed with Facthory a contract that allows for processing PHI, an accompanying Business Associate Agreement (BAA), and are running this tool within a HIPAA Account.

## Licence

Apache-2.0. See [LICENSE](LICENSE). "Facthory" and the Facthory logo are trademarks of their owner and are not covered by that licence. This includes the logo shown in the diagrams under `docs/images/`.
