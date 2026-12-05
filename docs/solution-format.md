# Solution format 1

This document specifies **solution format 1**, the shape of a Facthory solution repository. A solution declares in one manifest, `facthory.toml`, everything Facthory needs to offer it: what it answers, which tables it needs, which verified SQL it runs, the sample story to show, and the cases that prove it. This repository is a format-1 solution; `tests/test_format.py` checks its manifest against this document.

The words "must", "must not" and "may" are meant as in a specification. A validator can be written from this document alone.

## Principles

- **Queries run by reference.** The platform runs a query's SQL file as written. No model writes or rewrites SQL. A model, when one is involved, fills in only the **parameters** and, for a customer's own tables, a **mapping of table names**.
- **Packs.** A solution belongs to one or more packs (verticals): a healthcare solution may also be in a pharma or an insurance pack. An organization that has any of a solution's packs has the solution. There is no switch per solution.
- **Samples are read-only.** Facthory delivers the sample tables into a read-only sample catalog, with one schema per solution. The manifest names that schema. Results are never written there.
- **Cases prove it.** A case is the sample tables in and an expected table out. Cases run in Facthory's gate through the real engine. An expected table comes from independent logic and never from running the query under test.
- **English is required, German is optional.**

## The manifest

`facthory.toml` is a TOML 1.0 file at the root of the repository. Paths in it are relative to the root, use `/`, have no leading `/` and no `..`, and must name an existing file.

The top-level tables are `[solution]`, `[offer]`, `[guide]`, `[[table]]`, `[[query]]`, `[story]`, `[[case]]` and `[[job]]`. `[app]` and `[[analysis]]` are **reserved** for a later version of the format: a format-1 manifest must not contain them. Any other top-level table is an error. Inside every table except `[[job]]`, a key this document does not list is an error.

Names (`name` of a table, a column, a query, a case, a kept result) match `^[a-z][a-z0-9_]{0,62}$`, unless this document gives another pattern. Within one kind, names are unique.

### `[solution]`

| Key | Type | Rule |
| --- | --- | --- |
| `id` | string | Reverse-DNS, `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$`, at most 128 characters. |
| `title` | string | The solution's name, not empty. |
| `title_de` | string, optional | The German name. |
| `version` | string | A semantic version (`MAJOR.MINOR.PATCH`, with optional pre-release and build parts). |
| `contract` | string | Must be `"1"`. |
| `packs` | array of strings | The packs the solution belongs to: 1 to 16, each `^[a-z][a-z0-9-]{0,31}$`, in ascending order, none twice. This solution: `["healthcare"]`. |
| `schema` | string | The solution's schema in the sample catalog, `^[a-z_][a-z0-9_]{0,62}$`. This solution: `patient_cohort_engine`. |
| `licence` | string | The licence of the solution's code, an SPDX identifier, not empty. |
| `health_related` | boolean | When true the platform shows the research-not-clinical sentence with the solution. |

### `[offer]`

What the platform says when it offers the solution.

| Key | Type | Rule |
| --- | --- | --- |
| `question` | string | The question the solution answers. One sentence, at most 300 characters. |
| `data` | string | The data it needs. One sentence, at most 300 characters. |
| `question_de`, `data_de` | string, optional | German versions, with the same limit. |

### `[guide]`

| Key | Type | Rule |
| --- | --- | --- |
| `instructions` | string | The path of the agent guide: a Markdown file of at most 20,000 characters. |

The guide replaces the `[skill]` table of earlier drafts. It is written for the platform's tools (here `describe_solution`, `run_solution_sample` and `run_solution`): it never tells the agent to write SQL and never tells anyone to run a shell command.

### `[[table]]`

One entry per sample table. A table is also the **layout a customer's own table must match**, or be mapped to (by table name; columns are not renamed).

