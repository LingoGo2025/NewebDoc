#!/usr/bin/env python3
"""匯出機器可讀的 SA：把規格、網站地圖、流程、系統層規格、決策清單整理成 export/sa.json，給 AI 產生 SD 與寫程式。

用法：
  python3 scripts/export_sa.py            # 產生 export/sa.json 與 export/README.md
  python3 scripts/export_sa.py --check    # 已匯出過時，檢查是否和規格一致（check.py 會呼叫）
  python3 scripts/export_sa.py --stdout   # 印到畫面，不寫檔

內容（schema "spec-studio/sa@1"）：project、glossary、roles、regions、modules、external_systems、common_rules、
system（業務物件、狀態、權限、通知、排程、服務水準）、decisions、pages（含 SA 各小節，表格轉成欄位名稱→內容）、
apis、flows（步驟與分支）、regulations、trace（全案追溯編號 → 位置與內容）。
每頁標 sa_status（待補／試做／完成）：待補的頁面只有頁面說明與畫面文字，不能當成已定案的規格。
追溯編號寫法見 規範/spec-writing.md「追溯編號」。
"""
from __future__ import annotations

import datetime
import json
import re
import sys

import dev_notes
import law_apply
from _common import (API_RE, CONFIG, PAGE_ID, PAGE_RE, ROOT, SPEC, architecture_spec, decisions_spec, flow_list,
                     glossary_spec, page_desc, read, sitemap_tree, spec_sections, system_spec)

OUT_DIR = ROOT / "export"
OUT = OUT_DIR / "sa.json"
README = OUT_DIR / "README.md"
SA_MARK = re.compile(r"\*\*SA 規格(?:（([^）]*)）)?\*\*")
TRACE_CODE = re.compile(r"^(F|E|Q|AC)\d+$")


def table_dicts(head: list[str], rows: list[list[str]]) -> list[dict]:
    return [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in rows]


def sa_sections(sa: dict) -> dict:
    """{小節標題: {"rows": [...], "items": [...]}}（表格轉成欄位名稱 → 內容）。"""
    out = {}
    for sec in (sa or {}).get("sections", []):
        rows, items = [], []
        for b in sec["blocks"]:
            if b["type"] == "table":
                rows += table_dicts(b["head"], b["rows"])
            else:
                items += b["items"]
        out[sec["title"]] = {"rows": rows, "items": items}
    return out


def flow_steps(source: str) -> list[dict]:
    alias = dict(re.findall(r'^(?:actor|participant|database|queue|collections|boundary|control|entity) "([^"]+)" as (\w+)', source, re.M))
    name = {v: k.replace("\\n", " ") for k, v in alias.items()}
    steps, branch = [], []
    for raw in source.split("\n"):
        s = raw.strip()
        m = re.match(r"^(alt|opt|loop|group)\s*(.*)$", s)
        if m:
            branch.append(f"{m.group(1)} {m.group(2)}".strip())
            continue
        if s.startswith("else") and branch:
            branch[-1] = s
            continue
        if s == "end" and branch:
            branch.pop()
            continue
        m = re.match(r"^(\w+)\s*(-+(?:\[[^\]]*\])?-*>+)\s*(\w+)\s*:\s*(.*)$", s)
        if m and m.group(1) in name and m.group(3) in name:
            steps.append({"from": name[m.group(1)], "to": name[m.group(3)], "text": m.group(4),
                          "reply": "--" in m.group(2), "branch": " / ".join(branch)})
    return steps


