"""網站重建：編頁面 ID（plan、set）、起稿片段（draft）、產生示意圖與規格（build）（由 rebuild.py 拆出；指令仍用 rebuild.py）"""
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
from _common import (CONFIG, CONFIG_PATH, MOBILE_DIR, MOBILE_KEY, PAGE_RE, REGIONS, ROOT, SCREENS, SITEMAP, SPEC, STATES_DIR, STATES_KEY,
                     _DIGITS, expected_region, file_sha, read, screen_files, sitemap_buttons, spec_sections, state_files)

from rebuild_core import *  # noqa: F401,F403
from rebuild_summary import *  # noqa: F401,F403
from rebuild_crawl import *  # noqa: F401,F403


# ---------- 編號 ----------

def site_region(site: dict, url: str) -> dict:
    reg = site.get("region")
    if isinstance(reg, dict):
        path = urlparse(url).path
        for prefix in sorted(reg, key=len, reverse=True):
            if path.startswith(prefix):
                reg = reg[prefix]
                break
        else:
            reg = next(iter(reg.values()))
    for r in CONFIG["regions"]:
        if reg in (r.get("name"), r.get("column")):
            return r
    raise SystemExit(f"錯誤｜站台 {site['key']} 的區域「{reg}」不在 project.json › regions（可用：{'、'.join(REGIONS)}）")


def used_ids() -> set[str]:
    ids = {s.key for s in spec_sections()} | set(screen_files())
    for s in sites():
        ids |= {p["id"] for p in load_state(s["key"])["pages"] if p.get("id")}
    return ids


def cmd_plan(a) -> int:
    site = site_of(a.site)
    no_compare(site, "編頁面 ID")
    st = load_state(a.site)
    used = used_ids()
    core = title_core([p.get("title", "") for p in st["pages"] if p["status"] == "已讀"])
    names = {p.get("name") for p in st["pages"] if p.get("id")}
    inc = incoming_names(link_graph(a.site, st))
    idx = page_index(st)
    follow = [p for p in st["pages"] if p.get("tab_of") and p["status"] == "已讀" and not p.get("id") and not p.get("skip") and not p.get("include")
              and idx.get(p["tab_of"], {}).get("skip")]
    for p in follow:   # 原頁不納入（set --skip）：它的頁籤獨立頁面也不編號
        p["skip"] = True
        p["note"] = "原頁不納入，頁籤頁面一併略過（要納入用 set --include）"
    if follow:
        print(f"原頁不納入，頁籤的獨立頁面 {len(follow)} 頁一併略過：" + "、".join(f"「{p.get('tab', '')}」" for p in follow[:10])
              + ("…" if len(follow) > 10 else ""))
    todo = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("id") and not p.get("skip")]
    base = {p["url"]: p.get("name") or safe_name(core(p.get("title", ""))) or safe_name(p.get("link_text", "")) or "未命名頁面" for p in todo}
    clash = {n for n in base.values() if list(base.values()).count(n) > 1}   # 這次要編的頁面彼此同名：每一頁都改用能區分的名稱
    n_new = 0
    full: dict[str, list[dict]] = {}   # 區域編號用完、沒編到的頁面
    for p in st["pages"]:
        if p["status"] != "已讀" or p.get("id") or p.get("skip"):
            continue
        r = site_region(site, p["url"])
        prefix = r["prefix"]
        num = 1
        while f"{prefix}{num:0{_DIGITS}d}" in used:
            num += 1
        if num >= 10 ** _DIGITS:   # 編號超過位數（例如 2 位數用到 C99）：不產生 C100 這種不合規則的 ID
            full.setdefault(r["name"], []).append(p)
            continue
        pid = f"{prefix}{num:0{_DIGITS}d}"
        used.add(pid)
        name = base[p["url"]]
        if name in names or name in clash or name == safe_name(site.get("name", "")):
            cap = load_cap(a.site, p) or {}
            h1 = next((s for t, s in cap.get("sem", {}).get("h", []) if t in ("h1", "h2")), "")
            alt = next((x for x in (safe_name(h1), safe_name(inc.get(p["url"], "")), safe_name(p.get("link_text", ""))) if x and x not in names and x not in clash), "")
            name = alt or f"{name}{num}"
        names.add(name)
        p.update(id=pid, name=name, region=r["name"])
        n_new += 1
    save_state(a.site, st)
    print(f"新編號 {n_new} 頁（ID 依區域字首；名稱取自網頁標題，去掉全站共同的前後綴）")
    if a.full:
        for i, p in enumerate(st["pages"], 1):
            if p.get("id"):
                print(f"  #{i} {p['id']}｜{p['name']}｜{p['region']}｜{route(p['url'])[:50]}" + ("｜略過" if p.get("skip") else ""))
    else:
        by_reg: dict[str, list[str]] = {}
        for p in st["pages"]:
            if p.get("id") and p["status"] == "已讀":
                by_reg.setdefault(p.get("region", ""), []).append(p["id"])
        for reg, ids in by_reg.items():
            ids = sorted(ids)
            print(f"  {reg}：{ids[0]}～{ids[-1]} 之間 {len(ids)} 頁" if len(ids) > 1 else f"  {reg}：{ids[0]}")
        dup = [n for n in {p.get("name") for p in st["pages"] if p.get("id")} if n and sum(q.get("name") == n for q in st["pages"]) > 1]
        if dup:
            print("  名稱重複：" + "、".join(dup[:10]))
        print(f"  各頁 ID 與名稱看 summary {a.site}（依分組列出）；逐頁清單 plan {a.site} --full")
    print("要改 ID、名稱或不納入：rebuild.py set <站台> <#序號> --id … --name … --skip")
    for reg, ps in full.items():
        num = {q["url"]: i for i, q in enumerate(st["pages"], 1)}
        print(f"！區域「{reg}」的 {_DIGITS} 位數編號已用完，{len(ps)} 頁沒編號："
              + "、".join(f"#{num[q['url']]} {q.get('tab') or q.get('name') or route(q['url'])[:30]}" for q in ps[:12])
              + ("…" if len(ps) > 12 else "") + " → 先問使用者：不要的頁面 set --skip；頁籤頁面可改當狀態圖（set <原頁> --tab 頁籤=狀態）；"
              "或依 修改專案.md 另開區域（新字首）再 plan")
    return 1 if full else 0


def cmd_set(a) -> int:
    if a.id or a.name or a.desc:
        no_compare(site_of(a.site), "設定頁面 ID、名稱、說明（只有 --skip、--include 可用）")
    st = load_state(a.site)
    p = resolve(st, a.ref)
    if a.id:
        if not PAGE_RE.match(a.id):
            print(f"錯誤｜{a.id} 不符合頁面 ID 規則")
            return 1
        if a.id != p.get("id") and a.id in used_ids():
            print(f"錯誤｜{a.id} 已被使用")
            return 1
        p["id"] = a.id
        p["region"] = expected_region(a.id)
    if a.name:
        p["name"] = safe_name(a.name)
    if a.desc:
        p["desc"] = a.desc
    if a.skip:
        p["skip"] = True
    if a.include:
        p.pop("skip", None)
        p["include"] = True
        if p["status"] in ("略過", "同型"):
            p["status"] = "待讀"
    for arg in getattr(a, "tab_name", []) or []:
        if set_tab_name(st, p, arg):
            return 1
    for arg in getattr(a, "tab", []) or []:
        if set_tab(a.site, st, p, arg):
            return 1
    save_state(a.site, st)
    print(f"已更新｜{p.get('id', '')} {p.get('name', '')} {p['url']}" + ("（略過）" if p.get("skip") else ""))
    return 0


