#!/usr/bin/env python3
"""把 index.html 燈箱裡直接編輯的「設計者補充」併入規格（編輯介面在 scripts/fill.js，存在 assets/fill_pending.js）。

用法：
  python3 scripts/fill_apply.py --dry-run --targets A02 A03  # 開輪前預覽指定對象；全案預覽改用 --all
  python3 scripts/fill_apply.py --dry-run          # 有進行中的輪次時，預覽其鎖定範圍
  python3 scripts/fill_apply.py                    # 併入鎖定範圍、保留其他暫存，最後同步產生檔
  python3 scripts/fill_apply.py <檔案> [--dry-run]  # 併入別處的 fill_pending.js（例如別人改完傳回來的）
  python3 scripts/fill_apply.py --todo [ID…]       # 列出未回填、待確認、刪除待核對與未併入項目
  python3 scripts/fill_apply.py --check            # 按本輪對帳；--check --all 另做唯讀全案對帳
  python3 scripts/fill_apply.py --start-round "<交辦主題>" --targets A02 A03
  python3 scripts/fill_apply.py --start-round "<交辦主題>" --all  # 鎖定當下所有待辦對象；接續舊輪不帶參數
  python3 scripts/fill_apply.py --finish-round "<處理摘要>"   # 保存本輪摘要與鎖定範圍的對帳結果
  python3 scripts/fill_apply.py --reply <ID> <序號> <已處理|不處理|待確認> "<處理結果>"
  python3 scripts/fill_apply.py --reply <DEL-編號> <已處理|不處理|待確認> "<核對結果>"

對象：頁面 ID（寫在規格該頁）；全站、流程:<key>、區塊:<區塊 id>、D-001（決策回答）、衝突:C-001（寫在 設計者補充.md）。
頁面補充可帶位置（示意圖上的圖釘）：開頭「〔位置：電腦版 42.1%,63.0%｜靠近「立即申請」〕」，處理時對照該頁 SVG 的那個位置。
燈箱補充可選類別，以「〔類別：手機版〕」等標籤記在補充文字前；有位置時，類別放在位置標籤後。
併入後，文字未變的補充保留最新回覆。修改後保留前次紀錄編號，待 AI 用 --reply 回填。歷次回覆保存於「AI處理紀錄.json」。
刪除的原文、原回覆與核對結果保存在「設計者補充刪除紀錄.json」。併入失敗的內容留在暫存檔。
寫入前把規格備份到 .edit_backup/（留最近 60 份）。併入後 AI 要依補充修改內容（見 規範/修改專案.md「設計者補充直接編輯」）。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from _common import AI_ENTRY_ID, ANY_ID, DESIGNER_FILE_KEY, DESIGNER_FILE_NAME, DESIGNER_REPLY_RE, DESIGNER_STATES, ROOT, SPEC, TEXT_MARKER, designer_reply, read
from fill_history import History, lock

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

PENDING = ROOT / "assets" / "fill_pending.js"
DELETIONS = ROOT / "設計者補充刪除紀錄.json"
HEAD = "// 由 index.html「設計者補充」編輯產生；由 scripts/fill_apply.py 併入規格。請勿手動編輯。\n"
DESIGNER_KEY = "- 開發說明（設計者補充）"
PREVIOUS = re.compile(rf"^    - AI 前次紀錄：({AI_ENTRY_ID})$")
BACKUPS = ROOT / ".edit_backup"
EXTRA = ROOT / DESIGNER_FILE_NAME
EXTRA_HEAD = ("# 設計者補充（頁面以外）\n\n由 index.html 編輯、scripts/fill_apply.py 併入：流程、首頁各區、整份文件、決策回答與衝突回覆的補充。"
              "頁面的補充在規格各頁「- 開發說明（設計者補充）：」。AI 處理後用 fill_apply.py --reply 在該條下一層寫紀錄；其他內容不要手改。")


def one_line(value) -> str:
    return " ".join(str(value or "").split())


def load(path: Path) -> dict:
    """讀 fill_pending.js（window.FILL_PENDING={…};）；沒有檔案時回傳空的。"""
    if not path.exists():
        return {"updated": "", "notes": {}}
    text = path.read_text(encoding="utf-8-sig")
    assignment = re.search(r"^window\.FILL_PENDING\s*=", text, re.M)
    body = text[assignment.end():].strip().rstrip(";") if assignment else text
    data = json.loads(body)
    if not isinstance(data, dict) or not isinstance(data.get("notes"), dict):
        raise ValueError(f"{path.name} 的補充清單格式錯誤")
    for key, item in data["notes"].items():
        if not isinstance(item, dict) or any(
            not isinstance(item.get(field), list) for field in ("before", "notes")
        ):
            raise ValueError(f"{path.name} 的 {key} 缺少原始或編輯後的補充清單")
    return data


def save(path: Path, data: dict) -> None:
    write(path, HEAD + "window.FILL_PENDING=" + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + ";\n")


class Doc:
    """補充所在的檔案：頁面在規格（### 頁面ID｜…），其他對象在 設計者補充.md（### 對象｜名稱）。"""
    def __init__(self, path: Path, key_line: str):
        self.path, self.key = path, key_line
        self.original = read(path) if path.exists() else None
        self.lines = self.original.split("\n") if self.original is not None else []
        self.dirty = False

    def save(self) -> None:
        if not self.dirty:
            return
        latest = read(self.path) if self.path.exists() else None
        if latest != self.original:
            raise ValueError(f"{self.path.name} 在處理期間有變更，請重新預覽")
        if latest is not None:
            backup(self.path)
        write(self.path, "\n".join(self.lines).rstrip("\n") + "\n")


