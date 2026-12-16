#!/usr/bin/env python3
"""全案決策清單（規格「## 尚待確認的產品／介接事項」章的 D 編號表）：整理、一次問完、一次回填。

寫法見 規範/spec-writing.md「決策清單」。表頭：編號｜決策事項｜類別｜選項｜影響｜狀態｜決定。

用法：
  python3 scripts/decisions.py                    # 列出決策清單（待確認在前）
  python3 scripts/decisions.py --collect          # 找出應該進決策清單、還散在各頁的待確認（唯讀）
  python3 scripts/decisions.py --ask [--limit 10] [--category 金流] [D-003 D-005]
                                                  # 把待確認的決策排成一次問完的題目（貼給使用者，問完就停）
  python3 scripts/decisions.py --apply <答案.json> [--dry-run]
                                                  # 回填答案：{"D-003": "每月 5 日扣款", "D-007": {"status": "不適用", "answer": "原因"}}
                                                  # 狀態改「已決定」並寫日期；已補 SA 的頁面：移除「本頁待確認」裡引用該 D 的列、在「已定案」加一行；
                                                  # 最後列出還要依決定修改內容的位置（規則、欄位、畫面文字由 AI 依規範改）
  python3 scripts/decisions.py --add "<決策事項>" [--category 期限次數] [--impact "A02、B29"] [--options "A 每月／B 每季"]
                                                  # 新增一列（編號自動接續）
  python3 scripts/decisions.py --migrate [--dry-run]
                                                  # 舊專案：把本章的條列待確認逐條轉成 D 編號表（文字照抄，類別與影響頁面由關鍵字判斷）
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

from _common import (DECISION_HEAD, DECISION_HEADING, DECISION_INTRO, DECISION_STATES, ID_RE, PAGE_RE, SENSITIVE_CATEGORIES, SPEC,
                     decision_category, decision_row, decisions_spec, expand_ids, read, spec_sections)

TODAY = datetime.date.today().isoformat()
TABLE_HEAD = "| " + " | ".join(DECISION_HEAD) + " |\n|" + "---|" * len(DECISION_HEAD)


def page_ids(text: str) -> list[str]:
    return [i for i in dict.fromkeys(expand_ids(text)) if ID_RE.match(i)]


def chapter_bounds(text: str) -> tuple[int, int]:
    start = next((m.start() for m in re.finditer(r"^## .*$", text, re.M) if m.group().startswith(DECISION_HEADING)), -1)
    if start < 0:
        raise SystemExit("錯誤｜規格沒有「## 尚待確認的產品／介接事項」章")
    nxt = text.find("\n## ", start + 1)
    return start, (nxt + 1 if nxt >= 0 else len(text))


def write_rows(text: str, rows: list[dict], keep_bullets: bool = False) -> str:
    """把本章換成：標題、引言、D 表（keep_bullets 時保留原本的條列在表格後）。"""
    start, end = chapter_bounds(text)
    heading = text[start:text.find("\n", start)]
    old = text[start:end]
    tail = ""
    if keep_bullets:
        tail = "\n".join(ln for ln in old.split("\n") if ln.startswith("- "))
    body = [heading, "", DECISION_INTRO, "", TABLE_HEAD, *[decision_row(r) for r in rows], ""]
    if tail:
        body += [tail, ""]
    return text[:start] + "\n".join(body) + "\n" + text[end:]


def as_dicts(rows) -> list[dict]:
    return [dict(id=r.id, item=r.item, category=r.category, options=r.options, impact=r.impact, status=r.status, decided=r.decided)
            for r in rows]


def next_id(rows: list[dict]) -> str:
    nums = [int(r["id"].split("-")[1]) for r in rows if re.fullmatch(r"D-\d+", r["id"])]
    return f"D-{(max(nums) if nums else 0) + 1:03d}"


def cmd_list() -> int:
    rows, bullets, _ = decisions_spec()
    if not rows:
        print("決策清單還沒有 D 編號表" + (f"（本章有 {len(bullets)} 條條列待確認，可用 --migrate 轉換）" if bullets else ""))
        return 0
    rows.sort(key=lambda r: (r.status != "待確認", r.id))
    for r in rows:
        print(f"{r.id}｜{r.status}｜{r.category}｜{r.item[:70]}｜影響 {r.impact}" + (f"｜{r.decided}" if r.status != "待確認" else ""))
    print(f"\n共 {len(rows)} 項：" + "、".join(f"{s} {sum(1 for r in rows if r.status == s)}" for s in DECISION_STATES))
    return 0


def pending_rows(body: str) -> list[list[str]]:
    m = re.search(r"#### 摘要｜本頁待確認\n(.*?)(?=\n#### |\Z)", body, re.S)
    if not m:
        return []
    return [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in m.group(1).split("\n") if re.match(r"^\| Q\d+", ln)]


def cmd_collect() -> int:
    """散在各頁、該進決策清單的待確認（唯讀）。"""
    text = read(SPEC)
    rows, bullets, _ = decisions_spec(text)
    known = {r.id for r in rows}
    print("# 該進決策清單的待確認（AI 判斷後合併同一件事，用 --add 加入，再把頁面改成引用 D 編號）\n")
    if bullets:
        print(f"## 本章仍是條列的待確認 {len(bullets)} 條 → python3 scripts/decisions.py --migrate\n")
    print("## 頁面「本頁待確認」影響兩頁以上、還沒引用 D 編號的列\n")
    hits = 0
    for s in spec_sections(text):
        if not PAGE_RE.match(s.key):
            continue
        for r in pending_rows(s.body):
            joined = "｜".join(r)
            if re.search(r"D-\d+", joined):
                continue
            pages = page_ids(r[2] if len(r) > 2 else "")
            if len(set(pages) | {s.key}) >= 2:
                hits += 1
                print(f"- {s.key} {r[0]}：{r[1][:80]}｜影響 {'、'.join(pages)}｜類別建議 {decision_category(r[1])}")
    print("（無）" if not hits else "")
    print("\n## 開發說明的【待確認】提到其他頁面的句子\n")
    hits = 0
    for s in spec_sections(text):
        if not PAGE_RE.match(s.key):
            continue
        for ln in s.body.split("\n"):
            if "【待確認】" in ln and not re.search(r"D-\d+", ln):
                others = [p for p in page_ids(ln) if p != s.key]
                if others:
                    hits += 1
                    print(f"- {s.key}：{ln.strip()[2:][:100]}")
    print("（無）" if not hits else "")
    refs = sorted(set(re.findall(r"\bD-\d{3}\b", text)) - known)
    if refs:
        print(f"\n✗ 規格引用了決策清單沒有的編號：{'、'.join(refs)}")
    return 0


def cmd_ask(args: list[str]) -> int:
    rows, _, _ = decisions_spec()
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 10
    cat = args[args.index("--category") + 1] if "--category" in args else None
    ids = [a for a in args if re.fullmatch(r"D-\d+", a)]
    todo = [r for r in rows if r.status == "待確認" and (not ids or r.id in ids) and (not cat or r.category == cat)]
    todo.sort(key=lambda r: (r.options in ("", "—"), -len(page_ids(r.impact))))   # 有選項的先問，影響頁面多的先問
    if not todo:
        print("沒有待確認的決策。")
        return 0
    print("以下是需要你決定的事項，請一次回答（不知道可以回「待確認」，之後再問）：\n")
    for n, r in enumerate(todo[:limit], 1):
        print(f"{n}. 【{r.id}｜{r.category}】{r.item}")
        if r.impact and r.impact != "—":
            print(f"   影響：{r.impact}")
        opts = [o.strip() for o in re.split(r"[／/]", r.options) if o.strip() and r.options != "—"]
        if opts:
            for o in opts:
                if r.category in SENSITIVE_CATEGORIES:
                    o = o.replace("（建議）", "").replace("（AI 建議）", "")
                print(f"   {o}")
            print("   也可以直接描述。")
        else:
            print("   請直接描述" + ("（金額、期限、條文這類由你提供，AI 不建議數字）" if r.category in SENSITIVE_CATEGORIES else "") + "。")
    rest = len(todo) - limit
    print(f"\n回答方式：例如「1. 每月 5 日 2B 3 待確認」，只寫題號與答案即可。" + (f"（另有 {rest} 項下一輪再問）" if rest > 0 else ""))
    print("\n（AI：使用者回答後，把答案寫成 {\"D-xxx\": \"答案\"} 的 JSON，執行 python3 scripts/decisions.py --apply <檔案>）")
    return 0


def mark_page_decided(text: str, pid: str, did: str, answer: str) -> tuple[str, bool]:
    """已補 SA 的頁面：移除本頁待確認中引用 did 的列，在「摘要｜已定案」加一行。"""
    sec = next((s for s in spec_sections(text) if s.key == pid), None)
    if not sec or not re.search(r"\*\*SA 規格(（試做）)?\*\*", sec.body):
        return text, False
    lines = text.split("\n")
    a, b = sec.start - 1, sec.end
    block = lines[a:b]
    changed = False
    out, i = [], 0
    while i < len(block):
        ln = block[i]
        if re.match(r"^\| Q\d+ \|", ln) and did in ln:
            changed = True
            i += 1
            continue
        out.append(ln)
        if ln.strip() == "#### 摘要｜已定案":
            # 跳過空行，把「尚無」換掉，在既有條列後面加一行
            j = i + 1
            items = []
            while j < len(block) and not block[j].startswith("#### "):
                if block[j].strip() and block[j].strip() not in ("- 尚無", "尚無"):
                    items.append(block[j])
                j += 1
            out += [""] + items + [f"- {TODAY}：{answer}（{did}）", ""]
            i = j
            changed = True
            continue
        i += 1
    n = 0
    for i, ln in enumerate(out):   # 移除列之後，本頁待確認重新從 Q01 編號
        if re.match(r"^\| Q\d+ \|", ln):
            n += 1
            out[i] = re.sub(r"^\| Q\d+ \|", f"| Q{n:02d} |", ln)
    lines[a:b] = out
    return "\n".join(lines), changed


def cmd_apply(args: list[str]) -> int:
    path = next((a for a in args if a.endswith(".json")), None)
    if not path:
        print("用法：python3 scripts/decisions.py --apply <答案.json> [--dry-run]")
        return 2
    answers = json.loads(Path(path).read_text(encoding="utf-8"))
    text = read(SPEC)
    rows = as_dicts(decisions_spec(text)[0])
    by_id = {r["id"]: r for r in rows}
    unknown = [k for k in answers if k not in by_id]
    if unknown:
        print(f"錯誤｜決策清單沒有：{'、'.join(unknown)}")
        return 1
    touched: dict[str, list[str]] = {}
    for did, ans in answers.items():
        if isinstance(ans, dict):
            status, answer = ans.get("status", "已決定"), ans.get("answer", "")
        else:
            status, answer = "已決定", str(ans)
        if status not in DECISION_STATES:
            print(f"錯誤｜{did} 的狀態「{status}」不在 {DECISION_STATES}")
            return 1
        if status == "待確認":
            continue
        r = by_id[did]
        r["status"], r["decided"] = status, f"{TODAY}：{answer}" if answer else TODAY
        targets = page_ids(r["impact"]) + [s.key for s in spec_sections(text) if did in s.body and ID_RE.match(s.key)]
        for pid in dict.fromkeys(targets):
            if status == "已決定":
                text, ok = mark_page_decided(text, pid, did, answer)
                if ok:
                    touched.setdefault(pid, []).append(did)
    text = write_rows(text, rows, keep_bullets=True)
    if "--dry-run" in args:
        print("（--dry-run，不寫檔）")
    else:
        SPEC.write_text(text, encoding="utf-8")
    print(f"已回填 {sum(1 for a in answers.values() if not (isinstance(a, dict) and a.get('status') == '待確認'))} 項決策。")
    if touched:
        print("已更新 SA 的「本頁待確認」與「已定案」：" + "；".join(f"{p}（{'、'.join(v)}）" for p, v in touched.items()))
    print("\n接著依決定修改內容（規則、欄位、畫面文字、流程），位置如下：")
    for did in answers:
        r = by_id[did]
        refs = [s.key for s in spec_sections(text) if did in s.body] + page_ids(r["impact"])
        print(f"- {did} {r['item'][:40]}：{'、'.join(dict.fromkeys(refs)) or '（沒有頁面引用）'}")
    print("改完後在更新紀錄寫一行，執行 python3 scripts/sync.py")
    return 0


def cmd_add(args: list[str]) -> int:
    i = args.index("--add")
    item = args[i + 1] if i + 1 < len(args) else ""
    if not item:
        print("用法：--add \"<決策事項>\" [--category …] [--impact …] [--options …]")
        return 2
    get = lambda k: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else ""
    text = read(SPEC)
    rows = as_dicts(decisions_spec(text)[0])
    cat = get("--category") or decision_category(item)
    impact = get("--impact") or "、".join(page_ids(item)) or "全案"
    did = next_id(rows)
    rows.append(dict(id=did, item=item, category=cat, options=get("--options") or "—", impact=impact, status="待確認", decided="—"))
    SPEC.write_text(write_rows(text, rows, keep_bullets=True), encoding="utf-8")
    print(f"已新增 {did}（{cat}）：{item}｜影響 {impact}")
    return 0


def cmd_migrate(args: list[str]) -> int:
    text = read(SPEC)
    old_rows, bullets, _ = decisions_spec(text)
    rows = as_dicts(old_rows)
    if not bullets:
        print("本章沒有條列待確認，不需要轉換。")
        return 0
    for b in bullets:
        did = next_id(rows)
        rows.append(dict(id=did, item=b, category=decision_category(b), options="—",
                         impact="、".join(page_ids(b)) or "全案", status="待確認", decided="—"))
    new = write_rows(text, rows)
    print(f"轉換 {len(bullets)} 條條列 → {rows[len(old_rows)]['id']}～{rows[-1]['id']}（文字照抄；類別與影響由關鍵字判斷，請檢查）")
    if "--dry-run" in args:
        for r in rows[len(old_rows):]:
            print(f"  {r['id']}｜{r['category']}｜{r['impact']}｜{r['item'][:60]}")
        return 0
    SPEC.write_text(new, encoding="utf-8")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--collect" in args:
        return cmd_collect()
    if "--ask" in args:
        return cmd_ask(args)
    if "--apply" in args:
        return cmd_apply(args)
    if "--add" in args:
        return cmd_add(args)
    if "--migrate" in args:
        return cmd_migrate(args)
    return cmd_list()


if __name__ == "__main__":
    sys.exit(main())