def _tab_arg(p: dict, arg: str) -> tuple[dict | None, str]:
    old, _, new = arg.partition("=")
    item = next((t for t in p.get("tabs", []) if t["label"] == old.strip()), None)
    if not item:
        print(f"錯誤｜{p.get('id') or p['url']} 沒有名為「{old.strip()}」的頁籤（status 或 summary 看頁籤名稱）")
    return item, new.strip()


def set_tab_name(st: dict, p: dict, arg: str) -> int:
    """頁籤改名（名稱是推測的「內容：…」時）：頁籤狀態圖檔名與規格之後照新名稱。"""
    old, _, new = (x.strip() for x in arg.partition("="))
    if old in p.get("tabs_default", []) and new:   # 預設頁籤：只改名稱對照
        new = safe_name(new)
        site_label = next((k for k, v in p.get("tab_names", {}).items() if v == old), old)
        p.setdefault("tab_names", {})[site_label] = new
        p["tabs_default"] = [new if x == old else x for x in p["tabs_default"]]
        return 0
    item, new = _tab_arg(p, arg)
    if not item or not new:
        return 1
    new = safe_name(new)
    if item["label"] in p.get("tab_as", {}):
        p["tab_as"][new] = p["tab_as"].pop(item["label"])
    site_label = item.get("key", item["label"])
    p.setdefault("tab_names", {})[site_label] = new   # 重新擷取時照網站上的名稱找到頁籤，再換成新名稱
    if new != site_label:
        item["key"] = site_label
    q = next((q for q in st["pages"] if q["url"] == item.get("page")), None)
    if q:
        nu = tab_url(p["url"], new)
        q.update(url=nu, tab=new, tab_key=site_label)
        if not q.get("id"):
            q["name"] = new
        item["page"] = nu
    p["tabs_default"] = [new if x == item["label"] else x for x in p.get("tabs_default", [])]
    item["label"] = new
    return 0


def set_tab(key: str, st: dict, p: dict, arg: str) -> int:
    """頁籤當獨立頁面、頁籤狀態圖，或略過（之後重新擷取也照這個設定）。"""
    item, how = _tab_arg(p, arg)
    if not item:
        return 1
    if how not in TAB_AS:
        print(f"錯誤｜--tab 要寫 頁籤名稱={'|'.join(TAB_AS)}")
        return 1
    p.setdefault("tab_as", {})[item["label"]] = how
    folder = cap_dir(key)
    q = next((q for q in st["pages"] if q["url"] == item.get("page")), None)
    if how == "頁面" and not q and item.get("file"):
        file = next_file(st)
        (folder / item["file"]).replace(folder / file)
        q = {"url": tab_url(p["url"], item["label"]), "link_text": item["label"], "from": p["url"], "name": safe_name(item["label"]),
             "status": "已讀", "file": file, "hash": item.get("hash"), "group": f"tab:{p['url']}", "tab_of": p["url"],
             "tab": item["label"], "title": p.get("title", ""), "captured": p.get("captured"), "xv": p.get("xv")}
        st["pages"].append(q)
        for k in ("file", "hash", "svg_sha", "svg_bsha", "skip"):
            item.pop(k, None)
        item["page"] = q["url"]
    elif how == "狀態" and q:
        if q.get("id"):
            print(f"錯誤｜頁籤「{item['label']}」已編為 {q['id']}：要改成頁籤狀態圖，先依 修改專案.md 刪除該頁（規格、示意圖、網站地圖），"
                  f"再 set {key} {q['id']} --skip，重新擷取（crawl {key} --update）後照新設定")
            return 1
        stem = p["file"].replace(".json", "")
        n = 1
        while (folder / f"{stem}.t{n}.json").exists():
            n += 1
        (folder / q["file"]).replace(folder / f"{stem}.t{n}.json")
        st["pages"].remove(q)
        item.update(file=f"{stem}.t{n}.json", hash=q.get("hash"))
        item.pop("page", None)
    elif how == "略過":
        item["skip"] = True
        if q:
            q["skip"] = True
    else:
        item.pop("skip", None)
        if q:
            q.pop("skip", None)
    return 0


# ---------- 起稿片段 ----------

def page_desc_text(p: dict, cap: dict | None) -> str:
    if p.get("desc"):
        return p["desc"]
    if cap:
        h = [s for t, s in cap["sem"]["h"] if s]
        if h:
            return f"{h[0]}（現況頁面）"
    return f"{p.get('name', '')}（現況頁面）"


def cmd_draft(a) -> int:
    site = site_of(a.site)
    no_compare(site, "產生起稿片段")
    st = load_state(a.site)
    blocks, _ = shared_blocks(st, a.site)
    header = next((b for b in blocks if b["kind"] in ("header", "side")), None)
    regions: dict[str, dict] = {}
    for p in st["pages"]:
        if not p.get("id") or p.get("skip"):
            continue
        r = site_region(site, p["url"])
        reg = regions.setdefault(r["name"], {"name": r["name"], "column": r.get("column"), "prefix": r.get("prefix"),
                                             "desc": site.get("name", ""), "nodes": {}})
        seg = [s for s in urlparse(p["url"]).path.split("/") if s]
        node = seg[0] if seg else "首頁"
        cap = load_cap(a.site, p)
        reg["nodes"].setdefault(node, []).append({"id": p["id"], "name": p["name"], "desc": page_desc_text(p, cap),
                                                  "source": f"{p['url'].split('#')[0]}（{TODAY} 擷取）"})
    edges = link_graph(a.site, st)
    ids = {p["url"]: p["id"] for p in st["pages"] if p.get("id")}
    links_out = [[ids[s], t, ids[d]] for s, t, d, *_ in edges if s in ids and d in ids]
    nexts = {s for s, t, *_ in edges if STEP_WORD.search(t or "")}
    btn_common = site_buttons(load_cap(a.site, p) or {} for p in st["pages"] if p["status"] == "已讀" and not p.get("skip"))
    out = {"_說明": "網站重建的起稿片段：把 regions 併入完整的起稿描述（draft_apply.py --example 看格式），"
                   "節點依網站選單重新整理、補 title／desc；refs 寫站台。draft_apply 產生的示意圖會在 rebuild.py build 時換成描摹版。"
                   "links 是頁面之間的連結 [來源 ID, 連結文字, 目的 ID]（選單除外），flow_hint 是沿著「申請、下一步…」串起來的流程線索，"
                   "寫 flows 與頁面 buttons（[文字, \"前往 ID\"]）時參考；suggest_capture 是網址到不了、建議補擷取的畫面。",
           "refs": [{"file": site["url"], "about": f"現有網站（{site.get('name', '')}），{TODAY} 擷取 {sum(1 for p in st['pages'] if p.get('id'))} 頁",
                     "used_for": "頁面清單、畫面、欄位、名詞"}],
           "menu_hint": header["links"] if header else [],
           "menu_tree": [{"title": n, "url": u, "items": [k[0] for k in sub]} for n, u, sub in (header.get("tree") or [])] if header else [],
           "links": links_out,
           "flow_hint": [[(ids.get(u, u), t) for u, t in c] for c in flow_chains(edges)],
           "suggest_capture": {p["id"]: x for p in st["pages"] if p.get("id") and p["status"] == "已讀" and not p.get("skip")
                               for x in [suggest_captures(load_cap(a.site, p) or {}, p["url"] in nexts, btn_common)] if x},
           "regions": [dict(r, nodes=[{"title": k, "desc": "", "pages": v} for k, v in r["nodes"].items()]) for r in regions.values()]}
    path = WORK / a.site / "_起稿片段.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已產生 {path.relative_to(ROOT)}（{sum(len(n['pages']) for r in out['regions'] for n in r['nodes'])} 頁；選單：{'、'.join(out['menu_hint'][:10])}）")
    return 0


# ---------- 產生 ----------