def docs() -> dict:
    return {"spec": Doc(SPEC, DESIGNER_KEY), "extra": Doc(EXTRA, DESIGNER_FILE_KEY)}


def doc_for(ds: dict, key: str) -> Doc:
    spec = ds["spec"]
    return spec if re.fullmatch(ANY_ID, key) and designer_block(spec, key) else ds["extra"]


def designer_block(doc: Doc, pid: str):
    """回傳 (起點, 終點, 補充那一行（沒有為 -1）, [(補充文字, 下一層的行…)])；沒有這一節回傳 None。"""
    lines = doc.lines
    start = next((i for i, x in enumerate(lines) if re.match(rf"### {re.escape(pid)}｜", x)), -1)
    if start < 0:
        return None
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"#{1,3} ", lines[i])), len(lines))
    key = next((i for i in range(start, end) if lines[i].startswith(doc.key)), -1)
    items: list[tuple[str, list[str]]] = []
    if key >= 0:
        i = key + 1
        while i < end and (lines[i].startswith("  - ") or (items and lines[i].startswith("    "))):
            if lines[i].startswith("  - "):
                items.append((lines[i][4:].strip(), []))
            else:
                items[-1][1].append(lines[i])
            i += 1
    return start, end, key, items


def current(doc: Doc, pid: str) -> list[str]:
    found = designer_block(doc, pid)
    return [t for t, _ in found[3]] if found else []


def put_notes(doc: Doc, pid: str, notes: list[str], origins: list[int | None], title: str = "") -> None:
    """補充整段換成 notes；文字沒變的補充保留下一層（AI 處理紀錄），改過或新增的不帶紀錄（等 AI 重新處理）。"""
    lines = doc.lines
    doc.dirty = True
    found = designer_block(doc, pid)
    if found is None:   # 設計者補充.md 還沒有這一節
        if not lines or not "".join(lines).strip():
            lines[:] = EXTRA_HEAD.split("\n")
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", f"### {pid}｜{one_line(title) or default_title(pid)}", doc.key + "：", *[f"  - {t}" for t in notes]]
        return
    start, end, key, old = found
    items = []
    for text, origin in zip(notes, origins):
        items.append(f"  - {text}")
        if origin is not None and text == one_line(old[origin][0]):
            items.extend(old[origin][1])
        elif origin is not None:
            record = previous_record(old[origin][1])
            if record:
                items.append(f"    - AI 前次紀錄：{record}")
    if key >= 0:
        stop = key + 1
        while stop < end and (lines[stop].startswith("  - ") or (stop > key + 1 and lines[stop].startswith("    "))):
            stop += 1
        lines[key + 1:stop] = items
        return
    if doc.path != SPEC:
        lines[start + 1:start + 1] = [doc.key + "：", *items]
        return
    at = next((i for i in range(start, end) if lines[i].startswith("- 開發說明（AI 補充）")), -1)
    if at >= 0:
        at += 1
        while at < end and lines[at].startswith("  "):
            at += 1
    else:
        at = next((i for i in range(start + 1, end) if lines[i].strip() == TEXT_MARKER or lines[i].startswith("**")), end)
    lines[at:at] = [DESIGNER_KEY + "：", *items]


