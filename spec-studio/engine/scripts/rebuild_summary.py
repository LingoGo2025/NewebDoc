"""網站重建：共用區塊、狀態與摘要、頁面之間的連結（由 rebuild.py 拆出；指令仍用 rebuild.py）"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse, urlunparse

import _cdp
from _common import (CONFIG, CONFIG_PATH, MOBILE_DIR, MOBILE_KEY, PAGE_RE, REGIONS, ROOT, SCREENS, SITEMAP, SPEC, _DIGITS,
                     expected_region, file_sha, read, screen_files, sitemap_buttons, spec_sections)

from rebuild_core import *  # noqa: F401,F403


# ---------- 共用區塊 ----------

def region_kind(r: list) -> str:
    tag, x, y, w, h = r[:5]
    if tag == "footer":
        return "footer"
    if tag in ("aside",) or (tag == "nav" and x < 400 and h > 300 and w < 400):
        return "side"
    if tag in ("header", "nav") and y < 220:
        return "header"
    return ""


def region_sig(r: list) -> str:
    return hashlib.sha1(f"{r[5]}|{round(r[3] / 20)}|{round(r[4] / 10)}".encode()).hexdigest()[:10]


def shared_blocks(st: dict, key: str, mobile: bool = False) -> tuple[list[dict], dict[str, list]]:
    """偵測共用區塊：同一種位置（頁首、側欄、頁尾）內容與大小相同、出現在 2 頁以上（且至少 30%）的區域。
    回傳 ([{key, kind, sig, pages, box, rep, links}], {頁面 url: [(menu key, box)]})。"""
    caps = {}
    for p in st["pages"]:
        if p["status"] == "已讀" and not p.get("skip"):
            c = load_cap(key, p, mobile)
            if c:
                caps[p["url"]] = c
    count: dict[tuple, list] = {}
    for url, c in caps.items():
        for r in c["regions"]:
            kind = region_kind(r)
            if kind:
                count.setdefault((kind, region_sig(r)), []).append((url, r))
    need = max(2, int(len(caps) * 0.3 + 0.999))
    blocks = []
    for kind in ("header", "side", "footer"):
        cands = sorted(((sig, hits) for (k, sig), hits in count.items() if k == kind and len({u for u, _ in hits}) >= need),
                       key=lambda x: -len(x[1]))
        for n, (sig, hits) in enumerate(cands[:3]):
            mk = f"{key}-{kind}" + (f"-{n + 1}" if n else "")
            rep_url, rep_r = hits[0]
            links = []
            for text, _, vis in rep_r[6]:
                if vis and text not in [l[0] for l in links]:
                    links.append([text, vis])
            hidden = [t for t, _, vis in rep_r[6] if not vis]
            blocks.append({"key": mk, "kind": kind, "sig": sig, "pages": sorted({u for u, _ in hits}, key=list(caps).index),
                           "box": rep_r[1:5], "rep": rep_url, "links": [l[0] for l in links],
                           "hidden": list(dict.fromkeys(hidden))[:40], "tree": rep_r[7] if len(rep_r) > 7 else []})
    per_page: dict[str, list] = {}
    for b in blocks:
        for url in b["pages"]:
            r = next(r for r in caps[url]["regions"] if region_kind(r) == b["kind"] and region_sig(r) == b["sig"])
            boxes = per_page.setdefault(url, [])
            if not any(_contains(o[1], r[1:5]) or _contains(r[1:5], o[1]) for o in boxes):
                boxes.append((b["key"], r[1:5]))
    return blocks, per_page


def all_shared(mobile: bool = False) -> tuple[dict[str, dict], dict[str, dict[str, list]]]:
    """全部站台的共用區塊：各站自己偵測到的，加上跨站沿用（其他站台已有內容與大小相同的區塊，
    例如第二波只讀了一頁，頁首頁尾與第一波相同）。回傳 ({menu key: 區塊（含 site）}, {站台: {url: [(key, 方框)]}})。"""
    menus, per_site, sigmap = {}, {}, {}
    states = {s["key"]: load_state(s["key"]) for s in sites() if not is_compare(s)}   # 對照用站台不產生共用區塊
    for k, st in states.items():
        blocks, per_page = shared_blocks(st, k, mobile)
        for b in blocks:
            b["site"] = k
            menus[b["key"]] = b
            sigmap.setdefault((b["kind"], b["sig"]), b["key"])
        per_site[k] = per_page
    for k, st in states.items():
        for p in st["pages"]:
            if p["status"] != "已讀" or p.get("skip"):
                continue
            cap = load_cap(k, p, mobile)
            if not cap:
                continue
            boxes = per_site[k].setdefault(p["url"], [])
            for r in cap["regions"]:
                kind = region_kind(r)
                mk = sigmap.get((kind, region_sig(r))) if kind else None
                if mk and menus[mk]["site"] != k and not any(o[0] == mk or _contains(o[1], r[1:5]) or _contains(r[1:5], o[1]) for o in boxes):
                    boxes.append((mk, r[1:5]))
    return menus, per_site


def _contains(a: list, b: list) -> bool:
    return a[0] <= b[0] + 2 and a[1] <= b[1] + 2 and a[0] + a[2] >= b[0] + b[2] - 2 and a[1] + a[3] >= b[1] + b[3] - 2


# ---------- 摘要 ----------

def mobile_tag(p: dict) -> str:
    m = p.get("mobile")
    if m in (True, MOBILE_YES):
        return "｜手機版：有" + (f"（{p['mobile_url']}）" if p.get("mobile_url") else "")
    if m == MOBILE_NO:
        return "｜手機版：無"
    return "｜手機版：未判斷" + (f"（{p['mobile_why']}）" if p.get("mobile_why") else "")


def folder(url: str) -> str:
    """分組用的路徑資料夾（不含查詢）：/website/Page/content/xxx → /website/Page/content/。"""
    r = route(url).split("?")[0]
    return r.rsplit("/", 1)[0] + "/"


def flags(p: dict) -> list[str]:
    """需要使用者或 AI 留意的標記。"""
    out = []
    if p.get("suspect"):
        out.append(p["suspect"])
    if p.get("warn"):
        out.append(f"注意：{p['warn'][-1]}")
    if p.get("dialogs"):
        out.append(f"跳出確認框 {len(p['dialogs'])} 次（已按取消）")
    if p.get("changed"):
        out.append("有變動")
    return out


def print_status(key: str | None = None, full: bool = False) -> None:
    """站台摘要。預設精簡（依路徑分組計數＋要留意的頁面）；full 逐頁列出。"""
    keys = [key] if key else [s["key"] for s in sites()]
    if not keys:
        print("還沒有站台（rebuild.py add <站台> <網址> --region <區域>）")
    for k in keys:
        site = site_of(k)
        st = load_state(k)
        pages = st["pages"]
        cnt = {s: sum(p["status"] == s for p in pages) for s in STATUSES}
        print(f"■ {k}｜{site.get('name', '')}｜{site['url']}｜區域 {site.get('region')}｜第 {site.get('wave', 1)} 波"
              + ("｜需登入" if site.get("login") else ""))
        print("  頁面：" + "、".join(f"{s} {n}" for s, n in cnt.items() if n) + (f"；外站 {len(st['external'])} 個網域" if st["external"] else ""))
        same = {}
        for p in pages:
            if p["status"] == "同型":
                same[p["same_as"]] = same.get(p["same_as"], 0) + 1
        why: dict[str, int] = {}
        for p in pages:
            if p["status"] == "同型":
                n = (p.get("note") or "網址規則").split("（")[0].replace("內容與該頁完全相同", "內容相同").replace("版面結構與該頁相同", "版面結構相同")
                why[n] = why.get(n, 0) + 1
        if len(why) > 1 or (why and "網址規則" not in why):
            print("  同型依據：" + "、".join(f"{k} {v}" for k, v in why.items()))
        via: dict[str, int] = {}
        for p in pages:
            if p["status"] == "已讀" and p.get("via") in ("j", "f", "q", "s"):
                via[VIA_NAME[p["via"]]] = via.get(VIA_NAME[p["via"]], 0) + 1
        sm = st.get("sitemap") or {}
        if via or sm.get("added") or sm.get("out"):
            print("  連結以外找到的頁面：" + ("、".join(f"{k} {v} 頁" for k, v in via.items()) or "無")
                  + (f"｜{sm['note']}，範圍內 {sm['added']} 頁" + (f"、範圍外 {sm['out']} 個不讀" if sm.get("out") else "") if sm.get("note", "").startswith("sitemap") else ""))
        if not full:
            grp: dict[str, list[int]] = {}
            for p in pages:
                if p["status"] in ("已讀", "同型"):
                    g = grp.setdefault(folder(p["url"]), [0, 0])
                    g[0 if p["status"] == "已讀" else 1] += 1
            ided = sum(1 for p in pages if p["status"] == "已讀" and p.get("id"))
            rows = [f"{f}（{n}" + (f"＋同型 {m}" if m else "") + "）" for f, (n, m) in grp.items()]
            if rows:
                print(f"  已讀分組（已編號 {ided} 頁）：" + "、".join(rows[:12]) + (f"…等 {len(rows)} 組" if len(rows) > 12 else ""))
            marked = [(i, p) for i, p in enumerate(pages, 1) if p["status"] == "已讀" and flags(p)]
            for i, p in marked[:12]:
                print(f"  ！#{i} {(p.get('name') or p.get('title') or '')[:20]}｜{route(p['url'])[:50]}｜{'；'.join(flags(p))}")
            if len(marked) > 12:
                print(f"  ！…另 {len(marked) - 12} 頁有標記（status --full 看全部）")
        for i, p in enumerate(pages, 1):
            if p["status"] != "已讀" or not full:
                continue
            path = route(p["url"])
            tag = (f"{p['id']} {p.get('name', '')}" if p.get("id") else "（未編號）") + ("｜略過" if p.get("skip") else "")
            extra = (f"｜同型 {same[p['url']]} 頁" if p["url"] in same else "") + ("｜手動" if p.get("manual") else "") \
                + ("｜登入頁" if p.get("login_page") else "") + ("｜有變動" if p.get("changed") else "") + mobile_tag(p) \
                + (f"｜{p['suspect']}" if p.get("suspect") else "") + (f"｜注意：{p['warn'][-1]}" if p.get("warn") else "") + (f"｜跳出確認框 {len(p['dialogs'])} 次（已按取消）" if p.get("dialogs") else "")
            print(f"  #{i} {tag}｜{(p.get('title') or '')[:28]}｜{path[:60]}{extra}")
        for s in ("待登入", "待手動", "錯誤", "待讀"):
            rows = [f"#{i} {route(p['url'])[:60]}" + (f"（{p['note'][:60]}）" if p.get("note") else "")
                    for i, p in enumerate(pages, 1) if p["status"] == s]
            n_show = 8 if full else 5
            if rows:
                print(f"  {s}：" + "；".join(rows[:n_show]) + (f" …共 {len(rows)} 頁" if len(rows) > n_show else ""))
        skipped = [(i, p) for i, p in enumerate(pages, 1) if p["status"] == "略過"]
        if skipped:
            kinds: dict[str, list] = {}
            for i, p in skipped:
                note = p.get("note", "")
                kind = ("檔案下載" if p.get("download") or note.startswith("檔案下載") else
                        "排除規則" if note.startswith("符合排除規則") else "可能改資料" if "只讀不寫" in note else "其他")
                kinds.setdefault(kind, []).append((i, p))
            print("  略過：" + "、".join(f"{k} {len(v)} 頁" for k, v in kinds.items()))
            risky = kinds.get("可能改資料", []) + kinds.get("其他", [])
            for i, p in risky[:20]:   # 這類要讓使用者看過：誤擋時 set <站台> #序號 --include 放回來
                print(f"    #{i} {route(p['url'])[:70]}（{p.get('note', '')}）")
            if len(risky) > 20:
                print(f"    …另 {len(risky) - 20} 頁")
        if st.get("cross"):
            print("  連到其他站台：" + "、".join(f"{k}（{v['count']} 個連結）" for k, v in st["cross"].items()))
        if st.get("outside"):
            print("  同網域、在範圍外（未讀）：" + "、".join(f"{h}（{v['count']}）" for h, v in list(st["outside"].items())[:6])
                  + "；要納入時另加站台，或把起始網址改到上層")
        if st["external"]:
            print("  外站（不讀）：" + "、".join(f"{h}（{v['count']}）" for h, v in list(st["external"].items())[:8]))
        read = [p for p in pages if p["status"] == "已讀" and not p.get("skip")]
        yes = sum(p.get("mobile") in (True, MOBILE_YES) for p in read)
        no = [p for p in read if p.get("mobile") == MOBILE_NO]
        if read:
            print(f"  手機版：有手機版面 {yes} 頁、沒有 {len(no)} 頁、未判斷 {len(read) - yes - len(no)} 頁"
                  + (f"（沒有的原因：{no[0].get('mobile_why', '')}）" if no else ""))
        blocks, _ = shared_blocks(st, k)
        if blocks:
            print("  共用區塊：" + "；".join(f"{b['key']} {len(b['pages'])} 頁（{'、'.join(b['links'][:6])}）" for b in blocks))
        if not full:
            print(f"  → 逐頁清單 status {k} --full；全站摘要（分組、頁名、欄位與按鈕）summary {k}；單頁 show {k} #序號 --brief")


def field_text(f: dict) -> str:
    return (f["label"] or f.get("group") or f["placeholder"] or f["name"] or f["type"])[:20] + ("*" if f.get("required") else "")


def rule_text(rules: dict | None) -> str:
    """欄位驗證規則（網頁上的 maxlength、pattern、min／max、檔案類型、格式）寫成一句話。"""
    if not rules:
        return ""
    out = []
    if rules.get("format"):
        out.append({"email": "Email 格式", "tel": "電話格式", "number": "數字", "date": "日期", "url": "網址格式",
                    "datetime-local": "日期時間", "month": "年月", "time": "時間"}.get(rules["format"], rules["format"]))
    if rules.get("minlength") and rules.get("maxlength"):
        out.append(f"{rules['minlength']}～{rules['maxlength']} 字")
    elif rules.get("maxlength"):
        out.append(f"最多 {rules['maxlength']} 字")
    elif rules.get("minlength"):
        out.append(f"至少 {rules['minlength']} 字")
    if rules.get("min") or rules.get("max"):
        out.append(f"範圍 {rules.get('min', '')}～{rules.get('max', '')}")
    if rules.get("pattern"):
        out.append(f"格式規則 {rules['pattern'][:40]}")
    if rules.get("accept"):
        out.append(f"檔案 {rules['accept'][:40]}")
    return "；".join(out)


HIDDEN_NAMES = {"modals": "彈窗", "panels": "其他分頁籤", "collapsed": "摺疊內容", "menus": "下拉選單", "messages": "提示訊息"}


def hidden_text(hidden: dict | None, per: int = 3) -> str:
    """畫面上看不到（要點開才出現）的內容摘要。"""
    if not hidden:
        return ""
    return "；".join(f"{HIDDEN_NAMES.get(k, k)} {len(v)}：" + "、".join(x[:30] for x in v[:per]) + ("…" if len(v) > per else "")
                    for k, v in hidden.items() if v)


def tabs_text(p: dict, st: dict) -> str:
    """頁籤：預設、頁籤狀態圖、獨立頁面、擷取不到的。"""
    tabs = p.get("tabs") or []
    if not tabs:
        return ""
    idx = {q["url"]: (i, q) for i, q in enumerate(st["pages"], 1)}
    state = [t["label"] for t in tabs if t.get("file") and not t.get("skip") and not t.get("fail")]
    pages = [f"{t['label']}（{(idx[t['page']][1].get('id') or '#' + str(idx[t['page']][0]))}）" for t in tabs
             if t.get("page") in idx and not t.get("skip")]
    fail = [f"{t['label']}（{t['fail']}）" for t in tabs if t.get("fail")]
    out = [f"預設「{'、'.join(p.get('tabs_default', []))}」"]
    if state:
        out.append("狀態圖 " + "、".join(state))
    if pages:
        out.append("獨立頁面 " + "、".join(pages))
    if fail:
        out.append("擷取不到 " + "、".join(fail))
    if any(t["label"].startswith("內容：") for t in tabs) or any(x.startswith("內容：") for x in p.get("tabs_default", [])):
        out.append("「內容：」開頭的名稱是推測的（頁籤只有圖片）")
    return "；".join(out)


def tree_text(tree: list, kids: int = 6) -> str:
    """選單樹：第一層（子選單前幾項）。"""
    return "；".join(f"{n or '（無名稱）'}" + (f"（{'、'.join(k[0] for k in sub[:kids])}{'…' if len(sub) > kids else ''}）" if sub else "")
                    for n, _, sub in tree[:20])


def table_text(t: dict) -> str:
    from trace_svg import mask
    out = "/".join(t.get("columns", [])[:10]) + f"（{t.get('rows', 0)} 列"
    if t.get("pager"):
        out += f"，{t['pager'][:30]}"
    out += "）"
    if t.get("actions"):
        out += "；每列：" + "、".join(t["actions"][:4])
    if t.get("filters"):
        out += "；查詢條件：" + "、".join(t["filters"][:6])
    if t.get("sample"):
        out += "；範例：" + " | ".join(mask(c, "td")[0] for c in t["sample"][0][:6])
    return out


GENERIC_LINK = re.compile(r"^(更多|了解更多|查看更多|看更多|more|read more|詳細|詳情|檢視|查看|前往|點此|點我|這裡|here|>+|›+|»|→|\.+)$", re.I)
STEP_WORD = re.compile(r"^\s*(立即|馬上|免費|我要)?(下一步|繼續|開始|申請|申辦|註冊|登入|結帳|付款|購買|確認|前往|填寫|送出|加入|"
                       r"next|continue|start|apply|sign|checkout)\S{0,3}\s*$", re.I)   # 連結文字以動作開頭（「付款查詢專區」不算）


def link_graph(key: str, st: dict, caps: dict | None = None, every_text: bool = False) -> list[tuple[str, str, str, str, str]]:
    """頁面之間的連結：[(來源網址, 連結文字, 目的網址, 來源種類, 上下文)]，上下文是同一列第一格或清單項目的文字。只算內容裡的連結（選單與共用區塊另有選單樹），
    目的是同型或轉址時換成代表頁；只連到已讀頁面，同一對頁面只記第一個連結文字（every_text：每個不同的文字都記，上線對照比按鈕用）。"""
    idx = page_index(st)

    def rep(u: str) -> dict | None:
        q, hops = idx.get(norm(u)), 0
        while q and q["status"] in ("同型", "轉址") and q.get("same_as") and hops < 3:
            q, hops = idx.get(q["same_as"]), hops + 1
        return q if q and q["status"] == "已讀" and not q.get("skip") else None
    read = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("skip")]
    caps = {p["url"]: (caps or {}).get(p["url"]) or load_cap(key, p) or {} for p in read}
    # 沒用 header／nav 標記的側欄選單（後台常見）：同一個「文字→目的」出現在很多頁，就當成選單，不算頁面之間的連結
    freq: dict[tuple[str, str], int] = {}
    for p in read:
        for pair in {((text or "").strip(), norm(href)) for href, text, *rest in caps[p["url"]].get("links", []) if (rest[0] if rest else "a") != "m"}:
            freq[pair] = freq.get(pair, 0) + 1
    common = max(3, len(read) * 0.3)
    out, seen = [], set()
    for p in read:
        for href, text, *rest in caps[p["url"]].get("links", []):
            k = rest[0] if rest else "a"
            if k == "m" or freq.get(((text or "").strip(), norm(href)), 0) >= common:
                continue
            q = rep(href)
            pair = (p["url"], q["url"], (text or "").strip() if every_text else "") if q else None
            if not q or q["url"] == p["url"] or pair in seen:
                continue
            seen.add(pair)
            out.append((p["url"], (text or "").strip(), q["url"], k, rest[1] if len(rest) > 1 else ""))
    return out


def incoming_names(edges: list) -> dict[str, str]:
    """別頁連過來時最常用的連結文字（「了解更多」這類通用文字不算）：標題重複的頁面用它當名稱。
    同一個連結文字連到不同頁面（表格每列都叫「嵌入網址」）時，前面加上下文（同一列第一格：「7-11 ibon 嵌入網址」）。"""
    targets: dict[str, set] = {}
    for _, text, to, *_ in edges:
        targets.setdefault(re.sub(r"\s+", " ", text).strip(), set()).add(to)
    cnt: dict[str, dict[str, int]] = {}
    for _, text, to, _, ctx in edges:
        t = re.sub(r"\s+", " ", text).strip()
        if ctx and (len(targets.get(t, ())) > 1 or GENERIC_LINK.match(t) or not t):
            t = f"{ctx} {t}".strip() if t and not GENERIC_LINK.match(t) else ctx
        if 2 <= len(t) <= 24 and not GENERIC_LINK.match(t):
            cnt.setdefault(to, {})[t] = cnt.setdefault(to, {}).get(t, 0) + 1
    return {u: max(c, key=c.get) for u, c in cnt.items()}


def flow_chains(edges: list, limit: int = 8) -> list[list[tuple[str, str]]]:
    """可能的操作流程：沿著「申請、下一步、登入…」這類連結串起來的頁面（至少 3 頁）。回傳 [[(網址, 連結文字), …]]。"""
    nxt: dict[str, list[tuple[str, str]]] = {}
    for src, text, to, *_ in edges:
        if STEP_WORD.search(text or ""):
            nxt.setdefault(src, []).append((to, text))
    targets = {to for v in nxt.values() for to, _ in v}
    chains = []
    for start in [u for u in nxt if u not in targets] + [u for u in nxt if u in targets]:
        chain, cur = [(start, "")], start
        while cur in nxt and len(chain) < 8:
            step = next(((to, t) for to, t in nxt[cur] if to not in {c for c, _ in chain}), None)
            if not step:
                break
            chain.append(step)
            cur = step[0]
        if len(chain) >= 3 and not any(set(u for u, _ in chain) <= set(u for u, _ in c) for c in chains):
            chains.append(chain)
        if len(chains) >= limit:
            break
    return chains


def page_labels(read: list, caps: dict, core, edges: list) -> dict[str, str]:
    """頁名：網頁標題去掉全站前後綴；標題重複（例如整站都叫「○○平台」）時依序改用頁面大標題、別頁連過來的連結文字。"""
    t0 = {p["url"]: core(p.get("title", "")).strip() for _, p in read if not p.get("tab_of")}
    dup = {t for t in t0.values() if list(t0.values()).count(t) > 1}
    h1 = {p["url"]: next((x for tag, x in (caps.get(p["url"]) or {}).get("sem", {}).get("h", []) if tag in ("h1", "h2") and x), "")
          for _, p in read if p["url"] in t0 and (not t0[p["url"]] or t0[p["url"]] in dup)}
    hdup = {h for h in h1.values() if h and list(h1.values()).count(h) > 1}
    inc = incoming_names(edges)
    out = {}
    for _, p in read:
        if p.get("tab_of"):   # 獨立的頁籤頁面：用頁籤名稱
            out[p["url"]] = (p.get("name") or p.get("tab") or "")[:20]
            continue
        u, t = p["url"], t0[p["url"]]
        if not t or t in dup:
            h = h1.get(u, "")
            t = (h if h and h not in hdup else "") or inc.get(u) or h or p.get("link_text", "") or t
        out[u] = t[:20]
    return out


SEARCH_WORD = re.compile(r"查詢|搜尋|搜索|search|篩選", re.I)
SUBMIT_WORD = re.compile(r"送出|儲存|存檔|確認|確定|申請|新增|建立|下一步|登入|註冊|更新|上傳|修改|提交|變更|付款|結帳|寄送|發送|"
                         r"submit|save|confirm|apply|next|sign|register|update|upload|send", re.I)


def site_buttons(caps) -> set[str]:
    """出現在一半以上頁面的按鈕（頁首的登入、註冊）：不是該頁表單自己的按鈕。"""
    caps = list(caps)
    freq: dict[str, int] = {}
    for c in caps:
        for b in set((c.get("sem") or {}).get("buttons", [])):
            freq[b] = freq.get(b, 0) + 1
    return {b for b, n in freq.items() if n >= max(3, len(caps) / 2)}


def suggest_captures(cap: dict, has_next: bool = False, common: set | frozenset = frozenset()) -> list[str]:
    """網址到不了、但頁面裡看得出來的畫面：建議請使用者操作到該畫面後 snap 補擷取。
    has_next：本頁有「下一步、確認…」連結連到已讀頁面（後續步驟已經讀到），多步驟就不再建議。"""
    sem = cap.get("sem") or {}
    out = []
    fields = [f for f in sem.get("fields", []) if f.get("type") not in ("hidden",)]
    btns = [re.sub(r"\s+", "", b) if re.fullmatch(r"(\S\s)+\S", b or "") else b   # 「確 認 送 出」→「確認送出」
            for b in sem.get("buttons", []) if b not in common]
    tables = [t for t in sem.get("tables", []) if t.get("columns")]
    filters = {x for t in tables for x in t.get("filters", [])}
    form = [f for f in fields if (f.get("label") or f.get("group") or f.get("name")) not in filters]
    # 頁首的「登入、註冊」在前面，表單自己的按鈕在後面：取最後一個像送出的按鈕
    sub = next((b for b in reversed(btns) if b and SUBMIT_WORD.search(b) and not SEARCH_WORD.search(b) and not DANGER.search(b)
                and not re.search(r"登出|取消|返回|清除|重設|重新", b)), "")
    msgs = (sem.get("hidden") or {}).get("messages", [])
    if form and sub and not sem.get("password"):
        out.append(f"按「{sub[:10]}」後的畫面（成功、錯誤提示" + (f"，例如「{msgs[0][:16]}」" if msgs else "") + "）")
    elif form and any(SEARCH_WORD.search(b) for b in btns):
        if not tables:
            out.append("查詢結果（有資料、查無資料）")
    elif len(form) >= 2 and not sem.get("password") and not btns:
        out.append(f"填寫 {len(form)} 個欄位後送出的畫面（成功、錯誤提示）")
    for t in tables:
        if not t.get("rows"):
            out.append(f"列表「{'/'.join(t['columns'][:3])}」有資料的狀態")
    hid = sem.get("hidden") or {}
    act = lambda x: "個欄位）" in x  # noqa: E731   有欄位的彈窗、分頁籤是另一個操作畫面；純說明的只計數
    short = lambda x: re.split(r"[（：]", x)[0][:20]  # noqa: E731
    for m in [m for m in hid.get("modals", []) if act(m)][:3]:
        out.append(f"彈窗「{short(m)}」" + (f"（{m.split('（')[1].split('）')[0]}）" if "（" in m else ""))
    for x in [x for x in hid.get("panels", []) if act(x)][:3]:
        out.append(f"分頁籤「{short(x)}」")
    info = sum(1 for m in hid.get("modals", []) if not act(m)) + sum(1 for x in hid.get("panels", []) if not act(x))
    if info and out:
        out.append(f"另有說明用的彈窗或分頁籤 {info} 個")
    st = sem.get("steps") if not has_next and form else None
    if st and st.get("items"):
        cur = st.get("current", 0)
        rest = st["items"][cur + 1:]
        if rest:
            out.append("多步驟的後續步驟：" + "、".join(x[:12] for x in rest[:5]))
    elif st and st.get("text"):
        out.append(f"多步驟的其他步驟（頁面上有「{st['text'][:16]}」）")
    return out


# ---------- 待補清單 ----------
# 網址到不了、要靠使用者補的畫面與檔案：建議補擷取（查詢結果、送出後、彈窗、多步驟）、檔案下載、使用者截圖待畫。
# 存在 pages.json › todo，每項有編號 T1、T2…與狀態（待補／已補／不補），換對話或換 AI 都接得上。

TODO_STATUS = ("待補", "已補", "不補")
TODO_KINDS = [(re.compile(r"^(查詢結果|列表「)"), "查詢結果"), (re.compile(r"^(按「|填寫)"), "送出後"),
              (re.compile(r"^(彈窗|分頁籤)"), "彈窗"), (re.compile(r"^多步驟"), "多步驟")]
FILE_KIND = re.compile(r"\.([a-z0-9]{2,5})$", re.I)


def download_ext(url: str) -> str:
    """下載連結的檔案類型（網址或參數看得出來時），看不出來回傳「檔案」。"""
    u = urlparse(url)
    for x in [u.path] + [v for _, v in parse_qsl(u.query)]:
        m = FILE_EXT.search(unquote(x or ""))
        if m:
            return m.group(1).lower()
    return "檔案"


def collect_todo(key: str, st: dict) -> list[dict]:
    """依目前的擷取資料列出該補的項目（不含編號與狀態）。"""
    read = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("skip")]
    caps = {p["url"]: load_cap(key, p) or {} for p in read}
    edges = link_graph(key, st, caps)
    nexts = {src for src, text, *_ in edges if STEP_WORD.search(text or "")}
    common = site_buttons(caps.values())
    out: list[dict] = []
    for p in read:
        for x in suggest_captures(caps[p["url"]], p["url"] in nexts, common):
            if x.startswith("另有"):
                continue
            kind = next((k for rx, k in TODO_KINDS if rx.search(x)), "其他畫面")
            out.append({"page": p["url"], "kind": kind, "what": x})
    plain = re.compile(r"^(關閉|取消|清除|重設|重新填寫|列印|登出|返回|上一頁|回上頁|全選|展開|收合|更多|×|X)$")
    for p in read:   # 按鈕開的彈窗（還沒補擷取）、看不出去向的按鈕（請使用者告知或補擷取）
        have = [re.sub(r"\s+", "", x["label"]) for x in p.get("states", [])]
        seen = set()
        for *_, label, kind, dest in [x[:7] for x in caps[p["url"]].get("acts", [])]:
            if label in seen or label in common or plain.match(label):
                continue
            seen.add(label)
            key_ = re.sub(r"\s+", "", dest or label)
            if kind == "modal" and not any(key_ in h or h in key_ for h in have):
                out.append({"page": p["url"], "kind": "彈窗", "what": f"彈窗「{dest or label}」（按「{label}」開啟）"})
            elif kind == "js":
                out.append({"page": p["url"], "kind": "按鈕去向", "what": f"按鈕「{label}」去向待確認"})
    for p in read:   # 工具點了內容沒出來的頁籤：請使用者點到該頁籤後 snap --tab-of
        for t in p.get("tabs", []):
            if t.get("fail") and not t.get("skip"):
                out.append({"page": p["url"], "kind": "頁籤", "what": f"頁籤「{t['label']}」（{t['fail'][:30]}）"})
    for q in st["pages"]:
        if q["status"] == "略過" and q.get("download"):
            text = re.sub(r"\s+", " ", q.get("link_text") or "").strip()[:20] or unquote(urlparse(q["url"]).path.rsplit("/", 1)[-1])[:20]
            out.append({"page": q.get("from"), "kind": "下載檔案", "what": f"下載「{text}」（{download_ext(q['url'])}）", "dl": q["url"]})
    seen, uniq = set(), []
    for t in out:
        if (t["page"], t["what"]) not in seen:
            seen.add((t["page"], t["what"]))
            uniq.append(t)
    return uniq


def refresh_todo(key: str, st: dict) -> list[dict]:
    """重新整理 st["todo"]：保留已有項目的編號與狀態，加入新的；網站上已沒有、還沒處理的項目拿掉（已補、不補、手動加的保留）。"""
    old = st.get("todo", [])
    k = lambda t: (t.get("page"), t["what"])  # noqa: E731
    have = {k(t): t for t in old}
    nxt = max([t["n"] for t in old] or [0]) + 1
    out, seen = [], set()
    for t in collect_todo(key, st):
        seen.add(k(t))
        o = have.get(k(t))
        if o:
            o.update({x: t[x] for x in ("kind", "dl") if x in t})
            out.append(o)
        else:
            t.update(n=nxt, status="待補")
            nxt += 1
            out.append(t)
    out += [o for o in old if k(o) not in seen and (o["status"] != "待補" or o.get("manual"))]
    st["todo"] = sorted(out, key=lambda t: t["n"])
    return st["todo"]


def add_todo(st: dict, page: str | None, kind: str, what: str, **extra) -> dict:
    """手動加一項（例如使用者截圖待 AI 畫）。"""
    t = {"n": max([x["n"] for x in st.get("todo", [])] or [0]) + 1, "page": page, "kind": kind, "what": what, "status": "待補",
         "manual": True, **extra}
    st.setdefault("todo", []).append(t)
    return t


def find_todo(st: dict, ref: str) -> dict:
    m = re.fullmatch(r"[Tt]?(\d+)", (ref or "").strip())
    t = next((t for t in st.get("todo", []) if m and t["n"] == int(m.group(1))), None)
    if not t:
        raise SystemExit(f"錯誤｜待補清單沒有 {ref}（rebuild.py todo <站台> 看編號）")
    return t


def mark_todo(st: dict, ref: str | None, status: str, by: str = "") -> dict | None:
    if not ref:
        return None
    t = find_todo(st, ref)
    t["status"] = status
    t["date"] = TODAY
    if by:
        t["by"] = by
    elif status != "已補":
        t.pop("by", None)
    return t


def todo_ref(st: dict) -> callable:
    """網址 → 「ID 名稱」或「#序號 標題」。"""
    num = {p["url"]: i for i, p in enumerate(st["pages"], 1)}
    idx = page_index(st)

    def ref(u: str | None) -> str:
        p = idx.get(u or "")
        if not p:
            return "（新頁面）" if u is None else route(u)[:40]
        return f"{p['id']} {p.get('name', '')}".strip() if p.get("id") else f"#{num[u]} {(p.get('title') or route(u))[:16]}"
    return ref


