"""教材问答的整批校验、跨页引用与人工核查导出。"""

import html
import json
import re
from collections import defaultdict
from tempfile import TemporaryDirectory
from pathlib import Path

from .bundle import array, identifier, load_bundle, positive, sha256, source_path, text
from .slides import MEDIA, read_deck, read_json


def validate_question(title, seen):
    question = text(title, "question").strip()
    if not re.fullmatch(r"[^?？\r\n]+[?？]", question):
        raise ValueError(f"Expected one complete question: {question}")
    norm = re.sub(r"\s+", "", question[:-1]).casefold()
    if norm in seen:
        raise ValueError(f"Duplicate question: {question}")
    seen.add(norm)


def course_bundle(manifest):
    # 验证原件、抽取结果和完整页序，再按已编写的问答组织证据。
    root = manifest.resolve().parent
    data = read_json(manifest)
    if data["schema"] != 1:
        raise ValueError("Unsupported course schema")
    sources, claims, seen = {}, [], set()
    proofs, excluded = defaultdict(list), {}
    deck_ids, page_set, covered = set(), set(), set()
    with TemporaryDirectory() as temp:
        dest = Path(temp)
        for deck in array(data["decks"], "decks"):
            detail = read_json(source_path(root, deck["annotations"]))
            digest, code, title, edition, media = read_deck(
                source_path(root, deck["original"]), source_path(root, deck["extract"]), detail
            )
            if code in deck_ids or not media["text"]:
                raise ValueError(f"Duplicate or empty deck: {code}")
            deck_ids.add(code)
            for page in media["text"]:
                page_set.add((code, page))
            for skip in array(deck["excluded"], "excluded"):
                key = code, positive(skip["page"], "excluded page")
                if key in excluded or key not in page_set:
                    raise ValueError(f"Invalid exclusion: {key}")
                excluded[key] = text(skip["reason"], "exclusion reason")
            for medium, pages in media.items():
                suffix, note = MEDIA[medium]
                for page, lines in pages.items():
                    if not lines or (code, page) in excluded:
                        continue
                    sid = identifier(f"{code}-s{page:04d}{suffix}")
                    filename = f"{sid}.txt"
                    quote = "\n".join(lines)
                    content = (quote + "\n").encode("utf-8")
                    (dest / filename).write_bytes(content)
                    sources[sid] = {
                        "id": sid, "file": filename, "sha256": sha256(content), "title": title + note,
                        "edition": edition, "original_sha256": digest, "original_page": page,
                    }
                    proofs[code, page].append({"source": sid, "start": 1, "end": len(lines), "quote": quote})

        for item in array(data["questions"], "questions"):
            validate_question(item["question"], seen)
            qid = identifier(item["id"])
            evidence, cited = [], set()
            for group in array(item["references"], "references"):
                for page in array(group["pages"], "pages"):
                    key = identifier(group["deck"]), positive(page, "page")
                    if key in cited or key not in proofs:
                        raise ValueError(f"{qid}: duplicate, missing or excluded slide {key}")
                    cited.add(key)
                    evidence.extend(proofs[key])
            covered.update(cited)
            claims.append({
                "id": qid, "title": item["question"], "statement": item["answer"],
                "topic": item["topic"], "aliases": [qid, *array(item.get("aliases", []), "aliases")],
                "evidence": evidence,
            })
        missing = page_set - covered - excluded.keys()
        if missing:
            raise ValueError(f"{len(missing)} unaccounted slides: {sorted(missing)[:10]}")
        path = dest / "course.json"
        path.write_text(json.dumps({"schema": 1, "run_id": data["run_id"],
                                    "sources": list(sources.values()), "claims": claims},
                                   ensure_ascii=False), encoding="utf-8")
        return load_bundle(path)


def page_ranges(pages):
    spans = []
    for page in sorted(pages):
        if spans and page == spans[-1][1] + 1:
            spans[-1][1] = page
        else:
            spans.append([page, page])
    return "、".join(str(a) if a == b else f"{a}–{b}" for a, b in spans)


def export_questions(items, output, kind):
    # 审核表保留来源与状态，训练数据只包含通过人工审核的当前问答。
    entries, seen = [], set()
    if kind == "review":
        entries.append("# 教材问答核查表\n")
    count = 0
    for row in items:
        validate_question(row["title"], seen)
        if kind == "pairs":
            if not row["active"] or row["status"] != "reviewed":
                raise ValueError("Unreviewed or superseded answer")
            entries.append(json.dumps({"messages": [
                {"role": "user", "content": row["title"]},
                {"role": "assistant", "content": row["statement"]},
            ]}, ensure_ascii=False))
        else:
            pages = defaultdict(set)
            for ref in row["evidence"]:
                src = ref["source"]
                if "original_page" not in ref:
                    raise ValueError("Review sheets require slide references")
                name = src["title"]
                for _, suffix in MEDIA.values():
                    if suffix and name.endswith(suffix):
                        name = name.removesuffix(suffix)
                        break
                pages[name, src["edition"]].add(ref["original_page"])
            citations = " · ".join(f"{name}（{edition}）第 {page_ranges(nums)} 页"
                                   for (name, edition), nums in pages.items())
            state = "待审核" if row["status"] == "candidate" else "已审核"
            if not row["active"]:
                state += " · 历史记录"
            entries.extend([
                f"## {html.escape(row['topic'])} · {count + 1}\n",
                f"**问**　{html.escape(row['title'])}\n", f"**答**　{html.escape(row['statement'])}\n",
                f"**依据**　{html.escape(citations)}\n", f"{state} · 追溯编号 " + "`" + row["id"] + "`\n",
                "- [ ] 通过　[ ] 修改　[ ] 暂缓　　审核人 ______　意见 ______\n",
            ])
        count += 1
    if not count:
        raise ValueError("No eligible questions for export")
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(entries) + "\n")
    return {"exported": count, "path": str(output)}
