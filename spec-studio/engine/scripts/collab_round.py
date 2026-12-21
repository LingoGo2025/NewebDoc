#!/usr/bin/env python3
"""檢視 App 凍結的協作交辦，選擇要送進 fill_apply.py 的補充。"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

from _common import ROOT
from fill_apply import changes, docs, load, save, one_line

ID = re.compile(r"[0-9a-f]{32}")
DRAFT = Path("after/assets/fill_pending.js")


def proposals(directory: Path) -> list[tuple[Path, dict]]:
    rounds = (ROOT / ".ssk-collab" / "rounds").resolve()
    if directory.parent != rounds or not ID.fullmatch(directory.name):
        raise ValueError("請指定 App 本輪的協作交辦資料夾")
    batch = json.loads((directory / "round.json").read_text(encoding="utf-8"))
    ids = batch["proposals"]
    if batch["id"] != directory.name or any(not ID.fullmatch(value) for value in ids):
        raise ValueError("協作輪次清單格式不符")
    result = []
    for key in ids:
        folder = directory / key
        info = json.loads((folder / "proposal.json").read_text(encoding="utf-8"))
        if info["id"] != key:
            raise ValueError("提案編號不符")
        result.append((folder, info))
    return result


def collect(batches: list[tuple[Path, dict]]) -> dict:
    notes = defaultdict(list)
    for folder, proposal in batches:
        for key, item in load(folder / DRAFT)["notes"].items():
            notes[key].append((proposal, item))
    return notes


def preview(batches: list[tuple[Path, dict]], notes: dict) -> None:
    sources = docs()
    for _, batch in batches:
        print(f"提案 {batch['id']}｜{one_line(batch['author'])}｜基準 {batch['version']}")
        for item in batch["changes"]:
            print(f"- {item['path']}")
    for key, entries in sorted(notes.items()):
        print(f"補充對象 {key}")
        for proposal, item in entries:
            change = changes(sources, {key: item})[0]
            print(f"- {one_line(proposal['author'])}（{proposal['id']}）")
            for operation, text in change.delta():
                print(f"  {operation} {text}")
            if not change.delta():
                print("  內容無變更")
            if change.problem:
                print(f"  待確認：{change.problem}")


def prepare(directory: Path, notes: dict, targets: list[str]) -> None:
    sources = docs()
    result = {}
    for key in dict.fromkeys(targets):
        if key not in notes:
            raise ValueError(f"{key} 沒有協作補充")
        entries = [item for _, item in notes[key]]
        deltas = [changes(sources, {key: item})[0] for item in entries]
        first = deltas[0]
        if any(change.problem for change in deltas):
            raise ValueError(f"{key} 的基準已變動，請先和使用者確認")
        if len(entries) == 1 or all(item == entries[0] for item in entries):
            result[key] = entries[0]
            continue
        for change in deltas:
            if change.before != first.before or change.current != first.before or any(op != "+" for op, _ in change.delta()):
                raise ValueError(f"{key} 有多個不同版本，請先確認修改與刪除項目")
        added = list(dict.fromkeys(text for change in deltas for _, text in change.delta()))
        result[key] = {
            **entries[0],
            "notes": [*first.before, *added],
            "from": [*first.before, *([None] * len(added))],
            "fromIndex": [*range(len(first.before)), *([None] * len(added))],
        }
    output = directory / "待併入補充.js"
    save(output, {"updated": "", "notes": result})
    relative = output.relative_to(ROOT)
    print(f"待併入檔案 {relative}")
    print("請用 fill_apply.py 的 --dry-run 與 --targets 預覽以下對象，再依相同範圍開輪及併入。")
    for key in result:
        print(f"- {one_line(key)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round", type=Path, help="App 產生的本機協作輪次資料夾")
    parser.add_argument("--prepare", nargs="+", metavar="對象", help="挑選已確認可併入的補充對象")
    args = parser.parse_args()
    try:
        directory = args.round.resolve()
        batches = proposals(directory)
        notes = collect(batches)
        if args.prepare:
            prepare(directory, notes, args.prepare)
        else:
            preview(batches, notes)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"協作交辦錯誤｜{exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
