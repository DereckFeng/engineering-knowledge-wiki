# Engineering Knowledge Wiki

A local evidence ledger for engineering documents. Look up a claim, inspect the source lines and operating conditions, and see which document edition is active. Import verification checks the cited text and the stated quantity before a transaction writes to SQLite.

[中文说明](docs/quickstart.zh-CN.md) · [Evidence format](docs/evidence-format.md) · [Sources and attribution](docs/sources.md) · [Validation](docs/validation.md)

## Three-minute demo

From this repository, use Python 3.11+ with SQLite FTS5.

```bash
python -m venv .venv
# macOS or Linux
. .venv/bin/activate
python -m pip install .
engineering-wiki --db demo.sqlite demo
engineering-wiki --db demo.sqlite query "Stefan Boltzmann" --include-candidates
engineering-wiki --db demo.sqlite query "斯蒂芬-玻尔兹曼常数" --include-candidates --history
```

On Windows PowerShell, use `.\.venv\Scripts\python.exe` in place of `python` after creating the environment and call the command with `.\.venv\Scripts\engineering-wiki.exe`.

The bundled demo records the 2014 and 2022 CODATA values published by NIST. The 2022 row is active in the demo database, with its original line number and URL. History also shows the 2014 row. A separate synthetic mesh comparison retains the two mesh sizes and the `< 3%` threshold. The same source rejects a proposed `< 30%` claim.

```text
2014 · historical · source line 317
2022 · active     · source line 334
Synthetic trial · < 3% accepted as a candidate · < 30% rejected
```

## Use your evidence

```bash
engineering-wiki --db work.sqlite import-bundle evidence.json
engineering-wiki --db work.sqlite query "mesh sensitivity" --include-candidates
engineering-wiki --db work.sqlite trace CLAIM_ID
engineering-wiki --db work.sqlite export wiki.md --include-candidates
```

The public edition takes UTF-8 source text and a JSON evidence bundle. The importer checks the text digest, full cited lines, condition quotations and literal measurements. A new edition needs the active source digest in `--supersedes SOURCE=SHA256`. Source bytes stay in the local database. Repeating the same import returns zero inserted claims.

Review status records a human approval via `--reviewed-by NAME`. Mechanical validation and human approval are separate actions. A batch without a recorded approval enters as candidates. Queries can include candidates and history explicitly.

Search uses SQLite FTS5 and user-supplied aliases. People author and review the questions, interpretation of figures, and operating limits.

## Review technical courses

Use PowerShell 7 with desktop PowerPoint on Windows for the first step. Keep the exported material local.

```powershell
./scripts/Export-PptEvidence.ps1 -Path lesson.ppt -Output slides -RenderAll
engineering-wiki --db candidate.sqlite import-course course.json
engineering-wiki --db candidate.sqlite export review.md --format review --include-candidates
```

The manifest refers to local files under its directory. A minimal example uses one two-slide lesson.

```json
{
  "schema": 1, "run_id": "course-review-1",
  "decks": [{"original": "lesson.ppt", "extract": "slides/lesson.json", "annotations": "notes.json",
             "excluded": [{"page": 1, "reason": "Cover"}]}],
  "questions": [{"id": "q001", "topic": "units", "question": "What does the horizontal axis measure?",
                 "answer": "The example plots elapsed time in seconds.",
                 "references": [{"deck": "lesson", "pages": [2]}]}]
}
```

Set `notes.json` to `{"source_id":"lesson","source_title":"Example lesson","edition":"1"}` for native text. For image-only slides, supply `transcriptions`, `ocr_transcriptions` or `figure_descriptions` arrays of objects such as `{"page":2,"lines":["Elapsed time (s)"]}`. A question can reference several pages and decks. Each page must be cited or explicitly excluded. This check detects unaccounted pages. Review the individual facts, missing context and figures separately.

After human approval, export current approved questions with `engineering-wiki --db approved.sqlite export pairs.jsonl --format pairs`. Each line contains one user and one assistant message. This export rejects candidate and history options.

## Codex entry point

The local plugin supplies a skill for querying, tracing and importing with the CLI. Install the Python package first. On a supported host, register this repository as a local marketplace and enable **Engineering Knowledge Wiki**.

```bash
codex plugin marketplace add .
```

The [plugin description](plugins/engineering-knowledge-wiki/skills/engineering-knowledge-wiki/SKILL.md) gives the exact query and trace commands. See the [validation record](docs/validation.md) for the verified runtime and host status.

## License

Original code is released under [MIT](LICENSE). The [source notes](docs/sources.md) identify the factual demo data and the upstream project references.
