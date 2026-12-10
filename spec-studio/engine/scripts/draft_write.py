"""全自動起稿：寫入 project.json、網站地圖、專案規則、架構圖、流程、規格與第 12 階段（由 draft_apply.py 拆出；指令仍用 draft_apply.py）"""
from __future__ import annotations

import colorsys
import datetime
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import law_apply
from draft_core import *  # noqa: F401,F403
from draft_screens import *  # noqa: F401,F403


# ---------- project.json ----------

def apply_project(dr: Draft) -> None:
    path = ROOT / "project.json"
    cfg = json.loads(read(path))
    old_mockup = cfg.get("mockup", {})
    cfg["regions"] = []
    for r in dr.regions:
        item = {"name": r["name"], "column": r["column"], "prefix": r["prefix"]}
        if r.get("backend"):
            item["backend"] = True
        cfg["regions"].append(item)
    cfg["ids"]["page_prefixes"] = [r["prefix"] for r in dr.regions if r["prefix"] != "API"]
    cols = [r["column"] for r in dr.regions]
    layout = [[c] for c in cols if c != "api"]
    if "api" in cols:
        if layout:
            layout[-1].append("api")
        else:
            layout.append(["api"])
    cfg["index"]["layout"] = layout
    theme = cfg.setdefault("theme", {})
    primary = (dr.d.get("brand") or {}).get("primary")
    if primary and re.fullmatch(r"#[0-9a-fA-F]{6}", primary):
        theme.update({"primary": primary.lower(), "primary_dark": shade(primary, light=0.28),
                      "primary_soft": shade(primary, light=0.93), "sidebar": shade(primary, light=0.16, sat=0.45)})
    theme["_說明"] = re.sub(r"〔待訪談第 1 階段[^〕]*〕", MARK.format(1), theme.get("_說明", ""))
    if MARK.format(1) not in theme["_說明"]:
        theme["_說明"] = MARK.format(1) + theme["_說明"]
    mockup = {k: v for k, v in old_mockup.items() if k.startswith("_")}
    name = cfg.get("name", "")
    for r in dr.regions:
        base = dict(old_mockup.get(r["column"], {}))
        if r.get("device") == "mobile":   # 這一區的頁面除了桌機版，另有手機版（screens/mobile/）
            base["mobile"] = True
        if r["column"] == "api" or not r.get("backend"):
            base.setdefault("layout", "public")
            base.setdefault("brand", "logo")
            base.setdefault("footer", [f"© {name}", "隱私權政策　聯絡方式"])
            if r["column"] != "api":
                base["nav_items"] = [n["title"] for n in r.get("nodes", [])][:5]
                base.setdefault("buttons", ["登入"])
        else:
            base.setdefault("layout", "backend")
            base["nav"] = r.get("nav") or {"org": "member", "admin": "admin"}.get(r["column"], r["column"])
            base["label"] = base.get("label") or r["name"]
            base["badge"] = r["name"]
            base.setdefault("sublabel", "")
            base.setdefault("account", "")
            role_names = [ro["name"] for ro in dr.d.get("roles", []) if r["name"] in ro.get("regions", [])]
            if not any(base.get("identity", ["", "", ""])[1:]):
                base["identity"] = ["目前身分", role_names[0] if role_names else r["name"], r.get("desc", "")[:16]]
            if not base.get("account"):
                base["account"] = (role_names[0] + "　您好") if role_names else ""
            base.setdefault("footer", [f"© {name}", "支援中心"])
        mockup[r["column"]] = base
    cfg["mockup"] = mockup
    avoid = [w for g in dr.d.get("glossary", []) for w in g.get("avoid", [])]
    if avoid:   # 名詞對照的「不要用」→ 畫面用語檢查
        cfg["term_rules"] = [{"label": "名詞對照", "desc": "畫面不用規格「名詞對照」列為「不要用」的詞",
                              "terms": list(dict.fromkeys(avoid)), "allow_pattern": "不|非|無|未"}]
    if dr.d.get("short_name"):   # 示意圖頁首與側欄用的短品牌名（專案名稱太長會被截斷）
        cfg.setdefault("brand", {})["name"] = dr.d["short_name"]
    write(path, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")


# ---------- 網站地圖.md ----------

def apply_sitemap(dr: Draft) -> None:
    path = ROOT / "網站地圖.md"
    text = read(path)
    rows = ["| 區域 | 對象／用途 | 示意圖數 |", "|---|---|---:|"]
    for r in dr.regions:
        n_pages = sum(len(node.get("pages", [])) for node in r.get("nodes", []))
        count = (f"{len(r.get('apis', []))} API＋{n_pages} 頁" if r.get("apis") else str(n_pages))
        rows.append(f"| {r['name']} | {r.get('desc', '')} | {count} |")
    text = replace_section(text, "## 全站區域", MARK.format(4) + "\n\n" + "\n".join(rows))
    out = ["節點與按鈕寫法見 `規範/workflow.md`「網站地圖寫法」。", "", MARK.format(5), ""]
    for r in dr.regions:
        out += [f"### {r['name']}", "", f"_{r.get('desc', '')}_", ""]
        for a in r.get("apis", []):
            out += [f"#### {a['name']}", "", a.get("desc", ""), "",
                    f"- 按鈕（{a['id']}）：`{a['name']}`（點擊後以燈箱顯示流程圖、傳送欄位、回傳欄位與加解密方式）",
                    f"  - 說明：{a.get('desc', '')} 欄位與介接方式待確認。",
                    f"- 流程圖：`flows/{a['flow']}.svg`",
                    f"- 細節：[畫面與流程文字規格]({SPEC_NAME}#api-{a['id'].lower()})", ""]
        for node in r.get("nodes", []):
            out += [f"#### {node['title']}", "", node.get("desc") or node["title"], "", "頁面／按鈕："]
            for p in node.get("pages", []):
                out.append(f"- [{p['id']}]({SPEC_NAME}#{p['id'].lower()}) {p['name']}")
                out.append(f"  - 說明：{p['desc']}")
                if p.get("similar"):
                    out.append("  - 類似：" + "、".join(p["similar"]))
                if p.get("manage"):
                    out.append("  - 管理：" + "、".join(p["manage"]))
            out.append("")
    text = replace_section(text, "## 網站地圖節點", "\n".join(out))
    menus = ["側欄與頂部導覽的基準；表格標題寫 `（nav: key）`，改完執行 `python3 scripts/nav.py`。", "", MARK.format(5), ""]
    has_menu = False
    for r in dr.regions:
        if not r.get("backend") or r["column"] == "api":
            continue
        standalone = {p["id"] for n in r.get("nodes", []) for p in n.get("pages", []) if p.get("kind") == "login" or p.get("bare")}
        pages = [x for x in dr.region_pages(r) if x not in standalone]   # 登入等獨立頁不畫選單
        if not pages:
            continue
        has_menu = True
        key = r.get("nav") or {"org": "member", "admin": "admin"}.get(r["column"], r["column"])
        style, kind = "sidebar", "側欄"   # 主要畫面是桌機版；手機版變體的頁籤列由 mockup.py 依同一份選單畫出
        menus += [f"### {r['name']}{kind}（nav: {key}）", "", f"- 樣式：{style}", f"- 套用頁面：{' '.join(pages)}", "",
                  "| 順序 | 選單項目 | 反白頁面 |", "|---:|---|---|"]
        for i, node in enumerate(r.get("nodes", []), 1):
            menus.append(f"| {i} | {node.get('menu') or node['title']} | {' '.join(p['id'] for p in node.get('pages', []) if p['id'] not in standalone)} |")
        menus.append("")
    if not has_menu:
        menus.append("無（沒有後台區域）。")
    text = replace_section(text, "## 共用選單", "\n".join(menus))
    text = text.rstrip("\n") + f"\n- {TODAY}：AI 依起稿描述產生區域、節點、頁面按鈕與共用選單初稿（待審閱）。\n"
    write(path, text)


# ---------- 專案規則.md ----------

def apply_rules(dr: Draft) -> None:
    path = ROOT / "專案規則.md"
    text = read(path)
    d = dr.d
    text = replace_section(text, "## 回答語言", MARK.format(1) + "\n\n" + (d.get("language") or "一律使用繁體中文（台灣用語）。"))
    area = [MARK.format(4), ""]
    for r in dr.regions:
        ids = dr.region_pages(r)
        span = f"{ids[0]}–{ids[-1]}" if len(ids) > 1 else (ids[0] if ids else "尚無頁面")
        area.append(f"- {r['name']}（字首 {r['prefix']}，{span}）：{r.get('desc', '')}")
    text = replace_section(text, "## 區域歸屬", "\n".join(area))
    biz = [MARK.format(3), ""]
    for item in d.get("answers", []):
        q, a, src = answer_parts(item)
        biz.append(f"- 起稿問答｜{q}：{with_source(a, src)}")
    for rule in d.get("rules", []):
        biz.append(f"- {with_source(*rule_parts(rule))}")
    if d.get("refs"):
        biz.append("- 起稿依據：`參考資料/`（摘要見 `參考資料/_資料摘要.md`；檔案清單見規格「規格範圍 › 參考資料」）。")
    if not d.get("rules"):
        biz.append("- 業務規則：起稿時未提供，審閱時補上。")
    if any(g.get("avoid") for g in d.get("glossary", [])):
        biz.append("- 用語限制：見規格「名詞對照」的「不要用」欄（已寫進 `project.json › term_rules`，由 `check.py` 檢查畫面）。")
    else:
        biz.append("- 用語限制：起稿時未設定（`project.json › term_rules` 為空）。")
    text = replace_section(text, "## 業務規則與用語限制", "\n".join(biz))
    primary = (d.get("brand") or {}).get("primary")
    brand = [MARK.format(1), "",
             f"- 品牌名稱：沿用專案名稱；正式標誌待提供（放 `assets/`，寫進 `project.json › brand`）。",
             f"- 主色：{primary}（起稿推測，已寫入 `project.json › theme`）。" if primary else "- 主色：沿用範本預設，待提供。",
             "- 新頁面 SVG 以 `scripts/mockup.py` 產生，配色自動套用。"]
    text = replace_section(text, "## 品牌與素材", "\n".join(brand))
    text = replace_section(text, "## 配色對照", MARK.format(8) + "\n\n架構圖入口區域、使用者與外部系統的顏色見規格「系統架構 › 圖例」；"
                           "流程圖參與者顏色見規格「流程圖參與者類別」表。")
    write(path, text)


def apply_hero(dr: Draft) -> None:
    """index.html 首頁副標（內容區 hero）：把範本的「一句話說明」標記換成起稿描述的 tagline 或說明第一句。"""
    path = ROOT / "index.html"
    tagline = dr.d.get("tagline") or re.split(r"[，。,；]", dr.d["summary"])[0]
    write(path, read(path).replace("〔待訪談第 1 階段：一句話說明〕", tagline[:40]))


def apply_summary_card(dr: Draft) -> None:
    """index.html 內容區 cards：放一張「專案摘要」折疊卡（主題、起稿問答、規模與數量、待確認數）。"""
    import html as _h
    d = dr.d
    path = ROOT / "index.html"
    text = read(path)
    answers = "".join(f"<li><b>{_h.escape(q)}</b>：{_h.escape(with_source(a, src))}</li>"
                      for q, a, src in map(answer_parts, d.get("answers", [])))
    if d.get("refs"):
        answers += (f"<li><b>起稿依據</b>：參考資料 {len(d['refs'])} 個檔案（"
                    + _h.escape("、".join(str(x.get("file", "")) for x in d["refs"][:6]) + ("…" if len(d["refs"]) > 6 else ""))
                    + "）</li>")
    counts = (f"{len(dr.regions)} 個區域、{len(dr.pages)} 頁、{len(dr.apis)} 支 API、"
              f"{len([f for f in dr.flows if not f.get('_auto')])} 條流程、{len(module_list(dr))} 個業務模組；"
              f"尚待確認 {len(d.get('pending', []))} 項")
    card = (f'\n<details class="mapfold extfold" id="project-summary"><summary><span class="fold-num" aria-hidden="true">0</span>'
            f'專案摘要｜AI 起稿・待審閱</summary><div class="ext-body">'
            f'<p class="arch-intro"><span class="ext-badge">AI 起稿・待審閱</span> {_h.escape(d["summary"])}</p>'
            f'<p class="arch-intro">規模：{_h.escape(str(d.get("scale", "未指定")))}；{counts}。</p>'
            + (f'<ul class="arch-intro">{answers}</ul>' if answers else "")
            + '</div></details>\n')
    new = re.sub(r"(<!-- \[slot:cards\] -->)(.*?)(<!-- \[/slot:cards\] -->)",
                 lambda m: m.group(1) + card + m.group(3), text, count=1, flags=re.S)
    write(path, new)


# ---------- 架構圖 ----------

PUML_HEAD = """skinparam defaultFontName "PingFang TC"
skinparam defaultFontColor #203F3C
skinparam backgroundColor #FFFFFF
skinparam shadowing false
skinparam TitleFontSize 20
skinparam TitleFontColor #087E78
skinparam rectangle {
  RoundCorner 12
  BorderThickness 2
  FontSize 13
}
skinparam packageStyle rectangle
"""


def apply_architecture(dr: Draft, name: str) -> list[list[str]]:
    """寫 architecture/ 兩張圖，回傳規格圖例列。"""
    legend: list[list[str]] = []
    roles = dr.d.get("roles", [])
    ext = dr.d.get("externals", [])
    # 系統情境圖
    lines = ["' @title 系統情境圖", f"' @summary {name}與使用者、外部系統的邊界與交換資料（AI 起稿）。", "@startuml",
             f"title 系統情境圖｜{name}", "left to right direction", PUML_HEAD]
    for i, role in enumerate(roles, 1):
        lines.append(f'actor "{role["name"]}" as U{i}')
    lines.append(f'package "{name}（平台邊界）" as P {PLATFORM[0]};line:{PLATFORM[1][1:]} {{')
    for i, r in enumerate(dr.regions, 1):
        fill, line = dr.region_color(r)
        lines.append(f'  rectangle "{r["name"]}" as E{i} {fill};line:{line[1:]}')
        legend.append(["系統情境圖", fill, line, r["name"]])
    lines.append("}")
    legend.append(["系統情境圖", PLATFORM[0], PLATFORM[1], "平台邊界"])
    for i, e in enumerate(ext, 1):
        lines.append(f'rectangle "{e["name"]}" as X{i} {EXTERNAL[0]};line:{EXTERNAL[1][1:]}')
    if ext:
        legend.append(["系統情境圖", EXTERNAL[0], EXTERNAL[1], "外部系統"])
    for i, role in enumerate(roles, 1):
        for rn in role.get("regions", []):
            idx = next(k for k, r in enumerate(dr.regions, 1) if r["name"] == rn)
            lines.append(f"U{i} --> E{idx}")
    for i, e in enumerate(ext, 1):
        label = e.get("data", "")
        lines.append(f'P --> X{i}' + (f' : {label}' if label else ""))
    lines.append("@enduml")
    write(ROOT / "architecture" / "system_context.puml", "\n".join(lines) + "\n")
    # 功能架構圖
    lines = ["' @title 功能架構圖", "' @summary 入口層（網站地圖各區）→ 業務模組（標示涵蓋頁面）→ 共用服務（AI 起稿）。", "@startuml",
             f"title 功能架構圖｜{name}", PUML_HEAD,
             f'package "入口層（網站地圖各區）" as L1 {ENTRY_FRAME[0]};line:{ENTRY_FRAME[1][1:]} {{']
    legend.append(["功能架構圖", ENTRY_FRAME[0], ENTRY_FRAME[1], "入口層外框"])
    for i, r in enumerate(dr.regions, 1):
        fill, line = dr.region_color(r)
        ids = dr.region_pages(r)
        lines.append(f'  rectangle "{r["name"]}\\n{ids_text(ids) or "（尚無頁面）"}" as E{i} {fill};line:{line[1:]}')
        legend.append(["功能架構圖", fill, line, f"入口層：{r['name']}"])
    lines += [f"  E{i} -[hidden]right- E{i + 1}" for i in range(1, len(dr.regions))] + ["}"]
    modules = module_list(dr)
    if modules:
        lines.append(f'package "業務模組" as L2 {MODULE_FRAME[0]};line:{MODULE_FRAME[1][1:]} {{')
        for i, (mname, ids) in enumerate(modules, 1):
            lines.append(f'  rectangle "{mname}\\n{ids_text(ids)}" as M{i} {MODULE_BOX[0]};line:{MODULE_BOX[1][1:]}')
        lines += [f"  M{i} -[hidden]right- M{i + 1}" for i in range(1, len(modules)) if i % 5]   # 每排 5 個
        lines += [f"  M{i - 5} -[hidden]down- M{i}" for i in range(6, len(modules) + 1, 5)] + ["}"]
        legend += [["功能架構圖", MODULE_FRAME[0], MODULE_FRAME[1], "業務模組外框"],
                   ["功能架構圖", MODULE_BOX[0], MODULE_BOX[1], "業務模組"]]
    if dr.services:
        lines.append(f'package "共用服務" as L3 {SERVICE_FRAME[0]};line:{SERVICE_FRAME[1][1:]} {{')
        for i, s in enumerate(dr.services, 1):
            lines.append(f'  rectangle "{s["name"]}" as S{i} {SERVICE_BOX[0]};line:{SERVICE_BOX[1][1:]}')
        lines += [f"  S{i} -[hidden]right- S{i + 1}" for i in range(1, len(dr.services))] + ["}"]
        legend += [["功能架構圖", SERVICE_FRAME[0], SERVICE_FRAME[1], "共用服務外框"],
                   ["功能架構圖", SERVICE_BOX[0], SERVICE_BOX[1], "共用服務"]]
    lines += ["L1 -[hidden]down- L2" if modules else "", "L2 -[hidden]down- L3" if modules and dr.services else "", "@enduml"]
    write(ROOT / "architecture" / "functional_architecture.puml", "\n".join(x for x in lines if x is not None) + "\n")
    return legend


def module_list(dr: Draft) -> list[tuple[str, list[str]]]:
    order = [m["name"] for m in dr.d.get("modules", [])]
    found: dict[str, list[str]] = {}
    for item in [*dr.apis, *dr.pages]:
        m = item.get("module")
        if m:
            found.setdefault(m, []).append(item["id"])
    names = [n for n in order if n in found] + [n for n in found if n not in order]
    return [(n, sorted(found[n], key=id_key)) for n in names]


def id_key(pid: str) -> tuple:
    m = re.match(r"([A-Z]+)(\d+)", pid)
    return (m.group(1), int(m.group(2))) if m else (pid, 0)


# ---------- 流程 ----------

def flow_participants(dr: Draft, f: dict) -> list[tuple[str, str]]:
    names: list[str] = []
    for s in f.get("steps", []):
        m = STEP_RE.match(s)
        if m:
            for n in (m.group(1).strip(), m.group(3).strip()):
                if n not in names:
                    names.append(n)
    roles = {r["name"] for r in dr.d.get("roles", [])}
    out = []
    for n in names:
        kind = "actor" if n in roles else ("database" if ("資料庫" in n or n.endswith("DB")) else "participant")
        out.append((kind, n))
    return out


def participant_cat(dr: Draft, kind: str, name: str) -> str:
    if kind == "database":
        return "data"
    roles = {r["name"]: r for r in dr.d.get("roles", [])}
    if name in roles:
        regs = [r for r in dr.regions if r["name"] in roles[name].get("regions", [])]
        cats = {COLUMN_CAT.get(r["column"], "cross") for r in regs}
        return cats.pop() if len(cats) == 1 else "cross"
    m = re.search(r"\b(API\d{2}|[A-Z]\d{2})\b", name)
    if m:
        r = dr.page_region(m.group(1))
        if r:
            return COLUMN_CAT.get(r["column"], "cross")
    if name in {a["name"] for a in dr.apis}:
        return "api"
    if name in dr.region_ext:
        return "external"
    return "service"


def apply_flows(dr: Draft) -> dict[str, list[str]]:
    """寫 flows/*.puml，回傳 {類別: [參與者]}。"""
    cats: dict[str, list[str]] = {}
    for f in dr.flows:
        parts = flow_participants(dr, f)
        alias = {}
        decl = []
        for i, (kind, n) in enumerate(parts, 1):
            alias[n] = f"P{i}"
            decl.append(f'{kind} "{n}" as P{i}')
            cat = participant_cat(dr, kind, n)
            if cat != "data" and n not in cats.setdefault(cat, []):
                cats[cat].append(n)
        order = f.get("order", "")
        pages = re.findall(r"[A-Z]+\d+", order)
        head = [f"' @title {f['title']}", f"' @pages {','.join(pages)}"]
        if len(pages) > 1:
            head.append(f"' @order {order}")
        head.append(f"' @summary {f.get('summary', '')}")
        body = []
        for s in f.get("steps", []):
            m = STEP_RE.match(s)
            if m:
                body.append(f"{alias[m.group(1).strip()]} {m.group(2)} {alias[m.group(3).strip()]} : {m.group(4)}")
            else:
                line = s
                if re.match(r"^\s*note\b", s):   # note right of 參與者 : … ／ note over 甲, 乙 : …
                    head_part, sep, tail = s.partition(":")
                    for n in sorted(alias, key=len, reverse=True):
                        head_part = head_part.replace(n, alias[n])
                    line = head_part + sep + tail
                body.append(line)
        write(ROOT / "flows" / f"{f['key']}.puml", "\n".join(head + ["@startuml", *decl, "", *body, "@enduml"]) + "\n")
    return cats


# ---------- 規格 ----------

COMMON_RULES = """{mark}

#### 共用欄位規則

| 編號 | 欄位 | 規則 | 錯誤 |
|---|---|---|---|
| CF-01 | 姓名 | 去除前後空白後 1–50 字（預設規則） | CE-01 |
| CF-02 | 電子信箱 | Email 格式；上限 254 字（預設規則） | CE-01、CE-02 |
| CF-03 | 手機號碼 | 09 開頭 10 碼；可輸入「-」與空格，存檔時去除（預設規則） | CE-01、CE-03 |
| CF-04 | 日期 | YYYY-MM-DD；區間查詢的起日不得晚於迄日（預設規則） | CE-04 |

#### 共用表單行為

| 編號 | 行為 | 規則 |
|---|---|---|
| CB-01 | 防止重複送出 | 送出後按鈕鎖定並顯示處理中，完成或失敗後恢復（預設規則） |
| CB-02 | 離開未儲存 | 有未儲存的修改時，離開頁面前提醒（預設規則） |
| CB-03 | 列表 | 預設每頁 20 筆，依更新時間新到舊排列（預設規則） |

#### 共用錯誤文案

| 編號 | 情境 | 文案 |
|---|---|---|
| CE-01 | 必填未填 | 此欄位為必填（預設規則） |
| CE-02 | Email 格式錯誤 | 請輸入正確的電子信箱（預設規則） |
| CE-03 | 手機格式錯誤 | 請輸入 09 開頭的 10 碼手機號碼（預設規則） |
| CE-04 | 日期區間錯誤 | 起日不得晚於迄日（預設規則） |
| CE-05 | 系統錯誤 | 系統忙碌中，請稍後再試（預設規則） |

#### 共用驗收條件

| 編號 | 驗收條件 |
|---|---|
| CAC-01 | 必填與格式錯誤依 CF、CE 顯示，未通過時不送出（預設規則） |
| CAC-02 | 送出成功顯示成功訊息，失敗顯示 CE-05 且保留已填內容（預設規則） |

#### 非功能需求

- 瀏覽器、無障礙、安全、個資保護、效能：待確認。
"""


def api_section(a: dict) -> str:
    caller = a.get("caller") or "待確認"
    return f"""<a id="api-{a['id'].lower()}"></a>
### {a['id']}｜{a['name']}

- 目標：{a.get('desc', '')}
- 流程：見流程圖；呼叫方式、欄位與驗證方式待確認。
- 流程圖：`flows/{a['flow']}.svg`；PlantUML：`flows/{a['flow']}.puml`
- 規格狀態：AI 起稿；欄位、驗證、加解密與錯誤碼待確認。
- 開發說明（AI 補充）：
  - 【API 目的】{a.get('desc', '')}
  - 【待確認】網址、傳送與回傳欄位、驗證與加密方式、錯誤碼。
- 開發說明（設計者補充）：

**API 規格（待確認）**

> AI 起稿：各小節待補，不自行補成規格。

#### 介接資訊

| 項目 | 內容 |
|---|---|
| 呼叫方 | {caller} |
| 接收方 | 本平台 |
| 網址 | 待確認 |
| 方法與編碼 | 待確認 |
| 回傳方式 | 待確認 |

#### 傳送欄位

| 欄位 | 英文欄位名稱 | 必填 | 型態 | 欄位大小 | 說明 |
|---|---|---|---|---|---|
| 待確認 | 待確認 | 待確認 | 待確認 | 待確認 | 待確認 |

#### 回傳欄位

| 欄位 | 英文欄位名稱 | 型態 | 欄位大小 | 說明 |
|---|---|---|---|---|
| 待確認 | 待確認 | 待確認 | 待確認 | 待確認 |

#### 加解密方式

- 待確認。
"""


def apply_spec(dr: Draft, legend: list[list[str]], cats: dict[str, list[str]]) -> None:
    import page_stub   # 頁面段落骨架與 page_stub.py 相同
    path = ROOT / SPEC_NAME
    text = read(path)
    d = dr.d
    flows_of: dict[str, list[dict]] = {}
    for f in dr.flows:
        for pid in re.findall(r"[A-Z]+\d+", f.get("order", "")):
            flows_of.setdefault(pid, []).append(f)
    scope = [f"- 專案說明：{d['summary']} {MARK.format(1)}",
             f"- 畫面示意圖：{len(dr.pages)} 頁。", f"- API：{len(dr.apis)} 支。", f"- 跨頁流程圖：{len(dr.flows)} 條。",
             "- 系統架構圖：2 張（系統情境圖、功能架構圖），見「系統架構」章；PlantUML 原稿放 `architecture/`。"]
    if d.get("refs"):
        scope += ["", "#### 參考資料", "",
                  MARK.format(1) + " 起稿時讀過的使用者資料，放在 `參考資料/`（摘要見 `參考資料/_資料摘要.md`）；"
                  "內容標「依：檔名」者來自資料，其餘為 AI 推測。", "",
                  "| 檔案 | 內容 | 用在 |", "|---|---|---|"]
        scope += [f"| {str(x.get('file', '')).replace('|', '／')} | {str(x.get('about', '')).replace('|', '／')} | "
                  f"{_source(x.get('used_for')).replace('|', '／') or '—'} |" for x in d["refs"]]
    if d.get("benchmark"):
        scope += ["", "#### 功能範圍比對", "", MARK.format(5) + " AI 依同類成熟產品常見功能列出，逐項標示第一版是否納入。", "",
                  "| 功能 | 範圍 | 對應頁面 | 說明 |", "|---|---|---|---|"]
        scope += [f"| {b['feature']} | {b['scope']} | {'、'.join(b.get('pages', [])) or '—'} | "
                  f"{'；'.join(x for x in (b.get('note', ''), '依：' + _source(b.get('source')) if b.get('source') else '') if x)} |"
                  for b in d["benchmark"]]
    if d.get("journeys"):
        scope += ["", "#### 使用情境走查", "", MARK.format(5) + " 每個角色的主要任務，從進入網站寫到完成；頁面清單與流程依此補齊。", ""]
        for j in d["journeys"]:
            scope.append(f"- **{j.get('role', '')}｜{j.get('task', '')}**")
            scope += [f"  {i}. {st}" for i, st in enumerate(j.get("steps", []), 1)]
            if j.get("exceptions"):
                scope.append("  - 例外：" + "；".join(j["exceptions"]))
    text = replace_section(text, "## 規格範圍", "\n".join(scope))
    gloss_intro = [ln for ln in section_body(text, "## 名詞對照") if ln.startswith("> ")]
    cell = lambda v: (v if isinstance(v, str) else "、".join(v or [])).replace("|", "／")
    gloss = gloss_intro + ["", MARK.format(3) + " AI 依主題推測本案容易誤會的名詞，審閱時逐項確認。", "",
                           "| 統一用詞 | 意思 | 也會被說成 | 不要用 | 備註 |", "|---|---|---|---|---|"]
    gloss += [f"| {cell(g['term'])} | {cell(g.get('meaning', ''))} | {cell(g.get('aliases'))} | {cell(g.get('avoid'))} | {cell(g.get('note', ''))} |"
              for g in d.get("glossary", [])]
    text = replace_section(text, "## 名詞對照", "\n".join(gloss))
    text = replace_section(text, "#### 讀圖說明", "\n".join([
        "| 圖 | 讀圖說明 |", "|---|---|",
        f"| 系統情境圖 | 中間的方框是本平台，裡面是對外入口（網站地圖各區）；左邊是使用者，右邊是外部系統。{MARK.format(8)} |",
        f"| 功能架構圖 | 由上往下分三層：入口層是網站地圖各區，中間是業務模組（每塊下方是涵蓋的頁面），下方是共用服務。{MARK.format(6)} |"]))
    text = replace_section(text, "#### 圖例", "\n".join(["| 圖 | 底色 | 框線 | 意義 |", "|---|---|---|---|"]
                                                        + [f"| {a} | {b} | {c} | {m} |" for a, b, c, m in legend]))
    users = [MARK.format(2), "", "| 使用者 | 使用區域 | 說明 |", "|---|---|---|"]
    for role in d.get("roles", []):
        users.append(f"| {role['name']} | {'、'.join(role.get('regions', []))} | {role.get('desc', '')} |")
    text = replace_section(text, "#### 使用者", "\n".join(users))
    ext = ["- 首頁「外部系統串接」區塊直接讀取本表，依需求類別分組顯示，不另外維護。", "", MARK.format(8), ""]
    if d.get("externals"):
        ext += ["| 外部系統 | 需求類別 | 交換資料 | 依據 | 狀態 |", "|---|---|---|---|---|"]
        for e in d["externals"]:
            ext.append(f"| {e['name']} | {e.get('category', '系統需求')} | {e.get('data', '')} | {e.get('basis', '')} | "
                       f"{e.get('status') or '待確認'} |")
    else:
        ext.append("無。")
    text = replace_section(text, "#### 外部系統", "\n".join(ext))
    modules = module_list(dr)
    covered = {pid for _, ids in modules for pid in ids}
    loose = [x["id"] for x in [*dr.apis, *dr.pages] if x["id"] not in covered]
    mod = [MARK.format(6), "", "| 模組 | 涵蓋頁面 |", "|---|---|"] + [f"| {n} | {'、'.join(ids)} |" for n, ids in modules]
    if loose:
        mod += ["", f"- 暫不歸入模組：{'、'.join(loose)}（起稿時未歸類）"]
    text = replace_section(text, "#### 業務模組", "\n".join(mod))
    svc = [MARK.format(6), ""]
    if dr.services:
        svc += ["| 共用服務 | 用途 | 連到的外部系統 |", "|---|---|---|"]
        svc += [f"| {s['name']} | {s.get('use', '')} | {s.get('external') or '—'} |" for s in dr.services]
    else:
        svc.append("無。")
    text = replace_section(text, "#### 共用服務", "\n".join(svc))
    # 流程圖參與者類別：保留說明，重建表格
    labels = {"front": "前台", "member": "會員中心", "mgr": "後台", "cross": "跨區", "api": "API", "service": "平台服務",
              "external": "外部系統", "data": "資料"}
    for r in dr.regions:
        if r["column"] in COLUMN_CAT:
            labels[COLUMN_CAT[r["column"]]] = r["name"]
    table = ["流程圖（flows 目錄的 PUML）參與者依下表上色，由 `flow_sync.py` 自動加上類別與樣式，不手動寫顏色；新增參與者時先加進本表。`database` 一律歸「資料」。",
             "", "| 類別 | 代號 | 底色 | 框線 | 參與者 |", "|---|---|---|---|---|"]
    for code, fill, line in FLOW_CATS:
        who = "（所有 database）" if code == "data" else "、".join(cats.get(code, []))
        table.append(f"| {labels[code]} | {code} | {fill} | {line} | {who} |")
    text = replace_section(text, "#### 流程圖參與者類別", "\n".join(table))
    rules_body = ('<a id="common-rules"></a>\n\n> 各頁「SA 規格」只寫本頁特有內容，以下規則各頁共用，引用時寫編號（如 CF-01）。'
                  "標「（預設規則）」者確認一次即全站適用。\n\n" + COMMON_RULES.format(mark=MARK.format(10)))
    text = replace_section(text, "## 全站共用規則（試做）", rules_body)
    api = ["> 一支 API 對應一個網址。每支 API 以 `### API01｜名稱` 開段，寫法見 `規範/spec-writing.md`「API 規格」。", "",
           MARK.format(9), ""]
    api += [api_section(a) for a in dr.apis] if dr.apis else ["本專案沒有對外 API。"]
    text = replace_section(text, "## API 介接", "\n".join(api))
    pages = ["> 每頁以 `<a id=\"a01\"></a>`、`### A01｜頁面名稱` 開段，含區域、目前說明、SVG 畫面原稿、對應流程、開發說明與 SA 規格；寫法見 `規範/spec-writing.md`。", ""]
    for p in sorted(dr.pages, key=lambda x: id_key(x["id"])):
        region = dr.page_region(p["id"]) or p["_region"]
        block = page_stub.stub(p["id"], p["name"], p["desc"], f"{region['name']}／{p['_node']['title']}", mobile_line(p))
        fl = flows_of.get(p["id"], [])
        if fl:
            at = next(i for i, ln in enumerate(block) if ln.startswith("- SVG 畫面原稿："))
            block.insert(at + 1, "- 對應流程：" + "、".join(f"[{f['title']}](#flow-{f['key']})" for f in fl))
        # 開發說明（AI 補充）：除了頁面目的，再列描述裡已有的欄位、操作與待確認
        dev_at = block.index("- 開發說明（設計者補充）：")
        def _label(x):
            return (x[0] if isinstance(x, (list, tuple)) else x.get("label", "") if isinstance(x, dict) else str(x)).rstrip("*").strip()
        extra = []
        cols = [_label(x) for x in (p.get("fields") or [])] or list(p.get("columns") or [])
        if cols:
            extra.append(f"  - 【主要欄位】{'、'.join(cols[:10])}（示意，正式欄位見 SA 規格）")
        ops = [_label(x) for x in (p.get("buttons") or [])] + list(p.get("row_actions") or []) + list(p.get("table_actions") or [])
        if ops:
            extra.append(f"  - 【操作】{'、'.join(dict.fromkeys(o for o in ops if o))}")
        if p.get("pending"):
            extra.append(f"  - 【待確認】{'；'.join(p['pending'])}")
        if p.get("source"):
            extra.append(f"  - 【依據資料】{_source(p['source'])}（`參考資料/`）")
        block[dev_at:dev_at] = extra
        # 初版 SA 維持（待補）骨架，只在「摘要｜本頁待確認」列出待確認事項（逐頁細節留到第 11 階段）
        at = block.index("#### 摘要｜本頁待確認") + 1
        pend = list(p.get("pending", [])) + ["欄位、規則與導向是否符合實際作業"]
        block[at:at] = ["", "| 編號 | 問題 | 影響 |", "|---|---|---|",
                        *[f"| Q{i:02d} | {q} | {p['id']} |" for i, q in enumerate(pend, 1)], ""]
        pages += block
    text = replace_section(text, "## 頁面", "\n".join(pages))
    flows = ["> 每條流程以 `<a id=\"flow-<key>\"></a>`、`### 流程名稱` 開段，列頁面、流程摘要、SVG 與 PlantUML 路徑；原稿放 `flows/<key>.puml`。", "",
             MARK.format(7), ""]
    for f in dr.flows:
        pages_ = re.findall(r"[A-Z]+\d+", f.get("order", ""))
        flows += [f'<a id="flow-{f["key"]}"></a>', f"### {f['title']}", "", f"- 頁面：{', '.join(pages_)}",
                  f"- 流程摘要：{f.get('summary', '')}", f"- SVG：`flows/{f['key']}.svg`；PlantUML：`flows/{f['key']}.puml`", ""]
    text = replace_section(text, "## 跨頁流程", "\n".join(flows))
    order_rows = [f"| {f['title']}（{f['key']}） | {f.get('order', '').replace(',', ' → ')} | {f.get('summary', '')} |"
                  for f in dr.flows if len(re.findall(r"[A-Z]+\d+", f.get("order", ""))) > 1]
    intro = ("流程原稿（`flows/*.puml`）以 `@order` 標示頁面先後，供流程圖頁面圖例與燈箱「流程位置」使用。"
             "寫法：逗號分隔先後，`|` 表示並列頁面，例如 `C01,A01|A02`。")
    text = replace_section(text, "## 流程頁面順序", intro + ("\n\n| 流程 | 建議順序 | 說明 |\n|---|---|---|\n" + "\n".join(order_rows)
                                                              if order_rows else ""))
    from _common import DECISION_HEAD, DECISION_INTRO, decision_category, decision_row
    drows = []
    for i, x in enumerate(d.get("pending", []), 1):
        x = x if isinstance(x, dict) else {"item": str(x)}
        item = with_source(x.get("item") or x.get("q") or "", _source(x.get("source")))
        drows.append({"id": f"D-{i:03d}", "item": item, "category": x.get("category") or decision_category(item),
                      "options": x.get("options") or "—", "impact": x.get("impact") or "全案", "status": "待確認", "decided": "—"})
    pend = [DECISION_INTRO, "", "| " + " | ".join(DECISION_HEAD) + " |", "|" + "---|" * len(DECISION_HEAD),
            *[decision_row(r) for r in drows]]
    text = replace_section(text, "## 尚待確認的產品／介接事項", "\n".join(pend))
    text = text.rstrip("\n") + (f"\n- {TODAY}：AI 依起稿描述產生初稿（{len(dr.pages)} 頁、{len(dr.apis)} 支 API、{len(dr.flows)} 條流程），"
                                "標「AI 起稿」者待審閱。\n")
    write(path, text)


# ---------- 第 12 階段：舊系統移轉、相關法規 ----------

def apply_optional(dr: Draft) -> None:
    """選填兩章與 index.html 對應區塊：移轉寫第一輪內容；法規寫初查結果（law_apply.py，沒有來源的只寫名稱）。"""
    spec_path = ROOT / SPEC_NAME
    text = read(spec_path)
    mig = dr.d.get("migration") or {}
    if mig.get("system"):
        mig_lines = [f"- 舊系統：{mig['system']}", f"- 移轉範圍：{mig.get('scope') or '待確認'}",
                     "- 資料對照、切換方式、並行期間與時程：待確認。"]
        mig_html = f"舊系統：{mig['system']}；移轉範圍：{mig.get('scope') or '待確認'}；資料對照、切換方式與時程待確認。"
    else:
        mig_lines = ["- 起稿問答：沒有需要移轉的舊系統。"]
        mig_html = "起稿問答：沒有需要移轉的舊系統。"
    for key, title, lines in (("migration-plan", "## 舊系統移轉計畫（選填）", mig_lines),):
        body = [f'<a id="{key}"></a>', "", "- 狀態：AI 起稿，待審閱。" + MARK.format(12),
                "- 首頁對應：`index.html` 同名折疊區塊。", *lines]
        text = replace_section(text, title, "\n".join(body))
    text = replace_section(text, law_apply.HEADING, "\n".join(law_apply.spec_lines(dr.d, MARK.format(12))))
    write(spec_path, text)
    idx = ROOT / "index.html"
    html = read(idx)
    html = re.sub(r"(<!-- \[slot:regulations\] -->).*?(<!-- \[/slot:regulations\] -->)",
                  lambda m: m.group(1) + law_apply.slot_html(dr.d, mark=True) + m.group(2), html, flags=re.S)
    for slot, msg in (("migration", mig_html),):
        html = re.sub(rf"(<!-- \[slot:{slot}\] -->).*?(<!-- \[/slot:{slot}\] -->)",
                      lambda m: f'{m.group(1)}<p class="arch-intro"><span class="ext-badge">AI 起稿・待審閱</span> {msg}'
                                f'文字版見規格同名章節。</p>{m.group(2)}', html, flags=re.S)
    write(idx, html)
    rules = ROOT / "專案規則.md"
    s = read(rules)
    s = re.sub(r"〔待訪談第 12 階段[^〕]*〕", MARK.format(12) + "已依起稿描述寫入第一輪內容，見規格兩章。", s)
    write(rules, s)


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
