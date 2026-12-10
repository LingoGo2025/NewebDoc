#!/usr/bin/env python3
"""上線對照：拿上線後的系統（rebuild.py add --compare 讀到的對照用站台）對照既有規格。規範見 規範/上線對照.md。

用法（<站台> 是 project.json › rebuild › sites 裡 purpose 為 compare 的 key）：
  python3 scripts/compare.py match <站台> [--full]          # 自動配對：網站每一頁對應規格的哪個頁面 ID，列出已對上、要確認、
                                                           # 網站有規格沒有、規格有網站沒有（約 300 token；--full 逐頁列）
  python3 scripts/compare.py match <站台> --set '#5=A09' '#7=新' '#9=略過' '#3=?'
                                                           # 使用者確認後記下：對到 A09／規格沒有的新頁面／不對照／回到自動配對
  python3 scripts/compare.py match <站台> --accept         # 高把握的配對全部照收
  python3 scripts/compare.py diff <站台> [<頁面ID|#序號>] [--full]
                                                           # 差異比對：已對上的頁面逐項比欄位、必填、元件、選項、長度、按鈕、
                                                           # 換頁目的、表格欄位、每列操作、彈窗、步驟，加上多出與缺少的頁面；
                                                           # 每條差異一個編號（D001），存 重建/<站台>/差異.json
  python3 scripts/compare.py decide <站台> [--ask [--limit 30]]   # 決定進度；--ask 產生確認題（還沒決定的，一次 30 條）
  python3 scripts/compare.py decide <站台> --set 'D005=改SA' 'A03=待修:電話應選填' '頁面多了=可接受:官網介紹頁不在範圍'
                                                           # 記下決定：改 SA／待修（系統待修）／可接受，? 清除；選取可用 D005、
                                                           # D001-D010、頁面 ID、#序號、種類、全部（還沒決定的）；冒號後是說明
  python3 scripts/compare.py apply <站台> [--only D002,D004]    # 預覽「改 SA」怎麼改（自動／要人工）；回報影響範圍用
  python3 scripts/compare.py apply <站台> --write [--new]       # 套用：SA 表格、頁面描述、示意圖文字；--new 一併新增網站有、規格沒有的頁面
  python3 scripts/compare.py apply <站台> --retrace <頁面ID> [--write]   # 示意圖整頁換成系統畫面的描摹（舊圖先備份）
  python3 scripts/compare.py start <網址> [--login] [--production-ok]   # 使用者只給網址說要比對：沒加過就加入並讀取、配對、比對；加過就重新讀取再比對
  python3 scripts/compare.py start                               # 沒給網址（「系統修好了，再比一次」）：只有一個對照用站台就重跑它；好幾個就列出來請使用者選
  python3 scripts/compare.py report <站台>                       # 給開發的待修報告：重建/<站台>/待修報告.md、.csv
系統修好後再次對照：rebuild.py crawl <站台> --update → compare.py diff <站台>（消失的待修自動列已修好、又出現的另外標）→ report

對應結果只記在 重建/<站台>/對應.json，不改頁面 ID、規格、示意圖。
"""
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


# ---------- 指令 ----------