def todo_line(t: dict, ref) -> str:
    tail = f"（{t['by']}）" if t["status"] == "已補" and t.get("by") else ""
    return f"T{t['n']} [{t['kind']}] {ref(t.get('page'))}：{t['what']}{tail}"


def todo_counts(todo: list[dict]) -> str:
    return "、".join(f"{s} {n}" for s in TODO_STATUS for n in [sum(t["status"] == s for t in todo)] if n) or "沒有項目"


def cmd_todo(a) -> int:
    """待補清單：列出要使用者補的畫面與檔案；--done、--skip、--reopen 改狀態。"""
    st = load_state(a.site)
    todo = refresh_todo(a.site, st)
    changed = []
    for status, refs in (("已補", a.done), ("不補", a.skip), ("待補", a.reopen)):
        for r in refs or []:
            changed.append(f"T{mark_todo(st, r, status, a.by or '')['n']}→{status}")
    save_state(a.site, st)
    if changed:
        print("已更新：" + "、".join(changed))
    ref = todo_ref(st)
    print(f"■ {a.site} 待補清單｜{todo_counts(todo)}")
    pend = [t for t in todo if t["status"] == "待補"]
    limit = None if a.all else 40
    for kind in dict.fromkeys(t["kind"] for t in pend):
        rows = [t for t in pend if t["kind"] == kind]
        print(f"  {kind} {len(rows)} 項：")
        for t in rows[:limit]:
            print("    " + todo_line(t, ref))
        if limit and len(rows) > limit:
            print(f"    …另 {len(rows) - limit} 項（--all 全部列出）")
    if a.all:
        for s in ("已補", "不補"):
            rows = [t for t in todo if t["status"] == s]
            if rows:
                print(f"  {s} {len(rows)} 項：")
                for t in rows:
                    print("    " + todo_line(t, ref))
    if pend:
        print(f"→ 頁籤：login {a.site} --url <該頁網址> 請使用者點到該頁籤，snap {a.site} --tab-of 頁面ID --name 頁籤名稱 --todo T編號｜"
              f"畫面：login {a.site} 請使用者操作到該畫面，snap {a.site} --name 名稱 [--state-of 頁面ID] --todo T編號｜"
              f"按鈕去向：問使用者按了到哪頁，把規格「按鈕去向（擷取）」那條的「去向待確認」改成「按鈕」→ 頁面ID，再 todo {a.site} --done T編號｜"
              f"下載檔：使用者下載後 file {a.site} T編號 --file 路徑｜使用者自己的截圖：image {a.site} --file 路徑 --name 名稱 --todo T編號｜"
              f"不補：todo {a.site} --skip T編號…")
    return 0


