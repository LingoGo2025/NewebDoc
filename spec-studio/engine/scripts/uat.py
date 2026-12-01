#!/usr/bin/env python3
"""情境驗收劇本：把規格的「使用情境走查」與跨頁流程排成業務人員看得懂的驗收步驟，寫到 驗收劇本.md。

用法：
  python3 scripts/uat.py          # 產生或更新 驗收劇本.md
  python3 scripts/uat.py --check  # 只檢查是否過期（check.py 會在檔案存在時呼叫）

業務人員不必讀 SA 明細表：照劇本在 index.html 走一遍示意圖（燈箱可開「點按鈕換頁」），在「結果」欄寫 ✓ 或意見，
AI 再依意見修改規格。對照驗收條件以追溯編號（<頁面ID>-AC01）列出，SA 還是待補的頁面寫「SA 待補」。
本檔由工具產生，不手改；規格、走查或流程改了重新執行。寫法見 規範/spec-writing.md「情境驗收劇本」。
"""
from __future__ import annotations

import re
import sys

import dev_notes
from _common import CONFIG, PAGE_ID, PAGE_RE, ROOT, SPEC, flow_list, read, spec_sections

OUTPUT = ROOT / "驗收劇本.md"


def journeys(spec_text: str) -> list[dict]:
    """規格「#### 使用情境走查」：- **角色｜任務**，下接 1. 2. … 步驟與 - 例外：…"""
    m = re.search(r"#### 使用情境走查\n(.*?)(?=\n#### |\n## |\Z)", spec_text, re.S)
    out = []
    for line in (m.group(1).split("\n") if m else []):
        h = re.match(r"^- \*\*(.+?)\*\*", line)
        if h:
            role, _, task = h.group(1).partition("｜")
            out.append({"role": role.strip(), "task": task.strip() or role.strip(), "steps": [], "exceptions": []})
            continue
        if not out:
            continue
        s = re.match(r"^\s+\d+\.\s+(.*)$", line)
        if s:
            out[-1]["steps"].append(s.group(1).strip())
            continue
        e = re.match(r"^\s+- 例外：(.*)$", line)
        if e:
            out[-1]["exceptions"] += [x.strip() for x in re.split(r"[；;]", e.group(1)) if x.strip()]
    return out


def ac_ids(notes: dict, pid: str) -> str:
    sa = notes.get(pid, {}).get("sa") or {}
    for sec in sa.get("sections", []):
        if sec["title"].startswith("明細｜驗收條件"):
            ids = [f"{pid}-{r[0]}" for b in sec["blocks"] if b["type"] == "table" for r in b["rows"] if re.match(r"AC\d+", r[0])]
            if ids:
                return "、".join(ids)
    return "SA 待補"


def flow_actions(source: str, pid: str) -> list[str]:
    """流程中由本頁參與者發出、或送到本頁的訊息（依出現順序）。"""
    alias = dict(re.findall(r'^(?:actor|participant|boundary) "([^"]+)" as (\w+)', source, re.M))
    mine = {a for lab, a in alias.items() if re.search(rf"\b{pid}\b", lab)}
    actors = set(re.findall(r'^actor "[^"]+" as (\w+)', source, re.M))
    out = []
    for raw in source.split("\n"):
        m = re.match(r"^\s*(\w+)\s*-+(?:\[[^\]]*\])?-*>+\s*(\w+)\s*:\s*(.*)$", raw)
        if not m or not (m.group(1) in mine or m.group(2) in mine):
            continue
        text = m.group(3).strip()
        if m.group(1) in actors:
            out.append(text)                 # 使用者在本頁做的事
        elif m.group(1) in mine:
            out.append("（系統）" + text)     # 本頁送出後系統做的事
        else:
            out.append("看到：" + text)       # 系統回到本頁的結果
    return out


def name_of(sections: dict, pid: str) -> str:
    sec = sections.get(pid)
    return sec.heading.split("｜", 1)[-1] if sec else ""


def cell(text: str) -> str:
    return text.replace("|", "／").strip()


