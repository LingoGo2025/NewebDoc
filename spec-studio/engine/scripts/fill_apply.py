#!/usr/bin/env python3
"""把 index.html 燈箱裡直接編輯的「設計者補充」併入規格（編輯介面在 scripts/fill.js，存在 assets/fill_pending.js）。

用法：
  python3 scripts/fill_apply.py --dry-run          # 先列出各頁補充改了什麼（不寫檔）
  python3 scripts/fill_apply.py                    # 併入規格、清空暫存，最後執行 sync.py
  python3 scripts/fill_apply.py <檔案> [--dry-run]  # 併入別處的 fill_pending.js（例如別人改完傳回來的）
  python3 scripts/fill_apply.py --todo [ID…]        # 列出還沒處理（沒有 AI 處理紀錄或標待確認）的設計者補充與序號
  python3 scripts/fill_apply.py --reply <ID> <序號> <已處理|不處理|待確認> "<處理結果>"
                                                   # 處理完一條後寫回紀錄（寫在該條下一層，燈箱顯示給使用者看）

對象：頁面 ID（寫在規格該頁）；全站、流程:<key>、區塊:<區塊 id>、D-001（決策回答）、衝突:C-001（寫在 設計者補充.md）。
頁面補充可帶位置（示意圖上的圖釘）：開頭「〔位置：電腦版 42.1%,63.0%｜靠近「立即申請」〕」，處理時對照該頁 SVG 的那個位置。
燈箱補充可選類別，以「〔類別：手機版〕」等標籤記在補充文字前；有位置時，類別放在位置標籤後。
併入方式：該頁「- 開發說明（設計者補充）：」整段換成編輯後的內容（沒有這一行就加在 AI 補充之後）；文字沒變的補充保留
AI 處理紀錄，改過或新增的補充不帶紀錄，等 AI 處理後再用 --reply 寫。紀錄寫法：該條下一層「    - AI 已處理（日期）：…」。
編輯後規格又被改過（與編輯時的原內容不同）時不寫入，列出兩邊內容、留在暫存檔，請使用者決定。
寫入前把規格備份到 .edit_backup/（留最近 60 份）。併入後 AI 要依補充修改內容（見 規範/修改專案.md「設計者補充直接編輯」）。
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from _common import ANY_ID, DESIGNER_FILE_KEY, DESIGNER_FILE_NAME, DESIGNER_REPLY_RE, DESIGNER_STATES, ROOT, SPEC, TEXT_MARKER, read

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

PENDING = ROOT / "assets" / "fill_pending.js"
HEAD = "// 由 index.html「設計者補充」編輯產生；AI 以 python3 scripts/fill_apply.py 併入規格後清空。請勿手動編輯。\n"
DESIGNER_KEY = "- 開發說明（設計者補充）"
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
    body = text[text.index("=") + 1:].strip().rstrip(";") if "FILL_PENDING" in text else text
    data = json.loads(body)
    data.setdefault("notes", {})
    return data


def pending_pages() -> list[str]:
    """check.py 用：有待併入補充的頁面。"""
    try:
        return sorted(load(PENDING)["notes"])
    except (ValueError, json.JSONDecodeError):
        return ["（assets/fill_pending.js 格式錯誤）"]


def save(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(HEAD + "window.FILL_PENDING=" + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + ";\n",
                   encoding="utf-8")
    os.replace(tmp, path)


class Doc:
    """補充所在的檔案：頁面在規格（### 頁面ID｜…），其他對象在 設計者補充.md（### 對象｜名稱）。"""
    def __init__(self, path: Path, key_line: str):
        self.path, self.key = path, key_line
        self.lines = read(path).split("\n") if path.exists() else []
        self.dirty = False

    def save(self) -> None:
        if not self.dirty:
            return
        if self.path.exists():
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


def put_notes(doc: Doc, pid: str, notes: list[str], title: str = "") -> None:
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
    keep = {t: sub for t, sub in old}
    items = [ln for t in notes for ln in [f"  - {t}", *keep.get(t, [])]]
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


def sections(doc: Doc) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2)) for m in (re.match(r"^### (\S+?)｜(.*)$", x) for x in doc.lines) if m]


def cmd_todo(ids: list[str]) -> int:
    """列出還沒有 AI 處理紀錄（或標待確認）的設計者補充。"""
    ds = docs()
    targets = [(k, t, ds["spec"]) for k, t in sections(ds["spec"]) if re.fullmatch(ANY_ID, k)]
    targets += [(k, t, ds["extra"]) for k, t in sections(ds["extra"])]
    total = 0
    for key, title, doc in targets:
        if ids and key not in ids:
            continue
        found = designer_block(doc, key)
        rows = []
        for n, (t, sub) in enumerate(found[3], 1):
            m = reply_of(sub)
            if not m or m.group(1) == "待確認":
                rows.append(f"  {n}. {t}" + (f"\n     （上次待確認 {m.group(2)}：{m.group(3)}）" if m else ""))
        if rows:
            hint = KIND_HINT.get(key.split(":")[0] if ":" in key else ("D" if key.startswith("D-") else ("全站" if key == "全站" else "")), "")
            print(f"{key}｜{title}" + (f"（{hint}）" if hint else "") + "\n" + "\n".join(rows))
            total += len(rows)
    print(f"\n待處理 {total} 條。" + ("處理完每一條執行：python3 scripts/fill_apply.py --reply <對象> <序號> <已處理|不處理|待確認> \"<處理結果>\"，"
                                     "全部回報後執行 python3 scripts/sync.py" if total else ""))
    return 0


