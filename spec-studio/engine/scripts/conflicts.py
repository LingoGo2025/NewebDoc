#!/usr/bin/env python3
"""衝突檢查：找出文件裡邏輯、欄位、文字描述互相矛盾的地方，產生 assets/conflicts.js，供 index.html 頁首「衝突檢查」燈箱顯示。
寫法與流程見 規範/衝突檢查.md。

衝突來源有兩種，都記在專案根目錄的 衝突檢查.json（由本工具維護，不手改）：
  工具：每次執行時重新比對，機械可判斷的不一致（見下方 CHECKS）；問題消失就自動標「已處理」。
  AI  ：AI 讀內容後判斷的邏輯或描述衝突，用 --add 登錄；處理完用 --resolve／--dismiss 結案。
燈箱只顯示，不在網頁上確認：使用者看完直接告訴 AI 要怎麼處理（例如「C-003 照建議改」「C-005 不是衝突」）。

用法：
  python3 scripts/conflicts.py                     # 重新比對（工具類）並更新 衝突檢查.json 與 assets/conflicts.js（sync.py 每次都會執行）
  python3 scripts/conflicts.py --list [--all]      # 列出待確認的衝突（--all 含已結案），AI 先看這個，不必讀 JSON
  python3 scripts/conflicts.py --add --type 邏輯|欄位|文字 --title "<一句話說明衝突>" --pages "A02、B08" \\
         --detail "<哪裡寫了什麼、哪裡又寫了什麼>" --suggest "<AI 建議的改法>" [--where "<位置，例如 A02 SA 關鍵規則 BR-A02-03>"]
                                                   # AI 登錄一筆衝突（同標題的待確認項目不重複登錄）
  python3 scripts/conflicts.py --resolve C-003 [--note "<改了什麼>"]     # 已依使用者決定修改完成
  python3 scripts/conflicts.py --dismiss C-003 --note "<使用者說明的原因>"  # 使用者確認不是衝突（工具類之後不再提出）
  python3 scripts/conflicts.py --check             # 只檢查 assets/conflicts.js 是否過期（check.py 會呼叫）
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys

from _common import (ANY_ID, API_RE, PAGE_ID, ROOT, SITEMAP, SPEC, read, screen_files, spec_sections,
                     svg_texts)

DATA = ROOT / "衝突檢查.json"
OUTPUT = ROOT / "assets" / "conflicts.js"
HEADER = "// 由 scripts/conflicts.py 產生，請勿手動編輯；資料來源是 衝突檢查.json（同樣由工具維護）。\n"
TYPES = ("邏輯", "欄位", "文字")
OPEN, DONE, NOT = "待確認", "已處理", "不是衝突"
AUTO_NOTE = "問題已不存在（工具重新比對）"
SPEC_NAME = SPEC.name
SITEMAP_NAME = SITEMAP.name


def today() -> str:
    return dt.date.today().isoformat()


def norm(text: str) -> str:
    """比對用：只留中英數字。"""
    return re.sub(r"[^\w㐀-鿿]", "", text)


def strip_paren(text: str) -> str:
    return re.sub(r"（[^）]*）|\([^)]*\)", "", text).strip()


def md_table(body: str, heading: str) -> list[list[str]]:
    """取 `#### <heading>` 底下第一張表的資料列（不含表頭與分隔線）。"""
    m = re.search(rf"^#### {re.escape(heading)}[^\n]*\n(.*?)(?=\n#### |\Z)", body, re.S | re.M)
    rows = []
    for ln in (m.group(1).split("\n") if m else []):
        if ln.startswith("|") and not re.match(r"^\|\s*:?-", ln):
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
    return rows[1:]


# ---------- 工具可判斷的衝突 ----------

def check_names(found: list[dict], sections) -> None:
    """文字：網站地圖的頁面名稱與規格段落標題不同（括號內的補充說明不比）。"""
    names = {}
    for line in read(SITEMAP).split("\n"):
        m = re.match(rf"- \[({PAGE_ID})\]\([^)]*\)\s*(.+)", line)
        if m:
            names[m.group(1)] = m.group(2).strip()
    for s in sections:
        if s.key not in names or "｜" not in s.heading:
            continue
        title = s.heading.split("｜", 1)[1].strip()
        if norm(strip_paren(title)) != norm(strip_paren(names[s.key])):
            found.append(dict(
                key=f"name:{s.key}", type="文字", pages=[s.key],
                title=f"{s.key} 的頁面名稱前後不一致",
                detail=f"{SITEMAP_NAME}寫「{names[s.key]}」，{SPEC_NAME} 段落標題寫「{title}」。",
                where=f"{SITEMAP_NAME}、{SPEC_NAME} #{s.anchor}",
                suggest="確認正式名稱後兩處統一（index.html 網站地圖與燈箱標題會跟著同步）。"))


def check_unknown_ids(found: list[dict], known: set[str]) -> None:
    """文字：規格或網站地圖提到不存在的頁面 ID（可能是刪頁、改號後漏改）。"""
    for path, label in ((SPEC, SPEC_NAME), (SITEMAP, SITEMAP_NAME)):
        hits: dict[str, list[int]] = {}
        for n, line in enumerate(read(path).split("\n"), 1):
            if line.lstrip().startswith(">"):   # 範本的寫法說明（引用區塊）不比
                continue
            line = re.sub(r"`[^`]*`", "", line)   # 行內程式碼（寫法範例）不比
            for pid in re.findall(rf"(?<![A-Za-z0-9_-])({ANY_ID})(?![A-Za-z0-9_-])", line):
                if pid not in known:
                    hits.setdefault(pid, []).append(n)
        for pid, lines in sorted(hits.items()):
            more = f" 等 {len(lines)} 處" if len(lines) > 1 else ""
            found.append(dict(
                key=f"id:{label}:{pid}", type="文字", pages=[],
                title=f"{label}提到不存在的頁面 {pid}",
                detail=f"{label} 第 {lines[0]} 行{more}提到 {pid}，但網站地圖與示意圖都沒有這一頁。",
                where=f"{label} L{'、L'.join(map(str, lines[:5]))}",
                suggest="確認是改了編號、已刪除的頁面，還是打錯字，改成正確的頁面 ID。"))


def check_sa_vs_svg(found: list[dict], sections, files) -> None:
    """欄位：已補 SA 的頁面，「欄位規格」的欄位或「按鈕與導向」的按鈕在示意圖上找不到對應文字。"""
    for s in sections:
        if s.key not in files or not re.search(r"\*\*SA 規格(（試做）)?\*\*", s.body):
            continue
        svg = norm("".join(svg_texts(files[s.key])))
        for row in md_table(s.body, "明細｜欄位規格"):
            if len(row) < 2 or not row[1] or row[1] in ("—", "-"):
                continue
            parts = [p for p in re.split(r"[／/]", strip_paren(row[1])) if norm(p)]
            if parts and not any(norm(p) in svg for p in parts):
                found.append(dict(
                    key=f"field:{s.key}:{norm(row[1])}", type="欄位", pages=[s.key],
                    title=f"{s.key} 的欄位「{row[1]}」在示意圖上找不到",
                    detail=f"SA「欄位規格」{row[0]}「{row[1]}」，示意圖上沒有這個欄位名稱（可能畫面用了別的標籤、沒有標籤，或欄位已刪）。",
                    where=f"{SPEC_NAME} #{s.anchor} 欄位規格 {row[0]}、screens/{files[s.key].name}",
                    suggest="欄位名稱以一處為準：改畫面標籤或 SA 欄位名稱；畫面本來就不顯示標籤時，在 SA 規則欄註明即可。"))
        for row in md_table(s.body, "明細｜按鈕與導向"):
            if not row or not row[0]:
                continue
            label = strip_paren(row[0]).split("：", 1)[-1]
            parts = [norm(re.sub(r"\$\S+", "", p)) for p in re.split(r"[、，,]", label)]
            missing = [p for p in parts if p and p not in svg]
            if missing:
                found.append(dict(
                    key=f"button:{s.key}:{norm(row[0])}", type="欄位", pages=[s.key],
                    title=f"{s.key} 的按鈕「{'、'.join(missing)}」在示意圖上找不到",
                    detail=f"SA「按鈕與導向」寫「{row[0]}」，示意圖上找不到對應的按鈕文字。",
                    where=f"{SPEC_NAME} #{s.anchor} 按鈕與導向、screens/{files[s.key].name}",
                    suggest="按鈕文字以一處為準：改畫面或 SA；若 SA 寫的是描述（不是按鈕上的字），改成畫面上的實際文字。"))


def scan() -> list[dict]:
    sections = spec_sections()
    files = screen_files()
    known = set(files) | {s.key for s in sections if API_RE.match(s.key)}
    found: list[dict] = []
    check_names(found, sections)
    check_unknown_ids(found, known)
    check_sa_vs_svg(found, sections, files)
    return found


# ---------- 資料檔 ----------

def load() -> dict:
    if DATA.exists():
        try:
            return json.loads(DATA.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            sys.exit(f"✗ {DATA.name} 格式錯誤，請勿手改；可刪除後重新執行（AI 登錄的項目需重新登錄）")
    return {"updated": "", "items": []}


def next_id(items: list[dict]) -> str:
    nums = [int(i["id"][2:]) for i in items if re.fullmatch(r"C-\d+", i.get("id", ""))]
    return f"C-{max(nums, default=0) + 1:03d}"


def merge(data: dict, found: list[dict]) -> dict:
    """把這次工具比對結果併入資料：新的加入、消失的自動結案、自動結案後又出現的重開；使用者判定不是衝突的不再提出。"""
    items = [dict(i) for i in data.get("items", [])]
    by_key = {i["key"]: i for i in items if i.get("source") == "工具"}
    seen = set()
    for f in found:
        seen.add(f["key"])
        old = by_key.get(f["key"])
        if old is None:
            item = {"id": next_id(items), "source": "工具", "status": OPEN, "found": today(), **f}
            items.append(item)
            by_key[f["key"]] = item
            continue
        old.update({k: f[k] for k in ("type", "pages", "title", "detail", "where", "suggest")})
        if old["status"] == DONE and old.get("note") == AUTO_NOTE:
            old.update(status=OPEN, note="", closed="")
    for item in items:
        if item.get("source") == "工具" and item["key"] not in seen and item["status"] == OPEN:
            item.update(status=DONE, note=AUTO_NOTE, closed=today())
    out = {"updated": data.get("updated", ""), "items": items}
    if items != data.get("items", []):
        out["updated"] = today()
    return out


def save(data: dict) -> None:
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(build_js(data), encoding="utf-8")


def build_js(data: dict) -> str:
    order = {OPEN: 0, DONE: 1, NOT: 2}
    items = sorted(data["items"], key=lambda i: (order.get(i["status"], 3), TYPES.index(i["type"]) if i["type"] in TYPES else 9, i["id"]))
    keep = ("id", "source", "type", "status", "title", "detail", "where", "suggest", "pages", "note", "found", "closed")
    body = {"updated": data.get("updated", ""), "items": [{k: i.get(k, "") for k in keep} for i in items]}
    return HEADER + "window.DOC_CONFLICTS=" + json.dumps(body, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n"


def find(data: dict, cid: str) -> dict:
    item = next((i for i in data["items"] if i["id"] == cid.upper()), None)
    if item is None:
        sys.exit(f"✗ 找不到 {cid}（python3 scripts/conflicts.py --list --all 查看編號）")
    return item


def print_list(data: dict, show_all: bool) -> None:
    items = [i for i in data["items"] if show_all or i["status"] == OPEN]
    pending = sum(i["status"] == OPEN for i in data["items"])
    print(f"衝突檢查｜待確認 {pending} 項，共 {len(data['items'])} 項（最後更新 {data.get('updated') or '—'}）")
    for i in items:
        pages = "、".join(i.get("pages") or []) or "—"
        print(f"\n{i['id']}［{i['status']}｜{i['type']}｜{i['source']}］{i['title']}（頁面：{pages}）")
        print(f"  內容：{i['detail']}")
        if i.get("where"):
            print(f"  位置：{i['where']}")
        if i.get("suggest"):
            print(f"  建議：{i['suggest']}")
        if i.get("note"):
            print(f"  結案說明：{i['note']}")


def main() -> int:
    ap = argparse.ArgumentParser(description="衝突檢查")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--add", action="store_true")
    ap.add_argument("--type", choices=TYPES)
    ap.add_argument("--title")
    ap.add_argument("--pages", default="")
    ap.add_argument("--detail", default="")
    ap.add_argument("--suggest", default="")
    ap.add_argument("--where", default="")
    ap.add_argument("--resolve")
    ap.add_argument("--dismiss")
    ap.add_argument("--note", default="")
    args = ap.parse_args()

    data = merge(load(), scan())
    if args.check:
        stale = not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != build_js(data) \
            or not DATA.exists() or load()["items"] != data["items"]
        if stale:
            print("✗ assets/conflicts.js 已過期，請執行 python3 scripts/conflicts.py")
            return 1
        print(f"OK｜衝突檢查：待確認 {sum(i['status'] == OPEN for i in data['items'])} 項")
        return 0
    if args.add:
        if not (args.type and args.title and args.detail):
            sys.exit("✗ --add 需要 --type、--title、--detail（建議也給 --pages、--suggest）")
        key = "ai:" + hashlib.sha1(norm(args.title).encode()).hexdigest()[:10]
        dup = next((i for i in data["items"] if i.get("key") == key and i["status"] == OPEN), None)
        if dup:
            print(f"已有相同的待確認項目 {dup['id']}，不重複登錄")
        else:
            pages = [p for p in re.split(r"[、,，\s]+", args.pages) if p]
            item = {"id": next_id(data["items"]), "source": "AI", "status": OPEN, "found": today(), "key": key,
                    "type": args.type, "pages": pages, "title": args.title, "detail": args.detail,
                    "where": args.where, "suggest": args.suggest}
            data["items"].append(item)
            data["updated"] = today()
            print(f"已登錄 {item['id']}｜{args.title}")
    for cid, status in ((args.resolve, DONE), (args.dismiss, NOT)):
        if not cid:
            continue
        if status == NOT and not args.note:
            sys.exit("✗ --dismiss 需要 --note（寫下使用者說明的原因）")
        item = find(data, cid)
        item.update(status=status, note=args.note or "依使用者決定修改完成", closed=today())
        data["updated"] = today()
        print(f"{item['id']} 標為「{status}」")
    save(data)
    if args.list:
        print_list(data, args.all)
    elif not (args.add or args.resolve or args.dismiss):
        pending = [i for i in data["items"] if i["status"] == OPEN]
        print(f"已更新 assets/conflicts.js｜待確認 {len(pending)} 項（工具 {sum(i['source'] == '工具' for i in pending)}、AI {sum(i['source'] == 'AI' for i in pending)}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
