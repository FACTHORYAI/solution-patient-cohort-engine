# Solution formats 1 and 2

This document specifies **solution format 1** and **solution format 2**, the shapes of a Facthory solution repository. A solution declares in one manifest, `facthory.toml`, everything Facthory needs to offer it: what it answers, which tables it needs, which verified SQL it runs, the sample story to show, and the cases that prove it. Format 2 adds **analyses**: the tables an app needs to show a result, each made by a SQL file and proved by a case, and the **app** that reads them.

The manifest says which format it follows in `[solution].contract`: `"1"` or `"2"`. Format 2 is format 1 with additions, and format 1 stays valid: a format-1 platform reads a format-1 manifest as before, and every rule below applies to both formats unless it is marked **Format 2**. The rules marked Format 2 are collected under "Format 2" after the format-1 rules and listed under "What changed from format 1". This repository is a format-2 solution, version 0.4.0; `tests/test_format.py` checks its manifest and `tests/test_format_rules.py` checks the rules, for both formats, against broken manifests and a format-1 fixture.

The words "must", "must not" and "may" are meant as in a specification. A validator can be written from this document alone.

## Principles

- **Queries run by reference.** The platform runs a query's SQL file as written. No model writes or rewrites SQL. A model, when one is involved, fills in only the **parameters** and, for a customer's own tables, a **mapping of table names**.
- **Packs.** A solution belongs to one or more packs (verticals): a healthcare solution may also be in a pharma or an insurance pack. An organization that has any of a solution's packs has the solution. There is no switch per solution.
- **Samples are read-only.** Facthory delivers the sample tables into a read-only sample catalog, with one schema per solution. The manifest names that schema. Results are never written there.
- **Cases prove it.** A case is the sample tables in and an expected table out. Cases run in Facthory's gate through the real engine. An expected table comes from independent logic and never from running the query under test.
- **The app never counts rows.** Format 2: everything an app shows that is a number is a row of a kept table, as computed. No count is hidden or rounded.
- **English is required, German is optional.**

## The manifest

`facthory.toml` is a TOML 1.0 file at the root of the repository. Paths in it are relative to the root, use `/`, have no leading `/` and no `..`, and must name an existing file.

The top-level tables are `[solution]`, `[offer]`, `[guide]`, `[[table]]`, `[[query]]`, `[story]`, `[[case]]` and `[[job]]`. **Format 2** adds `[[analysis]]` and `[app]`; they are **reserved** in format 1, where a manifest must not contain them. Any other top-level table is an error. Inside every table except `[[job]]`, a key this document does not list is an error.

Names (`name` of a table, a column, a query, a case, a kept result, and in format 2 an analysis, an app table and an app section) match `^[a-z][a-z0-9_]{0,62}$`, unless this document gives another pattern. Within one kind, names are unique.

### `[solution]`

| Key | Type | Rule |
| --- | --- | --- |
| `id` | string | Reverse-DNS, `^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$`, at most 128 characters. |
| `title` | string | The solution's name, not empty. |
| `title_de` | string, optional | The German name. |
| `version` | string | A semantic version (`MAJOR.MINOR.PATCH`, with optional pre-release and build parts). |
| `contract` | string | `"1"` or `"2"`: the format the manifest follows. This solution: `"2"`. |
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

**Format 2** adds the keys `stage`, `built_from` and `built_by` to a table, described under "Table lineage". In format 1 they are errors.

A column's `type` is a DuckDB type name: `VARCHAR`, `BIGINT`, `INTEGER`, `DOUBLE`, `DATE`, `TIMESTAMP`, `BOOLEAN` or `VARCHAR[]`. The sample file must have exactly these columns, in this order, with these types. `required` is a boolean: it is true when a query that reads the table cannot run without the column. In format 2 that includes a query run as a step of an analysis, where the table may be the kept table of an earlier step. A customer's table must carry every required column with the declared type; a column that is not required may be absent.

### `[[query]]`

One entry per verified query.