def data_uris(key: str, cap: dict) -> dict[str, str]:
    import base64
    mime = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "svg": "image/svg+xml"}
    out = {}
    for url, name in (cap.get("img") or {}).items():
        f = cap_dir(key) / "img" / name
        if f.exists():
            out[url] = f"data:{mime[name.rsplit('.', 1)[1]]};base64," + base64.b64encode(f.read_bytes()).decode()
    return out


def crop_uris(key: str, cap: dict) -> dict[int, tuple]:
    """瀏覽器截圖裁下的圖片：{id(元素): (data URI, x, y, w, h)}（Painter 用）。"""
    import base64
    els, out = cap["els"], {}
    for i, (name, *box) in (cap.get("crops") or {}).items():
        f = cap_dir(key) / "img" / name
        if f.exists() and int(i) < len(els):
            mime = "image/png" if name.endswith(".png") else "image/jpeg"
            out[id(els[int(i)])] = (f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode(), *box)
    return out


def painter_for(key: str, cap: dict, vw: int, masking: bool = True):
    from trace_svg import Painter
    return Painter(vw, data_uris(key, cap), masking=masking, crops=crop_uris(key, cap))


def fragment_file(menu_key: str, mobile: bool = False) -> Path:
    return SHARED / f"{menu_key}{'.mobile' if mobile else ''}.svg"


def write_fragment(menu_key: str, inner: str, box: list, mobile: bool, defs: dict[str, str] | None = None) -> None:
    import svg_images
    SHARED.mkdir(parents=True, exist_ok=True)
    w = MW if mobile else VW
    fragment_file(menu_key, mobile).write_text(svg_images.finalize(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{box[3]}" viewBox="0 0 {w} {box[3]}">\n'
        f"<!-- 共用區塊外觀（網站重建擷取）：nav.py 依本檔更新各頁的 <g data-nav=\"{menu_key}\">；改選單時改本檔與網站地圖共用選單表 -->\n"
        f"{inner}\n</svg>\n", defs), encoding="utf-8")


def read_fragment(menu_key: str, mobile: bool = False) -> str | None:
    from nav import captured_inner
    return captured_inner(menu_key, mobile)


def body_sha(path: Path) -> str:
    """不含共用選單區塊內容（nav.py 會更新）與檔尾圖片資料的雜湊：判斷 SVG 是否被手動修改時用。"""
    import hashlib
    import svg_images
    if not path.exists():
        return ""
    text = svg_images.split(path.read_text(encoding="utf-8"))[0]
    text = re.sub(r'(<g data-nav="[^"]+">).*?(</g>)', r"\1\2", text, flags=re.S)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def hand_edited(path: Path, sha: str | None, bsha: str | None) -> bool:
    """本工具上次寫入後有沒有被手動修改（nav.py 更新共用選單、整理圖片資料不算）。"""
    return bool(sha) and file_sha(path) != sha and (not bsha or body_sha(path) != bsha)


def protected(pid: str, path: Path, recorded: str | None, recorded_body: str | None = None) -> str:
    """要覆蓋的 SVG 是否安全：本工具上次產生的、或 mockup 初稿未手改 → ''；否則回傳原因。"""
    if not path.exists():
        return ""
    sha = file_sha(path)
    if recorded and not hand_edited(path, recorded, recorded_body):
        return ""
    d = DESC / f"{pid}.json"
    if d.exists():
        try:
            if json.loads(d.read_text(encoding="utf-8")).get("_sha") == sha:
                return ""
        except json.JSONDecodeError:
            pass
    return "SVG 已手動修改，不覆蓋"


def desc_json(p: dict, cap: dict, svg: Path, links: list[tuple[str, str]] | None = None) -> dict:
    """links：本頁內容裡連到其他已編號頁面的連結 [(連結文字, 目的 ID)]，寫成 {label, to}，燈箱依此在畫面加「點按鈕換頁」熱區。"""
    from trace_svg import mask
    sem = cap["sem"]
    rows = []
    to = {t: d for t, d in (links or []) if t}

    def fd(f: dict) -> dict:
        return {"label": (f["label"] or f.get("group") or f["placeholder"] or f["name"] or "欄位") + ("*" if f["required"] else ""),
                "type": {"password": "text", "email": "text", "tel": "text", "number": "text", "search": "text",
                         "file": "upload"}.get(f["type"], f["type"] if f["type"] in ("text", "select", "date", "textarea", "radio", "checkbox") else "text"),
                **({"options": f["options"]} if f.get("options") else {}),
                **({"rule": rule_text(f.get("rules"))} if f.get("rules") else {})}
    tables = [t for t in sem["tables"] if t.get("columns")]
    filt = {x for t in tables for x in t.get("filters", [])}
    form = [fd(f) for f in sem["fields"] if (f["label"] or f.get("group") or f["name"]) not in filt]
    if form:
        rows.append([{"type": "form", "title": "表單", "fields": form}])
    for t in tables:
        fl = [fd(f) for f in sem["fields"] if (f["label"] or f.get("group") or f["name"]) in t.get("filters", [])]
        if fl:
            rows.append([{"type": "filters", "title": "查詢條件", "fields": fl}])
        b = {"type": "table", "title": t["caption"] or "列表", "columns": t["columns"]}
        if t.get("sample"):
            b["rows"] = [[mask(c, "td")[0] for c in r[:len(t["columns"])]] for r in t["sample"]]
        if t.get("actions"):
            b["row_actions"] = t["actions"]
        if t.get("pager"):
            b["pager"] = t["pager"]
        rows.append([b])
    if sem["buttons"]:
        rows.append([{"type": "actions", "buttons": [{"label": b, "to": to[b]} if b in to else b for b in sem["buttons"][:12]]}])
    meta = {"site": p.get("site"), "headings": sem["h"][:20]}
    rest = [{"label": t, "to": d} for t, d in (links or []) if t and t not in sem["buttons"][:12]]
    if rest:
        meta["links"] = rest[:40]   # 內容裡的其他連結（選單除外）
    if sem.get("hidden"):
        meta["hidden"] = sem["hidden"]   # 要點開才看得到的彈窗、分頁籤、摺疊內容、下拉選單、提示訊息
    return {"id": p["id"], "name": p["name"], "desc": p.get("desc") or "", "source": p["url"].split("#")[0],
            "rebuild": meta, "rows": rows, "_sha": file_sha(svg)}


def insert_stub(doc: str, pid: str, block: list[str]) -> str:
    from _common import spec_sections as secs
    lines = doc.split("\n")
    pages = [s for s in secs(doc) if PAGE_RE.match(s.key)]
    after = [s for s in pages if s.key > pid]
    if after:
        at = after[0].start - 1
    elif pages:
        at = pages[-1].end
    else:
        at = next((i for key in ("## 跨頁流程", "## 流程頁面順序", "## 更新紀錄") for i, ln in enumerate(lines) if ln.strip() == key), len(lines))
    return "\n".join(lines[:at] + block + lines[at:])


def set_mobile_line(doc: str, pid: str, value: str) -> str:
    sec = next((s for s in spec_sections(doc) if s.key == pid), None)
    if not sec:
        return doc
    lines = doc.split("\n")
    for i in range(sec.start - 1, sec.end):
        if lines[i].startswith(MOBILE_KEY):
            lines[i] = MOBILE_KEY + value
            break
    return "\n".join(lines)


_OTHER: dict[str, list] = {}


def other_indexes(key: str) -> list[dict]:
    """其他網站重建站台（上線對照的站台除外）的頁面索引；同一次 build 只讀一次（cmd_build 開頭清除）。"""
    if key not in _OTHER:
        out = []
        for site in sites():
            if site["key"] == key or is_compare(site):
                continue
            try:
                out.append(page_index(load_state(site["key"])))
            except Exception:  # noqa: BLE001  站台還沒讀過
                continue
        _OTHER[key] = out
    return _OTHER[key]