def cmd_match(a) -> int:
    site = rb.site_of(a.site)
    if not rb.is_compare(site):
        print(f"錯誤｜站台 {a.site} 不是上線對照用（add 時沒加 --compare）；網站改版後重讀用 rebuild.py crawl {a.site} --update")
        return 1
    st = rb.load_state(a.site)
    data = load_map(a.site)
    saved = data.get("pages", {})
    num = {p["url"]: i for i, p in enumerate(st["pages"], 1)}
    if a.set:
        spec_ids = {pid for pid in (s.heading.split("｜", 1)[0].strip() for s in spec_sections()) if PAGE_RE.match(pid)}
        for item in a.set:
            if "=" not in item:
                print(f"錯誤｜{item} 要寫成 #序號=頁面ID（或 =新、=略過、=?）")
                return 1
            ref, val = (x.strip() for x in item.split("=", 1))
            p = rb.resolve(st, ref)
            if val in ("?", "？"):
                saved.pop(p["url"], None)
            elif val == "新":
                saved[p["url"]] = {"id": None, "new": True, "level": "新", "confirmed": True}
            elif val == "略過":
                saved[p["url"]] = {"id": None, "skip": True, "level": "略過", "confirmed": True}
            elif val in spec_ids:
                saved[p["url"]] = {"id": val, "level": "確認", "confirmed": True}
            else:
                print(f"錯誤｜規格裡沒有頁面 {val}（{item}）")
                return 1
        print(f"已記下 {len(a.set)} 筆")
    pages, spec, info = score_all(a.site, site, st)
    res = assign(pages, info["scores"], saved)
    for _ in range(3):   # 先依網址、頁名、欄位配對，再依連結位置補強，直到沒有新線索
        if not link_bonus(info["edges"], spec, res, info["scores"]):
            break
        res = assign(pages, info["scores"], saved)
    if a.accept:
        n = 0
        for v in res.values():
            if v.get("level") == "高" and not v.get("confirmed"):
                v["confirmed"] = True
                n += 1
        print(f"已收下高把握的配對 {n} 頁")
    for u, v in res.items():   # 只留確認過的與這次的自動結果
        saved[u] = v
    for u in [u for u in saved if u not in res]:
        saved.pop(u)
    data["pages"] = saved
    save_map(a.site, data)
    report(a.site, st, pages, spec, info, res, num, a.full)
    return 0


def report(key, st, pages, spec, info, res, num, full) -> None:
    names = info["names"]
    label = lambda u: f"#{num[u]} {(names.get(u) or [''])[0][:14]}"
    sname = lambda pid: f"{pid} {spec[pid]['name'][:14]}" if pid in spec else pid
    ok = [(u, v) for u, v in res.items() if v.get("id") and (v.get("confirmed") or v["level"] == "高")]
    ask = [(u, v) for u, v in res.items() if v.get("id") and not v.get("confirmed") and v["level"] == "中"]
    new = [(u, v) for u, v in res.items() if not v.get("id") and not v.get("skip")]
    skip = [u for u, v in res.items() if v.get("skip")]
    mapped = {v["id"] for v in res.values() if v.get("id")}
    missing = [pid for pid, sp in spec.items() if pid not in mapped and sp["region"] in info["regions"]]
    pend = sum(p["status"] in ("待讀", "待登入", "待手動") for p in st["pages"])
    print(f"■ {key} 頁面對應｜網站 {len(pages)} 頁、規格 {sum(sp['region'] in info['regions'] for sp in spec.values())} 頁"
          f"（{'、'.join(sorted(info['regions']))}）" + (f"｜網站還有 {pend} 頁待讀、待登入或待手動" if pend else ""))
    cap = None if full else 30
    conf = sum(1 for _, v in ok if v.get("confirmed"))
    print(f"已對上 {len(ok)} 頁（使用者確認 {conf}、高把握 {len(ok) - conf}）：" +
          "、".join(f"{label(u)}→{v['id']}" + ("" if v.get("confirmed") or not full else f"（{v.get('why', '')}）") for u, v in ok[:cap])
          + (f"…（--full 全列）" if cap and len(ok) > cap else ""))
    if ask:
        print(f"要確認 {len(ask)} 頁：")
        for u, v in ask[:cap]:
            alt = "；其他可能：" + "、".join(f"{sname(x)}" for x, _ in v.get("cands", [])) if v.get("cands") else ""
            print(f"  {label(u)} → {sname(v['id'])}？（{v.get('why', '')}，{v['score']} 分）{alt}")
    if new:
        print(f"網站有、規格沒有 {len(new)} 頁：" + "、".join(
            label(u) + (f"（{'／'.join(sname(x) for x, _ in v['cands'])}？）" if v.get("cands") and not v.get("new") else "")
            for u, v in new[:cap]) + ("…（--full 全列）" if cap and len(new) > cap else ""))
    if missing:
        print(f"規格有、網站沒有 {len(missing)} 頁：" + "、".join(sname(x) for x in missing[:cap]) + ("…（--full 全列）" if cap and len(missing) > cap else "")
              + ("（網站還有頁面沒讀到，可能在那裡）" if pend else ""))
    if skip:
        print(f"不對照 {len(skip)} 頁：" + "、".join(label(u) for u in skip[:cap]))
    if ask or new or missing:
        print("→ 確認題（一則訊息，問完就停）：要確認的逐頁問對不對；「網站有、規格沒有」與「規格有、網站沒有」請使用者看有沒有其實是同一頁"
              "（例如改名、拆頁、合併），或是系統多做／漏做的。"
              f"回覆後 compare.py match {key} --set '#序號=頁面ID' '#序號=新' '#序號=略過'；高把握全部照收加 --accept")
    else:
        print("→ 頁面都對上了；下一步差異比對（規範/上線對照.md 第 3 節）")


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