def todo_brief(key: str, st: dict) -> str:
    """summary 最後一行：待補清單的摘要。"""
    todo = refresh_todo(key, st)
    save_state(key, st)
    pend = [t for t in todo if t["status"] == "待補"]
    if not todo:
        return ""
    ref = todo_ref(st)
    kinds = "、".join(f"{k} {n}" for k in dict.fromkeys(t["kind"] for t in pend) for n in [sum(t["kind"] == k for t in pend)])
    rows = [todo_line(t, ref) for t in pend[:10]]
    return (f"待補清單（網址到不了、要使用者補；{todo_counts(todo)}" + (f"｜待補：{kinds}" if kinds else "") + "）："
            + "；".join(rows) + (f"；…另 {len(pend) - 10} 項" if len(pend) > 10 else "")
            + f"\n  → 確認題問要補哪些；rebuild.py todo {key} 看全部與補法，不補的 --skip")


def cmd_summary(a) -> int:
    """全站摘要：依路徑分組，每組列頁名、主要欄位、按鈕、表格欄位；加上選單項目（含隱藏的子選單）。
    給確認題與編號用，取代逐頁 show（全站約 1–3k token）。"""
    st = load_state(a.site)
    pages = st["pages"]
    read = [(i, p) for i, p in enumerate(pages, 1) if p["status"] == "已讀" and not p.get("skip")]
    if not read:
        print("還沒有已讀的頁面（先 crawl）")
        return 1
    core = title_core([p.get("title", "") for _, p in read])
    caps = {p["url"]: load_cap(a.site, p) or {} for _, p in read}
    # 出現在一半以上頁面的按鈕、欄位（頁首的登入、搜尋等）不逐組重複列
    freq: dict[str, int] = {}
    for c in caps.values():
        sem = c.get("sem", {})
        for x in set(sem.get("buttons", [])) | {field_text(f) for f in sem.get("fields", [])}:
            freq[x] = freq.get(x, 0) + 1
    common = {x for x, n in freq.items() if n >= max(3, len(read) / 2)}
    same = {}
    for p in pages:
        if p["status"] == "同型":
            same[p["same_as"]] = same.get(p["same_as"], 0) + 1
    cnt = {s: sum(p["status"] == s for p in pages) for s in STATUSES}
    print(f"■ {a.site} 全站摘要｜" + "、".join(f"{s} {n}" for s, n in cnt.items() if n)
          + f"｜已編號 {sum(1 for _, p in read if p.get('id'))} 頁")
    blocks, _ = shared_blocks(st, a.site)
    for b in blocks:
        if b.get("tree") and any(sub for _, _, sub in b["tree"]):
            print(f"選單樹 {b['key']}：" + tree_text(b["tree"]))
        else:
            print(f"選單 {b['key']}：" + "、".join(b["links"][:40])
                  + (f"｜隱藏的子選單：{'、'.join(b['hidden'][:30])}" if b.get("hidden") else ""))
    if common:
        print("全站共通（各組不重列）：" + "、".join(sorted(common)[:15]))
    edges = link_graph(a.site, st, caps)
    label = page_labels(read, caps, core, edges)
    ref = {p["url"]: (f"{p['id']} {p.get('name', '')}" if p.get("id") else f"#{i} {label[p['url']]}") for i, p in read}

    groups: dict[str, list] = {}
    for i, p in read:
        groups.setdefault(folder(p["url"]), []).append((i, p))
    for g, items in groups.items():
        print(f"[{g}] {len(items)} 頁" + (f"＋同型 {sum(same.get(p['url'], 0) for _, p in items)}"
                                          if any(p["url"] in same for _, p in items) else ""))
        names = []
        for i, p in items:
            names.append(ref[p["url"]] + (f"(+{same[p['url']]})" if p["url"] in same else "") + ("！" if flags(p) else ""))
        print("  頁：" + "、".join(names))
        flds, btns, cols, hid = [], [], [], {}
        for _, p in items:
            sem = caps[p["url"]].get("sem", {})
            for k, v in (sem.get("hidden") or {}).items():
                hid.setdefault(k, [])
                hid[k] += [x for x in v if x not in hid[k]]
            for x in (field_text(f) for f in sem.get("fields", [])):
                if x not in common and x not in flds and not x.strip("*").isdigit():
                    flds.append(x)
            for x in sem.get("buttons", []):
                if x and x not in common and x not in btns:
                    btns.append(x)
            for t in sem.get("tables", []):
                c = table_text(t) if t.get("columns") else ""
                if c and c not in cols:
                    cols.append(c)
        if flds:
            print("  欄位：" + "、".join(flds[:12]) + (f"…等 {len(flds)} 個" if len(flds) > 12 else ""))
        if btns:
            print("  按鈕：" + "、".join(btns[:12]) + (f"…等 {len(btns)} 個" if len(btns) > 12 else ""))
        if cols:
            print("  表格：" + "｜".join(cols[:3]) + (f"…等 {len(cols)} 個" if len(cols) > 3 else ""))
        if hid:
            print("  點開才看得到：" + hidden_text(hid))
        for _, p in items:
            if p.get("tabs"):
                print(f"  頁籤｜{ref[p['url']]}：" + tabs_text(p, st))
    if a.links:
        print(f"頁面之間（內容裡的連結，選單除外）{len(edges)} 個：")
        by: dict[str, list[str]] = {}
        for src, text, to, *_ in edges:
            by.setdefault(src, []).append(f"「{text[:12] or '圖片連結'}」→{ref[to].split(' ')[0]}")
        for src, items in by.items():
            print(f"  {ref[src]}：" + "、".join(items))
    else:
        chains = flow_chains(edges)
        print(f"頁面之間：內容裡的連結 {len(edges)} 個（summary {a.site} --links 逐條）"
              + ("；流程線索：" + "｜".join(" → ".join((f"「{t[:8]}」" if t else "") + ref[u] for u, t in c) for c in chains) if chains else ""))
    brief = todo_brief(a.site, st)
    if brief:
        print(brief)
    marked = [(i, p) for i, p in read if flags(p)]
    if marked:
        print("！要留意：" + "；".join(f"#{i} {'、'.join(flags(p))}" for i, p in marked[:10]) + (" …" if len(marked) > 10 else ""))
    print(f"→ 單頁細節 show {a.site} #序號 --brief（約 200 token）；完整 show {a.site} #序號")
    return 0


