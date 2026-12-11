"""Validate a local evidence bundle before writing any database rows."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
QUALIFIER = re.compile(
    r"(?:[<>=≤≥≈~]|\b(?:at least|at most|less than|greater than|below|above|about|approximately)\b)"
    r"\s*\Z",
    re.IGNORECASE,
)


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256(content):
    return hashlib.sha256(content).hexdigest()


def stable_hash(value):
    return sha256(canonical_json(value).encode("utf-8"))


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"Invalid identifier: {value!r}")
    return value


def text(value, label):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"{label} must be non-empty text")
    return value


def array(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a JSON array")
    return value


def positive(value, label):
    if type(value) is not int or value < 1:
        raise ValueError(f"{label} must be a positive integer")
    return value


def source_path(root, value):
    child = Path(text(value, "source file"))
    if child.is_absolute() or ".." in child.parts:
        raise ValueError("Source files must stay inside the bundle directory")
    resolved = (root / child).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("Source files must stay inside the bundle directory")
    return resolved


@dataclass(frozen=True)
class Source:
    metadata: dict
    content: bytes
    lines: list[str]


@dataclass(frozen=True)
class Bundle:
    run_id: str
    sources: dict[str, Source]
    claims: list[dict]


def load_source(root, entry):
    logical_id = identifier(entry["id"])
    path = source_path(root, entry["file"])
    raw = path.read_bytes()
    digest = sha256(raw)
    if entry["sha256"] != digest:
        raise ValueError(f"Source digest mismatch: {logical_id}")
    title = text(entry["title"], "source title")
    url = entry.get("url")
    if url is not None:
        parsed = urlsplit(text(url, "source URL"))
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Source URLs must be HTTPS links without credentials")
    original_sha = entry.get("original_sha256")
    if original_sha is not None and (not isinstance(original_sha, str) or not HEX.fullmatch(original_sha)):
        raise ValueError("Original SHA-256 is invalid")
    metadata = {
        "logical_id": logical_id, "title": title,
        "edition": text(entry["edition"], "source edition"), "url": url,
        "sha256": digest, "original_sha256": original_sha,
        "revision": stable_hash([logical_id, digest]),
        "first_original_line": positive(entry.get("first_original_line", 1), "first original line"),
    }
    if "original_page" in entry:
        metadata["original_page"] = positive(entry["original_page"], "original page")
    return Source(metadata, raw, raw.decode("utf-8").splitlines())


def citation(entry, sources):
    source = sources[identifier(entry["source"])]
    start = positive(entry["start"], "start line")
    end = positive(entry.get("end", start), "end line")
    if not start <= end <= len(source.lines):
        raise ValueError("Citation span is outside the source")
    quote = text(entry["quote"], "quotation")
    if quote != "\n".join(source.lines[start - 1:end]):
        raise ValueError(f"Quotation must match all cited lines of {entry['source']}")
    offset = source.metadata["first_original_line"] - 1
    result = {
        "source": source.metadata, "start": start, "end": end, "quote": quote,
        "original_lines": [start + offset, end + offset],
    }
    if "original_page" in source.metadata:
        result["original_page"] = source.metadata["original_page"]
    return result


def cited(proofs, n):
    if type(n) is not int or not 0 <= n < len(proofs):
        raise ValueError("Evidence index is outside the claim citations")
    return proofs[n]["quote"]


def measurement(entry, proofs):
    literal = text(entry["literal"], "measurement literal")
    quote = cited(proofs, entry["evidence"])
    match = re.search(r"(?<![\w.,+\-−])" + re.escape(literal) + r"(?![\w/·]|[.,]\d)", quote)
    if not re.search(r"\d", literal) or not match or QUALIFIER.search(quote[:match.start()]):
        raise ValueError("Measurement, unit or qualifier does not match the cited source")
    return literal


def load_claim(entry, sources):
    proofs = [citation(item, sources) for item in array(entry["evidence"], "evidence")]
    if not proofs:
        raise ValueError("Claims need at least one citation")
    conditions = []
    for item in array(entry.get("conditions", []), "conditions"):
        condition = text(item["text"], "condition")
        if condition not in cited(proofs, item["evidence"]):
            raise ValueError("Condition is absent from its cited evidence")
        conditions.append(condition)
    label = text(entry["statement"], "claim statement")
    value = None
    if "measurement" in entry:
        if not conditions:
            raise ValueError("Quantitative claims need at least one cited condition")
        value = measurement(entry["measurement"], proofs)
        if any(char.isdecimal() for char in label):
            raise ValueError("Use the measurement field for the claimed value, not the statement")
    terms = [text(term, "search alias") for term in array(entry.get("aliases", []), "aliases")]
    return {
        "id": identifier(entry["id"]), "topic": identifier(entry["topic"]),
        "title": text(entry["title"], "topic title"), "statement": label,
        "measurement": value, "conditions": conditions, "aliases": terms, "evidence": proofs,
    }


def load_bundle(path):
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or type(document.get("schema")) is not int or document["schema"] != 1:
        raise ValueError("Unsupported evidence bundle schema")
    sources = {}
    for entry in array(document["sources"], "sources"):
        source = load_source(path.parent.resolve(), entry)
        logical_id = source.metadata["logical_id"]
        if logical_id in sources:
            raise ValueError(f"Duplicate source: {logical_id}")
        sources[logical_id] = source
    claims = [load_claim(entry, sources) for entry in array(document["claims"], "claims")]
    if not claims or len({claim["id"] for claim in claims}) != len(claims):
        raise ValueError("The bundle needs unique claims")
    used_sources = {proof["source"]["logical_id"] for claim in claims for proof in claim["evidence"]}
    if used_sources != sources.keys():
        raise ValueError("Every imported source needs at least one citation")
    return Bundle(identifier(document["run_id"]), sources, claims)