| Key | Type | Rule |
| --- | --- | --- |
| `name` | string | The query's name. |
| `title` | string | A short title, not empty. |
| `title_de` | string, optional | The German title. |
| `sql` | string | The path of the SQL file. It may live anywhere in the repository. |
| `reads` | array of strings | The tables the query reads, by bare name. At least one, at most 16, none twice. In format 1 each is a `[[table]]` name. In **format 2** a name may also be the `keep` of an analysis step (see "Reads inside an analysis"). |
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

A case has one of two forms. The first is a **query case**, in both formats; the second, an **analysis case**, is Format 2 and is described under "Analysis cases".

| Key | Type | Rule |
| --- | --- | --- |
| `name` | string | The case's name, unique among all cases. |
| `query` | string | A query name. |
| `params` | inline table | Values for the query's parameters; parameters not given take their defaults. May be empty. |
| `expected` | string | A Parquet file under `cases/`. |

The inputs of a case are the sample tables, all of them, as they are in `[[table]]`. The query's file is run with the case's parameters. The result must equal the expected table:

- the same column names, in the same order, with the same DuckDB types as the query's `columns`;
- the same rows, with repeats. The order is compared only when the query's `ordered` is true.

Every query has at least one query case. (In format 2 a query that reads a name that is no `[[table]]` is the exception: it has no query case and is proved by analysis cases.) An expected table is produced from independent logic: here `tools/make_cases.py` computes each one in Python from the sample tables, and does not run the SQL.

### `[[job]]`

Unchanged from earlier drafts: `name`, `entry`, `mode`, `inputs` and `outputs`, which the Python package uses. A format-1 platform ignores them, and ignores extraction, until a later step.

## Format 2

Format 2 is format 1 plus what follows. Each rule can be checked from the manifest, the SQL files and the sample tables.

### Table lineage

`[[table]]` gains three keys. They say where a table comes from, so the platform can draw a result's lineage as a pipeline (Raw, Extracted, Curated, Results, and the app's sections) without guessing.

| Key | Type | Rule |
| --- | --- | --- |
| `stage` | string | Required. `"raw"`, `"extracted"` or `"curated"`. |
| `built_from` | array of strings | Required unless `stage` is `"raw"`, where it must be absent. At least one table name, none twice; each is an existing `[[table]]`, not the table itself. **The stages are ordered, raw before extracted before curated: each table named is of the table's own stage or an earlier one.** The tables may not form a cycle: following `built_from` from any table never returns to it. |
| `built_by` | string, optional | A query name: the query whose answer is this table. Not allowed for a raw table. The query's `columns` must equal the table's `columns`, name and type, in order, and every table the query reads must be in `built_from`. |

