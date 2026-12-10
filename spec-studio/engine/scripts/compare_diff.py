"""上線對照：差異比對（diff）與逐條決定（decide）（由 compare.py 拆出；指令仍用 compare.py）"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import unicodedata
from urllib.parse import urlparse

import rebuild as rb
from _common import CONFIG, PAGE_RE, expected_region, read, screen_files, spec_sections, svg_texts
from compare_match import *  # noqa: F401,F403


# ---------- 差異比對 ----------

KINDS = ["頁面多了", "頁面少了", "欄位少了", "欄位多了", "欄位名稱", "必填", "元件", "選項", "長度格式",
         "按鈕少了", "按鈕多了", "換頁目的", "表格欄位少了", "表格欄位多了", "每列操作", "彈窗", "步驟"]
COMP = [("下拉", "select"), ("單選", "radio"), ("複選", "checkbox"), ("勾選", "checkbox"), ("日期", "date"), ("上傳", "file"),
        ("檔案", "file"), ("多行", "textarea"), ("唯讀", "readonly"), ("顯示", "readonly")]
COMP_NAME = {"select": "下拉", "radio": "單選", "checkbox": "複選", "date": "日期", "file": "上傳", "textarea": "多行", "text": "輸入"}
LEN_RE = re.compile(r"(?:最多|上限|不超過|至多|最長)\s*(\d+)\s*(?:個)?(?:字|碼|字元)|(\d+)\s*(?:個)?(?:字|碼|字元)以內|(\d+)\s*[~～-]\s*(\d+)\s*(?:個)?(?:字|碼|字元)")
PAGE_IN = None


def strip_mark(s: str) -> str:
    return re.sub(r"[\s　]*[↗→›»>＞]+\s*$", "", (s or "").strip()).rstrip("*＊").strip()


def spec_req(v: str):
    v = (v or "").strip()
    if re.match(r"^(是|必填|y|yes|✓|v|●)$", v, re.I):
        return True
    if re.match(r"^(否|選填|非必填|n|no|—|-|－|)$", v, re.I):
        return False
    return None   # 擇一、條件式：不比


def spec_comp(v: str) -> str:
    for word, t in COMP:
        if word in (v or ""):
            return t
    return "text" if re.search(r"輸入|文字|數字|密碼|Email|電話", v or "", re.I) else ""


def spec_options(v: str) -> list[str]:
    m = re.search(r"[：:](.+)", v or "")
    if not m:
        return []
    body = re.sub(r"[（(][^）)]*[）)]", "", m.group(1))
    opts = [x.strip() for x in re.split(r"[／/、，,]", body) if x.strip()]
    return opts if len(opts) >= 2 and all(len(x) <= 15 for x in opts) else []


def spec_len(v: str) -> str:
    m = LEN_RE.search(v or "")
    if not m:
        return ""
    return m.group(4) or m.group(1) or m.group(2) or ""


def site_kind(f: dict) -> str:
    t = f.get("type", "text")
    return t if t in COMP_NAME else ("textarea" if t == "textarea" else "text")


def spec_detail(pid: str, sec, notes: dict) -> dict:
    """規格這一頁：欄位、按鈕與換頁目的、表格欄位、每列操作、彈窗、全部文字（判斷「規格某處有寫」）。"""
    from export_sa import sa_sections
    global PAGE_IN
    if PAGE_IN is None:
        from _common import PAGE_ID
        PAGE_IN = re.compile(PAGE_ID)
    sa = sa_sections((notes.get(pid) or {}).get("sa"))
    d = {"fields": [], "buttons": {}, "columns": [], "actions": [], "modals": [], "src": {}}
    rows = (sa.get("明細｜欄位規格") or {}).get("rows", [])
    for r in rows:
        name = strip_mark(r.get("欄位", ""))
        if name and name not in ("—", "-"):
            d["fields"].append({"name": name, "req": spec_req(r.get("必填", "")), "comp": spec_comp(r.get("元件", "")),
                                "opts": spec_options(r.get("元件", "")), "len": spec_len(r.get("規則", "") + " " + r.get("元件", "")),
                                "src": f"SA 欄位規格 {r.get('編號', '')}".strip()})
    for it in (sa.get("明細｜欄位規格") or {}).get("items", []):
        m = re.match(r"\s*列表欄位[：:](.+)", it)
        if m:
            d["columns"] += [strip_mark(re.sub(r"[（(][^）)]*[）)]", "", x)) for x in re.split(r"[、，,／/]", m.group(1)) if x.strip()]
            d["src"]["columns"] = "SA 欄位規格（列表欄位）"
    for r in (sa.get("明細｜按鈕與導向") or {}).get("rows", []):
        comp = r.get("元件", "")
        names = [comp] + ([x for x in re.split(r"[、，／/]", comp.split("：", 1)[1])] if "：" in comp else [])
        to = set(PAGE_IN.findall(r.get("動作", "")))
        for n in names:
            n = strip_mark(n)
            if n:
                d["buttons"].setdefault(n, {"to": set(), "src": "SA 按鈕與導向"})["to"] |= to
    desc = rb.DESC / f"{pid}.json"
    dj = {}
    if desc.exists():
        try:
            dj = json.loads(desc.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            dj = {}
    for row in dj.get("rows", []):
        for blk in row if isinstance(row, list) else [row]:
            if not isinstance(blk, dict):
                continue
            if not rows:
                for f in blk.get("fields", []):
                    if isinstance(f, dict) and f.get("label"):
                        lab = f["label"]
                        d["fields"].append({"name": strip_mark(lab), "req": True if lab.rstrip().endswith(("*", "＊")) or f.get("required") else None,
                                            "comp": {"select": "select", "radio": "radio", "checkbox": "checkbox", "date": "date",
                                                     "file": "file", "textarea": "textarea"}.get(f.get("type", ""), ""),
                                            "opts": f.get("options", []) if isinstance(f.get("options"), list) else [], "len": "",
                                            "src": "頁面描述"})
            for b in blk.get("buttons", []):
                lab, to = (b, None) if isinstance(b, str) else (b.get("label", ""), b.get("to"))
                if strip_mark(lab):
                    e = d["buttons"].setdefault(strip_mark(lab), {"to": set(), "src": "頁面描述"})
                    if to:
                        e["to"].add(to)
            if blk.get("columns") and "columns" not in d["src"]:
                d["columns"] += [c for c in blk["columns"] if isinstance(c, str)]
                d["src"]["columns"] = "頁面描述"
            d["actions"] += [a for a in blk.get("row_actions", []) if isinstance(a, str)]
    meta = dj.get("rebuild") or {}
    for l in (dj.get("links") or []) + (meta.get("links") or []):
        if isinstance(l, dict) and l.get("label"):
            e = d["buttons"].setdefault(strip_mark(l["label"]), {"to": set(), "src": "頁面描述", "link": True})
            if l.get("to"):
                e["to"].add(l["to"])
    d["modals"] = [re.split(r"[（(：]", m)[0].strip() for m in (meta.get("hidden") or {}).get("modals", []) if "個欄位" in m]   # 只比有欄位的彈窗
    texts = list(sec.text_list)
    files = screen_files()
    if pid in files:
        try:
            texts += svg_texts(files[pid])
        except Exception:
            pass
    body = "\n".join(ln for ln in sec.body.split("\n")   # 規格範本的標題、引言不算（「明細｜畫面狀態」裡的「狀態」）
                     if not re.match(r"\s*(#|>|\*\*SA 規格|<a id=|- (區域|SVG 畫面原稿|手機版示意圖|開發說明)[：（])", ln))
    d["corpus"] = (nz("\n".join(texts)), nz(body))
    d["has_fields"] = bool(rows) or any(f["src"] == "頁面描述" for f in d["fields"])
    return d


def site_detail(key: str, st: dict, p: dict, cap: dict, common: set, edges: list) -> dict:
    sem = cap.get("sem", {})
    fields = []
    for f in sem.get("fields", []):
        name = strip_mark(f.get("label") or f.get("group") or f.get("placeholder") or f.get("name") or "")
        if name and f.get("type") not in ("hidden", "submit", "button"):
            alts = [x for x in (f.get("name"), f.get("placeholder"), f.get("group"), f.get("label")) if x]
            fields.append({"name": name, "alts": alts, "req": bool(f.get("required")), "comp": site_kind(f),
                           "opts": f.get("options", []), "len": (f.get("rules") or {}).get("maxlength", ""),
                           "rule": rb.rule_text(f.get("rules"))})
    links = [(t, dst) for src, t, dst, *_ in edges if src == p["url"] and t]
    texts = [e[5] for e in cap.get("els", []) if e and e[0] == "t" and len(e) > 5 and isinstance(e[5], str)]
    return {"fields": fields, "buttons": [strip_mark(b) for b in sem.get("buttons", []) if b not in common and strip_mark(b)],
            "links": links, "columns": [c for t in sem.get("tables", []) for c in t.get("columns", [])],
            "actions": [a for t in sem.get("tables", []) for a in t.get("actions", [])],
            "modals": [re.split(r"[（(：]", m)[0].strip() for m in (sem.get("hidden") or {}).get("modals", []) if "個欄位" in m],
            "steps": [x for x in ((sem.get("steps") or {}).get("items") or [])],
            "corpus": nz(" ".join(texts + [sem.get("title", "")] + [x for _, x in sem.get("h", [])] + [b for b in sem.get("buttons", [])]))}


def pair(a: list[dict], b: list[dict], th: float = 0.6) -> tuple[list, list, list]:
    """欄位一對一配對（名稱相同或相近）：回傳 (配對, 只在 a, 只在 b)。"""
    sim = lambda x, y: max(name_sim(u, v) for u in [x["name"]] + x.get("alts", []) for v in [y["name"]] + y.get("alts", []))
    cand = sorted(((sim(x, y), i, j) for i, x in enumerate(a) for j, y in enumerate(b)), reverse=True)
    ua, ub, pairs = set(), set(), []
    for sc, i, j in cand:
        if sc < th or i in ua or j in ub:
            continue
        ua.add(i); ub.add(j); pairs.append((a[i], b[j]))
    return pairs, [x for i, x in enumerate(a) if i not in ua], [y for j, y in enumerate(b) if j not in ub]


def in_corpus(text: str, corpus) -> bool:
    """規格（或網站）某處有這段文字：畫面上的文字任何長度都算；規格內文只認 4 個字以上（「狀態」這種短字到處都有）。"""
    t = nz(text)
    if not t:
        return False
    if isinstance(corpus, tuple):
        return t in corpus[0] or (len(t) >= 4 and t in corpus[1])
    return t in corpus


def page_diffs(pid: str, sp: dict, me: dict, ids: dict) -> list[dict]:
    out = []
    add = lambda kind, item, spec, site, src="", **data: out.append({"page": pid, "kind": kind, "item": item, "spec": spec, "site": site, "src": src,
                                                                    **({"data": data} if data else {})})   # data：套用「改 SA」用的系統實際值
    fd = lambda x, y: {"field": x["name"] if x else y["name"], "new_name": y["name"] if y else "", "req": y["req"] if y else None,
                       "comp": y["comp"] if y else "", "opts": [o for o in (y or {}).get("opts", [])], "len": (y or {}).get("len", ""),
                       "rule": (y or {}).get("rule", ""), "code": ((x or {}).get("src") or "").rsplit(" ", 1)[-1] if x else ""}
    req_t = lambda v: "必填" if v else ("選填" if v is False else "未寫")
    # 欄位
    pairs, only_spec, only_site = pair(sp["fields"], me["fields"])
    for x, y in pairs:
        if nz(x["name"]) != nz(y["name"]) and nz(x["name"]) not in {nz(v) for v in y.get("alts", [])}:
            add("欄位名稱", x["name"], x["name"], y["name"], x["src"], **fd(x, y))
        if x["req"] is not None and x["req"] != y["req"] and not (y["comp"] == "select" and x["req"]):   # 下拉選單本來就一定有值
            add("必填", x["name"], req_t(x["req"]), req_t(y["req"]), x["src"], **fd(x, y))
        if x["comp"] and x["comp"] != "readonly" and y["comp"] and x["comp"] != y["comp"]:
            add("元件", x["name"], COMP_NAME.get(x["comp"], x["comp"]), COMP_NAME.get(y["comp"], y["comp"]), x["src"], **fd(x, y))
        if x["opts"] and y["opts"] and y["comp"] in ("select", "radio", "checkbox"):
            hint = lambda o: re.match(r"^\s*(請選擇|請選取|--|－－|不限定|全部|select|choose)", o or "", re.I)
            xo, yo2 = [o for o in x["opts"] if not hint(o)], [o for o in y["opts"] if not hint(o)]
            so, yo = {nz(o) for o in xo}, {nz(o) for o in yo2}
            miss, extra = [o for o in xo if nz(o) not in yo], [o for o in yo2 if nz(o) not in so]
            if miss or extra:
                add("選項", x["name"], "／".join(xo[:8]), "／".join(yo2[:8]), x["src"], **dict(fd(x, y), opts=yo2))
        if x["len"] and y["len"] and str(x["len"]) != str(y["len"]):
            add("長度格式", x["name"], f"最多 {x['len']} 字", f"最多 {y['len']} 字", x["src"], **fd(x, y))
    for x in only_spec:
        if x["comp"] != "readonly" and not in_corpus(x["name"], me["corpus"]):
            add("欄位少了", x["name"], f"{x['name']}（{req_t(x['req'])}）", "—", x["src"], **fd(x, None))
    for y in only_site:
        if not in_corpus(y["name"], sp["corpus"]):
            add("欄位多了", y["name"], "—", f"{y['name']}（{req_t(y['req'])}" + (f"，{y['rule']}" if y.get("rule") else "") + "）", **fd(None, y))
    # 按鈕與換頁
    mine = {nz(b) for b in me["buttons"]} | {nz(t) for t, _ in me["links"]}
    for name, b in sp["buttons"].items():
        if len(nz(name)) > 12 or GENERIC.match(name) and not b["to"]:
            continue
        if nz(name) not in mine and not in_corpus(name, me["corpus"]):
            add("按鈕少了", name, name + (f"（→ {'、'.join(sorted(b['to']))}）" if b["to"] else ""), "—", b["src"], button=name)
    spec_btn = {nz(n): b for n, b in sp["buttons"].items()}
    for bname in dict.fromkeys(me["buttons"]):
        if nz(bname) not in spec_btn and not in_corpus(bname, sp["corpus"]) and not GENERIC.match(bname):
            add("按鈕多了", bname, "—", bname, button=bname, to=next((ids.get(d) for t2, d in me["links"] if nz(t2) == nz(bname) and ids.get(d)), ""))
    seen = set()
    for t, dst in me["links"]:
        b = spec_btn.get(nz(t))
        if not b or not b["to"] or nz(t) in seen:
            continue
        seen.add(nz(t))
        got = ids.get(dst)
        if got not in b["to"]:
            add("換頁目的", t, f"「{t}」→ {'、'.join(sorted(b['to']))}", f"「{t}」→ " + (got or ids.get('#' + dst, '規格沒有的頁面')), b["src"],
                button=t, old=sorted(b["to"]), new=got or "")
    # 表格
    if sp["columns"] and me["columns"]:
        sc, mc = {nz(c) for c in sp["columns"]}, {nz(c) for c in me["columns"]}
        for c in sp["columns"]:
            if nz(c) not in mc:
                add("表格欄位少了", c, c, "—", sp["src"].get("columns", ""), col=c, cols=list(me["columns"]))
        for c in me["columns"]:
            if nz(c) not in sc and not in_corpus(c, sp["corpus"]):
                add("表格欄位多了", c, "—", c, col=c, cols=list(me["columns"]))
    elif me["columns"] and not sp["columns"]:
        for c in me["columns"]:
            if not in_corpus(c, sp["corpus"]):
                add("表格欄位多了", c, "—", c, col=c, cols=list(me["columns"]))
    if sp["actions"] or me["actions"]:
        sa_, ma = {nz(x) for x in sp["actions"]}, {nz(x) for x in me["actions"]}
        for x in sp["actions"]:
            if nz(x) not in ma and not in_corpus(x, me["corpus"]):
                add("每列操作", x, x, "—", "頁面描述", action=x, actions=list(me["actions"]))
        for x in me["actions"]:
            if nz(x) not in sa_ and not in_corpus(x, sp["corpus"]):
                add("每列操作", x, "—", x, action=x, actions=list(me["actions"]))
    # 彈窗、步驟
    for m in me["modals"]:
        if m and not in_corpus(m, sp["corpus"]) and nz(m) not in {nz(x) for x in sp["modals"]}:
            add("彈窗", m, "—", f"彈窗「{m}」")
    for m in sp["modals"]:
        if m and nz(m) not in {nz(x) for x in me["modals"]} and not in_corpus(m, me["corpus"]):
            add("彈窗", m, f"彈窗「{m}」", "—", "頁面描述")
    for x in me["steps"]:
        if not in_corpus(re.sub(r"^\s*(step\s*)?\d+\s*", "", x, flags=re.I), sp["corpus"]):
            add("步驟", x, "—", "步驟：" + "→".join(me["steps"][:6]))
            break
    return out


def diff_path(key: str):
    return rb.WORK / key / "差異.json"


def cmd_diff(a) -> int:
    import dev_notes
    site = rb.site_of(a.site)
    if not rb.is_compare(site):
        print(f"錯誤｜站台 {a.site} 不是上線對照用（add 時沒加 --compare）")
        return 1
    st = rb.load_state(a.site)
    mp = load_map(a.site).get("pages")
    if not mp:
        print(f"錯誤｜還沒有頁面對應：先執行 compare.py match {a.site}，使用者確認後再比差異")
        return 1
    num = {p["url"]: i for i, p in enumerate(st["pages"], 1)}
    pages = site_pages(a.site, st)
    caps = {p["url"]: c for _, p, c in pages}
    edges = rb.link_graph(a.site, st, caps, every_text=True)
    common = rb.site_buttons(caps.values())
    secs = {s.heading.split("｜", 1)[0].strip(): s for s in spec_sections()}
    spec = spec_pages()
    notes = dev_notes.parse()
    ok = {u: v["id"] for u, v in mp.items() if v.get("id") and (v.get("confirmed") or v.get("level") == "高")}
    pending = [u for u, v in mp.items() if v.get("id") and u not in ok]
    ids = dict(ok)
    ids.update({"#" + u: f"規格沒有的頁面 #{num.get(u, '?')}" for u, v in mp.items() if not v.get("id")})
    items = []
    checked = {pid for u, pid in ok.items() if u in caps and pid in secs}   # 這次真的有比到的頁面
    for u, pid in ok.items():
        if u in caps and pid in secs:
            sp = spec_detail(pid, secs[pid], notes)
            items += [dict(x, at=f"#{num[u]}") for x in page_diffs(pid, sp, site_detail(a.site, st, next(p for _, p, _ in pages if p["url"] == u), caps[u], common, edges), ids)]
    regions = {rb.site_region(site, p["url"])["name"] for _, p, _ in pages}
    core = rb.title_core([p.get("title", "") for _, p, _ in pages])
    for u, v in mp.items():
        if not v.get("id") and not v.get("skip") and u in num:
            items.append({"page": f"#{num[u]}", "kind": "頁面多了", "item": u, "spec": "—",
                          "site": f"{core(st['pages'][num[u] - 1].get('title') or '')[:16]}（{urlparse(u).path[:30]}）", "src": "", "at": f"#{num[u]}"})
    mapped = {v["id"] for v in mp.values() if v.get("id")}
    for pid, sp in spec.items():
        if pid not in mapped and sp["region"] in regions:
            items.append({"page": pid, "kind": "頁面少了", "item": pid, "spec": f"{pid} {sp['name']}", "site": "—", "src": "規格", "at": ""})
    # 差異編號：同一條差異（頁面＋種類＋項目）重跑也用同一個編號，下一批逐條決定時接得上
    data = json.loads(diff_path(a.site).read_text(encoding="utf-8")) if diff_path(a.site).exists() else {}
    old = data.get("items", {})
    nxt = data.get("next", 1)
    cur = {}
    news, back = [], []
    for x in items:
        k = f"{x['page']}|{x['kind']}|{nz(x['item'])}"
        if k in cur:
            continue
        prev = old.get(k) or {}
        code = prev.get("code")
        if not code:
            code, nxt = f"D{nxt:03d}", nxt + 1
            x = dict(x, first=rb.TODAY)
            if old:
                news.append(code)
        cur[k] = dict(prev, **x, code=code)
        cur[k].pop("gone", None)
        cur[k].pop("unchecked", None)
        dec = prev.get("decision")
        if dec and dec.get("fixed"):   # 系統修好後又出現
            dec = dict(dec, reopened=rb.TODAY)
            dec.pop("fixed")
            cur[k]["decision"] = dec
            back.append(code)
        if dec and not dec.get("stale") and (dec.get("spec"), dec.get("site")) != (x["spec"], x["site"]):
            cur[k]["decision"] = dict(dec, stale=True)   # 決定之後規格或系統又變了：要重新決定
    # 上次有、這次沒有：頁面這次沒比到（沒讀到、對應還沒確認）的照舊保留，不當作消失
    keep = {k: dict(v, unchecked=rb.TODAY) for k, v in old.items()
            if k not in cur and not v.get("gone") and v["kind"] not in ("頁面多了", "頁面少了") and v["page"] not in checked}
    gone, fixed = {}, []
    for k, v in old.items():
        if k in cur or k in keep or v.get("gone"):
            continue
        v = dict(v, gone=rb.TODAY)
        d = v.get("decision") or {}
        if d.get("type") == "系統待修" and not d.get("stale"):
            v["decision"] = dict(d, fixed=rb.TODAY)
            v["decision"].pop("reopened", None)
            fixed.append(v["code"])
        gone[k] = v
    data.update({"_說明": "上線對照的差異清單（compare.py diff 產生）：每條一個編號，重跑沿用；gone＝這次比對已經沒有這條差異；"
                          "decision.fixed＝決定系統待修、之後比對消失（系統修好）；reopened＝修好後又出現；unchecked＝這次沒比到該頁、沿用上次。",
                 "updated": rb.TODAY, "next": nxt,
                 "items": {**cur, **keep, **gone, **{k: v for k, v in old.items() if v.get("gone") and k not in cur}}})
    todo = pending_todo(data)
    save_diff(a.site, data)
    now = list(cur.values()) + list(keep.values())
    show = [x for x in now if decided(x) != "可接受"]   # 可接受的不再列
    if a.page:
        want = a.page if not a.page.startswith("#") else a.page
        show = [x for x in show if x["page"] == want or x.get("at") == want]
    print_diffs(a.site, show, checked, spec, pending, gone, full=a.full or bool(a.page), num=num, allitems=now)
    if old and not (fixed or back or news or keep):
        print("再次對照：和上次一樣（沒有修好、又出現或新的差異）")
    if fixed or back or news or keep:
        print("再次對照：" + "；".join(t for t in [
            f"系統修好 {len(fixed)} 條（{'、'.join(sorted(fixed))}）" if fixed else "",
            f"修好後又出現 {len(back)} 條（{'、'.join(sorted(back))}）" if back else "",
            f"新的差異 {len(news)} 條（{'、'.join(news[:12])}{'…' if len(news) > 12 else ''}，要決定）" if news else "",
            f"{len({v['page'] for v in keep.values()})} 頁這次沒比到，{len(keep)} 條沿用上次（{'、'.join(sorted({v['page'] for v in keep.values()}))}）" if keep else ""] if t))
    if todo:
        print(todo_line(a.site, todo))
    print(f"→ 差異清單（含決定）：重建/{a.site}/差異清單.md；逐條決定 compare.py decide {a.site} --ask")
    return 0


def print_diffs(key, items, ok, spec, pending, gone, full, num, allitems) -> None:
    by: dict[str, list] = {}
    for x in items:
        by.setdefault(x["page"], []).append(x)
    pages_cmp = len(ok)   # ok：這次有比到的頁面 ID
    same = sum(1 for pid in ok if pid not in {x["page"] for x in allitems})
    kinds = {}
    for x in allitems:
        kinds[x["kind"]] = kinds.get(x["kind"], 0) + 1
    print(f"■ {key} 差異比對｜比對 {pages_cmp} 頁（一致 {same} 頁）、差異 {len(allitems)} 條"
          + (f"｜另有 {len(pending)} 頁對應還沒確認，沒有比（compare.py match {key}）" if pending else "")
          + (f"｜上次的差異這次沒有了 {len(gone)} 條" if gone else ""))
    cnt = decision_counts(allitems)
    if any(cnt[k] for k in DECISIONS):
        print("決定：" + "、".join(f"{k} {cnt[k]}" for k in ["未決定"] + DECISIONS if cnt[k]) + ("（可接受的不列）" if cnt["可接受"] else ""))
    if not items:
        print("→ 沒有差異" if not pending else "→ 先確認其餘頁面的對應")
        return
    print("種類：" + "、".join(f"{k} {kinds[k]}" for k in KINDS if k in kinds))
    whole = [x for x in items if x["kind"] in ("頁面多了", "頁面少了")]
    for kind, label in (("頁面少了", "規格有、網站沒有"), ("頁面多了", "網站有、規格沒有")):
        xs = sorted((x for x in whole if x["kind"] == kind), key=lambda x: int(x["page"][1:]) if x["page"][1:].isdigit() else 0)
        if xs:
            lim = None if full else 15
            print(f"{label} {len(xs)} 頁：" + "、".join(f"{x['code']} " + (x["spec"] if kind == "頁面少了" else f"{x['page']} {x['site']}") + tag(x) for x in xs[:lim])
                  + (f"…（--full 全列）" if lim and len(xs) > lim else ""))
    order = sorted((pg for pg in by if not all(x["kind"] in ("頁面多了", "頁面少了") for x in by[pg])), key=lambda pg: (pg.startswith("#"), pg))
    for pg in order:
        xs = sorted(by[pg], key=lambda x: (KINDS.index(x["kind"]), x["code"]))
        name = spec[pg]["name"][:14] if pg in spec else ""
        at = xs[0].get("at", "")
        head = (f"{pg} {name}" if name else pg) + (f"（{at}）" if at and at != pg else "")
        if full:
            print(head)
            for x in xs:
                print(f"  {x['code']} {x['kind']}｜{x['item'][:30] if x['kind'] not in ('頁面多了',) else ''}｜規格：{x['spec']}｜系統：{x['site']}"
                      + (f"｜出處：{x['src']}" if x.get("src") else "") + tag(x))
        else:
            brief = "；".join(f"{x['code']} {x['kind']}「{(x['item'] if x['kind'] != '頁面多了' else x['site'])[:16]}」{tag(x)}" for x in xs[:4])
            print(f"{head}：{brief}" + (f"…共 {len(xs)} 條" if len(xs) > 4 else ""))
    if not full:
        print(f"→ 逐頁細節 compare.py diff {key} <頁面ID|#序號>；全部 --full")


# ---------- 逐條決定 ----------

DECISIONS = ["改 SA", "系統待修", "可接受"]
DEC_WORDS = {"改sa": "改 SA", "改規格": "改 SA", "sa": "改 SA", "待修": "系統待修", "系統待修": "系統待修", "修系統": "系統待修",
             "可接受": "可接受", "接受": "可接受", "不用改": "可接受", "?": "", "？": "", "未決定": "",
             "完成": "完成", "已處理": "完成", "done": "完成"}   # 完成：人工待辦處理好了


def decided(x: dict) -> str:
    d = x.get("decision") or {}
    return "" if not d or d.get("stale") else d.get("type", "")


def pending_todo(data: dict) -> list[dict]:
    """套用「改 SA」後還要人工處理、還沒標完成的差異。全部要人工的差異在比對中消失，就當作已經處理。"""
    out = []
    for v in data.get("items", {}).values():
        d = v.get("decision") or {}
        if not d.get("todo") or d.get("done") or d.get("type") != "改 SA":
            continue
        if v.get("gone") and not d.get("applied"):
            d["done"] = rb.TODAY
            continue
        out.append(v)
    return sorted(out, key=lambda v: v["code"])


def todo_line(key: str, todo: list[dict]) -> str:
    return (f"人工待辦 {len(todo)} 條（套用改 SA 後還要人工處理）：" + "；".join(f"{v['code']} {v['page']} {v['decision']['todo'][:40]}" for v in todo[:8])
            + (f"…共 {len(todo)} 條" if len(todo) > 8 else "") + f" → 處理完 compare.py decide {key} --set '{todo[0]['code']}=完成'")


def decision_counts(items) -> dict:
    cnt = {k: 0 for k in ["未決定"] + DECISIONS}
    for x in items:
        cnt[decided(x) or "未決定"] += 1
    return cnt


def load_diff(key: str) -> dict:
    p = diff_path(key)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_diff(key: str, data: dict) -> None:
    diff_path(key).write_text(json.dumps(data, ensure_ascii=False, indent=1, default=list) + "\n", encoding="utf-8")
    write_list(key, data)


def write_list(key: str, data: dict) -> None:
    """給人看的差異清單（每次 diff、decide 重寫）：換電腦、換 AI 都看得到做到哪裡。"""
    live = sorted((v for v in data.get("items", {}).values() if not v.get("gone")), key=lambda v: v["code"])
    cell = lambda t: str(t or "").replace("|", "／").replace("\n", " ")
    cnt = decision_counts(live)
    lines = [f"# 上線對照差異清單｜{key}", "",
             f"由 `scripts/compare.py` 產生（{data.get('updated', '')}），不要手改：決定用 `compare.py decide {key} --set …` 記錄。",
             "", "決定：" + "、".join(f"{k} {cnt[k]}" for k in ["未決定"] + DECISIONS), "",
             "| 編號 | 頁面 | 種類 | 項目 | 規格 | 系統 | 決定 | 說明 |", "|---|---|---|---|---|---|---|---|"]
    for v in live:
        d = v.get("decision") or {}
        dec = ("要重新決定（原：" + d.get("type", "") + "）") if d.get("stale") else d.get("type", "")
        item = v["site"] if v["kind"] == "頁面多了" else v["item"]
        lines.append(f"| {v['code']} | {cell(v.get('at') if v['page'].startswith('#') else v['page'] + (' ' + v['at'] if v.get('at') else ''))} | {v['kind']} | "
                     f"{cell(item)[:40]} | {cell(v['spec'])[:60]} | {cell(v['site'])[:60]} | {dec} | {cell(d.get('note'))} |")
    todo = pending_todo(data)
    if todo:
        lines += ["", "## 人工待辦（套用改 SA 後還要人工處理）", ""] + [f"- {v['code']} {v['page']} {v['kind']}「{cell(v['item'])[:30]}」：{v['decision']['todo']}" for v in todo]
    gone = [v for v in data.get("items", {}).values() if v.get("gone")]
    fixed = [v for v in gone if (v.get("decision") or {}).get("fixed")]
    if fixed:
        lines += ["", f"系統修好的差異（決定系統待修、之後比對不再出現）：{len(fixed)} 條：" + "、".join(f"{v['code']}（{v['decision']['fixed']}）" for v in sorted(fixed, key=lambda v: v["code"]))]
    rest = [v for v in gone if v not in fixed]
    if rest:
        lines += ["", f"已經沒有的差異（最近一次比對時不再出現）：{len(rest)} 條：" + "、".join(sorted(v["code"] for v in rest))]
    unc = [v for v in live if v.get("unchecked")]
    if unc:
        lines += ["", f"這次沒比到的頁面（沿用上次的差異）：{'、'.join(sorted({v['page'] for v in unc}))}"]
    (rb.WORK / key / "差異清單.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def select(items: list[dict], token: str) -> list[dict]:
    """D005、D001-D010、頁面 ID（A03）、#序號、種類（欄位少了）、全部（還沒決定的全部）。"""
    t = token.strip()
    m = re.fullmatch(r"D(\d+)\s*[-~～]\s*D?(\d+)", t, re.I)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
        return [x for x in items if lo <= int(x["code"][1:]) <= hi]
    if re.fullmatch(r"D\d+", t, re.I):
        return [x for x in items if x["code"].upper() == t.upper()]
    if t in KINDS:
        return [x for x in items if x["kind"] == t]
    if t in ("全部", "其餘", "其他", "all"):
        return [x for x in items if not decided(x)]
    return [x for x in items if x["page"] == t or x.get("at") == t]