def default_title(key: str) -> str:
    if key == "全站":
        return "整份文件"
    if key.startswith("D-"):
        return "決策回答"
    return key.split(":", 1)[-1]


def reply_of(sub: list[str]):
    return next((m for m in map(DESIGNER_REPLY_RE.match, sub) if m), None)


def previous_record(sub: list[str]) -> str | None:
    match = reply_of(sub)
    if match and match.group(3):
        return match.group(3)
    return next((m.group(1) for m in map(PREVIOUS.fullmatch, sub) if m), None)


def reply_line(reply: list) -> str:
    state, date, body, record = reply
    return f"    - AI {state}（{date}） [{record}]：{body}"


def sections(doc: Doc) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in (re.match(r"^### (\S+?)｜(.*)$", x) for x in doc.lines) if m]


@dataclass
class Change:
    key: str
    item: dict
    doc: Doc
    before: list[str]
    after: list[str]
    origins: list[int | None]
    removed: list[int]
    current: list[str]
    problem: str = ""

    def delta(self) -> list[tuple[str, str]]:
        rows = []
        for text, origin in zip(self.after, self.origins):
            if origin is None:
                rows.append(("+", text))
            elif text != self.before[origin]:
                rows.append(("~", f"{self.before[origin]} → {text}"))
        rows.extend(("−", self.before[i]) for i in self.removed)
        return rows


def changes(ds: dict, pending: dict) -> list[Change]:
    result = []
    for key, item in pending.items():
        before = [one_line(t) for t in item["before"]]
        after = [one_line(t) for t in item["notes"]]
        supplied = item.get("from")
        if not isinstance(supplied, list) or len(supplied) != len(after):
            supplied = after  # 舊暫存檔以相同原文配對
        indexed = item.get("fromIndex")
        if not isinstance(indexed, list) or len(indexed) != len(after):
            indexed = [None] * len(after)
        remaining = list(range(len(before)))
        pairs = []
        for text, source, origin in zip(after, supplied, indexed):
            if not text:
                continue
            source = one_line(source)
            if not (type(origin) is int and origin in remaining and before[origin] == source):
                origin = next((i for i in remaining if source and before[i] == source), None)
            if origin is not None:
                remaining.remove(origin)
            pairs.append((text, origin))
        after = [text for text, _ in pairs]
        doc = doc_for(ds, key)
        now = [one_line(t) for t in current(doc, key)]
        problem = ""
        if re.fullmatch(ANY_ID, key) and doc is not ds["spec"]:
            problem = "規格沒有這一頁"
        elif now != after and now != before:
            problem = "編輯後規格的設計者補充又改過"
        result.append(Change(key, item, doc, before, after, [origin for _, origin in pairs], remaining, now, problem))
    return result