def tag(x: dict) -> str:
    d = x.get("decision") or {}
    if d.get("stale"):
        return "〔上次決定後內容變了，要重新決定〕"
    if x.get("unchecked"):
        return f"〔{d.get('type') or '未決定'}・這次沒比到，沿用上次〕"
    if d.get("reopened"):
        return f"〔{d['type']}・修好後又出現〕"
    return f"〔{d['type']}〕" if d.get("type") else ""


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

# ---------- 一個網址開始或重跑 ----------

def cmd_start(a) -> int:
    """使用者只給網址、說要比對：沒加過就加入對照用站台並讀取、配對頁面；加過就重新讀取（--update）再比對。"""
    import subprocess
    from pathlib import Path
    from urllib.parse import urlparse
    if not a.url:   # 「系統修好了，再比一次」沒給網址：用專案裡的對照用站台
        cmps = [x for x in rb.sites() if rb.is_compare(x)]
        if not cmps:
            print("錯誤｜專案還沒有對照用站台：請使用者提供要比對的系統網址（建議用測試站），再執行 compare.py start <網址>")
            return 1
        if len(cmps) > 1:
            print("專案有好幾個對照用站台，請使用者選要重跑哪一個（可以全部）：")
            for x in cmps:
                st = rb.load_state(x["key"]) if (rb.WORK / x["key"]).exists() else {"pages": []}
                d = load_diff(x["key"])
                todo = sum(1 for v in d.get("items", {}).values() if not v.get("gone") and decided(v) == "系統待修")
                print(f"  {x['key']}｜{x['url']}｜{x.get('region')}｜讀過 {sum(q['status'] == '已讀' for q in st['pages'])} 頁、待修 {todo} 條、最近比對 {d.get('updated', '—')}")
            print("→ 使用者選好後：compare.py start <網址>（一次一個）")
            return 4
        a.url = cmps[0]["url"]
        print(f"沒指定網址：用專案裡的對照用站台 {cmps[0]['key']}（{a.url}）")
    bare = a.url.strip()
    local = re.match(r"(localhost|127\.|\d+\.\d+\.\d+\.\d+|\[::1\])", bare)
    url = bare if "://" in bare else ("http://" if local else "https://") + bare   # 沒寫 http(s) 時：本機用 http，其他用 https
    host = (urlparse(url).hostname or "").lower()
    loc = urlparse(url).netloc.lower()   # 主機加連接埠：同一台主機不同連接埠是不同網站
    if not host:
        print(f"錯誤｜看不懂網址「{a.url}」")
        return 1
    if not spec_pages():
        print("規格還沒有任何頁面：這不是上線對照，而是從網站建立規格 → 依 規範/網站重建.md 進行（rebuild.py add …，不加 --compare）")
        return 3
    same = [x for x in rb.sites() if urlparse(x["url"]).netloc.lower() == loc]
    cmp_site = next((x for x in same if rb.is_compare(x)), None)
    py, here = sys.executable, Path(__file__).parent
    def run(*args):
        sys.stdout.flush()   # 先印出自己的說明，再接子程式的輸出
        return subprocess.run([py, str(here / "rebuild.py"), *args], cwd=rb.ROOT).returncode
    if not cmp_site and same and not a.anyway:
        x = same[0]
        print(f"提醒｜{host} 是網站重建的站台「{x['key']}」（規格就是從它產生的）。網站改版後要更新規格，用網站重建的重新擷取：rebuild.py crawl {x['key']} --update（網站重建.md 第 6 節）。"
              f"使用者確定要用上線對照（只比差異、逐條決定，不重畫）時，加 --anyway 再執行一次。")
        return 3
    if cmp_site:
        key = cmp_site["key"]
        st = rb.load_state(key)
        left = sum(q["status"] == "待讀" for q in st["pages"])
        if left or not any(q["status"] == "已讀" for q in st["pages"]):
            print(f"■ 接著讀取對照用站台 {key}（上次還有 {left} 頁沒讀完）")
            code = run("crawl", key)
        else:
            print(f"■ 重跑比對｜{key}（{cmp_site['url']}）：重新讀取整個網站，會覆蓋上次讀到的網站內容（重建/{key}/ 的擷取資料）；"
                  f"頁面對應、差異編號、你的決定與已套用到規格的修改都保留，規格與示意圖不會被改。")
            if cmp_site.get("production"):
                print(f"提醒｜這個網址看不出是測試站（上次已確認仍要讀）：{rb.PROD_RISK}。")
            code = run("crawl", key, "--update")
    else:
        regions = rb.CONFIG.get("regions", [])
        region = a.region or (regions[0]["name"] if regions else "")
        base = re.sub(r"[^a-z0-9]+", "_", host.split(".")[0]).strip("_") or "site"
        key = "cmp_" + base
        keys = {x["key"] for x in rb.sites()}
        n = 2
        while key in keys:
            key, n = f"cmp_{base}_{n}", n + 1
        print(f"■ 開始上線對照｜{url}：加入對照用站台 {key}（區域：{region}"
              + ("；沒指定，先用第一個區域，網站涵蓋其他區域時告訴我" if not a.region and len(regions) > 1 else "") + "）。只讀網站來和現有規格比，規格與示意圖在你決定前不會改。")
        args = ["add", key, url, "--region", region, "--compare", "--name", host]
        if a.login:
            args.append("--login")
        if a.production_ok:
            args.append("--production-ok")
        code = run(*args)
        if code:
            return code   # 2：看不出是測試站，問使用者
        rb.CONFIG.clear()
        rb.CONFIG.update(json.loads(rb.CONFIG_PATH.read_text(encoding="utf-8")))
        if a.login:
            print(f"→ 這個網站要登入：rebuild.py login {key} 開視窗，請使用者自己登入後回覆，再執行 compare.py start {a.url}")
            return 0
        code = run("crawl", key)
    st = rb.load_state(key)
    left = sum(q["status"] == "待讀" for q in st["pages"])
    login = sum(q["status"] == "待登入" for q in st["pages"])
    if not any(q["status"] == "已讀" for q in st["pages"]):
        bad = next((q.get("note") for q in st["pages"] if q["status"] == "錯誤"), "")
        print(f"→ 一頁都沒讀到{('（' + bad + '）') if bad else ''}：請使用者確認網址正確、網站開著（測試站可能要連 VPN 或公司網路），再執行 compare.py start {a.url}")
        return 1
    if left:
        print(f"→ 還有 {left} 頁沒讀完（每次最多讀 8 分鐘）：再執行 compare.py start {a.url} 接著讀；讀完才比對")
        return 0
    if login:
        print(f"提醒｜有 {login} 頁要登入才看得到：rebuild.py login {key}，請使用者自己登入後回覆，再執行 compare.py start {a.url}；這次先比對已讀到的頁面")
    print()
    had = any(v.get("confirmed") for v in load_map(key).get("pages", {}).values())
    cmd_match(argparse.Namespace(site=key, full=False, set=None, accept=False))
    if not had:   # 第一次：頁面對應要使用者確認後才比差異（配錯頁會比出一堆假差異）
        print(f"\n→ 第一次對照：先用上面的確認題請使用者確認頁面對應（問完就停）；回覆後 compare.py match {key} --set '#序號=ID' … [--accept]，"
              f"再 compare.py diff {key}。之後系統修好要重跑，同樣執行 compare.py start {a.url}")
        return 0
    mp = load_map(key).get("pages", {})
    unsure = [u for u, v in mp.items() if v.get("id") and not (v.get("confirmed") or v.get("level") == "高")]
    print()
    if not any(v.get("confirmed") or v.get("level") == "高" for v in mp.values()):
        print(f"→ 還沒有可以比對的頁面：先依上面的確認題請使用者確認頁面對應（compare.py match {key} --set …），再 compare.py diff {key}")
        return 0
    cmd_diff(argparse.Namespace(site=key, page=None, full=False))
    if unsure:
        print(f"→ 另有 {len(unsure)} 頁對應要使用者確認（見上面的配對結果），確認後再 compare.py diff {key}")
    return 0