def hot_targets(st: dict, cap: dict, p: dict, height: int) -> list[list]:
    """畫面上的連結熱區：[x, y, w, h, 目標頁面 ID, 連結文字]。只留連到已編號頁面的（同型、轉址換成代表頁），連到本頁的不算
    （頁籤的獨立頁面連到原頁的算：燈箱從「功能設定」回到「餘額提領」）。"""
    own = {p["url"]}
    idxs = [page_index(st)] + other_indexes(p.get("site", ""))   # 先找本站台，再找其他網站重建站台（前台頁首的「會員登入」連到會員中心）

    def by_path(u: str) -> dict | None:   # 只差查詢參數（「登入」連到 single_login，已編號的是 single_login?backurl=…）：同路徑只有一個已編號頁面時就是它
        base = urlparse(norm(u))._replace(query="", fragment="").geturl()
        hits = {q["id"]: q for idx in idxs for q in idx.values()
                if q.get("id") and not q.get("skip") and q["status"] == "已讀" and "#" not in q["url"]
                and urlparse(q["url"])._replace(query="", fragment="").geturl() == base}
        return next(iter(hits.values())) if len(hits) == 1 else None

    def target(u: str) -> dict | None:
        for idx in idxs:
            q, hops = idx.get(norm(u)), 0
            while q and q["status"] in ("同型", "轉址") and q.get("same_as") and hops < 3:
                q, hops = idx.get(q["same_as"]), hops + 1
            if q:
                return q if q["status"] == "已讀" and q.get("id") and not q.get("skip") else None
        return by_path(u)
    out = []
    for x, y, w, h, href, text, *_ in cap.get("hot", []):
        q = target(href)
        if q and q["url"] not in own and y < height:
            out.append([x, y, w, h, q["id"], text])
    return out


def target_id(st: dict, p: dict, url: str) -> str | None:
    """網址對應的已編號頁面 ID（同型、轉址換成代表頁；本頁不算）。"""
    r = hot_targets(st, {"hot": [[0, 0, 0, 0, url, ""]]}, p, 1)
    return r[0][4] if r else None


def act_spots(st: dict, cap: dict, p: dict, others: list | None = None) -> list[list]:
    """按鈕開彈窗的熱區：本頁有補擷取的狀態圖（snap --state-of）名稱對得上彈窗標題或按鈕文字的，連到該狀態圖：
    [x, y, w, h, 本頁 ID, 按鈕文字, 狀態名稱]。換頁的按鈕已在 cap["hot"]（hot_targets）。"""
    states = [t["label"] for t in p.get("states", []) if t.get("file") or t.get("image")]
    norm_ = lambda x: re.sub(r"\s+", "", x or "")  # noqa: E731
    out = []
    for x, y, w, h, label, kind, dest, *_ in cap.get("acts", []):
        if kind != "modal" or not p.get("id"):
            continue
        hit = next((sl for sl in states if norm_(dest) and (norm_(dest) in norm_(sl) or norm_(sl) in norm_(dest))), None) or \
            next((sl for sl in states if norm_(label) in norm_(sl)), None)
        if hit and not any(o[0] <= x + w / 2 <= o[0] + o[2] and o[1] <= y + h / 2 <= o[1] + o[3] for o in others or []):
            out.append([x, y, w, h, p["id"], label, hit])
    return out


BTN_KEY = "按鈕去向（擷取）："
BTN_PLAIN = re.compile(r"^(關閉|取消|清除|重設|重新填寫|列印|登出|返回|上一頁|回上頁|全選|展開|收合|更多|×|X)$")


def button_line(st: dict, p: dict, cap: dict, common: set, old: str = "") -> str:
    """一頁按鈕的去向（擷取時讀網頁程式碼判斷，不按下去）：「異動密碼」→ B60；「驗證電子信箱」開啟彈窗「驗證信箱」；
    「儲存」送出到 /save；看不出去向的寫「去向待確認」。old 是規格現有的這一條：使用者把「待確認」改成 → 頁面 ID 的保留。"""
    kept = {m.group(1): m.group(0) for m in re.finditer(rf"「([^」]+)」\s*(?:→|前往|導向)\s*{PAGE_RE.pattern.strip('^$')}", old or "")}
    parts, seen = [], set()
    for x, y, w, h, label, kind, dest, *_ in cap.get("acts", []):
        if label in seen or label in common or BTN_PLAIN.match(label):
            continue
        seen.add(label)
        if kind == "nav":
            tid = target_id(st, p, dest)
            if tid:
                parts.append(f"「{label}」→ {tid}")
            elif norm(dest) != norm(p["url"]):
                parts.append(f"「{label}」換頁到 {urlparse(dest).path or dest}（還沒讀取或不在範圍）")
            else:
                parts.append(f"「{label}」重新整理本頁（查詢結果在本頁）")
        elif kind == "modal":
            parts.append(f"「{label}」開啟彈窗「{dest}」")
        elif kind == "post":
            parts.append(f"「{label}」送出到 {urlparse(dest).path or dest}（送出後的畫面見待補清單）")
        elif kind == "search":
            parts.append(f"「{label}」查詢，結果顯示在本頁")
        elif kind == "ajax":
            parts.append(f"「{label}」背景送出到 {urlparse(dest).path or dest}（不換頁，結果多半以提示訊息顯示）")
        elif kind == "js":
            parts.append(kept.get(label) or f"「{label}」去向待確認（呼叫網頁程式，請使用者告知或補擷取）")
    return "；".join(parts)


def apply_buttons(key: str, st: dict, doc: str, ids: set | None = None) -> str:
    """各頁規格「開發說明（AI 補充）」寫一條「按鈕去向（擷取）：」（換頁的「按鈕」→ 頁面 ID 讓燈箱加熱區）。ids：只寫這些頁。"""
    have = {s.key: s for s in spec_sections(doc)}
    read = [p for p in st["pages"] if p["status"] == "已讀" and p.get("id") and not p.get("skip") and p["id"] in have]
    caps = {p["url"]: load_cap(key, p) or {} for p in read}
    common = site_buttons(caps.values())
    for p in read:
        if ids is not None and p["id"] not in ids or not caps[p["url"]].get("acts"):
            continue
        sec = have[p["id"]]
        body = "\n".join(doc.split("\n")[sec.start - 1:sec.end])
        m = re.search(rf"^  - {re.escape(BTN_KEY)}(.*)$", body, re.M)
        line = button_line(st, p, caps[p["url"]], common, m.group(1) if m else "")
        if line:
            doc = set_dev_note(doc, p["id"], BTN_KEY, line)
            have = {s.key: s for s in spec_sections(doc)}
    return doc