def load_deletions() -> list[dict]:
    if not DELETIONS.exists():
        return []
    data = json.loads(DELETIONS.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{DELETIONS.name} 的格式錯誤")
    for n, item in enumerate(data, 1):
        if not isinstance(item, dict) or item.get("id") != f"DEL-{n:03d}" or not item.get("target") or not item.get("text"):
            raise ValueError(f"{DELETIONS.name} 第 {n} 條缺少編號、對象或原文")
        reply = item.get("reply")
        if reply is not None and (not isinstance(reply, list) or len(reply) not in (3, 4)
                                  or reply[0] not in DESIGNER_STATES or not one_line(reply[2])):
            raise ValueError(f"{DELETIONS.name} 第 {n} 條的回覆格式錯誤")
    return data


def save_deletions(items: list[dict]) -> None:
    write(DELETIONS, json.dumps(items, ensure_ascii=False, indent=2) + "\n")


def track_deletions(items: list[dict], change: Change, history: History, row: dict) -> None:
    """先記下原文及舊回覆，再寫規格。中途失敗重跑可沿用已預存的編號。"""
    found = designer_block(change.doc, change.key)
    existing = {item["origin"] for item in items if item.get("applying") == change.item and item["target"] == change.key}
    for origin in change.removed:
        if origin in existing:
            continue
        text, sub = found[3][origin]
        previous = reply_of(sub)
        deleted = f"DEL-{len(items) + 1:03d}"
        record = history.add(row, kind="刪除", target=change.key, note=text, deleted=deleted,
                             previous=previous_record(sub))
        items.append({
            "id": deleted, "target": change.key, "text": text, "record": record,
            "previous": designer_reply(previous) if previous else None,
            "origin": origin, "applying": change.item,
        })


def note_targets(ds: dict):
    yield from ((k, t, ds["spec"]) for k, t in sections(ds["spec"]) if re.fullmatch(ANY_ID, k))
    yield from ((k, t, ds["extra"]) for k, t in sections(ds["extra"]))


def migrate_history(history: History) -> bool:
    """給現存但無編號的回覆補編號，保留其日期、原文與處理結果。呼叫者持有鎖。"""
    active = history.active()
    if active and "targets" not in active:
        return False  # 舊版尚未鎖定的輪次，先等使用者指定對象
    targets = active["targets"] if active else None
    ds = docs()
    deleted = load_deletions()
    changed_deletions = False
    for key, _, doc in note_targets(ds):
        if targets is not None and key not in targets:
            continue
        _, _, heading, entries = designer_block(doc, key)
        line = heading + 1
        for n, (text, sub) in enumerate(entries, 1):
            for offset, value in enumerate(sub, 1):
                match = DESIGNER_REPLY_RE.match(value)
                if match and not match.group(3):
                    state, date, body, _ = designer_reply(match)
                    record = history.add(history.legacy(), kind="回覆", target=key, note=text, slot=n,
                                         state=state, date=date, detail=body)
                    doc.lines[line + offset] = reply_line([state, date, body, record])
                    doc.dirty = True
            line += 1 + len(sub)
    for item in deleted:
        if item.get("record") or (targets is not None and item["target"] not in targets):
            continue
        row = history.legacy()
        target, text, deleted_id = item["target"], item["text"], item["id"]
        previous = item.get("previous")
        parent = previous[3] if previous and len(previous) == 4 else None
        if previous and not parent:
            state, date, body = previous[:3]
            parent = history.add(row, kind="回覆", target=target, note=text, deleted=deleted_id,
                                 state=state, date=date, detail=body)
            item["previous"] = [state, date, body, parent]
        record = history.add(row, kind="刪除", target=target, note=text, deleted=deleted_id, previous=parent)
        item["record"] = record
        if item.get("reply"):
            state, date, body = item["reply"][:3]
            linked = history.add(row, kind="刪除回覆", target=target, note=text, deleted=deleted_id,
                                 state=state, date=date, detail=body, previous=record)
            item["reply"] = [state, date, body, linked]
        changed_deletions = True
    changed = history.dirty
    history.save()
    for doc in ds.values():
        doc.save()
    if changed_deletions:
        save_deletions(deleted)
    return changed or changed_deletions


def outstanding_notes(ds: dict, targets: list[str] | None = None):
    for key, title, doc in note_targets(ds):
        if targets is not None and key not in targets:
            continue
        for n, (text, sub) in enumerate(designer_block(doc, key)[3], 1):
            match = reply_of(sub)
            reply = designer_reply(match) if match and match.group(4).strip() else ()
            if not reply or reply[0] == "待確認":
                yield key, title, n, text, reply


def missing_history_refs(targets: list[str] | None = None) -> list[str]:
    entries = {entry["id"]: entry for row in History().rounds for entry in row["entries"]}
    refs = {entry["previous"] for entry in entries.values()
            if entry.get("previous") and (targets is None or entry.get("target") in targets)}
    for key, _, doc in note_targets(docs()):
        if targets is not None and key not in targets:
            continue
        refs.update(record for _, sub in designer_block(doc, key)[3] if (record := previous_record(sub)))
    for item in load_deletions():
        if targets is not None and item["target"] not in targets:
            continue
        if item.get("record"):
            refs.add(item["record"])
        refs.update(reply[3] for key in ("previous", "reply") if (reply := item.get(key)) and len(reply) == 4 and reply[3])
    return sorted(refs - entries.keys())


def review(ids: list[str] | None = None, *, targets: list[str] | None = None):
    ds = docs()
    pages = targets if not ids else [key for key in ids if targets is None or key in targets]
    active = list(outstanding_notes(ds, pages))
    deleted = [row for row in load_deletions()
               if (targets is None or row["target"] in targets)
               and (not ids or row["id"] in ids or row["target"] in ids)
               and (not row.get("reply") or row["reply"][0] == "待確認")]
    pending = changes(ds, {key: item for key, item in load(PENDING)["notes"].items() if pages is None or key in pages})
    return active, deleted, pending


def review_counts(active: list, deleted: list[dict], pending: list[Change]) -> dict:
    return {
        "未回填": sum(not row[4] for row in active),
        "已回填待確認": sum(bool(row[4]) for row in active),
        "刪除待核對": sum(not row.get("reply") for row in deleted),
        "刪除已回填待確認": sum(bool(row.get("reply")) for row in deleted),
        "待併入": sum(not row.problem for row in pending),
        "併入失敗": sum(bool(row.problem) for row in pending),
    }


def review_summary(counts: dict) -> str:
    return "、".join(f"{label} {count} {'處' if label in ('待併入', '併入失敗') else '條'}" for label, count in counts.items())


KIND_HINT = {
    "流程": "流程補充：改 flows/ 的流程圖與規格「流程頁面順序」",
    "區塊": "首頁區塊補充：改對應的規格章節",
    "全站": "整份文件補充：可能影響多頁，先查影響範圍",
    "D": "決策回答：用 decisions.py --apply 回填，再依決定改內容",
    "衝突": "衝突回覆：依回覆處理後用 conflicts.py 結案",
}


def print_change(change: Change) -> None:
    key, item = change.key, change.item
    title = f"｜{item['title']}" if item.get("title") else ""
    if change.problem:
        print(f"✗ {key}{title}：{change.problem}（留在暫存檔）")
        print(f"    規格目前：{'／'.join(change.current) or '（空）'}")
        print(f"    編輯內容：{'／'.join(change.after) or '（空）'}")
    elif change.current == change.after:
        print(f"- {key}{title}：規格已經是這個內容，略過")
        return
    else:
        print(f"✓ {key}{title}（{item.get('at', '')}）")
    for op, text in change.delta():
        print(f"    {op} {text}")


def cmd_todo(ids: list[str], *, targets: list[str] | None = None, check: bool = False) -> int:
    active, deleted, pending = review(ids, targets=targets)
    if targets is not None:
        print(f"本輪範圍｜{'、'.join(targets)}")
    previous_key = None
    for key, title, n, text, reply in active:
        if previous_key != key:
            hint = KIND_HINT.get("D" if key.startswith("D-") else key.split(":", 1)[0])
            if hint:
                print(f"{key}｜{hint}")
            previous_key = key
        print(f"{key} #{n}｜{title}｜{'待確認' if reply else '未回填'}：{text}")
        if reply:
            print(f"    上次待確認（{reply[1]}）{reply[3] or ''}：{reply[2]}")
    for row in deleted:
        reply = row.get("reply")
        print(f"{row['id']}｜{row['target']}｜{'刪除已回填待確認' if reply else '刪除待核對'}：{row['text']}")
        if row.get("previous"):
            state, date, body = row["previous"][:3]
            print(f"    刪除前 AI {state}（{date}）：{body}")
        if reply:
            print(f"    上次待確認（{reply[1]}）：{reply[2]}")
    for row in pending:
        print_change(row)
    counts = review_counts(active, deleted, pending)
    print(f"\n對帳｜{review_summary(counts)}")
    if targets is not None:
        print(f"範圍外待併入｜{len(load(PENDING)['notes'].keys() - set(targets))} 處")
    if check:
        missing = missing_history_refs(targets)
        if missing:
            print("錯誤｜找不到 AI 處理紀錄：" + "、".join(missing))
            return 2
        return int(any(counts[key] for key in ("未回填", "刪除待核對", "待併入", "併入失敗")))
    return 0


def record_reply(history: History, *, state: str, body: str, previous: str | None, **entry) -> list:
    row = history.scoped_round()
    for item in row["entries"]:
        if (item["id"] == previous and item.get("state") == state and item.get("detail") == body
                and all(item.get(key) == entry[key] for key in ("kind", "target", "note"))):
            return [state, item["date"], body, previous]
    date = datetime.date.today().isoformat()
    key = history.add(row, **entry, state=state, date=date, detail=body, previous=previous)
    history.save()
    return [state, date, body, key]


def require_target(row: dict, target: str) -> None:
    if target not in row["targets"]:
        raise ValueError(f"{target} 在 {row['id']} 的鎖定範圍外（{'、'.join(row['targets'])}）")


def reply_deleted(args: list[str], history: History) -> int:
    if len(args) < 3 or args[1] not in DESIGNER_STATES or not one_line(" ".join(args[2:])):
        print('用法：python3 scripts/fill_apply.py --reply <DEL-編號> <已處理|不處理|待確認> "<核對結果>"')
        return 2
    key, state = args[:2]
    items = load_deletions()
    item = next((item for item in items if item["id"] == key), None)
    if item is None:
        print(f"錯誤｜沒有 {key} 的刪除紀錄，請先核對 --todo")
        return 1
    require_target(history.scoped_round(), item["target"])
    if migrate_history(history):
        items = load_deletions()
        item = next(item for item in items if item["id"] == key)
    if "applying" in item and (state != "不處理" or load(PENDING)["notes"].get(item["target"]) == item["applying"]):
        print(f"錯誤｜{key} 的刪除尚未併入，請先處理暫存檔")
        return 1
    item.pop("applying", None)
    item.pop("origin", None)
    previous = item.get("reply")
    item["reply"] = record_reply(history, kind="刪除回覆", target=item["target"], note=item["text"], deleted=key,
                                 state=state, body=one_line(" ".join(args[2:])), previous=previous[3] if previous else item["record"])
    save_deletions(items)
    print(f"已記錄｜{item['reply'][3]}｜{key}｜{item['target']}｜AI {state}")
    return 0


def cmd_reply(args: list[str], history: History) -> int:
    """在第 n 條設計者補充下寫 AI 處理紀錄（取代舊的一行）。"""
    if args and re.fullmatch(r"DEL-\d+", args[0]):
        return reply_deleted(args, history)
    if len(args) < 4 or args[2] not in DESIGNER_STATES or not args[1].isdigit():
        print("用法：python3 scripts/fill_apply.py --reply <對象> <序號> <已處理|不處理|待確認> \"<處理結果>\"")
        return 2
    pid, n, state, body = args[0], int(args[1]), args[2], one_line(" ".join(args[3:]))
    if not body:
        print("錯誤｜請寫處理結果（改了什麼；不處理寫原因；待確認寫要問使用者的問題）")
        return 2
    require_target(history.scoped_round(), pid)
    migrate_history(history)
    doc = doc_for(docs(), pid)
    found = designer_block(doc, pid)
    if not found or not 1 <= n <= len(found[3]):
        print(f"錯誤｜{pid} 沒有第 {n} 條設計者補充（用 --todo 看序號）")
        return 1
    text, sub = found[3][n - 1]
    reply = record_reply(history, kind="回覆", target=pid, note=text, slot=n, state=state, body=body, previous=previous_record(sub))
    sub = [x for x in sub if not (DESIGNER_REPLY_RE.match(x) or PREVIOUS.match(x))] + [reply_line(reply)]
    i = found[2] + 1 + sum(1 + len(s) for _, s in found[3][:n - 1])
    doc.lines[i:i + 1 + len(found[3][n - 1][1])] = [f"  - {text}", *sub]
    doc.dirty = True
    doc.save()
    print(f"已記錄｜{reply[3]}｜{pid} 第 {n} 條「{text[:30]}」：AI {state}。本輪回報後執行 python3 scripts/sync.py --generated-only。")
    return 0


def backup(path: Path) -> None:
    BACKUPS.mkdir(exist_ok=True)
    shutil.copy2(path, BACKUPS / f"{datetime.datetime.now():%Y%m%d-%H%M%S-%f}__{path.name}")
    for old in sorted(BACKUPS.iterdir())[:-60]:
        old.unlink()


def write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def merge(source: Path, targets: list[str], history: History | None = None) -> bool:
    local = load(PENDING)
    external = source.resolve() != PENDING.resolve()
    if external and not source.is_file():
        raise ValueError(f"找不到補充檔案 {source}")
    incoming = load(source)["notes"] if external else local["notes"]
    row = history.scoped_round() if history is not None else None
    if row is not None and set(targets) != set(row["targets"]):
        raise ValueError(f"{row['id']} 的併入範圍必須與鎖定範圍一致")
    pending = {key: item for key, item in incoming.items() if key in targets}
    print(f"{'本輪範圍' if row else '預覽範圍'}｜{'、'.join(targets) or '無'}｜範圍外待併入 {len(incoming) - len(pending)} 處")
    if not pending:
        print("範圍內沒有待併入的設計者補充。")
        return False
    ds = docs()
    overlapping = [key for key in pending.keys() & local["notes"].keys() if pending[key] != local["notes"][key]]
    if external and overlapping:
        if row is not None:
            for key in sorted(overlapping):
                history.add(row, kind="併入失敗", target=key, detail="外部檔案和專案暫存有不同版本",
                            before=pending[key]["before"], current=current(doc_for(ds, key), key),
                            after=pending[key]["notes"], local=local["notes"][key]["notes"])
            history.save()
        raise ValueError(f"外部檔案和專案暫存有不同版本（{'、'.join(sorted(overlapping))}），請先確認要使用的版本")
    planned = changes(ds, pending)
    counts = Counter(op for change in planned if change.problem or change.current != change.after for op, _ in change.delta())
    for change in planned:
        print_change(change)
    blocked = [change for change in planned if change.problem]
    print(f"差異｜新增 {counts['+']} 條、修改 {counts['~']} 條、刪除 {counts['−']} 條、併入失敗 {len(blocked)} 處。")
    if history is None:
        print("（--dry-run，不寫檔）")
        return False

    items = load_deletions()
    accepted = [change for change in planned if not change.problem]
    merged = [change for change in accepted if change.current != change.after]
    existing_count = len(items)
    for change in blocked:
        history.add(row, kind="併入失敗", target=change.key, detail=change.problem,
                    before=change.before, current=change.current, after=change.after, revision=change.item.get("revision"))
    for change in merged:
        old = designer_block(change.doc, change.key)
        for n, (text, origin) in enumerate(zip(change.after, change.origins), 1):
            if origin is None:
                history.add(row, kind="新增意見", target=change.key, note=text, slot=n, revision=change.item.get("revision"))
            elif text != change.before[origin]:
                history.add(row, kind="修改意見", target=change.key, note=text, slot=n,
                            original=change.before[origin], previous=previous_record(old[3][origin][1]), revision=change.item.get("revision"))
        if change.removed:
            track_deletions(items, change, history, row)
        put_notes(change.doc, change.key, change.after, change.origins, change.item.get("title", ""))
    history.save()
    if len(items) != existing_count:
        save_deletions(items)
    for doc in ds.values():
        try:
            doc.save()
        except (OSError, ValueError) as exc:
            for change in merged:
                if change.doc is doc:
                    history.add(row, kind="併入失敗", target=change.key, detail=str(exc),
                                before=change.before, current=change.current, after=change.after, revision=change.item.get("revision"))
            history.save()
            raise
    completed = {change.key: change.item for change in accepted}
    finalized = [item for item in items if "applying" in item and completed.get(item["target"]) == item["applying"]]
    for item in finalized:
        del item["applying"]
        del item["origin"]
    if finalized:
        save_deletions(items)

    # 保留併入期間存進專案的新補充、其他來源的補充及併入失敗的內容。
    latest = load(PENDING)
    kept = latest["notes"].copy()
    for key, item in completed.items():
        if kept.get(key) == item:
            del kept[key]
    for change in blocked:
        kept.setdefault(change.key, change.item)
    if kept != latest["notes"]:
        latest["notes"] = kept
        if not kept:
            latest["updated"] = ""
        elif not latest.get("updated") and not local["notes"]:
            latest["updated"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        save(PENDING, latest)
    print(f"\n{row['id']}｜已併入 {len(merged)} 處：{'、'.join(change.key for change in merged) or '—'}｜暫存剩 {len(kept)} 處")
    print("接著執行 python3 scripts/fill_apply.py --todo 列出本輪待辦，逐條回填後執行 --check 對帳。")
    return True


def apply(source: Path) -> int:
    with lock():
        history = History()
        targets = history.scoped_round()["targets"]
        migrate_history(history)
        if not merge(source, targets, history):
            return 0
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "sync.py"), "--generated-only"], cwd=ROOT, env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    print("\n".join((r.stdout + r.stderr).strip().splitlines()[-4:]))
    return r.returncode