def print_page_links(key: str, st: dict, p: dict, cap: dict, brief: bool = False) -> None:
    """單頁的連出、連入（內容裡的連結）與建議補擷取。"""
    edges = link_graph(key, st)
    num = {q["url"]: i for i, q in enumerate(st["pages"], 1)}
    ref = lambda u: (page_index(st)[u].get("id") or f"#{num[u]}")  # noqa: E731
    out = [f"「{t[:12] or '圖片連結'}」→{ref(to)}" for src, t, to, *_ in edges if src == p["url"]]
    inc = [f"{ref(src)}「{t[:12] or '圖片連結'}」" for src, t, to, *_ in edges if to == p["url"]]
    n = 8 if brief else 20
    if out:
        print("連到：" + "、".join(out[:n]) + (f"…共 {len(out)} 個" if len(out) > n else ""))
    if inc:
        print("從這些頁連過來：" + "、".join(inc[:n]) + (f"…共 {len(inc)} 個" if len(inc) > n else ""))
    allcaps = [load_cap(key, q) or {} for q in st["pages"] if q["status"] == "已讀" and not q.get("skip")]
    sg = suggest_captures(cap, any(src == p["url"] and STEP_WORD.search(t or "") for src, t, *_ in edges), site_buttons(allcaps))
    if sg:
        todo = {(t.get("page"), t["what"]): t for t in st.get("todo", [])}
        print("建議補擷取：" + "、".join(x + (f"（T{t['n']} {t['status']}）" if (t := todo.get((p["url"], x))) else "") for x in sg))
    extra = [t for t in st.get("todo", []) if t.get("page") == p["url"] and t["kind"] in ("下載檔案", "截圖待畫")]
    if extra:
        print("待補：" + "、".join(f"T{t['n']} {t['what']}（{t['status']}）" for t in extra[:8]) + (f"…共 {len(extra)} 項" if len(extra) > 8 else ""))