def tab_spots(st: dict, cap: dict, p: dict, shown: set[str] | None = None, others: list | None = None) -> list[list]:
    """頁籤的熱區：頁籤多半不是連結（點了切換內容），cap["hot"] 沒有它們，改用畫面上頁籤文字的位置。
    [x, y, w, h, 目標頁面 ID, 頁籤名稱, 頁籤狀態]：獨立頁面的頁籤連到該頁；狀態圖的頁籤連到原頁並帶狀態名稱（燈箱切到該頁籤畫面）；
    預設頁籤連回原頁。shown：這張 SVG 正在顯示的頁籤（不加熱區）；others：已有的連結熱區（同位置的不重複）。"""
    idx = page_index(st)
    par = p if p.get("tabs") else idx.get(p.get("tab_of") or "")
    if not par or not par.get("id") or par.get("skip") or not par.get("tabs"):
        return []
    site_name = {v: k for k, v in (par.get("tab_names") or {}).items()}   # 改過名稱的頁籤：畫面上是網站上的名稱
    items = [(site_name.get(d, d), d, par["id"], d) for d in par.get("tabs_default", [])]
    for t in par["tabs"]:
        if t.get("fail") or t.get("skip"):
            continue
        if t.get("page"):
            q = idx.get(t["page"])
            if q and q.get("id") and not q.get("skip"):
                items.append((t.get("key", t["label"]), t["label"], q["id"], None))
        elif t.get("file"):
            items.append((t.get("key", t["label"]), t["label"], par["id"], t["label"]))
    texts = [e for e in cap.get("els", []) if e[0] == "t"]
    found = {}
    for screen, *_ in items:
        found[screen] = [e for e in texts if str(e[5]).strip() == screen.strip()]

    def row_score(e) -> int:   # 同一排（y 相差 6 以內）找得到幾個其他頁籤：頁籤列上的那一個，不是內文裡同名的字
        return sum(1 for k, v in found.items() if k != e[5] and any(abs(o[2] - e[2]) <= 6 for o in v))
    boxes = par.get("tab_boxes") or {}   # crawl 記下的頁籤位置（0.60.0 起）；沒有時用畫面上的頁籤文字
    out = []
    for screen, label, target, state in items:
        if label in (shown or set()):
            continue
        if boxes.get(label):
            x, y, w, h = (int(v) for v in boxes[label])
        else:
            if not found[screen]:
                continue
            e = max(found[screen], key=lambda e: (row_score(e), -e[2]))
            if len(items) > 1 and row_score(e) == 0:
                continue
            x, y, w, h = int(e[1]) - 10, int(e[2]) - 8, int(e[3]) + 20, int(e[4]) + 16
        if any(o[0] <= x + w / 2 <= o[0] + o[2] and o[1] <= y + h / 2 <= o[1] + o[3] for o in others or []):
            continue
        spot = [x, y, w, h, target, label]
        if state is not None and target == par["id"]:
            spot.append(state)
        out.append(spot)
    return out


def unnumbered_note(st: dict) -> str:
    """已讀、沒略過、還沒編號的頁面（重新擷取時新讀到的頁籤獨立頁面也在這裡）：沒編號就不會產生示意圖，也不會有熱區。"""
    todo = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("id") and not p.get("skip")]
    if not todo:
        return ""
    tabs = [p for p in todo if p.get("tab_of")]
    idx = page_index(st)
    sample = "、".join(f"{(idx.get(p['tab_of'], {}).get('id') or '?')}「{p.get('tab', '')}」" for p in tabs[:8])
    return (f"還沒編號 {len(todo)} 頁" + (f"（其中頁籤的獨立頁面 {len(tabs)} 頁：{sample}{'…' if len(tabs) > 8 else ''}）" if tabs else "")
            + "：沒編號的頁面不會產生示意圖，也不會有連結熱區 → 先回報使用者，plan（只為沒編號的頁面編，已有的 ID 不變）、"
              "要當狀態圖的頁籤用 set --tab 頁籤=狀態，再 build")


def old_mobile_hotspots(pid: str) -> dict:
    """頁面描述裡既有的手機版熱區（手機版 SVG 還在的才留）。"""
    try:
        hot = json.loads((DESC / f"{pid}.json").read_text(encoding="utf-8")).get("hotspots") or {}
    except (OSError, json.JSONDecodeError):
        return {}
    return {k: v for k, v in hot.items() if k.startswith("screens/mobile/") and (ROOT / k).exists()}


def set_mobile_hotspots(pid: str, svg: str, spots: list) -> None:
    """手機版 build：把手機版熱區寫進桌機版 build 寫好的頁面描述（沒有頁面描述就不寫）。"""
    f = DESC / f"{pid}.json"
    try:
        desc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    hot = {k: v for k, v in (desc.get("hotspots") or {}).items() if not k.startswith("screens/mobile/")}
    if spots:
        hot[svg] = spots
    desc.pop("hotspots", None)
    if hot:
        desc["hotspots"] = hot
    f.write_text(desc_text(desc), encoding="utf-8")


def desc_text(desc: dict) -> str:
    """頁面描述 JSON：熱區每張 SVG 寫成一行（數字多，逐行縮排會讓檔案變長、AI 讀了費 token），其他照常縮排。"""
    hot = desc.pop("hotspots", None)
    text = json.dumps(desc, ensure_ascii=False, indent=1)
    if hot:
        rows = ",\n".join(f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(v, ensure_ascii=False, separators=(',', ':'))}" for k, v in hot.items())
        text = text[:text.rstrip().rfind("}")].rstrip() + ',\n "hotspots": {\n' + rows + "\n }\n}"
        desc["hotspots"] = hot
    return text


def set_states_line(doc: str, pid: str, value: str) -> str:
    """規格「- 頁籤狀態圖：」：放在手機版示意圖（沒有時放 SVG 畫面原稿）下一行；value 空白時刪除這一行。"""
    sec = next((s for s in spec_sections(doc) if s.key == pid), None)
    if not sec:
        return doc
    lines = doc.split("\n")
    span = range(sec.start - 1, sec.end)
    cur = next((i for i in span if lines[i].startswith(STATES_KEY)), None)
    if cur is not None:
        if value:
            lines[cur] = STATES_KEY + value
        else:
            del lines[cur]
    elif value:
        at = next((i for i in span if lines[i].startswith(MOBILE_KEY)), None)
        at = at if at is not None else next((i for i in span if lines[i].startswith("- SVG 畫面原稿：")), None)
        if at is None:
            return doc
        lines.insert(at + 1, STATES_KEY + value)
    return "\n".join(lines)


DEV_AI_KEY = "- 開發說明（AI 補充）"


def set_dev_note(doc: str, pid: str, prefix: str, value: str) -> str:
    """規格 pid 段落「- 開發說明（AI 補充）：」底下以 prefix 開頭的那一條：有就換成 prefix＋value，沒有就加在最後一條之後。"""
    sec = next((s for s in spec_sections(doc) if s.key == pid), None)
    if not sec:
        return doc
    lines = doc.split("\n")
    head = next((i for i in range(sec.start - 1, min(sec.end, len(lines))) if lines[i].startswith(DEV_AI_KEY)), None)
    if head is None:
        return doc
    j, cur = head + 1, None
    while j < len(lines) and lines[j].startswith("  "):
        if lines[j].startswith("  - " + prefix):
            cur = j
        j += 1
    if cur is not None:
        lines[cur] = "  - " + prefix + value
    else:
        lines.insert(j, "  - " + prefix + value)
    return "\n".join(lines)


def download_source(st: dict, url: str | None) -> dict | None:
    """下載連結所在的頁面（同型頁換成代表頁）；沒有編號時回傳 None。"""
    idx = page_index(st)
    src = idx.get(url or "")
    seen = set()
    while src and src.get("same_as") and src["url"] not in seen:
        seen.add(src["url"])
        src = idx.get(src["same_as"])
    return src if src and src.get("id") and not src.get("skip") else None


def apply_downloads(key: str, st: dict, doc: str) -> tuple[str, list[str]]:
    """使用者補的下載檔（rebuild.py file，記在 pages.json › downloads）：在連結所在頁面的規格寫【下載內容】。
    回傳（規格, 寫入或更新的頁面 ID）；頁面還沒編號或沒有規格段落的，等 build 再寫。"""
    done = []
    have = {s.key for s in spec_sections(doc)}
    for d in st.get("downloads", []):
        src = download_source(st, d.get("from"))
        if not src or src["id"] not in have:
            continue
        where = f"`重建/{key}/_下載/{d['text']}`" if d.get("text") else f"`重建/{key}/_下載/{d['file']}`"
        new = set_dev_note(doc, src["id"], f"【下載內容】「{d['label']}」",
                           f"（{d['ext']}）：{d['desc']}（使用者提供的檔案，{d['added']}；內容見 {where}）")
        if new != doc:
            done.append(src["id"])
            doc = new
    return doc, done


