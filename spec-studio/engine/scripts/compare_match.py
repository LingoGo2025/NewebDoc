"""上線對照：文字比對、規格與網站兩邊的頁面、配對分數（由 compare.py 拆出；指令仍用 compare.py）"""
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

HIGH, MID, HINT = 60, 35, 20     # 分數門檻：高把握、要確認、列為「其他可能」
MARGIN = 15                      # 高把握還要比第二名多這麼多分
GENERIC = re.compile(r"^(首頁|回首頁|home|更多|了解更多|查看更多|詳細|詳情|檢視|查看|前往|點此|按此|下一頁|上一頁|返回|回上頁|"
                     r"確定|取消|送出|查詢|搜尋|登入|登出|註冊|關閉|close|submit|search|more|\d+)$", re.I)


# ---------- 文字比對 ----------

def nz(s: str) -> str:
    """比對用：全形轉半形、小寫、去掉空白與標點。"""
    s = unicodedata.normalize("NFKC", s or "").lower()
    return re.sub(r"[\s\*:：|｜/／、,，.。\-–—_()（）\[\]【】「」『』<>《》!！?？>›»#]+", "", s)


def bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)} or ({s} if s else set())


def name_sim(a: str, b: str) -> float:
    a, b = nz(a), nz(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if min(len(a), len(b)) >= 2 and (a in b or b in a):   # 一個包含另一個：越短越不可靠（「申請」⊂「申請完成」）
        return 0.5 + 0.4 * min(len(a), len(b)) / max(len(a), len(b))
    x, y = bigrams(a), bigrams(b)
    return 2 * len(x & y) / (len(x) + len(y))


def label_set(values) -> set[str]:
    out = set()
    for v in values:
        t = nz(v)
        if 2 <= len(t) <= 20 and not t.isdigit():
            out.add(t)
    return out


# ---------- 規格這一邊 ----------

URL_IN_TEXT = re.compile(r"https?://[^\s)）」』`'\"<>，、]+")


def url_key(url: str) -> tuple[str, str]:
    """忽略網域（測試站、正式站網域不同），比路徑與參數。"""
    u = urlparse(rb.norm(url))
    return (u.path.rstrip("/") or "/").lower(), u.query


def spec_pages() -> dict[str, dict]:
    """規格裡的每個頁面：名稱、區域、記載的網址、看得到的文字（欄位、按鈕、表格欄位、示意圖文字）。"""
    files = screen_files()
    from_sites: dict[str, list[str]] = {}
    for s in rb.sites():   # 網站重建做的頁面：當初讀的網址
        if rb.is_compare(s):
            continue
        for p in rb.load_state(s["key"])["pages"]:
            if p.get("id"):
                from_sites.setdefault(p["id"], []).append(p["url"])
    out = {}
    for sec in spec_sections():
        pid = sec.heading.split("｜", 1)[0].strip()
        if not PAGE_RE.match(pid):
            continue
        name = sec.heading.split("｜", 1)[1].strip() if "｜" in sec.heading else pid
        urls = set(URL_IN_TEXT.findall(sec.body)) | set(from_sites.get(pid, []))
        labels: list[str] = []
        desc = rb.DESC / f"{pid}.json"
        if desc.exists():
            try:
                d = json.loads(desc.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                d = {}
            if d.get("source"):
                urls.add(d["source"])
            for row in d.get("rows", []):
                for blk in row if isinstance(row, list) else [row]:
                    if not isinstance(blk, dict):
                        continue
                    labels += [f.get("label", "") for f in blk.get("fields", []) if isinstance(f, dict)]
                    labels += [b if isinstance(b, str) else b.get("label", "") for b in blk.get("buttons", [])]
                    labels += [c for c in blk.get("columns", []) if isinstance(c, str)]
        m = re.search(r"#### 明細｜欄位規格\n(.*?)(?=\n#### |\Z)", sec.body, re.S)
        if m:   # SA 欄位規格表的第一欄
            labels += [r.split("|")[1] for r in m.group(1).split("\n") if r.startswith("|") and not r.startswith("|---")][1:]
        links = []
        def walk(o):   # 頁面描述裡的 {label, to}：按鈕、連結換到哪一頁
            if isinstance(o, dict):
                if isinstance(o.get("label"), str) and isinstance(o.get("to"), str):
                    links.append((nz(o["label"]), o["to"]))
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        if desc.exists():
            walk(d)
        texts = []
        if pid in files:
            try:
                texts = svg_texts(files[pid])
            except Exception:
                texts = []
        out[pid] = {"id": pid, "name": name, "region": expected_region(pid), "urls": {url_key(u) for u in urls},
                    "labels": label_set(labels + texts), "links": links}
    return out


# ---------- 網站這一邊 ----------

def site_pages(key: str, st: dict) -> list[tuple[int, dict, dict]]:
    """要對照的頁面：已讀、沒略過（同型頁由代表頁代表）。回傳 [(序號, 頁面, 擷取)]。"""
    return [(i, p, rb.load_cap(key, p) or {}) for i, p in enumerate(st["pages"], 1) if p["status"] == "已讀" and not p.get("skip")]


def page_names(key: str, st: dict, pages: list) -> tuple[dict[str, list[str]], list]:
    """每頁可能的名稱：頁名（標題去前後綴，重複時改大標題或連結文字）、大標題、別頁連過來的連結文字（含選單）。"""
    caps = {p["url"]: c for _, p, c in pages}
    core = rb.title_core([p.get("title", "") for _, p, _ in pages])
    edges = rb.link_graph(key, st, caps)
    inc = rb.incoming_names(edges)
    labels = rb.page_labels([(i, p) for i, p, _ in pages], caps, core, edges)
    incoming: dict[str, dict[str, int]] = {}
    for _, p, c in pages:
        for href, text, *_ in c.get("links", []):
            t = re.sub(r"\s+", " ", text or "").strip()
            if 2 <= len(t) <= 24 and not GENERIC.match(t):
                d = incoming.setdefault(rb.norm(href), {})
                d[t] = d.get(t, 0) + 1
    out = {}
    for _, p, c in pages:
        u = p["url"]
        names = [labels.get(u, ""), core(p.get("title", "")), inc.get(u, "")]   # 連結文字重複時含上下文（「7-11 ibon 嵌入網址」）
        names += [x for tag, x in c.get("sem", {}).get("h", [])[:3] if tag in ("h1", "h2", "h3")]
        names += sorted(incoming.get(u, {}), key=lambda t: -incoming[u][t])[:4]
        names += [f"{ctx} {t}" for _, t, dst, _, ctx in edges if dst == u and ctx and t][:3]   # 連進來的連結加上同一列的文字
        out[u] = [n for n in dict.fromkeys(x.strip() for x in names) if n]
    return out, edges


def page_labels_of(c: dict, common: set) -> tuple[set[str], set[str]]:
    sem = c.get("sem", {})
    fields = [f.get("label") or f.get("group") or f.get("placeholder") or "" for f in sem.get("fields", [])]
    cols = [x for t in sem.get("tables", []) for x in t.get("columns", [])]
    btns = [b for b in sem.get("buttons", []) if b not in common]
    return label_set(fields + cols), label_set(btns)


# ---------- 配對 ----------

def score_all(key: str, site: dict, st: dict) -> tuple[list, dict, dict]:
    spec = spec_pages()
    pages = site_pages(key, st)
    names, edges = page_names(key, st, pages)
    common = rb.site_buttons(c for _, _, c in pages)
    df: dict[str, int] = {}
    for sp in spec.values():
        for l in sp["labels"]:
            df[l] = df.get(l, 0) + 1
    n = max(len(spec), 1)
    w = lambda l: math.log(1 + n / max(df.get(l, 1), 1))
    own = {p["url"]: page_labels_of(c, common) for _, p, c in pages}
    sdf: dict[str, int] = {}   # 網站上有幾頁有這個字（同一組頁面共用的分頁籤、按鈕分不出是哪一頁）
    for fl, bl in own.values():
        for l in fl | bl:
            sdf[l] = sdf.get(l, 0) + 1
    regions = {rb.site_region(site, p["url"])["name"] for _, p, _ in pages} or {rb.site_region(site, site["url"])["name"]}
    scores: dict[str, list[tuple[float, str, str]]] = {}
    for i, p, c in pages:
        uk = url_key(p["url"])
        start = rb.norm(p["url"]) == rb.norm(site["url"])
        fl, bl = own[p["url"]]
        mine = fl | bl
        distinct = {l for l in mine if sdf.get(l, 0) <= 2}
        row = []
        for pid, sp in spec.items():
            why, s = [], 0.0
            if uk in sp["urls"]:
                s += 60; why.append("網址相同")
            elif any(uk[0] == k[0] for k in sp["urls"]):
                s += 45; why.append("網址路徑相同")
            sim = max((name_sim(a, sp["name"]) for a in names[p["url"]]), default=0)
            if sim >= 0.5:
                s += 40 * sim; why.append("頁名相同" if sim == 1 else "頁名相近")
            if len(mine) >= 2 and distinct:
                hit = mine & sp["labels"]
                total = sum(w(l) for l in mine)
                r = sum(w(l) for l in hit) / total if total else 0
                r *= min(1, len(hit & distinct) / 2)   # 至少要有兩個只在這一兩頁出現的字對上才算滿分
                if r >= 0.2:
                    s += 45 * r; why.append(f"欄位按鈕 {len(hit)}/{len(mine)}")
            if start and "首頁" in sp["name"]:
                s += 40; why.append("網站起始頁")
            if s and sp["region"] in regions:
                s += 5
            if s >= HINT:
                row.append((round(s), pid, "、".join(why)))
        scores[p["url"]] = sorted(row, reverse=True)
    return pages, spec, {"scores": scores, "names": names, "regions": regions, "edges": edges}


def assign(pages: list, scores: dict, saved: dict) -> dict[str, dict]:
    """一頁對一個 ID：使用者確認過的先定，其餘依分數由高到低分配。"""
    res, used = {}, set()
    for _, p, _ in pages:
        s = saved.get(p["url"])
        if s and s.get("confirmed"):
            res[p["url"]] = dict(s)
            if s.get("id"):
                used.add(s["id"])
    pairs = sorted(((sc, u, pid, why) for u, row in scores.items() if u not in res for sc, pid, why in row), reverse=True)
    for sc, u, pid, why in pairs:
        if u in res or pid in used or sc < MID:
            continue
        others = [x for x in scores[u] if x[1] != pid]
        strong = sc >= HIGH or (sc >= 45 and "頁名相同" in why)   # 頁名完全相同、又沒有相近的其他頁面，也算高把握
        level = "高" if strong and (not others or sc - others[0][0] >= MARGIN) else "中"
        own = lambda x: x[0] - 35 * x[2].count("連過來")   # 不算連結位置加分：只看頁面本身（網址、頁名、欄位）
        if level == "高" and "連過來" in why and any(own(o) >= max(own((sc, pid, why)), 20) for o in others):
            level = "中"   # 靠連結位置才贏、頁面本身更像別頁（例如系統改了按鈕的去處）：要使用者確認
        res[u] = {"id": pid, "score": sc, "level": level, "why": why, "cands": [[x[1], x[0]] for x in others[:2]]}
        used.add(pid)
    for _, p, _ in pages:
        if p["url"] not in res:
            row = scores.get(p["url"], [])
            res[p["url"]] = {"id": None, "level": "新", "cands": [[x[1], x[0]] for x in row[:2]]}
    return res


def link_bonus(edges: list, spec: dict, res: dict, scores: dict) -> int:
    """連結位置：網站上 X 頁的「下一步」連到 Y，規格裡 X 對應的頁面「下一步」連到 A06 → Y 可能是 A06。"""
    spec_to = {}
    for pid, sp in spec.items():
        for lab, to in sp.get("links", []):
            spec_to.setdefault((pid, lab), set()).add(to)
    added = 0
    for src, text, dst, *_ in edges:
        sid = (res.get(src) or {}).get("id")
        if not sid or (res.get(dst) or {}).get("level") == "高":
            continue
        for to in spec_to.get((sid, nz(text)), ()):
            if to not in spec:
                continue
            row = scores.setdefault(dst, [])
            old = next((x for x in row if x[1] == to), None)
            why = f"從 {sid}「{text[:8]}」連過來"
            if old and why in old[2]:
                continue
            new = ((old[0] if old else 5) + 35, to, "、".join(x for x in ((old[2] if old else ""), why) if x))
            if old:
                row.remove(old)
            row.append(new)
            row.sort(reverse=True)
            added += 1
    return added


def map_path(key: str):
    return rb.WORK / key / "對應.json"


def load_map(key: str) -> dict:
    p = map_path(key)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_map(key: str, data: dict) -> None:
    data["_說明"] = ("上線對照的頁面對應（compare.py match 產生）：網站每頁對應規格的哪個頁面 ID。"
                    "confirmed＝使用者確認過；new＝規格沒有的新頁面；skip＝不對照。不改規格與示意圖。")
    data["updated"] = rb.TODAY
    map_path(key).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def tag(x: dict) -> str:
    d = x.get("decision") or {}
    if d.get("stale"):
        return "〔上次決定後內容變了，要重新決定〕"
    if x.get("unchecked"):
        return f"〔{d.get('type') or '未決定'}・這次沒比到，沿用上次〕"
    if d.get("reopened"):
        return f"〔{d['type']}・修好後又出現〕"
    return f"〔{d['type']}〕" if d.get("type") else ""


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
