"""Convert slide and line references into the regular Wiki evidence bundle."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .bundle import array, identifier, load_bundle, positive, sha256, text


MEDIA = {
    "text": ("", ""),
    "visual": ("-visual", " (visual transcription)"),
    "ocr": ("-ocr", " (OCR transcription; verify against slide image)"),
    "figure": ("-figure", " (editorial figure reading; verify against slide image)"),
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def slide_lines(entry):
    lines = array(entry["lines"], "slide lines")
    for line in lines:
        if text(line, "slide line").splitlines() != [line]:
            raise ValueError("A slide line cannot contain a line break")
    return lines


def transcribed_pages(entries, pages):
    transcriptions = {}
    for entry in array(entries, "slide transcriptions"):
        page = positive(entry["page"], "transcribed slide number")
        if page not in pages or page in transcriptions:
            raise ValueError(f"Unknown or duplicate transcription slide {page}")
        transcriptions[page] = slide_lines(entry)
    return transcriptions


def read_deck(original, extract_path, specification):
    extract = read_json(extract_path)
    if type(extract.get("schema")) is not int or extract["schema"] != 1:
        raise ValueError("Unsupported PowerPoint extract schema")
    if original.suffix.lower() not in {".ppt", ".pptx"} or extract["file"] != original.name:
        raise ValueError("The extract must identify the original PowerPoint file")
    with original.open("rb") as handle:
        original_digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if original_digest != extract["sha256"]:
        raise ValueError("Original PowerPoint digest mismatch")
    pages = {}
    for page, slide in enumerate(array(extract["slides"], "slides"), 1):
        if page != positive(slide["page"], "slide number"):
            raise ValueError("Slides must be numbered consecutively")
        pages[page] = slide_lines(slide)
    contents = {
        "text": pages,
        "visual": transcribed_pages(specification.get("transcriptions", []), pages),
        "ocr": transcribed_pages(specification.get("ocr_transcriptions", []), pages),
        "figure": transcribed_pages(specification.get("figure_descriptions", []), pages),
    }
    source_id = identifier(specification["source_id"])
    title = text(specification["source_title"], "source title")
    edition = text(specification["edition"], "edition")
    return original_digest, source_id, title, edition, contents


def slide_bundle(original, extract_path, claims_path):
    specification = read_json(claims_path)
    original_digest, source_id, title, edition, contents = read_deck(original, extract_path, specification)
    sources = {}
    claims = []
    with TemporaryDirectory() as staging:
        root = Path(staging)
        for claim in array(specification["claims"], "claims"):
            references = []
            for location in array(claim["evidence"], "evidence"):
                page = positive(location["page"], "slide number")
                start = positive(location["start"], "start line")
                end = positive(location.get("end", start), "end line")
                medium = location.get("medium", "text")
                if medium not in MEDIA:
                    raise ValueError(f"Unknown evidence medium: {medium}")
                lines = contents[medium].get(page, [])
                if not start <= end <= len(lines):
                    raise ValueError(f"Citation span is outside slide {page}")
                key = (page, medium)
                if key not in sources:
                    suffix, title_note = MEDIA[medium]
                    page_id = identifier(f"{source_id}-s{page:04d}{suffix}")
                    name = f"{page_id}.txt"
                    content = ("\n".join(lines) + "\n").encode("utf-8")
                    (root / name).write_bytes(content)
                    sources[key] = {
                        "id": page_id, "file": name, "sha256": sha256(content),
                        "title": title + title_note,
                        "edition": edition,
                        "original_sha256": original_digest, "original_page": page,
                    }
                references.append({
                    "source": sources[key]["id"], "start": start, "end": end,
                    "quote": "\n".join(lines[start - 1:end]),
                })
            claims.append({**claim, "evidence": references})
        bundle_path = root / "bundle.json"
        bundle_path.write_text(json.dumps({
            "schema": 1, "run_id": specification["run_id"],
            "sources": list(sources.values()), "claims": claims,
        }, ensure_ascii=False), encoding="utf-8")
        return load_bundle(bundle_path)