def save_version(**options) -> None:
    """自動存一版差異（versions.py）。存版失敗不影響輪次本身，下次 sync.py 會再補存。"""
    try:
        import versions
        line = versions.record(**options)
    except (Exception, SystemExit) as e:   # noqa: BLE001  任何原因都只提醒
        line = f"提醒｜版本差異還沒存成（{e}），請執行 python3 scripts/versions.py"
    if line:
        print(line)


def all_targets(history: History) -> list[str]:
    pending = set(load(PENDING)["notes"])
    notes = {key for key, *_ in outstanding_notes(docs())}
    deleted = {item["target"] for item in load_deletions()
               if not item.get("reply") or item["reply"][0] == "待確認"}
    active = history.active()
    recorded = {item["target"] for item in active["entries"] if item.get("target")} if active else set()
    return sorted(pending | notes | deleted | recorded)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, nargs="?")
    command = parser.add_mutually_exclusive_group()
    command.add_argument("--dry-run", action="store_true")
    command.add_argument("--start-round", nargs="?", const="", metavar="主題")
    command.add_argument("--finish-round", nargs="+", metavar="處理摘要")
    command.add_argument("--reply", nargs="+", metavar="回覆參數")
    command.add_argument("--todo", nargs="*", metavar="對象")
    command.add_argument("--check", action="store_true")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--targets", nargs="+", metavar="對象")
    selection.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if args.targets and not (args.dry_run or args.start_round is not None):
        parser.error("--targets 只能搭配 --dry-run 或 --start-round")
    if args.all and not (args.dry_run or args.start_round is not None or args.check):
        parser.error("--all 只能搭配 --dry-run、--start-round 或 --check")
    if args.source and any((args.start_round is not None, args.finish_round, args.reply, args.todo is not None, args.check)):
        parser.error("補充檔案路徑只能用於預覽或併入")
    return args


