# Agent instructions

Start here. This file explains how the `core`, `tpc-h` and `ssb` projects fit together and the rules to follow when changing them. Then read the README of the benchmark you are touching, and its `AGENTS.md` (currently: update the README once changes are confirmed; ask the user if unclear).

## Versioning

Projects in this workspace are versioned independently (semver) in their `pyproject.toml`:

- `pyproject.toml` (workspace root `benchmarks`)
- `core/pyproject.toml` (`bench-core`)
- `ssb/pyproject.toml` (`iw-ssb`)
- `tpc-h/pyproject.toml` (`iw-tpch`)

Rules:

1. Any change that alters behavior (new feature, new CLI option, schema change, bug fix) must bump the version of every project it affects.
2. A change to `core` affects every project that depends on it (`ssb`, `tpc-h`) and the workspace root, so bump all of them.
3. Bump the minor version for new features or schema/CLI additions, the patch version for bug fixes, and the major version for breaking changes.
4. A change confined to one benchmark (`ssb` or `tpc-h`) bumps only that project.
5. Documentation-only changes do not need a bump.
6. After editing versions, run `uv lock` in this directory so `uv.lock` stays in sync, and commit it with the change.
7. Document user-visible changes (new options, new columns) in the READMEs of the affected benchmarks.

## Results folders

Changes in any `results/` folder must never be committed automatically. ALWAYS ask the user whether to commit them or not.

## Project layout

This is a uv workspace (one shared virtualenv and `uv.lock`) with three members:

```
benchmarks/
├── core/      bench-core: shared harness (library, no CLI entry point of its own)
│   └── src/bench_core/
│       ├── spec.py              BenchmarkSpec: everything that differs per benchmark
│       ├── config.py            binds the harness to one spec; env/.env, names, paths
│       ├── cli.py               argparse: setup / list / run / teardown
│       ├── commands.py          implementation of each command
│       ├── execution.py         query execution and timing
│       ├── queries.py           loads queries/<workload>/query_*.sql
│       ├── validation.py        compares SF1 results to the reference JSON
│       ├── results.py           summary stats, console output, JSON/CSV files
│       ├── snowflake_results.py saves a run to the BENCHMARK_RUNS hybrid table
│       ├── sql_scripts.py       runs .sql DDL scripts with placeholder substitution
│       └── sql/                 shared DDL templates (warehouses, results table, teardown)
├── tpc-h/     iw-tpch: TPC-H benchmark (CLI: iw-tpch, wrapper iwtpch.sh)
└── ssb/       iw-ssb: Star Schema Benchmark (CLI: iw-ssb, wrapper iwssb.sh)
```

Key idea: `core` contains all the logic; a benchmark (`tpc-h`, `ssb`) is only data (queries, DDL, reference results) plus a small `BenchmarkSpec`. Both benchmarks share one CLI shape (`setup`, `list`, `run`, `teardown`), one results format and one `BENCHMARK_RUNS` table layout, so a feature added to `core` appears in all of them.

Each benchmark folder contains:

- `src/<pkg>/cli.py`: defines a `BenchmarkSpec` (name, schema prefix, tables, query ids, reference file) and calls the shared `main()`. It holds no benchmark logic.
- `queries/<workload>/`: the SQL queries to run.
- `sql/`: benchmark-specific DDL (table setup per table type: standard, interactive, iceberg).
- `results/`: JSON/CSV output of each run, plus the SF1 reference results file.
- `iwtpch.sh` / `iwssb.sh`: thin wrappers around `uv run iw-tpch` / `uv run iw-ssb`.
- `AGENTS.md`, `README.md`: benchmark-specific agent rules and user docs.
- `.env` (from `.env.example`): `SOLUTION_NAME`, `CONNECTION_NAME`, etc.

How the pieces work together:

1. A benchmark's `main()` builds its `BenchmarkSpec` and passes it to `bench_core.cli.main`, which calls `config.configure(spec)`. From then on all shared modules read paths and names from `config` instead of hard-coding them.
2. `setup` runs SQL scripts through `sql_scripts.execute_script`. `config.sql_script_path` prefers a script in the benchmark's own `sql/` and falls back to `core/src/bench_core/sql/`, so a benchmark can override any shared template. Placeholders such as `{{SOLUTION_NAME}}` are substituted at run time.
3. `run` loads the queries, executes them with timing, optionally validates the results (SF1 only), then writes JSON/CSV to `results/`. With `--save-to-snowflake` it also inserts a row into `<SOLUTION_NAME>_BENCH_DB.<results_schema>.BENCHMARK_RUNS`.
4. `teardown` drops the objects created by `setup`, again through the shared and benchmark-specific scripts.

Where to make a change:

- Behavior shared by every benchmark (new CLI option, result column, timing logic): `core`, then bump versions per the rules above.
- Anything specific to one benchmark (queries, tables, DDL): that benchmark's folder only.
- Adding a new benchmark: create a new member folder modeled on `ssb/`, add it to `[tool.uv.workspace] members` in the root `pyproject.toml`, and run `uv lock`.

Running and checking (from this directory): `uv sync` installs the workspace; `uv run iw-ssb --help` / `uv run iw-tpch --help` show the CLI; `uv run ruff check .` lints. Running `setup`/`run`/`teardown` needs a Snowflake connection and `SOLUTION_NAME` in the benchmark's `.env`, and creates real objects, so do not run them without the user's approval.