def cmd_decide(a) -> int:
    site = rb.site_of(a.site)
    if not rb.is_compare(site):
        print(f"錯誤｜站台 {a.site} 不是上線對照用（add 時沒加 --compare）")
        return 1
    data = load_diff(a.site)
    live = [v for v in data.get("items", {}).values() if not v.get("gone")]
    todo_all = pending_todo(data)
    if not live and not todo_all:
        print(f"錯誤｜還沒有差異清單：先執行 compare.py diff {a.site}")
        return 1
    if a.set:
        plan = []
        for item in a.set:
            if "=" not in item:
                print(f"錯誤｜{item} 要寫成 選取=決定[:說明]，例如 D005=改SA、A03=待修:電話應為選填、頁面多了=可接受:官網介紹頁不在範圍")
                return 1
            sel, val = item.split("=", 1)
            val, _, note = val.partition(":") if ":" in val else val.partition("：")
            key = re.sub(r"\s+", "", val).lower()
            if key not in DEC_WORDS:
                print(f"錯誤｜{val} 不是可用的決定（改SA、待修、可接受；? 清除）")
                return 1
            typ = DEC_WORDS[key]
            hits = select(live + [v for v in todo_all if v.get("gone")] if typ == "完成" else live, sel)
            if typ == "完成":
                hits = [x for x in hits if (x.get("decision") or {}).get("todo") and not x["decision"].get("done")]
            if not hits:
                print(f"錯誤｜{sel} 沒有人工待辦可以標完成（看 compare.py diff 的「人工待辦」）" if typ == "完成" else
                      f"錯誤｜{sel} 沒有選到任何差異（可用 D005、D001-D010、頁面 ID、#序號、種類名稱、全部）")
                return 1
            plan.append((hits, typ, note.strip()))
        n = 0
        for hits, typ, note in plan:   # 依序套用：後面的覆蓋前面的（「全部=改SA」之後再「D003=待修」）
            for x in hits:
                if typ == "完成":
                    x["decision"]["done"] = rb.TODAY
                elif typ:
                    x["decision"] = {"type": typ, "note": note or (x.get("decision") or {}).get("note", "") if typ == decided(x) else note,
                                     "date": rb.TODAY, "spec": x["spec"], "site": x["site"]}
                else:
                    x.pop("decision", None)
                n += 1
        save_diff(a.site, data)
        print(f"已記下 {n} 條")
    cnt = decision_counts(live)
    print(f"■ {a.site} 逐條決定｜差異 {len(live)} 條：" + "、".join(f"{k} {cnt[k]}" for k in ["未決定"] + DECISIONS))
    pnum = lambda pg: int(pg[1:]) if pg[1:].isdigit() else 0
    todo = sorted((x for x in live if not decided(x)),
                  key=lambda x: (x["kind"] in ("頁面多了", "頁面少了"), x["kind"] if x["kind"] in ("頁面多了", "頁面少了") else "",
                                 pnum(x["page"]) if x["page"].startswith("#") else 0, x["page"], x["code"]))
    if a.ask and todo:
        lim = a.limit or 30
        batch = todo[:lim]
        print(f"確認題（一則訊息，問完就停）：以下 {len(batch)} 條" + (f"（還有 {len(todo) - lim} 條下一輪再問）" if len(todo) > lim else "")
              + "，每條請回「改 SA」（以系統為準，改規格）、「待修」（以規格為準，請開發修系統）或「可接受」（差異不影響，記理由、之後不再列）；"
              "可以整頁、整類或範圍一起回（例如「A03 全部改 SA」「頁面多了全部可接受」「D010-D020 待修」），也可以加一句說明。")
        last = None
        whole = {"頁面多了": "網站有、規格沒有的頁面（改 SA＝補進規格）", "頁面少了": "規格有、網站沒有的頁面（改 SA＝從規格移除；待修＝請開發補做）"}
        for x in batch:
            head = whole.get(x["kind"]) or x["page"] + (f" {x['at']}" if x.get("at") and x["page"] != x.get("at") else "")
            if head != last:
                last = head
                print(f"【{head}】")
            if x["kind"] == "頁面多了":
                print(f"  {x['code']} {x['page']} {x['site'][:50]}" + tag(x))
            elif x["kind"] == "頁面少了":
                print(f"  {x['code']} {x['spec'][:50]}" + tag(x))
            else:
                print(f"  {x['code']} {x['kind']}「{x['item'][:24]}」：規格 {x['spec'][:40]}／系統 {x['site'][:40]}" + tag(x))
        print(f"→ 使用者回覆後：compare.py decide {a.site} --set 'D005=改SA' 'A03=待修:說明' '頁面多了=可接受:理由' …")
    elif todo:
        print(f"還沒決定 {len(todo)} 條 → compare.py decide {a.site} --ask 產生確認題（預設一次 30 條）")
    else:
        print(f"全部決定了 → 改 SA 的 compare.py apply {a.site} 預覽後套用；系統待修的 compare.py report {a.site} 產生給開發的待修報告")
    todo_all = pending_todo(data)
    if todo_all:
        print(todo_line(a.site, todo_all))
    print(f"清單：重建/{a.site}/差異清單.md")
    return 0


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