ACT_WORD = {"nav": "換頁", "modal": "彈窗", "post": "送出", "ajax": "背景送出", "search": "本頁查詢", "js": "待確認", "back": "返回"}


def acts_text(cap: dict, limit: int = 12) -> str:
    """按鈕的去向（擷取時讀網頁程式碼判斷，不按下去）：異動密碼→換頁 /edit、驗證電子信箱→彈窗「驗證信箱」、儲存→送出 /save。"""
    out, seen = [], set()
    for *_, label, kind, dest in [a[:7] for a in cap.get("acts", [])]:
        if label in seen:
            continue
        seen.add(label)
        where = f"「{dest}」" if kind == "modal" else (" " + (urlparse(dest).path or dest) if dest else "")
        out.append(f"{label[:16]}→{ACT_WORD.get(kind, kind)}{where}")
    return "、".join(out[:limit]) + ("…" if len(out) > limit else "")


def cmd_show(a) -> int:
    st = load_state(a.site)
    p = resolve(st, a.ref)
    cap = load_cap(a.site, p)
    if not cap:
        print(f"{a.ref} 還沒有擷取資料（狀態：{p['status']}）")
        return 1
    if a.brief:   # 精簡：標題、欄位、按鈕、表格欄位、標記，不列內容文字（約 200 token）
        sem = cap["sem"]
        print(f"{p.get('id', '')} {p.get('name', '')}｜{sem['title'][:40]}｜{route(p['url'])[:70]}")
        if sem["h"]:
            print("標題：" + "｜".join(s[:30] for _, s in sem["h"][:5]))
        if sem["fields"]:
            print("欄位：" + "、".join(field_text(f) + f"({f['type']}" + (f"，{rule_text(f.get('rules'))}" if f.get("rules") else "")
                                      + (f"：{'/'.join(f['options'][:5])}" if f.get("options") and f["type"] in ("radio", "checkbox") else "") + ")"
                                      for f in sem["fields"][:15])
                  + (f"…共 {len(sem['fields'])} 個" if len(sem["fields"]) > 15 else ""))
        if sem["buttons"]:
            print("按鈕：" + "、".join(b[:16] for b in sem["buttons"][:12]))
        if cap.get("acts"):
            print("按鈕去向：" + acts_text(cap))
        for t in [t for t in sem["tables"] if t.get("columns")][:2]:
            print("表格：" + table_text(t))
        if sem.get("hidden"):
            print("點開才看得到：" + hidden_text(sem["hidden"]))
        if p.get("tabs"):
            print("頁籤：" + tabs_text(p, st))
        if p.get("states"):
            print("操作後的狀態：" + "、".join(x["label"] + ("（使用者截圖）" if x.get("image") else "") for x in p["states"]))
        print_page_links(a.site, st, p, cap, brief=True)
        if flags(p):
            print("！" + "；".join(flags(p)))
        return 0
    _, per_page = shared_blocks(st, a.site)
    boxes = [b for _, b in per_page.get(p["url"], [])]
    from trace_svg import inside
    print(f"{p.get('id', '')} {p.get('name', '')}｜{cap['sem']['title']}｜{p['url']}｜{cap['size'][0]}×{cap['size'][1]}")
    print("標題：" + "｜".join(f"{t} {s}" for t, s in cap["sem"]["h"][:12]))
    texts = []
    for e in cap["els"]:
        if e[0] == "t" and not any(inside(e, b) for b in boxes) and e[5] not in texts:
            texts.append(e[5])
    body = "／".join(texts)
    print("內容文字：" + (body[:900] + "…" if len(body) > 900 else body))
    if cap["sem"]["fields"]:
        print("欄位：" + "；".join(f"{field_text(f).rstrip('*')}（{f['type']}{'，必填' if f['required'] else ''}"
                                 + (f"，{rule_text(f.get('rules'))}" if f.get("rules") else "")
                                 + (f"，選項 {'/'.join(f['options'][:6])}" if f.get('options') else "") + "）" for f in cap["sem"]["fields"][:25]))
    if cap["sem"]["buttons"]:
        print("按鈕：" + "、".join(cap["sem"]["buttons"][:20]))
    if cap.get("acts"):
        print("按鈕去向：" + acts_text(cap, 30))
    for t in [t for t in cap["sem"]["tables"] if t.get("columns")][:4]:
        print(f"表格：{t['caption']} " + table_text(t))
    if cap["sem"].get("hidden"):
        print("點開才看得到：" + hidden_text(cap["sem"]["hidden"], per=8))
    if p.get("tabs"):
        print("頁籤：" + tabs_text(p, st))
    if p.get("states"):
        print("操作後的狀態：" + "、".join(x["label"] + ("（使用者截圖）" if x.get("image") else "") for x in p["states"]))
    if cap["sem"].get("frames"):
        print("內嵌頁面：" + "、".join(f"{s or '（無網址）'}" + ("" if ok else "（跨網域，未讀）") for s, ok in cap["sem"]["frames"][:5]))
    print_page_links(a.site, st, p, cap)
    imgs = [e for e in cap["els"] if e[0] in ("i", "v")]
    print(f"圖片 {len(imgs)} 張（已存小圖 {len(cap.get('img', {}))}）｜共用區塊：{'、'.join(k for k, _ in per_page.get(p['url'], [])) or '無'}")
    return 0


def title_core(titles: list[str]) -> callable:
    """去掉全站共同的標題前後綴（例如「｜藍新金流服務平台」）。"""
    seps = r"\s*[|｜\-–—_:：]\s*"
    parts = [re.split(seps, t) for t in dict.fromkeys(titles) if t]   # 同標題的頁面（同一頁的頁籤）只算一次
    common = {}
    for ps in parts:
        if len(ps) > 1:
            for x in (ps[0], ps[-1]):
                common[x] = common.get(x, 0) + 1
    noise = {x for x, n in common.items() if n >= max(2, len(parts) // 3)}

    def core(t: str) -> str:
        ps = [x for x in re.split(seps, t or "") if x and x not in noise]
        return ps[0] if ps else (t or "")
    return core


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
