"""Command line interface for a local engineering knowledge ledger."""

import argparse
import html
import json
import sqlite3
from pathlib import Path

from . import store
from .bundle import HEX, identifier, load_bundle, text
from .slides import slide_bundle
from .questions import course_bundle, export_questions

DEMO_DIR = Path(__file__).with_name("demo")


def activation(pairs):
    result = {}
    for value in pairs:
        logical_id, sep, digest = value.partition("=")
        if not sep or not HEX.fullmatch(digest) or logical_id in result:
            raise ValueError("Expected unique --supersedes entries in SOURCE=SHA256 form")
        result[identifier(logical_id)] = digest
    return result


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("wiki.sqlite"))
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("import-bundle", help="Verify citations and import a local evidence bundle")
    ingest.add_argument("bundle", type=Path)
    slides = sub.add_parser("import-slides", help="Import claims anchored to extracted PowerPoint slides")
    slides.add_argument("original", type=Path, help="Original .ppt or .pptx")
    slides.add_argument("extract", type=Path, help="JSON produced by Export-PptEvidence.ps1")
    slides.add_argument("claims", type=Path, help="Claim descriptions and slide/line references")
    course = sub.add_parser("import-course", help="Check every slide disposition and import one answer per question")
    course.add_argument("manifest", type=Path)
    for command in (ingest, slides, course):
        command.add_argument("--supersedes", action="append", default=[], metavar="SOURCE=SHA256")
        command.add_argument("--reviewed-by", metavar="NAME", help="Record the human who approved this import")
    query = sub.add_parser("query", help="Search current claims")
    query.add_argument("terms")
    query.add_argument("--limit", type=int, default=10)
    for command in (query, sub.add_parser("export", help="Write traceable Markdown or JSONL")):
        command.add_argument("--topic")
        command.add_argument("--include-candidates", action="store_true")
        command.add_argument("--history", action="store_true")
        if command is not query:
            command.add_argument("output", type=Path)
            command.add_argument("--format", choices=("markdown", "jsonl", "review", "pairs"), default="markdown")
    trace = sub.add_parser("trace", help="Show citations, conditions and edition for a claim")
    trace.add_argument("claim")
    source = sub.add_parser("source", help="Save the checked local source bytes")
    source.add_argument("revision")
    source.add_argument("output", type=Path)
    sub.add_parser("status", help="List active source editions and check SQLite integrity")
    sub.add_parser("demo", help="Run the offline demonstration with bundled evidence")
    return parser


def safe(text_value):
    return html.escape(text_value, quote=False).replace("[", "&#91;").replace("]", "&#93;")


def markdown_record(row):
    out = [
        f"## {safe(row['title'])}", "", safe(row["statement"]),
        "", f"Status {row['status']} · {'current' if row['active'] else 'historical'}",
        "", f"Claim ID `{row['id']}`",
    ]
    for condition in row["conditions"]:
        out.append(f"- Cited condition · {safe(condition)}")
    for item in row["evidence"]:
        source = item["source"]
        first, last = item["original_lines"]
        page = f", original page {item['original_page']}" if "original_page" in item else ""
        out.extend([
            f"- {safe(source['title'])}, {safe(source['edition'])}, source lines {first}–{last}{page}",
            *("  > " + safe(line) for line in item["quote"].splitlines()),
        ])
        if source["url"]:
            out.append(f"  {safe(source['url'])}")
    return "\n".join(out)


def export(db, args):
    items = store.query(db, topic=args.topic, candidates=args.include_candidates, history=args.history)
    if args.format in ("review", "pairs"):
        if args.format == "pairs" and (args.include_candidates or args.history):
            raise ValueError("Training pairs require current reviewed answers")
        return export_questions(items, args.output, args.format)
    count = 0
    with args.output.open("x", encoding="utf-8") as handle:
        if args.format == "markdown":
            handle.write("# Engineering Knowledge Wiki\n\n")
        for count, row in enumerate(items, 1):
            if args.format == "markdown":
                handle.write(markdown_record(row) + "\n\n")
            else:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"exported": count, "path": str(args.output)}


def demo(db):
    batches = [load_bundle(DEMO_DIR / name) for name in ("codata-2014.json", "codata-2022.json", "trial.json")]
    known = {batch.run_id for batch in batches}
    if any(row[0] not in known for row in db.execute("SELECT run_id FROM wiki_run")):
        raise ValueError("Use a separate database for the demonstration")
    first, latest, trial = batches
    old_digest = first.sources["codata-sigma"].metadata["sha256"]
    reports = [
        store.import_bundle(db, first, {}),
        store.import_bundle(db, latest, {"codata-sigma": old_digest}),
        store.import_bundle(db, trial, {}),
    ]
    negative = "The negative bundle was unexpectedly accepted"
    try:
        load_bundle(DEMO_DIR / "trial-wrong-value.json")
    except ValueError as exc:
        negative = str(exc)
    else:
        raise RuntimeError(negative)
    history = list(store.query(db, topic="radiation-constant", candidates=True, history=True))
    editions = [
        {"edition": item["evidence"][0]["source"]["edition"], "current": item["active"],
         "value": " ".join(item["measurement"].split()), "claim_id": item["id"]}
        for item in history
    ]
    return {"imports": reports, "editions": sorted(editions, key=lambda row: row["edition"]),
            "negative_case_rejected": negative, "status": "candidate"}


def run(args):
    if args.command == "import-course":
        batch = course_bundle(args.manifest)
        reviewer = text(args.reviewed_by, "reviewer") if args.reviewed_by is not None else None
        with store.open_wiki(args.db) as db:
            return store.import_bundle(db, batch, activation(args.supersedes), reviewer)
    if args.command in ("import-bundle", "import-slides"):
        batch = (load_bundle(args.bundle) if args.command == "import-bundle"
                 else slide_bundle(args.original, args.extract, args.claims))
        reviewer = text(args.reviewed_by, "reviewer") if args.reviewed_by is not None else None
        with store.open_wiki(args.db) as db:
            return store.import_bundle(db, batch, activation(args.supersedes), reviewer)
    if args.command == "demo":
        with store.open_wiki(args.db) as db:
            return demo(db)
    with store.open_wiki(args.db, readonly=True) as db:
        if args.command == "query":
            return list(store.query(db, args.terms, topic=args.topic, candidates=args.include_candidates,
                                    history=args.history, limit=args.limit))
        if args.command == "trace":
            return store.trace(db, args.claim)
        if args.command == "source":
            return store.original(db, args.revision, args.output)
        if args.command == "export":
            return export(db, args)
        return store.status(db)


def main():
    parser = build_parser()
    try:
        result = run(parser.parse_args())
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0
