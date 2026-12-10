"""上線對照：套用使用者決定「改 SA」的差異（compare.py apply 呼叫）。規範見 規範/上線對照.md 第 3 節。

能機械套用的自動改：SA 欄位規格與按鈕與導向表格的儲存格、列表欄位、頁面描述（screens/desc）、
示意圖上的欄位名稱文字；示意圖是 mockup.py 產生且沒手改過的，改頁面描述後重新產生。
刪除（欄位、按鈕、頁面）、彈窗、步驟與手改示意圖上的增減列為「要人工」，由 AI 依 修改專案.md 局部修改。
新頁面（網站有、規格沒有）以 --new 依系統畫面描摹並新增規格段落；整頁換成系統畫面用 --retrace（舊圖先備份）。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import compare as cp
import rebuild as rb
from _common import CONFIG, PAGE_RE, SPEC, _DIGITS, file_sha, read, screen_files, spec_sections, svg_texts

COMP_WORD = {"select": "下拉", "radio": "單選", "checkbox": "複選", "date": "日期", "file": "上傳", "textarea": "多行", "text": "輸入"}
DESC_TYPE = {"select": "select", "radio": "radio", "checkbox": "checkbox", "date": "date", "file": "file", "textarea": "textarea", "text": "text"}


# ---------- 規格 Markdown：頁面段落裡的表格 ----------

def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def row(cs: list[str]) -> str:
    return "| " + " | ".join(cs) + " |"


class Page:
    """一頁規格段落（行陣列），可以讀寫 SA 小節的表格。"""

    def __init__(self, lines: list[str], start: int, end: int):
        self.lines, self.start, self.end = lines, start, end

    def sub(self, title: str) -> tuple[int, int] | None:
        for i in range(self.start, self.end):
            if self.lines[i].startswith("#### ") and self.lines[i][5:].strip().startswith(title):
                j = next((k for k in range(i + 1, self.end) if self.lines[k].startswith(("#### ", "**畫面文字", "<a id="))), self.end)
                return i, j
        return None

    def table(self, title: str) -> tuple[list[str], list[int]] | None:
        """(表頭, 資料列的行號)。"""
        span = self.sub(title)
        if not span:
            return None
        rows = [k for k in range(span[0] + 1, span[1]) if self.lines[k].startswith("|")]
        if len(rows) < 2:
            return None
        return cells(self.lines[rows[0]]), rows[2:]

    def table_end(self, title: str) -> int:
        """表格最後一行的下一行（新增列插在這裡）。"""
        span = self.sub(title)
        last = max((k for k in range(span[0] + 1, span[1]) if self.lines[k].startswith("|")), default=span[0] + 1)
        return last + 1

    def insert(self, at: int, text: str) -> None:
        self.lines.insert(at, text)
        self.end += 1


def page_of(lines: list[str], pid: str) -> Page | None:
    anchor = f'<a id="{pid.lower()}"></a>'
    try:
        s = lines.index(anchor)
    except ValueError:
        return None
    e = next((k for k in range(s + 1, len(lines)) if lines[k].startswith(("<a id=", "## "))), len(lines))
    return Page(lines, s, e)


# ---------- 單一差異怎麼改 ----------

def field_row(pg: Page, d: dict):
    t = pg.table("明細｜欄位規格")
    if not t:
        return None
    head, rows = t
    for k in rows:
        cs = cells(pg.lines[k])
        rec = dict(zip(head, cs))
        if (d.get("code") and rec.get("編號") == d["code"]) or cp.nz(cp.strip_mark(rec.get("欄位", ""))) == cp.nz(d["field"]):
            return head, k, cs
    return None


def set_cell(pg: Page, k: int, head: list[str], cs: list[str], col: str, value: str) -> bool:
    if col not in head:
        return False
    cs = cs + [""] * (len(head) - len(cs))
    cs[head.index(col)] = value
    pg.lines[k] = row(cs)
    return True


def comp_text(d: dict) -> str:
    w = COMP_WORD.get(d.get("comp") or "text", "輸入")
    opts = [o for o in d.get("opts") or [] if o]
    return f"{w}：{'／'.join(opts)}" if opts and d.get("comp") in ("select", "radio", "checkbox") else w


def len_rule(old: str, n: str) -> str:
    if cp.LEN_RE.search(old or ""):
        return cp.LEN_RE.sub(f"最多 {n} 字", old, count=1)
    return f"{old}；最多 {n} 字" if old and old not in ("—", "-") else f"最多 {n} 字"


def sa_edit(pg: Page, x: dict) -> str:
    """改 SA 表格；回傳做了什麼（空字串＝沒改到）。"""
    d, kind = x.get("data") or {}, x["kind"]
    if kind in ("欄位名稱", "必填", "元件", "選項", "長度格式"):
        hit = field_row(pg, d)
        if not hit:
            return ""
        head, k, cs = hit
        rec = dict(zip(head, cs))
        if kind == "欄位名稱":
            return f"SA {rec.get('編號', '')} 欄位改為「{d['new_name']}」" if set_cell(pg, k, head, cs, "欄位", d["new_name"]) else ""
        if kind == "必填":
            v = "是" if d.get("req") else "否"
            return f"SA {rec.get('編號', '')} 必填改為「{v}」" if set_cell(pg, k, head, cs, "必填", v) else ""
        if kind in ("元件", "選項"):
            v = comp_text(d)
            return f"SA {rec.get('編號', '')} 元件改為「{v}」" if set_cell(pg, k, head, cs, "元件", v) else ""
        if kind == "長度格式" and d.get("len"):
            v = len_rule(rec.get("規則", ""), str(d["len"]))
            return f"SA {rec.get('編號', '')} 規則改為「{v}」" if set_cell(pg, k, head, cs, "規則", v) else ""
        return ""
    if kind == "欄位多了":
        t = pg.table("明細｜欄位規格")
        if not t:
            return ""
        head, rows = t
        codes = [int(m.group(1)) for k in rows for m in [re.match(r"F(\d+)", cells(pg.lines[k])[0])] if m]
        code = f"F{(max(codes) + 1 if codes else 1):02d}"
        vals = {"編號": code, "欄位": d["field"], "元件": comp_text(d), "必填": "是" if d.get("req") else "否", "預設值": "—",
                "規則": d.get("rule") or "—", "錯誤": "—"}
        pg.insert(pg.table_end("明細｜欄位規格"), row([vals.get(h, "—") for h in head]))
        return f"SA 欄位規格新增 {code}「{d['field']}」"
    if kind == "換頁目的" and d.get("new"):
        out = []
        t = pg.table("明細｜按鈕與導向")
        if t:
            head, rows = t
            for k in rows:
                cs = cells(pg.lines[k])
                rec = dict(zip(head, cs))
                if cp.nz(cp.strip_mark(rec.get("元件", ""))) == cp.nz(d["button"]) and "動作" in head:
                    act = rec["動作"]
                    for o in d.get("old", []):
                        act = re.sub(rf"\b{re.escape(o)}\b", d["new"], act)
                    if act != rec["動作"]:
                        set_cell(pg, k, head, cs, "動作", act)
                        out.append(f"SA 按鈕與導向「{d['button']}」改為 {d['new']}")
        for k in range(pg.start, pg.end):   # 開發說明「「按鈕」→ A06」的寫法
            for o in d.get("old", []):
                new = re.sub(rf"(「{re.escape(d['button'])}」\s*→\s*){re.escape(o)}\b", rf"\g<1>{d['new']}", pg.lines[k])
                if new != pg.lines[k]:
                    pg.lines[k] = new
                    out.append(f"開發說明「{d['button']}」→ {d['new']}")
        return "；".join(dict.fromkeys(out))
    if kind == "按鈕多了":
        t = pg.table("明細｜按鈕與導向")
        if not t:
            return ""
        head, rows = t
        vals = {"元件": d["button"], "條件": "—", "動作": f"前往 {d['to']}" if d.get("to") else "待確認（上線對照新增）"}
        pg.insert(pg.table_end("明細｜按鈕與導向"), row([vals.get(h, "—") for h in head]))
        return f"SA 按鈕與導向新增「{d['button']}」"
    if kind in ("表格欄位多了", "表格欄位少了"):
        span = pg.sub("明細｜欄位規格")
        if not span:
            return ""
        for k in range(span[0], span[1]):
            m = re.match(r"(\s*-\s*列表欄位[：:])(.+?)(（.*）)?\s*$", pg.lines[k])
            if m:
                pg.lines[k] = f"{m.group(1)}{'、'.join(d['cols'])}{m.group(3) or ''}"
                return f"SA 列表欄位改為「{'、'.join(d['cols'])}」"
        return ""
    return ""


def desc_edit(dj: dict, x: dict) -> str:
    d, kind = x.get("data") or {}, x["kind"]
    blocks = [b for r in dj.get("rows", []) for b in (r if isinstance(r, list) else [r]) if isinstance(b, dict)]
    forms = [b for b in blocks if isinstance(b.get("fields"), list)]
    def find():
        for b in forms:
            for f in b["fields"]:
                if isinstance(f, dict) and cp.nz(cp.strip_mark(f.get("label", ""))) == cp.nz(d.get("field", "")):
                    return b, f
        return None, None
    if kind in ("欄位名稱", "必填", "元件", "選項"):
        b, f = find()
        if not f:
            return ""
        req = f.get("label", "").rstrip().endswith(("*", "＊")) or f.get("required")
        name = cp.strip_mark(f["label"])
        if kind == "欄位名稱":
            name = d["new_name"]
        if kind == "必填":
            req = bool(d.get("req"))
        if kind in ("元件", "選項"):
            f["type"] = DESC_TYPE.get(d.get("comp") or "text", "text")
            if d.get("opts"):
                f["options"] = d["opts"]
        f["label"] = name + ("*" if req else "")
        f.pop("required", None)
        return "頁面描述"
    if kind == "欄位多了":
        if not forms:
            return ""
        f = {"label": d["field"] + ("*" if d.get("req") else ""), "type": DESC_TYPE.get(d.get("comp") or "text", "text")}
        if d.get("opts"):
            f["options"] = d["opts"]
        forms[0]["fields"].append(f)
        return "頁面描述"
    if kind == "欄位少了":
        b, f = find()
        if f:
            b["fields"].remove(f)
            return "頁面描述"
        return ""
    if kind == "換頁目的" and d.get("new"):
        hit = False
        def walk(o):
            nonlocal hit
            if isinstance(o, dict):
                if cp.nz(o.get("label", "")) == cp.nz(d["button"]) and o.get("to") in d.get("old", []):
                    o["to"] = d["new"]; hit = True
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(dj)
        return "頁面描述" if hit else ""
    if kind == "按鈕多了":
        acts = [b for b in blocks if b.get("type") == "actions"]
        if not acts:
            return ""
        acts[0].setdefault("buttons", []).append({"label": d["button"], "to": d["to"]} if d.get("to") else d["button"])
        return "頁面描述"
    if kind in ("表格欄位多了", "表格欄位少了"):
        tb = [b for b in blocks if b.get("type") == "table"]
        if tb:
            tb[0]["columns"] = list(d["cols"])
            return "頁面描述"
    if kind == "每列操作":
        tb = [b for b in blocks if b.get("type") == "table"]
        if tb:
            tb[0]["row_actions"] = list(d["actions"])
            return "頁面描述"
    return ""


def svg_rename(path: Path, old: str, new: str) -> bool:
    text = path.read_text(encoding="utf-8")
    o, n = html.escape(old, quote=False), html.escape(new, quote=False)
    pat = re.compile(rf"(<(text|tspan)\b[^>]*>)(\s*){re.escape(o)}(\s*[*＊]?\s*)(</\2>)")
    out, k = pat.subn(lambda m: f"{m.group(1)}{m.group(3)}{n}{m.group(4)}{m.group(5)}", text)
    if k:
        path.write_text(out, encoding="utf-8")
    return bool(k)


MANUAL = {
    "欄位少了": "刪掉 SA 欄位規格該列與引用它的驗收條件、錯誤碼；示意圖拿掉該欄位",
    "按鈕少了": "刪掉 SA 按鈕與導向該列；示意圖拿掉該按鈕；流程有這一步時一併調整",
    "彈窗": "在 SA 明細｜畫面狀態補一列（或刪掉規格裡的彈窗）；需要畫面時請使用者操作到彈窗後 rebuild.py snap",
    "步驟": "在 SA 摘要或畫面狀態寫明步驟；示意圖補步驟列",
    "頁面少了": "依 修改專案.md 刪除頁面（規格段落、示意圖、網站地圖按鈕、流程、架構），先用 impact.py 查影響",
}
NEW_TODO = "歸入業務模組（規格「系統架構 › 業務模組」與功能架構圖）、整理網站地圖節點、需要時加進流程、補手機版"
VISUAL = {"欄位多了": "加上欄位", "按鈕多了": "加上按鈕", "必填": "改必填標記", "元件": "改元件樣式", "選項": "改選項文字",
          "表格欄位多了": "加表格欄位", "表格欄位少了": "拿掉表格欄位", "每列操作": "改每列操作", "換頁目的": ""}


# ---------- 指令 ----------

def svg_mode(pid: str) -> tuple[str, Path | None, dict]:
    """mockup：mockup.py 產生、沒手改（改頁面描述後可重新產生）；traced：網站重建描摹；hand：手改過或沒有頁面描述。"""
    svg = screen_files().get(pid)
    path = rb.DESC / f"{pid}.json"
    dj = {}
    if path.exists():
        try:
            dj = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            dj = {}
    if not svg:
        return "none", None, dj
    if dj and not dj.get("rebuild") and dj.get("_sha") == file_sha(svg):
        return "mockup", svg, dj
    if dj.get("rebuild") and dj.get("_sha") == file_sha(svg):
        return "traced", svg, dj
    return "hand", svg, dj


MODE_TEXT = {"mockup": "示意圖是 mockup 初稿、沒手改：改頁面描述後重新產生", "traced": "示意圖是網站描摹：只改文字，增減要人工或 --retrace",
             "hand": "示意圖手改過：只改欄位名稱文字，其他要人工", "none": "沒有示意圖"}


def todo_items(key: str, only: set | None) -> tuple[dict, list[dict]]:
    data = cp.load_diff(key)
    items = [v for v in data.get("items", {}).values()
             if not v.get("gone") and cp.decided(v) == "改 SA" and not (v.get("decision") or {}).get("applied")
             and (not only or v["code"] in only)]
    return data, sorted(items, key=lambda v: (v["kind"] in ("頁面多了", "頁面少了"), v["page"], v["code"]))


def next_id(prefix: str, used: set[str]) -> str:
    n = 1
    while f"{prefix}{n:0{_DIGITS}d}" in used:
        n += 1
    return f"{prefix}{n:0{_DIGITS}d}"


def run(a) -> int:
    site = rb.site_of(a.site)
    if not rb.is_compare(site):
        print(f"錯誤｜站台 {a.site} 不是上線對照用（add 時沒加 --compare）")
        return 1
    only = {c.strip().upper() for c in (a.only or "").split(",") if c.strip()} or None
    if a.retrace:
        return retrace(a, site)
    data, items = todo_items(a.site, only)
    if not items:
        print("沒有要套用的「改 SA」（compare.py decide 記錄決定後再執行）")
        return 0
    st = rb.load_state(a.site)
    num = {p["url"]: i for i, p in enumerate(st["pages"], 1)}
    secs = {s.heading.split("｜", 1)[0].strip(): s for s in spec_sections()}
    lines = read(SPEC).split("\n")
    by: dict[str, list] = {}
    for x in items:
        if x["kind"] not in ("頁面多了", "頁面少了"):
            by.setdefault(x["page"], []).append(x)
    report, auto_n, manual_n, changed_pages = [], 0, 0, []
    new_pages = [x for x in items if x["kind"] == "頁面多了"]
    for pid, xs in by.items():
        if not PAGE_RE.match(pid) or pid not in secs:
            continue
        pg = page_of(lines, pid)
        mode, svg, dj = svg_mode(pid)
        retraced = dj.get("rebuild", {}).get("site") == a.site
        report.append(f"{pid} {secs[pid].heading.split('｜', 1)[-1][:14]}（{MODE_TEXT['traced' if retraced else mode] if not retraced else '已整頁換成系統畫面：示意圖與頁面描述不用再改'}）")
        desc_dirty = False
        for x in xs:
            did, todo = [], []
            if x["kind"] in MANUAL:
                todo.append(MANUAL[x["kind"]])
            else:
                r = sa_edit(pg, x) if pg else ""
                if r:
                    did.append(r)
                elif x.get("src", "").startswith("SA"):
                    todo.append("SA 表格找不到對應的列，請手動修改")
                r2 = ""
                if dj and not retraced:
                    r2 = desc_edit(dj, x)
                    if r2:
                        did.append(r2)
                        desc_dirty = True
                if not retraced and svg:
                    if x["kind"] == "欄位名稱" and mode != "mockup":
                        if a.write and svg_rename(svg, x["data"]["field"], x["data"]["new_name"]):
                            did.append("示意圖文字")
                        elif not a.write and x["data"]["field"] in " ".join(svg_texts(svg)):
                            did.append("示意圖文字")
                        else:
                            todo.append(f"示意圖找不到文字「{x['data']['field']}」，請手動改")
                    elif mode == "mockup" and (x["kind"] in VISUAL or x["kind"] == "欄位名稱") and r2:
                        did.append("重新產生示意圖")
                    elif VISUAL.get(x["kind"]):
                        todo.append(f"示意圖{VISUAL[x['kind']]}（或 apply --retrace {pid} 整頁換成系統畫面）")
            auto_n += bool(did)
            manual_n += bool(todo)
            what = x["site"] if x["kind"] == "頁面多了" else x["item"]
            report.append(f"  {x['code']} {x['kind']}「{what[:20]}」：" + "；".join(dict.fromkeys(did))
                          + (("｜" if did else "") + "要人工：" + "；".join(todo) if todo else ""))
            if a.write:
                dec = x["decision"]
                if did:
                    dec["applied"] = rb.TODAY
                if todo:
                    dec["todo"] = "；".join(todo)
        if a.write:
            if desc_dirty:
                path = rb.DESC / f"{pid}.json"
                path.write_text(json.dumps(dj, ensure_ascii=False, indent=1), encoding="utf-8")
                if mode == "mockup":
                    r = subprocess.run([sys.executable, str(Path(__file__).parent / "mockup.py"), str(path), "--force"],
                                       cwd=rb.ROOT, capture_output=True, text=True, encoding="utf-8")
                    if r.returncode:
                        report.append(f"  ！重新產生示意圖失敗：{(r.stdout + r.stderr).strip()[-200:]}")
            changed_pages.append(pid)
    for x in [x for x in items if x["kind"] == "頁面少了"]:
        report.append(f"{x['page']} 頁面少了（{x['code']}）：要人工：{MANUAL['頁面少了']}")
        manual_n += 1
        if a.write:
            x["decision"]["todo"] = MANUAL["頁面少了"]
    # 新頁面
    plan_new = []
    if new_pages:
        used = rb.used_ids()
        mp = cp.load_map(a.site).get("pages", {})
        names, _ = cp.page_names(a.site, st, cp.site_pages(a.site, st))
        for x in new_pages:
            u = x["item"]
            p = next((q for q in st["pages"] if q["url"] == u), None)
            if not p:
                continue
            region = rb.site_region(site, u)
            pid = p.get("id") or next_id(region.get("prefix", "A"), used)
            used.add(pid)
            name = rb.safe_name((names.get(u) or [p.get("title", "")])[0]) or pid
            plan_new.append((x, p, pid, name))
        report.append("新頁面（網站有、規格沒有，決定改 SA）：" + "、".join(f"{x['code']} #{num.get(p['url'])} → {pid} {name}" for x, p, pid, name in plan_new)
                      + ("" if a.new else f"｜加 --new 才會產生（依系統畫面描摹示意圖、新增規格段落與網站地圖按鈕）"))
    print(f"■ {a.site} 套用改 SA｜{'已套用' if a.write else '預覽'} {len(items)} 條：自動 {auto_n} 條、要人工 {manual_n} 條" + (f"、新頁面 {len(plan_new)} 頁" if plan_new else ""))
    print("\n".join(report))
    if not a.write:
        ids = sorted({x["page"] for x in items if PAGE_RE.match(x["page"])})
        print(f"→ 先回報影響範圍（修改專案.md 標準流程第 1–2 步）：python3 scripts/impact.py {' '.join(ids) or '<ID>'}；"
              f"使用者同意後 compare.py apply {a.site} --write" + (" --new" if plan_new else ""))
        return 0
    lines_out = "\n".join(lines)
    if new_pages and a.new and plan_new:
        for x, p, pid, name in plan_new:
            p["id"], p["name"] = pid, name
        rb.save_state(a.site, st)
        SPEC.write_text(lines_out, encoding="utf-8")
        rb.cmd_build(argparse.Namespace(site=a.site, mobile=False, dry_run=False, no_mobile=True, nested=True,
                                        only={p["url"] for _, p, _, _ in plan_new}, force=set()))
        lines_out = read(SPEC)
        mp = cp.load_map(a.site)
        for x, p, pid, name in plan_new:
            mp.setdefault("pages", {})[p["url"]] = {"id": pid, "level": "確認", "confirmed": True, "added": rb.TODAY}
            x["decision"]["applied"] = rb.TODAY
            x["decision"]["todo"] = NEW_TODO
            changed_pages.append(pid)
        cp.save_map(a.site, mp)
        print(f"新頁面要人工：{NEW_TODO}（check.py 會提醒）")
    codes = [x["code"] for x in items if (x.get("decision") or {}).get("applied")]
    if codes:
        lines_out = changelog(lines_out, a.site, codes, sorted(set(changed_pages)),
                              [x["code"] for x in items if (x.get("decision") or {}).get("todo")])
    SPEC.write_text(lines_out, encoding="utf-8")
    cp.save_diff(a.site, data)
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "sync.py")], cwd=rb.ROOT, capture_output=True, text=True, encoding="utf-8")
    tail = [ln for ln in (r.stdout + r.stderr).strip().splitlines() if ln.strip()][-4:]
    print("sync.py：\n  " + "\n  ".join(tail))
    print(f"→ 要人工的依 修改專案.md 局部修改，改完 compare.py diff {a.site} 確認差異消失；手機版示意圖有的話一併檢查")
    return 0


def changelog(text: str, key: str, codes: list[str], pages: list[str], todo: list[str]) -> str:
    line = (f"- {rb.TODAY}：上線對照（{key}）套用使用者決定「改 SA」的差異 {'、'.join(codes)}，以系統為準修改 {'、'.join(pages) or '—'}"
            + (f"；要人工處理 {'、'.join(todo)}" if todo else "") + "（差異清單見 重建/" + key + "/差異清單.md）。")
    m = re.search(r"^## 更新紀錄\s*\n\n?", text, re.M)
    if not m:
        return text.rstrip("\n") + "\n\n## 更新紀錄\n\n" + line + "\n"
    return text[:m.end()] + line + "\n" + text[m.end():]


def retrace(a, site: dict) -> int:
    """整頁換成系統畫面：舊示意圖與頁面描述先備份，再依對照用站台的擷取重新描摹（規格段落不動）。"""
    pid = a.retrace.upper()
    mp = cp.load_map(a.site).get("pages", {})
    url = next((u for u, v in mp.items() if v.get("id") == pid and (v.get("confirmed") or v.get("level") == "高")), None)
    if not url:
        print(f"錯誤｜{pid} 沒有已確認的頁面對應（compare.py match {a.site}）")
        return 1
    secs = {s.heading.split("｜", 1)[0].strip(): s for s in spec_sections()}
    if pid not in secs:
        print(f"錯誤｜規格沒有 {pid}")
        return 1
    name = secs[pid].heading.split("｜", 1)[1].strip()
    old = screen_files().get(pid)
    if not a.write:
        print(f"預覽｜{pid} {name} 的示意圖會換成系統畫面（{url}）的描摹；舊示意圖" + ("與頁面描述" if (rb.DESC / f'{pid}.json').exists() else "")
              + f"先備份到 重建/{a.site}/_備份/。規格段落不動。使用者同意後 compare.py apply {a.site} --retrace {pid} --write")
        return 0
    bak = rb.WORK / a.site / "_備份" / rb.TODAY
    bak.mkdir(parents=True, exist_ok=True)
    for f in [old, rb.DESC / f"{pid}.json"]:
        if f and f.exists():
            shutil.copy2(f, bak / f.name)
    st = rb.load_state(a.site)
    p = next(q for q in st["pages"] if q["url"] == url)
    p["id"], p["name"] = pid, rb.safe_name(name)
    rb.save_state(a.site, st)
    rb.cmd_build(argparse.Namespace(site=a.site, mobile=False, dry_run=False, no_mobile=True, nested=True, only={url}, force={pid}))
    data = cp.load_diff(a.site)   # 只剩示意圖要改的人工待辦：整頁換成系統畫面後就完成了
    done = []
    for v in data.get("items", {}).values():
        d = v.get("decision") or {}
        if v["page"] == pid and d.get("todo", "").startswith("示意圖") and not d.get("done"):
            d["done"] = rb.TODAY
            done.append(v["code"])
    if done:
        cp.save_diff(a.site, data)
        print(f"人工待辦已完成（示意圖已換成系統畫面）：{'、'.join(done)}")
    text = changelog(read(SPEC), a.site, [], [pid], [])
    text = text.replace(f"套用使用者決定「改 SA」的差異 ，以系統為準修改 {pid}",
                        f"把 {pid} 的示意圖整頁換成系統畫面的描摹（舊圖備份在 重建/{a.site}/_備份/{rb.TODAY}/）", 1)
    SPEC.write_text(text, encoding="utf-8")
    print(f"已把 {pid} 示意圖換成系統畫面（舊檔備份：重建/{a.site}/_備份/{rb.TODAY}/）；SA 表格的差異另用 compare.py apply {a.site} --write 套用")
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "sync.py")], cwd=rb.ROOT, capture_output=True, text=True, encoding="utf-8")
    tail = [ln for ln in (r.stdout + r.stderr).strip().splitlines() if ln.strip()][-3:]
    print("sync.py：\n  " + "\n  ".join(tail))
    return 0