KIND_HINT = {
    "流程": "流程補充：改 flows/ 的流程圖與規格「流程頁面順序」",
    "區塊": "首頁區塊補充：改對應的規格章節",
    "全站": "整份文件補充：可能影響多頁，先查影響範圍",
    "D": "決策回答：用 decisions.py --apply 回填，再依決定改內容",
    "衝突": "衝突回覆：依回覆處理後用 conflicts.py 結案",
}


def cmd_reply(args: list[str]) -> int:
    """在第 n 條設計者補充下寫 AI 處理紀錄（取代舊的一行）。"""
    if len(args) < 4 or args[2] not in DESIGNER_STATES or not args[1].isdigit():
        print("用法：python3 scripts/fill_apply.py --reply <對象> <序號> <已處理|不處理|待確認> \"<處理結果>\"")
        return 2
    pid, n, state, body = args[0], int(args[1]), args[2], one_line(" ".join(args[3:]))
    if not body:
        print("錯誤｜請寫處理結果（改了什麼；不處理寫原因；待確認寫要問使用者的問題）")
        return 2
    doc = doc_for(docs(), pid)
    found = designer_block(doc, pid)
    if not found or not 1 <= n <= len(found[3]):
        print(f"錯誤｜{pid} 沒有第 {n} 條設計者補充（用 --todo 看序號）")
        return 1
    text, sub = found[3][n - 1]
    sub = [x for x in sub if not DESIGNER_REPLY_RE.match(x)] + [f"    - AI {state}（{datetime.date.today().isoformat()}）：{body}"]
    i = found[2] + 1 + sum(1 + len(s) for _, s in found[3][:n - 1])
    doc.lines[i:i + 1 + len(found[3][n - 1][1])] = [f"  - {text}", *sub]
    doc.dirty = True
    doc.save()
    print(f"已記錄｜{pid} 第 {n} 條「{text[:30]}」：AI {state}。全部回報後執行 python3 scripts/sync.py，燈箱就看得到。")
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


def main() -> int:
    args = sys.argv[1:]
    if "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    if "--todo" in args:
        return cmd_todo([a for a in args if not a.startswith("--")])
    if "--reply" in args:
        return cmd_reply(args[args.index("--reply") + 1:])
    dry = "--dry-run" in args
    src = next((Path(a).expanduser() for a in args if not a.startswith("--")), PENDING)
    try:
        data = load(src)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"錯誤｜讀不到 {src}：{e}")
        return 1
    if not data["notes"]:
        print("沒有待併入的設計者補充。")
        return 0
    ds = docs()
    merged, kept = [], {}
    for pid, item in data["notes"].items():
        new = [one_line(t) for t in item.get("notes") or [] if one_line(t)]
        before = [one_line(t) for t in item.get("before") or []]
        if re.fullmatch(ANY_ID, pid) and not designer_block(ds["spec"], pid):
            print(f"✗ {pid}：規格沒有這一頁，留在暫存檔。內容：{'／'.join(new)}")
            kept[pid] = item
            continue
        doc = doc_for(ds, pid)
        now = current(doc, pid)
        if now == new:
            print(f"- {pid}：規格已經是這個內容，略過")
            continue
        if now != before:
            print(f"✗ {pid}：編輯後規格的設計者補充又改過，沒有寫入（留在暫存檔，請使用者決定）\n"
                  f"    規格目前：{'／'.join(now) or '（空）'}\n    編輯內容：{'／'.join(new) or '（空）'}")
            kept[pid] = item
            continue
        src = [one_line(t) if t else None for t in item.get("from") or []]
        if len(src) != len(new):
            src = [t if t in before else None for t in new]
        rows = [f"\n    ~ {o} → {t}" if o and o != t else f"\n    + {t}" for t, o in zip(new, src) if o != t]
        rows += [f"\n    − {t}" for t in before if t not in src]
        print(f"✓ {pid}" + (f"｜{item['title']}" if item.get("title") else "") + f"（{item.get('at', '')}）" + "".join(rows))
        put_notes(doc, pid, new, item.get("title", ""))
        merged.append(pid)
    if dry:
        print("\n（--dry-run，不寫檔）")
        return 0
    for doc in ds.values():
        doc.save()
    save(PENDING, {"updated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M") if kept else "", "notes": kept})
    print(f"\n已併入 {len(merged)} 處：{'、'.join(merged) or '—'}" + (f"｜留在暫存檔 {len(kept)} 頁" if kept else ""))
    if merged:
        print("接著（AI）：python3 scripts/fill_apply.py --todo 列出待處理的補充，逐條依標準流程修改（先確認範圍），"
              "每條處理完用 --reply 寫處理結果（燈箱會顯示給使用者看），最後寫更新紀錄並執行 sync.py。")
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "sync.py")], cwd=ROOT, env=env, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    print("\n".join((r.stdout + r.stderr).strip().splitlines()[-4:]))
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