def main() -> int:
    args = arguments()
    requested = list(dict.fromkeys(args.targets)) if args.targets else None
    try:
        source = args.source.expanduser() if args.source is not None else PENDING
        if args.dry_run:
            history = History()
            if history.active() and "targets" in history.active():
                targets = history.scoped_round()["targets"]
                if args.all or (requested is not None and set(requested) != set(targets)):
                    raise ValueError(f"預覽必須使用本輪鎖定範圍：{'、'.join(targets)}")
            elif args.all:
                targets = sorted(load(source)["notes"])
            elif requested is not None:
                targets = requested
            else:
                raise ValueError("開輪前請用 --targets 指定預覽對象，或明確使用 --all")
            merge(source, targets)
            return 0
        if args.check or args.todo is not None:
            history = History()
            row = history.scoped_round() if history.active() and not args.all else None
            if row and args.todo:
                deletions = {item["id"]: item["target"] for item in load_deletions()}
                for key in args.todo:
                    require_target(row, deletions.get(key, key))
            return cmd_todo(args.todo or [], targets=row["targets"] if row else None, check=args.check)
        if args.reply or args.start_round is not None or args.finish_round:
            with lock():
                history = History()
                if args.reply:
                    return cmd_reply(args.reply, history)
                if args.start_round is not None:
                    summary = one_line(args.start_round)
                    active = history.active()
                    if active and summary and active["title"] != summary:
                        raise ValueError(f"{active['id']}「{active['title']}」仍在進行。接續時省略主題，新交辦先登錄前一輪摘要")
                    mode = "接續" if active else "開始"
                    if not active:   # 開輪前的修改先存成自己的一版，本輪的差異才不會混在一起
                        save_version(close=True)
                    row = history.start(summary or "設計者補充", all_targets(history) if args.all else requested)
                    print(f"{mode}｜{row['id']}｜{row['title']}｜鎖定範圍：{'、'.join(row['targets'])}")
                else:
                    summary = one_line(" ".join(args.finish_round))
                    if not summary:
                        raise ValueError("請附上本輪處理結果與影響範圍摘要")
                    targets = history.scoped_round()["targets"]
                    counts = review_counts(*review(targets=targets))
                    row = history.finish(summary, counts)
                    print(f"已結束｜{row['id']}｜{'、'.join(targets)}｜{summary}")
                    print(f"本輪對帳｜{review_summary(counts)}")
                history.save()
                if args.finish_round:
                    save_version(round_row=row)
                return 0
        return apply(source)
    except (OSError, ValueError) as e:
        print(f"錯誤｜無法完成設計者補充作業：{e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
