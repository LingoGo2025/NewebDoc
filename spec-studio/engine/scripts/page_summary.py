#!/usr/bin/env python3
"""依頁面查閱 SA、設計者補充、設計稿及 D／Q 編號。只列狀態和原文位置。

用法：python3 scripts/page_summary.py A02 B12
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

# 查詢連 Python 模組快取都不寫入專案。
sys.dont_write_bytecode = True

from _common import PAGE_RE, ROOT, SA_MARK_RE, SPEC, TEXT_MARKER, decisions_spec, expand_ids, flow_list, read, spec_sections
from fill_apply import DELETIONS, PENDING, changes, designer_block, docs, load, load_deletions, reply_of
from propose import ASSETS, NOTES, load_notes

DECISION_ID = re.compile(r"\bD-\d+\b")
QUESTION_ROW = re.compile(r"^\s*\|\s*(Q\d+)\s*\|")
DESIGN_ID = re.compile(r"[a-f0-9]{32}")


def location(path: Path) -> str:
    return str(path.relative_to(ROOT))


def print_notes(key: str, doc, block, change, proposals: list[dict], deleted: list[dict], reviews: dict) -> None:
    """Markdown 行號用補充首行定位，暫存及歷史以對象或紀錄編號定位。"""
    groups = defaultdict(list)
    if block and block[2] >= 0:
        line = block[2] + 2
        for _, sub in block[3]:
            reply = reply_of(sub)
            status = reply[1] if reply and reply[4].strip() else "未回填"
            groups[status].append(f"L{line}")
            line += 1 + len(sub)

    refs = [f"{status} {len(lines)} @{location(doc.path)}:{','.join(lines)}" for status, lines in groups.items()]
    if change:
        counts = Counter(op for op, _ in change.delta())
        delta = "".join(f" {op}{counts[op]}" for op in ("+", "~", "−") if counts[op])
        status = "併入失敗" if change.problem else "待併入"
        refs.append(f"{status}{delta} @{location(PENDING)}#notes/{key}")
    waiting = []
    for proposal in proposals:
        if not isinstance(proposal, dict) or not DESIGN_ID.fullmatch(str(proposal.get("id", ""))):
            raise ValueError(f"{location(NOTES)}#{key} 的提案缺少有效編號")
        if not reviews.get(proposal["id"]):
            waiting.append(proposal["id"])
    if waiting:
        refs.append(f"AI 代填・待審閱 {len(waiting)} @{location(NOTES)}#{key}/{'、'.join(waiting)}")
    deleted_groups = defaultdict(list)
    for row in deleted:
        status = f"已刪除・{row['reply'][0]}" if row.get("reply") else "刪除待核對"
        deleted_groups[status].append(row["id"])
    refs.extend(f"{status} {len(ids)} @{location(DELETIONS)}#{'、'.join(ids)}" for status, ids in deleted_groups.items())
    if refs or PAGE_RE.fullmatch(key):
        label = "設計者補充" if PAGE_RE.fullmatch(key) else key
        empty = f"無 @{location(doc.path)}:L{max(block[0], block[2]) + 1}" if block else "無"
        print(f"  {label}｜{'；'.join(refs) or empty}")


def design_records(page: str):
    folder = ASSETS / ".designs" / page
    index = folder / "index.json"
    records = json.loads(read(index)) if index.exists() else []
    if not isinstance(records, list):
        raise ValueError(f"{location(index)} 的設計稿清單格式有誤")
    known = set()
    for record in records:
        if not isinstance(record, dict) or not DESIGN_ID.fullmatch(str(record.get("id", ""))):
            raise ValueError(f"{location(index)} 的設計稿缺少有效編號")
        record_id = record["id"]
        known.add(record_id)
        ai = record.get("origin") == "ai"
        status = "AI 已回覆" if record.get("reply") else "處理中"
        if ai:
            review = "已審閱" if record.get("reviewed") else "待審閱"
            status = f"AI 代填・{review}／{status}"
        image_id = record.get("imageId") or record_id
        kind = "png" if record.get("format") == "png" else "svg"
        yield status, f"{location(index)}#{record_id}", folder / f"{image_id}.{kind}"

    for path in sorted((folder / ".ai_proposals").glob("*.json")):
        if path.stem in known or not DESIGN_ID.fullmatch(path.stem):
            continue
        proposal = json.loads(read(path))
        if not isinstance(proposal, dict) or proposal.get("id") != path.stem or proposal.get("format") not in ("png", "svg"):
            raise ValueError(f"{location(path)} 的設計稿提案格式有誤")
        yield "AI 代填・待審閱", location(path), folder / f"{path.stem}.{proposal['format']}"


def page_metadata(page, lines: list[str], block, decisions: list) -> tuple[str, str, str]:
    sa = f"缺少 @L{page.start}"
    d_refs = {}
    questions = []
    in_questions = False
    note_start = block[2] if block else -1
    note_end = note_start + 1 + sum(1 + len(sub) for _, sub in block[3]) if note_start >= 0 else -1
    for n in range(page.start - 1, page.end):
        line = lines[n]
        if line.strip() == TEXT_MARKER:
            break
        if note_start <= n < note_end:
            continue
        if match := SA_MARK_RE.fullmatch(line.strip()):
            sa = f"{match[1] or '完成'} @L{n + 1}"
        if line.startswith("#### "):
            in_questions = line.strip() == "#### 摘要｜本頁待確認"
        if in_questions and (match := QUESTION_ROW.match(line)):
            questions.append(f"{match[1]}@L{n + 1}")
        for did in DECISION_ID.findall(line):
            d_refs.setdefault(did, n + 1)
    related = []
    for row in decisions:
        all_pages = row.impact in ("全案", "全站")
        cited = d_refs.pop(row.id, None)
        if all_pages or cited or page.key in expand_ids(row.impact):
            related.append(f"{row.id}@L{row.line}" + ("（全案）" if all_pages else ""))
    related.extend(f"{did}@L{line}（決策表未登錄）" for did, line in d_refs.items())
    return sa, "、".join(related) or "無", "、".join(questions) or "無"


def summarize(ids: list[str]) -> int:
    sources = docs()
    spec = sources["spec"]
    if spec.original is None:
        raise ValueError(f"找不到 {location(SPEC)}")
    pages = {s.key: s for s in spec_sections(spec.original) if PAGE_RE.fullmatch(s.key)}
    missing = [key for key in ids if key not in pages]
    for key in missing:
        print(f"找不到頁面 {key}", file=sys.stderr)
    ids = [key for key in ids if key in pages]
    if not ids:
        return 1

    pending = load(PENDING)
    reviews = pending.get("proposalReviews") or {}
    if not isinstance(reviews, dict):
        raise ValueError(f"{location(PENDING)} 的提案審閱紀錄格式有誤")
    proposals = load_notes()
    deletions = defaultdict(list)
    for row in load_deletions():
        deletions[row["target"]].append(row)

    flow_metadata = flow_list()
    flows = {key: [f"流程:{flow['key']}" for flow in flow_metadata if key in flow["pages"]] for key in ids}
    targets = set(ids).union(*(flows.values()))
    pending_changes = {c.key: c for c in changes(sources, {
        key: item for key, item in pending["notes"].items() if key in targets
    })}
    decisions = decisions_spec(spec.original)[0]

    for key in ids:
        block = designer_block(spec, key)
        sa, d_ids, q_ids = page_metadata(pages[key], spec.lines, block, decisions)
        print(f"{key}｜{location(SPEC)}")
        print(f"  SA｜{sa}")
        for target in [key, *flows[key]]:
            doc = spec if target == key else sources["extra"]
            target_block = block if target == key else designer_block(doc, target)
            print_notes(target, doc, target_block, pending_changes.get(target),
                        proposals.get(target, []), deletions[target], reviews)
        drafts = list(design_records(key))
        if not drafts:
            print("  設計稿｜無")
        for status, source, image in drafts:
            print(f"  設計稿｜{status} @{source} @圖檔 {location(image)}")
        print(f"  D｜{d_ids}")
        print(f"  Q｜{q_ids}")
    return int(bool(missing))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", nargs="+", metavar="頁面ID")
    args = parser.parse_args()
    try:
        return summarize(list(dict.fromkeys(page.upper() for page in args.pages)))
    except (OSError, ValueError) as error:
        print(f"讀取頁面摘要失敗｜{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