def backup_svg(key: str, path: Path) -> None:
    """build --redraw 覆蓋手改過的 SVG 前，先備份到 重建/<站台>/_備份/<日期>/（保留相對 screens/ 的路徑）。"""
    dest = WORK / key / "_備份" / TODAY / path.relative_to(SCREENS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        dest.write_bytes(path.read_bytes())


def build_states(key: str, p: dict, st: dict, shared: list, vw: int, sdefs: dict, doc: str, skipped: list[str],
                 hot: dict | None = None, force: bool = False) -> tuple[str, int, int]:
    """畫 p 的頁籤狀態圖到 screens/states/，更新規格那一行。回傳（規格, 張數, 示意資料替換數）。
    p["states"] 是使用者操作後補的狀態（snap --state-of 擷取的照樣描摹；image --state-of 的截圖由 AI 畫，檔案存在就列進來）。"""
    from trace_svg import render_page
    have = state_files().get(p["id"], [])
    keep, parts, n, masked = set(), [], 0, 0
    for t in p.get("tabs", []) + p.get("states", []):
        if t.get("fail") or t.get("skip"):
            continue
        if t.get("image"):   # 使用者截圖：AI 照截圖畫好放在 screens/states/ 才列進規格
            old = next((f for f in have if f.name.endswith(f"__{safe_name(t['label'])}.svg")), None)
            if old:
                keep.add(old)
                parts.append(f"「{t['label']}」`screens/states/{old.name}`")
            continue
        if t.get("page"):   # 獨立頁面：寫它的 ID，燈箱不畫在這一頁
            q = next((q for q in st["pages"] if q["url"] == t["page"]), None)
            if q and q.get("id") and not q.get("skip"):
                parts.append(f"「{t['label']}」另見 {q['id']}")
            continue
        cap = load_cap(key, {"file": t.get("file")})
        if not cap:
            continue
        path = STATES_DIR / f"{p['id']}_{p['name']}__{safe_name(t['label'])}.svg"
        old = next((f for f in have if f.name.endswith(f"__{safe_name(t['label'])}.svg")), None)
        if old and hand_edited(old, t.get("svg_sha"), t.get("svg_bsha")) and force:
            backup_svg(key, old)
        elif old and hand_edited(old, t.get("svg_sha"), t.get("svg_bsha")):
            skipped.append(f"{p['id']} 頁籤狀態圖「{t['label']}」（已手動修改，不覆蓋）")
            if hot is not None:
                sp = hot_targets(st, cap, p, int(min(cap["size"][1], 12000)))
                hot[f"screens/states/{old.name}"] = sp + tab_spots(st, cap, p, {t["label"]}, sp)
            keep.add(old)
            parts.append(f"「{t['label']}」`screens/states/{old.name}`")
            continue
        painter = painter_for(key, cap, vw)
        how = "使用者操作後擷取" if t.get("manual") else "切到頁籤"
        svg = render_page(cap, f"{p['id']}｜{p['name']}（{'狀態' if t.get('manual') else '頁籤'}：{t['label']}）",
                          f"網站重建：{p['url'].split('#')[0]} {how}「{t['label']}」（{(cap.get('captured') or TODAY)[:10]} 擷取）",
                          painter, shared, vw, sdefs)
        masked += painter.masked
        STATES_DIR.mkdir(parents=True, exist_ok=True)
        if old and old != path:
            old.unlink()
        path.write_text(svg, encoding="utf-8")
        t["svg_sha"], t["svg_bsha"] = file_sha(path), body_sha(path)
        if hot is not None:
            sp = hot_targets(st, cap, p, int(min(cap["size"][1], 12000)))
            hot[f"screens/states/{path.name}"] = sp + tab_spots(st, cap, p, {t["label"]}, sp)
        keep.add(path)
        parts.append(f"「{t['label']}」`screens/states/{path.name}`")
        n += 1
    recorded = {t.get("svg_bsha") for t in p.get("tabs", []) + p.get("states", []) if t.get("svg_bsha")}
    for f in have:
        if f in keep:
            continue
        if body_sha(f) in recorded or not f.exists():
            f.unlink(missing_ok=True)
        else:
            skipped.append(f"{p['id']} 頁籤狀態圖 {f.name}（網站上已沒有這個頁籤，但檔案手動修改過，請確認是否刪除並從規格移除）")
            parts.append(f"「{f.stem.split('__', 1)[-1]}」`screens/states/{f.name}`")
    value = ""
    if parts:
        default = "、".join(p.get("tabs_default", [])) or "初始畫面"
        value = f"預設「{default}」；" + "；".join(parts)
    return set_states_line(doc, p["id"], value), n, masked


def section_of(text: str, heading: str) -> tuple[int, int] | None:
    m = re.search(rf"^{re.escape(heading)}\s*$", text, re.M)
    if not m:
        return None
    nxt = re.search(r"^## ", text[m.end():], re.M)
    return m.end(), (m.end() + nxt.start() if nxt else len(text))


def add_sitemap_buttons(site: dict, pages: list[dict]) -> list[str]:
    """網站地圖沒有按鈕的頁面：加到該區域的「<站台>（網站重建，待整理）」節點，並更新全站區域表的頁數。"""
    have = {pid for items in sitemap_buttons().values() for pid, _, _ in items}
    todo = [p for p in pages if p["id"] not in have]
    if not todo:
        return []
    text = read(SITEMAP)
    spec_name = SPEC.name
    for region in dict.fromkeys(expected_region(p["id"]) for p in todo):
        items = [p for p in todo if expected_region(p["id"]) == region]
        node = f"#### {site.get('name') or site['key']}（{'上線對照新增' if is_compare(site) else '網站重建'}，待整理）"
        lines = []
        for p in items:
            lines += [f"- [{p['id']}]({spec_name}#{p['id'].lower()}) {p['name']}", f"  - 說明：{p['_desc']}"]
        span = section_of(text, "## 網站地圖節點")
        if not span:
            raise SystemExit("錯誤｜網站地圖.md 沒有「## 網站地圖節點」章節")
        body = text[span[0]:span[1]]
        rm = re.search(rf"^### {re.escape(region)}\s*$", body, re.M)
        if not rm:
            body = body.rstrip("\n") + f"\n\n### {region}\n\n_{site.get('name', '')}_\n\n"
            rm = re.search(rf"^### {re.escape(region)}\s*$", body, re.M)
        rend = re.search(r"^### ", body[rm.end():], re.M)
        rend = rm.end() + rend.start() if rend else len(body)
        region_body = body[rm.end():rend]
        nm = region_body.find(node)
        if nm >= 0:
            nend = re.search(r"^#{3,4} ", region_body[nm + len(node):], re.M)
            at = nm + len(node) + (nend.start() if nend else len(region_body) - nm - len(node))
            new_region = region_body[:at].rstrip("\n") + "\n" + "\n".join(lines) + "\n\n" + region_body[at:].lstrip("\n")
        else:
            new_region = region_body.rstrip("\n") + "\n\n" + node + "\n\n" + \
                f"依現有網站 {site['url']} 擷取（{TODAY}），節點待依網站選單整理。\n\n頁面／按鈕：\n" + "\n".join(lines) + "\n\n"
        body = body[:rm.end()] + new_region + body[rend:]
        text = text[:span[0]] + body + text[span[1]:]
    write_counts = sitemap_buttons(text)
    for region, items in write_counts.items():
        text = re.sub(rf"^(\| {re.escape(region)} \|[^|\n]*\| )(\d+)( \|)$", lambda m: f"{m.group(1)}{len(items)}{m.group(3)}", text, flags=re.M)
    SITEMAP.write_text(text, encoding="utf-8")
    return [p["id"] for p in todo]


def write_menus() -> list[str]:
    """共用選單表（全部站台）：依各頁 SVG 實際含有的 <g data-nav> 重寫 captured 選單；
    其他選單移除改用描摹版的頁面（重建頁面的選單由擷取外觀負責）。"""
    from _common import expand_ids, mobile_files
    menus, _ = all_shared()
    files, mfiles = screen_files(), mobile_files()
    has = lambda path, key: path is not None and f'data-nav="{key}"' in read(path)
    traced, site_name = set(), {}
    for s in sites():
        site_name[s["key"]] = s
        traced |= {p["id"] for p in load_state(s["key"])["pages"] if p.get("svg_sha") and not p.get("skip")}
    text = read(SITEMAP)
    span = section_of(text, "## 共用選單")
    if not span:
        raise SystemExit("錯誤｜網站地圖.md 沒有「## 共用選單」章節")
    body = re.sub(r"^無（沒有後台區域）。\s*$", "", text[span[0]:span[1]], flags=re.M)
    notes, kept = [], []
    for ch in re.split(r"(?=^### )", body, flags=re.M):
        m = re.match(r"### .+?（nav: ([\w-]+)）", ch)
        if not m:
            kept.append(ch)
            continue
        if m.group(1) in menus or "- 樣式：captured" in ch:
            continue   # captured 選單全部重寫
        pm = re.search(r"^- 套用頁面：(.*)$", ch, re.M)
        if pm:
            pages = expand_ids(pm.group(1))
            left = [x for x in pages if x not in traced]
            if left != pages:
                if not left:
                    notes.append(f"移除選單 {m.group(1)}（頁面都改用擷取外觀）")
                    continue
                ch = ch.replace(pm.group(0), "- 套用頁面：" + " ".join(left))
                ch = re.sub(r"^(\|\s*\d+\s*\|[^|]*\|)([^|\n]*)(\|)",
                            lambda r: r.group(1) + " " + " ".join(x for x in r.group(2).split() if x not in traced) + " " + r.group(3),
                            ch, flags=re.M)
                notes.append(f"選單 {m.group(1)} 移除 {len(pages) - len(left)} 頁")
        kept.append(ch)
    kind_name = {"header": "頁首", "side": "側欄", "footer": "頁尾"}
    new = []
    for key, b in menus.items():
        ids = sorted(pid for pid, path in files.items() if has(path, key))
        if not ids:
            continue
        site = site_name[b["site"]]
        lines = [f"### {site.get('name') or site['key']}{kind_name[b['kind']]}（nav: {key}）", "", "- 樣式：captured"]
        if any(has(mfiles.get(i), key) for i in ids):
            lines.append("- 手機版樣式：captured-mobile")
        lines += [f"- 外觀：`screens/_shared/{key}.svg`（網站重建擷取；改選單時改外觀檔與下表，再執行 nav.py）",
                  f"- 套用頁面：{' '.join(ids)}", f"- 來源：{site['url']}（網站重建擷取）", "",
                  "| 順序 | 選單項目 | 反白頁面 |", "|---:|---|---|"]
        lines += [f"| {i} | {t} |  |" for i, t in enumerate(b["links"], 1)]
        if b["hidden"]:
            lines += ["", "- 下拉選單項目（畫面上收合，未畫出）：" + "、".join(b["hidden"])]
        new.append("\n".join(lines) + "\n\n")
    body = re.sub(r"\n{3,}", "\n\n", "".join(kept).rstrip("\n") + "\n\n" + "".join(new))
    SITEMAP.write_text(text[:span[0]] + "\n\n" + body.lstrip("\n") + text[span[1]:], encoding="utf-8")
    return notes


def cmd_build(a) -> int:
    from page_stub import stub
    from nav import shared_defs
    from trace_svg import fragment, render_page
    site = site_of(a.site)
    _OTHER.clear()
    only = getattr(a, "only", None)   # 上線對照套用時：只畫指定的頁面（新頁面、整頁換成系統畫面）
    if not only:
        no_compare(site, "產生示意圖與規格")
    st = load_state(a.site)
    pages = [p for p in st["pages"] if p["status"] == "已讀" and p.get("id") and not p.get("skip") and (not only or p["url"] in only)]
    if not pages:
        print("沒有已編號的頁面（先執行 plan）")
        return 1
    mobile = a.mobile
    redraw = getattr(a, "redraw", None) or []
    force = set(getattr(a, "force", None) or set()) | ({p["id"] for p in pages} if "all" in redraw else set(redraw))
    redrawn: list[str] = []
    if not mobile and not only and unnumbered_note(st):
        print("！" + unnumbered_note(st))
    if mobile:
        pages = [p for p in pages if p.get("mobile") in (True, MOBILE_YES)
                 and (cap_dir(a.site) / p["file"].replace(".json", ".m.json")).exists()]
        if not pages:
            print("沒有手機版擷取資料（現有網站沒有手機版面，或還沒判斷：rebuild.py crawl <站台> --mobile）")
            return 0 if getattr(a, "nested", False) else 1
    menus, per_site = all_shared(mobile)
    blocks = [b for b in menus.values() if b["site"] == a.site]
    per_page = per_site.get(a.site, {})
    vw = MW if mobile else VW
    # 共用區塊片段：由代表頁畫一次，各頁引用同一份
    for b in blocks:
        rep = next(p for p in st["pages"] if p["url"] == b["rep"])
        cap = load_cap(a.site, rep, mobile)
        painter = painter_for(a.site, cap, vw, masking=False)
        if not a.dry_run:
            write_fragment(b["key"], fragment(cap, b["box"], painter), b["box"], mobile, painter.defs)
    sdefs = shared_defs(mobile)
    doc = read(SPEC)
    existing = {s.key for s in spec_sections(doc)}
    files = screen_files()
    ids = {p["url"]: p["id"] for p in pages}
    page_links: dict[str, list[tuple[str, str]]] = {}   # 本頁內容裡連到其他已編號頁面的連結（頁面描述的 to）
    for src, text, dst, *_ in link_graph(a.site, st):
        if dst in ids:
            page_links.setdefault(src, []).append((text, ids[dst]))
    written, skipped, stubs, masked, states_n = [], [], [], 0, 0
    for p in pages:
        cap = load_cap(a.site, p, mobile)
        p["site"] = a.site
        folder = MOBILE_DIR if mobile else SCREENS
        path = folder / f"{p['id']}_{p['name']}.svg"
        if mobile:
            old = next(iter(MOBILE_DIR.glob(f"{p['id']}_*.svg")), None) if MOBILE_DIR.exists() else None
            why = "手機版 SVG 已手動修改，不覆蓋" if old and hand_edited(old, p.get("mobile_sha"), p.get("mobile_bsha")) else ""
        else:
            old = files.get(p["id"])
            why = protected(p["id"], old, p.get("svg_sha"), p.get("svg_bsha")) if old else ""
            if why and p["id"] in force:
                if not a.dry_run:
                    backup_svg(a.site, old)
                redrawn.append(p["id"])
                why = ""
        if why:
            skipped.append(f"{p['id']}（{why}）")
            continue
        painter = painter_for(a.site, cap, vw)
        shared = []
        for mk, box in per_page.get(p["url"], []):
            inner = read_fragment(mk, mobile) if not a.dry_run else ""
            if inner is not None:
                shared.append((mk, box, inner))
        via = f" 切到頁籤「{p['tab']}」" if p.get("tab_of") else ""
        svg = render_page(cap, f"{p['id']}｜{p['name']}", f"網站重建：{p['url'].split('#')[0]}{via}（{(p.get('captured') or TODAY)[:10]} 擷取）",
                          painter, shared, vw, sdefs)
        masked += painter.masked
        if a.dry_run:
            written.append(p["id"])
            continue
        folder.mkdir(parents=True, exist_ok=True)
        if old and old != path:
            old.unlink()
        path.write_text(svg, encoding="utf-8")
        written.append(p["id"])
        p["_desc"] = page_desc_text(p, cap)
        if mobile:
            p["mobile_sha"], p["mobile_bsha"] = file_sha(path), body_sha(path)
            doc = set_mobile_line(doc, p["id"], f"`screens/mobile/{path.name}`")
            set_mobile_hotspots(p["id"], f"screens/mobile/{path.name}", hot_targets(st, cap, p, int(min(cap["size"][1], 12000))))
            continue
        p["svg_sha"], p["svg_bsha"] = file_sha(path), body_sha(path)
        mob = next(iter(MOBILE_DIR.glob(f"{p['id']}_*.svg")), None) if MOBILE_DIR.exists() else None
        if only:
            mob = None   # 上線對照：既有的手機版不動（需要時另外處理）
        if mob and not p.get("mobile_sha"):
            mob.unlink()   # draft_apply／mockup 的手機版初稿與描摹版桌機版不一致，等手機版擷取後再補
        desc = desc_json(p, cap, path, page_links.get(p["url"]))
        # 熱區（燈箱點了換頁）：{SVG 路徑: [[x, y, w, h, 頁面 ID, 文字]]}，頁籤狀態圖另列
        spots = hot_targets(st, cap, p, int(min(cap["size"][1], 12000)))
        shown = set(p.get("tabs_default", [])) if p.get("tabs") else ({p["tab"]} if p.get("tab_of") else set())
        spots = spots + tab_spots(st, cap, p, shown, spots)
        desc["hotspots"] = {f"screens/{path.name}": spots + act_spots(st, cap, p, spots)}
        desc["hotspots"].update(old_mobile_hotspots(p["id"]))   # 手機版之後的手機版 build 再更新；手改過、略過的保留上次的
        if p["id"] not in existing:
            region = expected_region(p["id"])
            block = stub(p["id"], p["name"], p["_desc"], region, "" if only else MOBILE_TODO.format(key=a.site))
            k = block.index(f"  - 【頁面目的】{p['_desc']}")
            block.insert(k + 1, f"  - 【依據資料】現有網站 {p['url'].split('#')[0]}{via}（{(p.get('captured') or TODAY)[:10]} 擷取）")
            if cap["sem"].get("hidden"):
                block.insert(k + 2, f"  - 【點開才看得到】{hidden_text(cap['sem']['hidden'], per=5)}（網站重建擷取；要畫成畫面時請使用者操作到該畫面後 snap）")
            doc = insert_stub(doc, p["id"], block)
            existing.add(p["id"])
            stubs.append(p["id"])
        elif mob and not p.get("mobile_sha"):
            doc = set_mobile_line(doc, p["id"], MOBILE_TODO.format(key=a.site))
        if p.get("mobile") == MOBILE_NO and not only:   # 現有網站沒有手機版面：不做手機版，規格寫明原因
            mob = next(iter(MOBILE_DIR.glob(f"{p['id']}_*.svg")), None) if MOBILE_DIR.exists() else None
            if mob and hand_edited(mob, p.get("mobile_sha"), p.get("mobile_bsha")):
                skipped.append(f"{p['id']} 手機版（網站已沒有手機版面，但手機版 SVG 手動修改過，請確認是否刪除）")
            else:
                if mob:
                    mob.unlink()
                p.pop("mobile_sha", None)
                p.pop("mobile_bsha", None)
                doc = set_mobile_line(doc, p["id"], MOBILE_NO_LINE.format(why=p.get("mobile_why", ""), date=(p.get("captured") or TODAY)[:10]))
        if p.get("tabs") or p.get("states") or state_files().get(p["id"]):   # 規格段落建好後再畫頁籤狀態圖、寫那一行
            doc, ns, ms = build_states(a.site, p, st, shared, vw, sdefs, doc, skipped, desc["hotspots"], p["id"] in force)
            states_n += ns
            masked += ms
        desc["hotspots"] = {k: v for k, v in desc["hotspots"].items() if v}
        if not desc["hotspots"]:
            desc.pop("hotspots")
        DESC.mkdir(parents=True, exist_ok=True)
        (DESC / f"{p['id']}.json").write_text(desc_text(desc), encoding="utf-8")
    if a.dry_run:
        print(f"（試算）會產生 {len(written)} 張 SVG：{' '.join(written)}；略過：{'、'.join(skipped) or '無'}；"
              f"共用區塊：{'、'.join(b['key'] for b in blocks) or '無'}")
        return 0
    dl_done: list[str] = []
    if not mobile:
        doc, dl_done = apply_downloads(a.site, st, doc)
        doc = apply_buttons(a.site, st, doc)
    SPEC.write_text(doc, encoding="utf-8")
    added = [] if mobile else add_sitemap_buttons(site, [p for p in pages if p["id"] in written])
    for p in st["pages"]:
        p.pop("_desc", None)
    save_state(a.site, st)
    notes = write_menus()
    print(f"已產生 {len(written)} 張{'手機版 ' if mobile else ''}SVG：{' '.join(written)}"
          + (f"；頁籤狀態圖 {states_n} 張（screens/states/）" if states_n else ""))
    if skipped:
        print("略過：" + "、".join(skipped) + "（依 修改專案.md 對照 show 的內容局部修改；手改的內容不要了、要照網站重畫並更新熱區時，"
              f"問過使用者再 build {a.site} --redraw <ID…|all>，舊檔先備份到 重建/{a.site}/_備份/{TODAY}/）")
    if redrawn:
        print(f"重畫手改過的 {len(redrawn)} 頁：{' '.join(redrawn)}（舊檔備份在 重建/{a.site}/_備份/{TODAY}/）")
    if stubs:
        print(f"新增規格段落 {len(stubs)} 頁：{' '.join(stubs)}")
    if added:
        print(f"網站地圖新增按鈕 {len(added)} 個（放在「{site.get('name') or site['key']}（{'上線對照新增' if is_compare(site) else '網站重建'}，待整理）」節點，請依網站選單整理）")
    used = sorted({k for p in pages for k, _ in per_page.get(p["url"], [])})
    shared_text = "、".join(used) or "無"
    print(f"共用區塊：{shared_text}" + ("；" + "；".join(notes) if notes else ""))
    if masked:
        print(f"示意資料：{masked} 處疑似個資已換成示意值")
    if dl_done:
        print(f"下載內容：{len(dl_done)} 處寫進規格【下載內容】：{' '.join(dict.fromkeys(dl_done))}")
    if not mobile:
        no = [p["id"] for p in pages if p.get("mobile") == MOBILE_NO]
        if no:
            print(f"手機版：{len(no)} 頁現有網站沒有手機版面，規格寫「無相關設計」：{' '.join(no)}")
        if not a.no_mobile and any(p.get("mobile") in (True, MOBILE_YES) for p in pages):
            print("— 手機版 —")
            cmd_build(argparse.Namespace(site=a.site, mobile=True, dry_run=False, no_mobile=False, nested=True))
        elif not a.no_mobile and any(not p.get("mobile") for p in pages):
            print(f"手機版：有 {sum(not p.get('mobile') for p in pages)} 頁還沒判斷 → rebuild.py crawl {a.site} --mobile，再 build")
    if getattr(a, "nested", False):
        return 0
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "sync.py")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    tail = [ln for ln in (r.stdout + r.stderr).strip().splitlines() if ln.strip()][-6:]
    print("sync.py：\n  " + "\n  ".join(tail))
    return 0


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