def build() -> dict:
    spec_text = read(SPEC)
    sections = spec_sections(spec_text)
    notes = dev_notes.parse()
    arch = architecture_spec(spec_text)
    sysspec = system_spec(spec_text)
    tree = sitemap_tree()
    buttons = {b.id: (r.name, n.title, b) for r in tree for n in r.nodes for b in n.buttons}
    flows = flow_list()
    trace: dict[str, dict] = {}
    pages = []
    for s in sections:
        if not PAGE_RE.match(s.key):
            continue
        pid = s.key
        m = SA_MARK.search(s.body)
        status = (m.group(1) or "完成") if m else "缺少"
        sa = sa_sections(notes.get(pid, {}).get("sa"))
        for title, sec in sa.items():
            for r in sec["rows"]:
                code = next(iter(r.values()), "")
                if TRACE_CODE.match(code):
                    trace[f"{pid}-{code}"] = {"page": pid, "section": title, "row": r}
                elif re.match(rf"^BR-{pid}-\d+$", code):
                    trace[code] = {"page": pid, "section": title, "row": r}
        region, node, btn = buttons.get(pid, ("", "", None))
        get = lambda k: (re.search(rf"^- {k}：(.*)$", s.body, re.M) or [None, ""])[1].strip()
        desc, desc_state = page_desc(pid)
        pages.append({
            "id": pid, "name": s.heading.split("｜", 1)[-1], "region": region, "node": node,
            "modules": [mname for mname, ids in arch.modules if pid in ids],
            "description": get("目前說明"), "map_note": btn.desc if btn else "",
            "similar": btn.similar if btn else [], "managed_by": btn.manage if btn else [],
            "svg": get("SVG 畫面原稿").strip("`"), "mobile": get("手機版示意圖"),
            "flows": [f["key"] for f in flows if pid in f["pages"]],
            "dev_notes": notes.get(pid, {}).get("ai", []), "designer_notes": notes.get(pid, {}).get("designer", []),
            "sa_status": status, "sa": sa if status != "待補" else {},
            "screen_text": s.text_list,
            "page_desc": f"screens/desc/{pid}.json" if desc else "", "page_desc_state": desc_state,
        })
    apis = [{"id": s.key, "name": s.heading.split("｜", 1)[-1], "pages": notes.get(s.key, {}).get("pages", []),
             "dev_notes": notes.get(s.key, {}).get("ai", []), "spec": sa_sections(notes.get(s.key, {}).get("api"))}
            for s in sections if API_RE.match(s.key)]
    common = sa_sections((notes.get("_common") or {}).get("sa"))
    for title, sec in common.items():
        for r in sec["rows"]:
            code = next(iter(r.values()), "")
            if re.match(r"^(CF|CB|CE|CAC)-\d+$", code):
                trace[code] = {"page": "", "section": f"全站共用規則｜{title}", "row": r}
    system = {"status": sysspec.status or "缺少"}
    for title, t in sysspec.sections.items():
        system[title] = {"head": t.head, "rows": table_dicts(t.head, t.rows), "items": t.items}
        for r in table_dicts(t.head, t.rows):
            code = r.get("編號", "")
            if re.match(r"^(OBJ|NT|JOB)-\d+$", code):
                trace[code] = {"page": "", "section": f"系統層規格｜{title}", "row": r}
    decisions = [{k: v for k, v in d.__dict__.items() if k != "line"} for d in decisions_spec(spec_text)[0]]
    for d in decisions:
        trace[d["id"]] = {"page": "", "section": "決策清單", "row": d}
    laws = law_apply.parse_spec(spec_text)
    return {
        "schema": "spec-studio/sa@1",
        "project": {"name": CONFIG.get("name", ""), "engine_version": CONFIG.get("engine_version", ""),
                    "exported": datetime.date.today().isoformat(), "spec": SPEC.name},
        "notice": "sa_status 為「待補」的頁面還沒有 SA，只能當畫面參考；「試做」是 AI 起稿待使用者確認；"
                  "含「待確認」的內容與 decisions 中狀態為待確認的項目都不可自行補成規格，實作時做成設定或保留介面。",
        "glossary": [{"term": g.term, "meaning": g.meaning, "aliases": g.aliases, "avoid": g.avoid, "note": g.note}
                     for g in glossary_spec(spec_text)],
        "roles": table_dicts(*(lambda t: (t.get("head") or [], t.get("rows", [])))(arch.tables.get("使用者", {}))),
        "regions": CONFIG.get("regions", []),
        "modules": [{"name": n, "pages": ids} for n, ids in arch.modules],
        "external_systems": table_dicts(*(lambda t: (t.get("head") or [], t.get("rows", [])))(arch.tables.get("外部系統", {}))),
        "shared_services": table_dicts(*(lambda t: (t.get("head") or [], t.get("rows", [])))(arch.tables.get("共用服務", {}))),
        "common_rules": common,
        "system": system,
        "decisions": decisions,
        "pages": pages,
        "apis": apis,
        "flows": [{"key": f["key"], "title": f["title"], "pages": f["pages"], "order": f["order"], "summary": f["summary"],
                   "steps": flow_steps(f["source"])} for f in flows],
        "regulations": {k: v for k, v in laws.items() if not k.startswith("_")},
        "trace": trace,
    }


README_TEXT = """# SA 匯出（export/）

由 `python3 scripts/export_sa.py` 產生，不手改；規格改了重新匯出。給 AI 產生系統設計（SD）與寫程式使用。

- `sa.json`：整份 SA 的結構化版本（schema `spec-studio/sa@1`）。
  - `pages[].sa_status`：待補（還沒有 SA，只能當畫面參考）、試做（AI 起稿待確認）、完成。
  - `pages[].sa`：SA 各小節，表格已轉成「欄位名稱 → 內容」。
  - `pages[].page_desc`：畫面描述 JSON（欄位、選項、按鈕），`page_desc_state` 為「最新」才和示意圖一致。
  - `system`：業務物件、狀態與生命週期、角色權限、通知、排程與批次作業、使用量與服務水準。
  - `decisions`：決策清單；狀態「待確認」的項目不可自行決定，實作時做成設定值或保留介面，並在程式註解寫 D 編號。
  - `trace`：全案追溯編號 → 位置與內容。SD、程式註解、測試名稱都用這些編號（例如 `A02-AC03`、`BR-A02-01`、`OBJ-01`、`D-004`）。
- 規則：含「待確認」的內容不可自行補成規格；「（預設規則）」是 AI 依常見做法先訂、等使用者確認的規則。
- 流程：`flows[].steps` 依循序圖順序，`branch` 是所在的 alt／else 分支。
- 規範：專案 `規範/spec-writing.md`「追溯編號」「匯出 sa.json」，SD 寫法見 `規範/sd.md`。
"""


def dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


def strip_date(text: str) -> str:
    return re.sub(r'"exported": "[^"]*"', "", text)


def main() -> int:
    data = build()
    text = dump(data)
    if "--stdout" in sys.argv:
        print(text)
        return 0
    if "--check" in sys.argv:
        if not OUT.exists():
            print("（尚未匯出 export/sa.json）")
            return 0
        if strip_date(OUT.read_text(encoding="utf-8")) != strip_date(text):
            print("✗ export/sa.json 已過期，請執行 python3 scripts/export_sa.py")
            return 1
        print("OK｜export/sa.json 與規格一致")
        return 0
    OUT_DIR.mkdir(exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    README.write_text(README_TEXT, encoding="utf-8")
    filled = sum(1 for p in data["pages"] if p["sa_status"] in ("試做", "完成"))
    print(f"已匯出 export/sa.json（{len(data['pages'])} 頁，SA 已補 {filled} 頁；{len(data['flows'])} 條流程；"
          f"決策 {len(data['decisions'])} 項；追溯編號 {len(data['trace'])} 個）與 export/README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