# ---------- 給開發的待修報告 ----------

def cmd_report(a) -> int:
    """重建/<站台>/待修報告.md 與 .csv：使用者決定「系統待修」的差異，給開發修正用。"""
    import csv
    site = rb.site_of(a.site)
    if not rb.is_compare(site):
        print(f"錯誤｜站台 {a.site} 不是上線對照用（add 時沒加 --compare）")
        return 1
    data = load_diff(a.site)
    allv = list(data.get("items", {}).values())
    if not allv:
        print(f"錯誤｜還沒有差異清單：先 compare.py diff {a.site}")
        return 1
    live = [v for v in allv if not v.get("gone")]
    todo = sorted((v for v in live if decided(v) == "系統待修"), key=lambda v: (v["page"].startswith("#"), v["page"], KINDS.index(v["kind"]) if v["kind"] in KINDS else 99, v["code"]))
    fixed = sorted((v for v in allv if v.get("gone") and (v.get("decision") or {}).get("fixed")), key=lambda v: v["code"])
    sa = sorted((v for v in allv if (v.get("decision") or {}).get("type") == "改 SA" and (v["decision"].get("applied") or v["decision"].get("done"))), key=lambda v: v["code"])
    undecided = [v for v in live if not decided(v)]
    stale = [v for v in live if (v.get("decision") or {}).get("stale")]
    st = rb.load_state(a.site)
    num = {p["url"]: i for i, p in enumerate(st["pages"], 1)}
    urls = {v["id"]: u for u, v in load_map(a.site).get("pages", {}).items() if v.get("id")}
    spec = spec_pages()
    cell = lambda t: str(t or "").replace("|", "／").replace("\n", " ").strip()

    def where(v):
        pg = v["page"]
        if pg.startswith("#"):
            u = st["pages"][int(pg[1:]) - 1]["url"] if pg[1:].isdigit() and int(pg[1:]) <= len(st["pages"]) else ""
            return f"網站頁面 {pg}", u
        name = spec.get(pg, {}).get("name", "")
        return f"{pg} {name}".strip(), urls.get(pg, "")

    def status(v):
        d = v.get("decision") or {}
        return ("修好後又出現" if d.get("reopened") else "待修") + ("（最近一次比對沒讀到該頁，沿用上次）" if v.get("unchecked") else "")

    def want(v):   # 規格寫的（系統應該）
        return "（規格沒有這一頁）" if v["kind"] == "頁面多了" else v["spec"]

    def item(v):
        return v["site"] if v["kind"] == "頁面多了" else v["item"]

    proj = CONFIG.get("name", "") if isinstance(CONFIG, dict) else ""
    head = ["編號", "狀態", "頁面", "網址", "種類", "項目", "規格寫的（應該）", "系統現況", "規格出處", "說明", "決定日期"]
    rows = []
    for v in todo:
        pg, u = where(v)
        d = v["decision"]
        rows.append([v["code"], status(v), pg, u, v["kind"], cell(item(v)), cell(want(v)), cell(v["site"] if v["kind"] != "頁面多了" else "有這一頁"),
                     v.get("src") or "", cell(d.get("note")), d.get("date", "")])
    out = rb.WORK / a.site
    with open(out / "待修報告.csv", "w", encoding="utf-8-sig", newline="") as f:   # utf-8-sig：Excel 直接開不會亂碼
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(rows)
    L = [f"# {proj + ' ' if proj else ''}上線對照待修報告", "",
         f"- 對照系統：{site.get('name') or a.site}（{site['url']}）",
         f"- 最近一次比對：{data.get('updated', '')}；報告產生：{rb.TODAY}",
         f"- 待修 {len(todo)} 條（其中修好後又出現 {sum(1 for v in todo if status(v) != '待修')} 條）、已修好 {len(fixed)} 條、規格已依系統調整 {len(sa)} 條",
         "- 「規格寫的」是 SA 規格（畫面與流程文字規格.md）目前的內容，開發依它修正；有疑問請找 SA 確認後再改。",
         "- 修好後請通知 SA 重新掃描比對；比對不再出現的差異會自動列為已修好。", ""]
    if any(v.get("unchecked") for v in todo):
        L += [f"> 注意：最近一次比對有頁面沒讀到，狀態沿用上次：{'、'.join(sorted({v['page'] for v in todo if v.get('unchecked')}))}。", ""]
    if undecided or stale:
        L += [f"> 注意：還有 {len(undecided)} 條差異沒決定" + (f"（其中 {len(stale)} 條是決定後內容又變了）" if stale else "") + "，本報告沒有列入。", ""]
    L += ["## 待修清單", ""]
    if not todo:
        L += ["目前沒有待修的差異。", ""]
    by: dict[str, list] = {}
    for v, r in zip(todo, rows):
        by.setdefault(r[2], []).append((v, r))
    for pg, xs in by.items():
        u = xs[0][1][3]
        L += [f"### {pg}", ""] + ([f"網址：{u}", ""] if u else [])
        L += ["| 編號 | 狀態 | 種類 | 項目 | 規格寫的（應該） | 系統現況 | 規格出處 | 說明 |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {r[0]} | {r[1]} | {r[4]} | {r[5][:40]} | {r[6][:80]} | {r[7][:80]} | {cell(r[8])} | {r[9]} |" for _, r in xs] + [""]
    if fixed:
        L += ["## 已修好（比對不再出現）", ""] + [f"- {v['code']} {where(v)[0]} {v['kind']}「{cell(item(v))[:30]}」：{v['decision']['fixed']} 比對確認" for v in fixed] + [""]
    if sa:
        L += ["## 規格已依系統調整（參考，不用修）", "",
              "這些差異決定以系統為準，SA 規格已改成系統現況。"] + [""] + \
             [f"- {v['code']} {where(v)[0]} {v['kind']}「{cell(item(v))[:30]}」" + ("：系統沒有，規格已刪除" if v["kind"].endswith("少了") else
                                                                       "：規格已新增" if v["kind"] == "頁面多了" else f"→ {cell(v['site'])[:50]}") for v in sa] + [""]
    (out / "待修報告.md").write_text("\n".join(L), encoding="utf-8")
    print(f"■ {a.site} 待修報告｜待修 {len(todo)} 條（又出現 {sum(1 for v in todo if status(v) != '待修')}）、已修好 {len(fixed)} 條、規格已依系統調整 {len(sa)} 條")
    if undecided or stale:
        print(f"！還有 {len(undecided)} 條沒決定" + (f"（{len(stale)} 條要重新決定）" if stale else "") + f"，報告沒列：compare.py decide {a.site} --ask")
    print(f"→ 重建/{a.site}/待修報告.md（給開發看）、待修報告.csv（Excel 可開，匯入議題追蹤用）")
    print(f"→ 系統修好後：rebuild.py crawl {a.site} --update → compare.py diff {a.site}（消失的自動列已修好）→ 再產生一次報告")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="上線對照", usage=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    x = sub.add_parser("match"); x.add_argument("site"); x.add_argument("--full", action="store_true")
    x.add_argument("--set", nargs="+", metavar="#序號=ID"); x.add_argument("--accept", action="store_true")
    x = sub.add_parser("diff"); x.add_argument("site"); x.add_argument("page", nargs="?"); x.add_argument("--full", action="store_true")
    x = sub.add_parser("decide"); x.add_argument("site"); x.add_argument("--set", nargs="+", metavar="選取=決定")
    x.add_argument("--ask", action="store_true"); x.add_argument("--limit", type=int)
    x = sub.add_parser("apply"); x.add_argument("site"); x.add_argument("--write", action="store_true")
    x.add_argument("--only", help="只套用這幾條，例如 D002,D004"); x.add_argument("--new", action="store_true")
    x.add_argument("--retrace", metavar="頁面ID")
    x = sub.add_parser("report"); x.add_argument("site")
    x = sub.add_parser("start"); x.add_argument("url", nargs="?"); x.add_argument("--region"); x.add_argument("--login", action="store_true")
    x.add_argument("--production-ok", action="store_true"); x.add_argument("--anyway", action="store_true")
    a = ap.parse_args()
    if a.cmd == "match":
        return cmd_match(a)
    if a.cmd == "diff":
        return cmd_diff(a)
    if a.cmd == "decide":
        return cmd_decide(a)
    if a.cmd == "start":
        return cmd_start(a)
    if a.cmd == "report":
        return cmd_report(a)
    if a.cmd == "apply":
        import compare_apply
        return compare_apply.run(a)
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