This solution: `notes` is raw; `posology` and `clinical_entities` are extracted, built from `notes`; `graph_nodes` and `graph_edges` are curated, built from `notes`, `posology` and `clinical_entities` by `build_graph_nodes` and `build_graph_edges`. (`graph_edges` declared `evidence_start` and `evidence_end` as `INTEGER`, as the sample and the Python schema have them, while `build_graph_edges` answered `BIGINT` because DuckDB's `instr` does. The query now casts both to `INTEGER` and the table is unchanged.)

### `[[analysis]]`

An analysis is an ordered list of queries run on the sample tables, each kept result readable by the steps after it. It makes the tables an app needs. At most 8 analyses; names unique.

| Key | Type | Rule |
| --- | --- | --- |
| `name` | string | The analysis's name. |
| `title` | string | A short title, not empty. |
| `title_de` | string, optional | The German title. |
| `question` | string | The `keep` of the step whose query is the question. |
| `step` | array of tables | `[[analysis.step]]`, run in order, 1 to 16. |

A **step** is `{ query, keep, stage, params }`:

- `query` is a query name.
- `keep` names the kept table, `^[a-z][a-z0-9_]{0,62}$`, unique in the analysis.
- `stage` is `"curated"` or `"result"`.
- `params` is an inline table of values for the query's parameters, and may be omitted.

**Reads inside an analysis.** Each name in a step's query's `reads` resolves to the `keep` of an **earlier** step if one has that name, else to a `[[table]]`. A read that resolves to neither is an error. A `keep` that has the name of a `[[table]]` must have that table's columns exactly, name and type, in order: a later step that reads that name reads the kept table, not the sample. A query may therefore list in `reads` a name that is no `[[table]]`, if every analysis that uses the query gives that name by an earlier step. A query that does so:

- must be a step of at least one analysis;
- cannot be a `[story]` step;
- has no query case: it is proved by analysis cases, so at least one step that runs it has the stage `"result"` (an expected table compares its answer).

**Criteria.** The criteria of an analysis are the declared parameters of the question's query. A step's query receives, for each of its declared parameters:

1. the criterion of the same name, when the question's query declares one; the two declarations must then be identical: `type`, `max`, `nonempty`, `optional` and `default`;
2. else the value in the step's `params`;
3. else the parameter's default.

A step may not give a value for a criterion: no key of a step's `params` is the name of a criterion. Every value in `params` obeys its parameter's `type`, `max` and `nonempty`.

**Kept tables and caps.** A step answers at most what the platform keeps. Format 2 sets no cap of its own on the rows of a kept table. The caps that exist are those in the caps table below: 4 MiB for one file, which bounds each expected file of a case, 8 MiB for a version, and 1,000 rows for a chart.

**What the platform does with an analysis.** It runs the steps in order with the criteria the member gives, binding parameters as values and running each SQL file as written. It keeps the tables in the organization's `results` catalog, in the solution's `schema`; running again writes a new version of the same tables. The curated tables an analysis builds are kept beside the results. The lineage it shows is read from the manifest: Raw, Extracted and Curated from each table's `stage` and `built_from`, Results from the steps whose stage is `"result"`, and the app's sections from `[[app.section]]` through `[[app.table]]` to a result's `keep`.

### Analysis cases

A `[[case]]` of the second form is `{ name, analysis, criteria, expected }`:

| Key | Type | Rule |
| --- | --- | --- |
| `name` | string | The case's name. |
| `analysis` | string | An analysis name. |
| `criteria` | inline table | Values for the question's parameters; each key is a criterion and each value obeys it. Criteria not given take their defaults. May be empty. |
| `expected` | inline table | From `keep` name to a Parquet file under `cases/`: a key for **every step whose stage is `"result"`** and for no other. |

The inputs are the sample tables. The steps run in order, each kept result feeding the next, and the keeps that have a table's name are the built tables, not the samples. A step sees only the tables its query reads. The comparison for each expected table is that of a query case: the same column names, in order, with the same DuckDB types as the step's query declares, and the same rows, with repeats; order is compared only when the step's query is `ordered`.

Every analysis has at least two cases with different criteria (compared with the defaults filled in), and at least one of them has an empty cohort: the question's answer has no rows. Every result table must then still be well-formed, in its declared columns; what each holds is stated for this solution below. As for query cases, an expected table is produced from independent logic: `tools/make_cases.py` computes each in Python from the sample tables and never runs the SQL.

### `[app]`

The app's own files are described under "The app" below. The tables and sections are declared here, so that lineage and the platform's reads are settled.

| Key | Type | Rule |
| --- | --- | --- |
| `title` | string | The app's name, not empty. |
| `title_de` | string, optional | The German name. |
| `analyses` | array of strings | At least one analysis name, none twice. |
| `entry` | string, optional | The path of the app's entry file: an `.html` file in `app/` that exists, and that follows the rules under "The app". |
| `actions` | array of strings, optional | The actions the app may ask the page around it to do: at most 16 names, each `^[a-z][a-z0-9-]{0,63}$`, none twice. |
| `table` | array of tables | `[[app.table]]`, at most 16. |
| `section` | array of tables | `[[app.section]]`, at most 16. |

An **app table** is `{ name, result, key }`:

- `name` is what the app calls the table, unique among app tables.
- `result` is a `keep` name that every analysis in `analyses` has, with the same columns, name and type, in order, **and whose step has the stage `"result"`**: an app reads results, not the curated tables.
- `key` is optional: one column of the result that the app may filter on by equality. It must exist and be `VARCHAR`, `BIGINT` or `DATE`.

An **app section** is `{ name, title, title_de, reads }`: `name` is unique among sections, `title` is required and not empty, `title_de` is optional, and `reads` is an array of `[[app.table]]` names, none twice, which may be empty for a section that shows only the criteria. The sections are shown in the order they are listed.

## The app

An app is the files under `app/` that the platform shows in a sandboxed frame. It reads only the kept tables that `[[app.table]]` declares, and the page around the frame (not the app) shows when the run happened, the versions, Rerun, sharing and the lineage. This section is all an author needs to write one.

### Files

`[app].entry` is the path of one HTML document, here `app/index.html`. The document may name stylesheets and scripts, classic or `type="module"`, **by a relative path** that stays inside `app/` and names a file that exists. At publish the platform writes each of them into the document, one page. Rules, each checked by `tests/formatcheck.py` (`check_app_files`) with a failing example in `tests/test_app_files.py`:

- The entry is an `.html` file in `app/`. Every stylesheet (`<link rel="stylesheet" href>`) is a `.css` file and every script (`<script src>`) a `.js` or `.mjs` file, each a relative path inside `app/` that exists.
- No import map. Every `<script>` has no `type`, or `text/javascript`, or `module`.
- No `import` statement and no `import()` in a script, and no `export … from`: a script's imports are not followed, so every script is named in the entry. This includes the import of a package by name.
- No `@import` in a stylesheet. A `url()` in a stylesheet and a `src`, `srcset`, `poster`, `action`, `formaction`, `href` or `data` attribute on any other element is a `data:` URL or a `#fragment`: no file, no absolute URL. A `<link>` that is no stylesheet has a `data:` `href` or none.
- No event attribute (`onclick` and the like). A `style` attribute follows the rules for a stylesheet. No `<meta http-equiv="refresh">`.
- A script or stylesheet does not hold `</script` or `</style`, as it is written into the page.
- **The inlined page is at most 512 KiB of UTF-8** (512 × 1,024 bytes; a constant of the format). The inlined page is the entry with each relative stylesheet and script written in; the two library scripts below stay references and are not counted.
- **Forbidden in the app's scripts**, the inline ones and those in files: `fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `Worker`, `localStorage`, `sessionStorage`, `indexedDB`, `document.cookie`, `eval` and `new Function`. The check is a plain scan of the script's text: a name counts when it stands as a whole identifier (`prefetch` and `evaluate` do not match) or as a member of the global object (`window.fetch`, `self.`, `globalThis.`, `top.`, `parent.`), and `new Function` with any white space between the two words. The platform refuses a page that fails it.

### Libraries

Only these two, by exactly these URLs, as classic scripts: `/lib/react.js` (React 19, as the globals `React` and `ReactDOM`, with `ReactDOM.createRoot`) and `/lib/charts.js` (ECharts 6 as the global `echarts`; the platform serves 6.1.0). No JSX compiler exists: write `React.createElement`. No other library, font or image comes from anywhere but a `data:` URL.

### Theme and height

The frame sets CSS custom properties on `<html>` and `data-theme="light"` or `"dark"`. An app uses only these, each with a fallback: `--fh-bg`, `--fh-bg-secondary`, `--fh-border`, `--fh-divider`, `--fh-text`, `--fh-text-secondary`, `--fh-primary`, `--fh-error`, `--fh-blue`, `--fh-green`, `--fh-grey`, `--fh-orange`, `--fh-red`, `--fh-yellow`, `--fh-font`, `--fh-font-mono` and `--fh-shadow`. Chart colours are read from the computed properties and set again when the theme changes.

The frame measures the body and the page grows to it: never `100vh`, never an inner page scroll. A table may scroll inside its own box.

### The host object `window.facthory`

The app's only way out.

| Member | What it is |
| --- | --- |
| `locale` | `"en"` or `"de"`; anything else is treated as `"en"`. |
| `theme` | `{ scheme: "light" \| "dark" }`. `on("theme", fn)` fires when it changes. |
| `tables` | The declared `[[app.table]]` names the app may read. |
| `run` | `{ criteria: { <name>: <value> }, ranAt: <ISO time>, canRun: <boolean> }` for the run the page is showing, or `null` while none is ready. `on("run", fn)` fires when the page shows another run (after a rerun, or when the viewer picks a version): the app then reads its tables again. |
| `readTable(name, { offset, limit, where })` | A promise of `{ columns: [{ name, type }], rows: [[…]], total, more, ranAt }`. `limit` is at most 500. `where` is at most one equality `{ column, value }` on the table's declared `key`. A cell longer than 16 KiB comes cut, as `{ cut: true, text }`. It rejects with `{ error, table }`, `error` one of `no_access`, `no_run`, `too_many`, `too_fast`, `unknown`. |
| `startRun(criteria)` | A promise of `{ state: "running" }`; later `on("run", …)` fires. It rejects with `{ error }`, `error` one of `no_access`, `too_fast`, `invalid` (with `{ error, param }`) or `unknown`. It may be called only from the viewer's own click. |
| `actions` | The declared action names the page accepts (`[app].actions`). An action that is not in `actions` is not offered in the app. |
| `action(name, payload)` | Asks the page to do the action; returns a boolean. |

A response belongs to the run whose `ranAt` it carries: an app drops a response whose `ranAt` differs from that of the newest `run`.

### What an app may do with a table

Everything an app shows that is a number is a row of a kept table, as computed: it never counts, sums or groups rows for a number it shows, and no count is hidden or rounded. It may sort and page what it holds, and filter a list it already holds for selection. It may format two numbers it shows (a share of one in the other).

This solution's app, `app/index.html`, shows five sections (Criteria; How the cohort narrows; Who is in it; Connections; Evidence), in English and German, light and dark. `tests/app/` holds its browser tests, on a stand-in host (see its `README.md`); the tests and the stand-in are development tools and ship nothing.

### What changed from format 1

- `[solution].contract` may be `"2"`.
- `[[table]]` has `stage`, `built_from` and optional `built_by`.
- `[[query]].reads` may name a kept result that is no `[[table]]`, and such a query has no query case.
- `[[analysis]]` and `[app]` (with `[[app.table]]` and `[[app.section]]`) have meaning; in format 1 they are reserved.
- `[[table]]` stages are ordered: a table is built from tables of its own stage or an earlier one.
- An `[[app.table]]` reads a keep whose stage is `"result"`.
- `[app]` has `entry` (with the rules under "The app") and optional `actions`.
- `[[case]]` has a second form, for an analysis.
- The caps table has four new rows, and the file cap per version is 128 (it was 64).
- A format-2 platform also reads each analysis case's expected files, the app's `entry` and the files it names.

Everything else is as in format 1, including `[[job]]`, which a platform may still ignore.

## This solution's analysis: `drug_interaction`

Title "Drug together with an interacting drug" (German "Medikament zusammen mit einem interagierenden Medikament"). Its steps run in this order. The criteria are `primary_drug` and `interacting_terms`, the parameters of the question's query, `cohort_drug_interaction`: a drug matches a term when its name contains the term as plain text, ignoring case (`%` and `_` are ordinary characters); a list is one text with the terms separated by commas, and an empty item is ignored.

| Step | Query | Keeps | Stage | Reads |
| --- | --- | --- | --- | --- |
| 1 | `build_graph_nodes` | `graph_nodes` | curated | `notes`, `posology`, `clinical_entities` |
| 2 | `build_graph_edges` | `graph_edges` | curated | `notes`, `posology`, `clinical_entities` |
| 3 | `cohort_drug_interaction` | `cohort` (the question) | result | `graph_nodes`, `graph_edges` (the kept ones) |
| 4 | `cohort_narrowing` | `narrowing` | result | `graph_nodes`, `graph_edges` |
| 5 | `cohort_makeup` | `makeup` | result | `cohort`, `notes` |
| 6 | `cohort_connections` | `connections` | result | `cohort`, `graph_nodes`, `graph_edges` |
| 7 | `cohort_evidence` | `evidence` | result | `cohort`, `graph_edges`, `notes` |

`cohort` comes oldest first: by `event_date`, then `subject_id`, then `primary_drug`, which is total because a row is one subject, one date and one drug. The app shows the first 500 rows of a large cohort and says so; the tests check the order.

An empty cohort has no rows in `cohort`, `makeup`, `connections` and `evidence`. `narrowing` always has its three rows, with the counts as computed (the last is 0). No table rounds or hides a count.

### `narrowing`

How the cohort narrows, one row per condition `cohort_drug_interaction` applies, in the order it applies them: `step` (`INTEGER`, 1, 2, 3), `key` (`VARCHAR`, a stable identifier the app translates) and `patients` (`BIGINT`, distinct patients left).

| `step` | `key` | Patients left |
| --- | --- | --- |
| 1 | `all_patients` | Every `Patient` node in the graph. |
| 2 | `on_primary_drug` | Those with a drug whose name contains `primary_drug`. |
| 3 | `with_interacting_drug` | Of those, the ones who also have a drug that contains one of `interacting_terms` (the primary drug itself may be that drug). |

`patients` never rises from one step to the next, and the last step equals the number of distinct patients in `cohort`. The tests check both over several criteria.

### `makeup`

The cohort's make-up as counts of distinct patients, exactly what the app draws: `dimension` (`VARCHAR`), `value` (`VARCHAR`), `patients` (`BIGINT`) and `series` (`VARCHAR`, nullable: null when a dimension has one series). One row per dimension, value and series that occurs.

| `dimension` | `value` | `series` |
| --- | --- | --- |
| `interacting_drug` | A drug in `interacting_drugs`. **A patient who takes several interacting drugs is counted under each**, so these counts add up to more than the cohort. | null |
| `first_event_month` | The month, as `YYYY-MM`, of the patient's first cohort event, the earliest `event_date` of the patient in `cohort`. | null |
| `age_band` | `under_18`, `18_39`, `40_64`, `65_79` or `80_plus`: the patient's age in whole years **at that first cohort event**. Whole years are the difference of the years, less one when the birthday has not come yet in the event's year (a 29 February birthday comes on 1 March in a year without one). The date of birth is the greatest one in the patient's notes. `unknown` when the notes give no date of birth or it falls after that date. | The patient's gender as the notes spell it (`F`, `M`), or `unknown` when absent. If a patient's notes disagree, the greatest value is used. |

`first_event_month` and `age_band` each add up to the number of patients in `cohort`. No other dimension is held: the table has what the app draws and nothing else (the gender and the year of the first event are no longer dimensions of their own).

Order: `dimension` ascending; then, for `first_event_month`, the month ascending, and for the other dimensions `patients` descending, then `value`, then `series` (a null last). An empty cohort gives a well-formed table with no rows.

### `connections`

The edges a graph of the cohort needs, with no other read. Each cohort patient is joined to each drug that put them in the cohort: the primary drug and every interacting drug, found along the graph's medication path `Patient -RXNORM_CODE-> RxNorm -DRUG_GENERIC-> Drug` in one note. The path is shown as one edge with the relationship `TAKES`, one per patient and drug.

Columns: `source_id`, `source_label`, `source_type`, `target_id`, `target_label`, `target_type`, `relationship` (all `VARCHAR`), `source_connections` and `target_connections` (`BIGINT`: the number of edges the node has in the whole set, before `max_nodes` is applied) and `nodes_total` (`BIGINT`: how many nodes the whole set has). Ordered by `source_id`, `target_id`, `relationship`.

The parameter `max_nodes` (`integer`, default 300, `max` 300) is not a criterion. Only edges whose two ends are both among the first `max_nodes` nodes by number of connections, ties by node id, are returned, so an app can say "300 of N shown, by number of connections" from `nodes_total`. A node whose neighbours are all left out has no row. An empty cohort has no nodes and no rows; so does a `max_nodes` below 2.

### `evidence`

For each cohort patient, the facts that put them in the cohort and where the note says so, one row per supporting span: `subject_id`, `note_id`, `event_date` (the note's date), `fact`, `kind`, `start` and `end` (`INTEGER`: the character span in the note's text, start included and end excluded, counted from 0, as the edge's `evidence_start` and `evidence_end` give it) and `text` (the note's full text; null when the note is not in `notes`). Ordered by `subject_id`, `event_date`, `note_id`, `start` (a null last), then `end`, `kind` and `fact`.

`kind` is a closed list:

| `kind` | The row says |
| --- | --- |
| `primary_drug` | The note of a cohort row (same patient, date and drug) names the primary drug; `fact` is the drug's name. |
| `interacting_drug` | A note, on any date, names a drug in the patient's `interacting_drugs`; `fact` is the drug's name. |
| `primary_drug_strength` | The strength the same note gives for that primary drug; `fact` is `drug: strength text`, for example `warfarin: 3 mg`. |
| `interacting_drug_strength` | The same for an interacting drug. |

A drug use that is both the primary and an interacting drug gives a row of each kind. The span is that of the edge, which marks the words of the note, so for a brand name it is that name (the note says `coumadin`, the fact is `warfarin`).

**An edge with no span** (its `evidence_start` and `evidence_end` are null, because the extracted text was not found in the note) is kept: its row has `start` and `end` null and still carries the note's `text`, and it sorts after the rows that have a span. No supporting edge is dropped for lacking a span. Edges that agree on patient, note, date, fact, kind and span are one row.

## Caps

| What | Limit |
| --- | --- |
| Files in a version | 128 (`check_file_count`) |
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
| Analyses (format 2) | 8 |
| Steps of an analysis (format 2) | 16 |
| App tables (format 2) | 16 |
| App sections (format 2) | 16 |
| App actions (format 2) | 16 |
| Inlined app page (format 2) | 512 KiB |

"A version" is the set of files a platform reads, listed next. There is no cap on the rows of a kept table beyond those above.

## What a platform reads, and what it ignores

A format-1 platform reads `facthory.toml`, and each file the manifest names: the guide, each table's sample, each query's SQL file, each query case's expected file, and the story's page (and German page). A format-2 platform also reads each analysis case's expected files, the app's `entry` and each stylesheet and script the entry names. Those files are the version for the caps above.

It ignores everything else: `[[job]]` entries and the Python they name, anything under `src/` except the SQL files a query names, `tests/`, `tools/`, `docs/`, the `Dockerfile` and `pyproject.toml`. They stay in the repository so it still works as a plain Python project.

A format-1 platform does not read a format-2 manifest: `[[analysis]]` and `[app]` are reserved in format 1.

## Checking a repository

`tests/test_format.py` is the self-check for this repository. It reads the manifest against this document: patterns and caps, every path, each query's parameters against the `$names` in its file, each file that reads only sample tables as one `SELECT` over only its declared tables (run with no access to files, URLs or other catalogs), `ordered` and the declared columns, `required` columns by dropping each in turn, every query case run in DuckDB over the samples against its expected file, every analysis case run step by step (each step sees only the names it reads, each kept result feeds the next) against its expected files, the invariants of `narrowing`, the cap on `connections`, every result table against the independent Python logic for criteria no case uses, the age bands at their edges, and the story's steps and charts.

`tests/formatcheck.py` holds the rules that need no engine, for both formats: lineage (with its ordered stages), analyses, criteria, reads that resolve, analysis cases, the app (its tables, its actions, its entry and the files that entry names). `tests/test_app_files.py` shows each rule for the app's files to fail on a broken copy of a small valid app. `tests/test_format_rules.py` runs it on this manifest, on a format-1 fixture (`tests/fixtures/format1_facthory.toml`) and on copies with one rule broken at a time.

`tools/make_cases.py` regenerates the expected files:

```
uv run python tools/make_cases.py
uv run pytest
```
