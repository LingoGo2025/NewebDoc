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
from compare_match import *  # noqa: F401,F403
from compare_diff import *  # noqa: F401,F403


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
        print(f"→ 一頁都沒讀到{('（' + bad + '）') if bad else ''}：請使用者確認網址正確、網站開著（測試站可能要連 VPN 或公司網路），再執行 compare.py start {a.url}；"
              f"如果是 AI 工具的沙盒擋住連網或開瀏覽器，用允許連網／提升權限的方式重跑同一個指令，不要改用 AI 自己的瀏覽器手動比對")
        return 1
    if left:
        print(f"→ 還有 {left} 頁沒讀完（每次最多讀 8 分鐘）：再執行 compare.py start {a.url} 接著讀；讀完才比對")
        return 0
    if login:
        print(f"提醒｜有 {login} 頁要登入才看得到：rebuild.py login {key}，請使用者自己登入後回覆，再執行 compare.py start {a.url}；這次先比對已讀到的頁面")
    print()
    had = any(v.get("confirmed") for v in load_map(key).get("pages", {}).values())
    cmd_match(argparse.Namespace(site=key, full=False, set=None, accept=False))
    mp = load_map(key).get("pages", {})
    unsure = [u for u, v in mp.items() if v.get("id") and not (v.get("confirmed") or v.get("level") == "高")]
    print()
    if not any(v.get("confirmed") or v.get("level") == "高" for v in mp.values()):
        print(f"→ 還沒有可以比對的頁面：先依上面的確認題請使用者確認頁面對應（問完就停）；回覆後 compare.py match {key} --set '#序號=ID' … [--accept]，"
              f"再 compare.py diff {key}")
        return 0
    # 第一次也直接比：只比使用者確認過與高把握的配對（diff 本來就只比這些），要確認的頁面等使用者回覆後再補比
    cmd_diff(argparse.Namespace(site=key, page=None, full=False))
    print()
    if not had or unsure:
        print(f"→ 回報：讀到的頁數、上面的頁面對應與差異摘要，接著附上配對確認題（{'第一次對照，請使用者看一眼高把握的配對；' if not had else ''}"
              f"{f'要確認 {len(unsure)} 頁' if unsure else '沒有要逐頁確認的'}），問完就停。"
              f"回覆後 compare.py match {key} --set '#序號=ID' … [--accept]，再 compare.py diff {key} 補比；"
              f"之後 compare.py decide {key} --ask 逐條決定。")
    else:
        print(f"→ 回報：差異摘要；還有沒決定的差異時接著 compare.py decide {key} --ask 產生確認題（問完就停）。")
    print(f"  （之後系統修好要重跑，同樣執行 compare.py start {a.url}）")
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