| Key | Type | Rule |
| --- | --- | --- |
| `name` | string | The bare name the SQL reads. |
| `sample` | string | The path of the table's sample, a Parquet file. |
| `synthetic` | boolean | Whether the sample is synthetic. |
| `licence` | string | The licence of the sample data, not empty. |
| `columns` | array of tables | `{ name, type, required }`, in the table's column order, names unique. |

A column's `type` is a DuckDB type name: `VARCHAR`, `BIGINT`, `INTEGER`, `DOUBLE`, `DATE`, `TIMESTAMP`, `BOOLEAN` or `VARCHAR[]`. The sample file must have exactly these columns, in this order, with these types. `required` is a boolean: it is true when a query that reads the table cannot run without the column. A customer's table must carry every required column with the declared type; a column that is not required may be absent.

### `[[query]]`

One entry per verified query.

| Key | Type | Rule |
| --- | --- | --- |
| `name` | string | The query's name. |
| `title` | string | A short title, not empty. |
| `title_de` | string, optional | The German title. |
| `sql` | string | The path of the SQL file. It may live anywhere in the repository. |
| `reads` | array of strings | The declared tables the query reads, by bare name; each is a `[[table]]` name. At least one, at most 16. |
| `answer` | string | The default name of the kept result, for example `cohort`. |
| `ordered` | boolean | Whether row order is part of the answer. |
| `aggregated` | boolean, optional | Default false. True when the answer is a summary (counts, measures) and not a list of records. Only an aggregated answer may be charted. |
| `columns` | array of tables | The answer's `{ name, type }`, in order, names unique. Types are DuckDB type names as above. |
| `params` | array of tables | The query's parameters; empty when it has none. At most 16. |

The `columns` are the columns and types the file's `SELECT` returns, as DuckDB names them (a `count` is `BIGINT`, a list of strings is `VARCHAR[]`).

#### Parameters

A parameter is `{ name, type, default, optional, nonempty, max }`.

| Key | Rule |
| --- | --- |
| `name` | `^[a-z][a-z0-9_]{0,62}$`. The SQL refers to it as `$name`. Unique within the query. |
| `type` | One of `text`, `integer`, `number`, `date`, `boolean`. They bind as `VARCHAR`, `BIGINT`, `DOUBLE`, `DATE` and `BOOLEAN`. |
| `default` | A value of the parameter's type. Required unless `optional` is true; when absent the parameter's default is null. |
| `optional` | Boolean, default false. True means the parameter may be null (bound as SQL `NULL`); the SQL file must then handle `NULL`. |
| `nonempty` | Boolean, default false, only for `text`. True means a blank text (empty or only spaces) is not a value. |
| `max` | For `text`: the largest length in bytes (UTF-8), required, at most 1,024. For `integer` and `number`: the largest value, optional. Not allowed for `date` and `boolean`. |

A `date` value is an ISO text `YYYY-MM-DD` that is a real date. A `number` may be written as a TOML integer or float. A default, and every value a case or a story step gives, must satisfy `type`, `max` and `nonempty`.

The type says what the platform binds; the SQL file says what a value means. A query whose file treats the empty text as "unbounded" declares that parameter as `text` with default `""`, as `cohort_by_drug` does for its date window. A query whose file tests `IS NULL` declares it `optional`.

#### The rules for a SQL file

- Exactly one statement, and it is a `SELECT` (a leading `WITH` is fine). A trailing `;` is fine.
- Parameters appear only as `$name`. Every parameter the file uses is declared, and every declared parameter is used. No `?` and no `$1`.
- It reads only its declared tables, by bare name. It never reads a file, a URL or another catalog.
- It is deterministic. When `ordered` is true its `ORDER BY` fixes the order of the rows completely: the same rows from the same tables, in any input order, come out in the same order. When `ordered` is false only the set of rows (with repeats) is the answer.
- It is at most 64 KiB.
- It returns the declared `columns`, with those names and types.
- Every table in `reads` is needed: the file fails without it.

### `[story]`

What the platform runs on the samples when a member accepts the offer.