def build() -> str:
    spec_text = read(SPEC)
    sections = {s.key: s for s in spec_sections(spec_text)}
    notes = dev_notes.parse()
    out = [f"# {CONFIG.get('name', '')}情境驗收劇本", "",
           "> 由 `scripts/uat.py` 依規格「使用情境走查」與跨頁流程產生，不手改；規格改了重新執行。"
           "請依劇本打開 `index.html` 走一遍示意圖（燈箱工具列「點按鈕換頁」可以照按鈕換頁），在「結果」欄寫 ✓ 或意見，交給 AI 修改規格。"
           "「對照驗收條件」是開發與測試用的追溯編號，業務人員不必看。", ""]
    js = journeys(spec_text)
    n = 0
    if js:
        out += ["## 使用情境", ""]
        for j in js:
            n += 1
            out += [f"### 情境 {n}｜{j['role']}：{j['task']}", "", "| 步驟 | 頁面 | 要做的事／應該看到 | 對照驗收條件 | 結果 |", "|---|---|---|---|---|"]
            for i, step in enumerate(j["steps"], 1):
                m = re.match(rf"^({PAGE_ID})\s*(.*)$", step)
                pid, text = (m.group(1), m.group(2)) if m else ("—", step)
                page = f"{pid} {name_of(sections, pid)}".strip() if pid != "—" else "—"
                out.append(f"| {i} | {cell(page)} | {cell(text)} | {ac_ids(notes, pid) if pid != '—' else '—'} |  |")
            if j["exceptions"]:
                out += ["", "例外情境：", "", "| 例外 | 應該看到 | 結果 |", "|---|---|---|"]
                for e in j["exceptions"]:
                    cond, _, expect = e.partition("→")
                    out.append(f"| {cell(cond)} | {cell(expect) or '—'} |  |")
            out.append("")
    flows = [f for f in flow_list() if len(f["pages"]) > 1]
    if flows:
        out += ["## 跨頁流程", "", "每條流程依頁面順序走一遍；分支是要另外試的情況（例如失敗、退回）。", ""]
        for f in flows:
            n += 1
            order = f["order"] or [[p] for p in f["pages"]]
            out += [f"### 情境 {n}｜{f['title']}", "", f"{f['summary']}", "",
                    "| 步驟 | 頁面 | 要做的事／應該看到 | 對照驗收條件 | 結果 |", "|---|---|---|---|---|"]
            for i, step in enumerate(order, 1):
                pages = [p for p in step if PAGE_RE.match(p)]
                if not pages:
                    continue
                label = "、".join(f"{p} {name_of(sections, p)}" for p in pages)
                acts = "；".join(ac_ids(notes, p) for p in pages)
                acts_txt = [a for p in pages for a in flow_actions(f["source"], p)][:3]
                hint = "；".join(acts_txt) or ("進入本頁並完成本頁操作" if i < len(order) else "看到結果畫面")
                out.append(f"| {i} | {cell(label)} | {hint} | {acts} |  |")
            branches = [s.strip() for s in f["source"].split("\n") if re.match(r"^\s*(alt|else)\s+\S", s)]
            if branches:
                out += ["", "要另外試的分支：", "", "| 分支 | 結果 |", "|---|---|"]
                out += ["| " + cell(re.sub(r"^(alt|else)\s+", "", b)) + " |  |" for b in branches]
            out.append("")
    if n == 0:
        out += ["規格還沒有「使用情境走查」與多頁流程，沒有可產生的情境。", ""]
    return "\n".join(out).rstrip() + "\n"


def is_stale() -> bool:
    return OUTPUT.exists() and OUTPUT.read_text(encoding="utf-8") != build()


def main() -> int:
    if "--check" in sys.argv:
        if not OUTPUT.exists():
            print("（尚未產生 驗收劇本.md）")
            return 0
        if is_stale():
            print("✗ 驗收劇本.md 已過期，請執行 python3 scripts/uat.py")
            return 1
        print("OK｜驗收劇本.md 與規格一致")
        return 0
    text = build()
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"已更新 {OUTPUT.name}（{text.count('### 情境')} 個情境）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