| Key | Type | Rule |
| --- | --- | --- |
| `page` | string | The path of the starting page, Markdown. |
| `page_de` | string, optional | The path of a German page. |
| `step` | array of tables | `[[story.step]]`, run in order, at least one, at most 16. |
| `chart` | array of tables, optional | `[[story.chart]]`, at most 16. |

A **step** is `{ query, params, keep }`: `query` is a query name, `params` an inline table of values for that query's parameters (parameters not given take their defaults; the table may be omitted), and `keep` the name of the kept result, unique in the story.

A **chart** is `{ title, title_de, from, kind, x, y }`. It is a definition without data: the platform fills it from the kept rows.

- `title` is required, `title_de` optional.
- `from` is the `keep` name of a step. That step's query must be `aggregated`, and its answer on the samples must have at most 1,000 rows.
- `kind` is `bar`, `line` or `table`.
- For `bar` and `line`, `x` and `y` are required and are columns of the step's answer. `y` must be numeric (`BIGINT`, `INTEGER` or `DOUBLE`); `x` must not be a list. For `table`, `x` and `y` must be absent: the table shows all columns.

A step that no chart reads is still run and kept.

### `[[case]]`

| Key | Type | Rule |
| --- | --- | --- |
| `name` | string | The case's name. |
| `query` | string | A query name. |
| `params` | inline table | Values for the query's parameters; parameters not given take their defaults. May be empty. |
| `expected` | string | A Parquet file under `cases/`. |

The inputs of a case are the sample tables, all of them, as they are in `[[table]]`. The query's file is run with the case's parameters. The result must equal the expected table:

- the same column names, in the same order, with the same DuckDB types as the query's `columns`;
- the same rows, with repeats. The order is compared only when the query's `ordered` is true.

Every query has at least one case. An expected table is produced from independent logic: here `tools/make_cases.py` computes each one in Python from the sample tables, and does not run the SQL.

### `[[job]]`

Unchanged from earlier drafts: `name`, `entry`, `mode`, `inputs` and `outputs`, which the Python package uses. A format-1 platform ignores them, and ignores extraction, until a later step.

## Caps

| What | Limit |
| --- | --- |
| Files in a version | 64 |
| Bytes in a version, all files | 8 MiB |
| Bytes of one file | 4 MiB |
| Queries | 32 |
| Parameters of a query | 16 |
| Tables read by a query | 16 |
| Sample tables | 16 |
| SQL file | 64 KiB |
| Text parameter (`max`) | 1,024 bytes |
| Offer line (`question`, `data`, and the German ones) | 300 characters |
| Agent guide | 20,000 characters |
| Story steps, story charts | 16 each |
| Rows a chart reads | 1,000 |
| Solution `id` | 128 characters |

"A version" is the set of files a format-1 platform reads, listed next.

## What a format-1 platform reads, and what it ignores

It reads `facthory.toml`, and each file the manifest names: the guide, each table's sample, each query's SQL file, each case's expected file, and the story's page (and German page). Those files are the version for the caps above.

It ignores everything else: `[[job]]` entries and the Python they name, anything under `src/` except the SQL files a query names, `tests/`, `tools/`, `docs/`, the `Dockerfile` and `pyproject.toml`. They stay in the repository so it still works as a plain Python project.

`[app]` and `[[analysis]]` are reserved table names. A later version of the format gives them meaning; a format-1 manifest does not contain them.

## Checking a repository

`tests/test_format.py` is the self-check for this repository. It reads the manifest against this document: patterns and caps, every path, each query's parameters against the `$names` in its file, each file as one `SELECT` over only its declared tables (run with no access to files, URLs or other catalogs), `ordered` and the declared columns, `required` columns by dropping each in turn, every case run in DuckDB over the samples against its expected file, and the story's steps and charts.

`tools/make_cases.py` regenerates the expected files:

```
uv run python tools/make_cases.py
uv run pytest tests/test_format.py
```
