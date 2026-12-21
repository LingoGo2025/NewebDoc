#!/usr/bin/env python3
"""把規格中每頁的「開發說明」打包成 assets/dev_notes.js，供燈箱「開發說明」頁籤使用。

規格寫法（放在各頁「對應流程」行之後）：
  - 開發說明（AI 補充）：
    - 項目（AI 依現有規格整理，未知內容標示待確認）
  - 開發說明（設計者補充）：
    - 項目（設計者寫的處理備註，可在燈箱直接編輯；沒有就留空，燈箱仍保留此區塊）
      - AI 已處理（2026-12-18） [AI-0001-01]：處理結果（用 fill_apply.py --reply 寫）
  打包成 "designer"（文字）與 "designer_ai"（與 designer 對齊：[狀態, 日期, 說明, 編號] 或 null）。

  **SA 規格（試做）**          ← 選填，放在開發說明之後、畫面文字之前
  > 說明                        ← 區塊開頭的引言（選填）
  #### 1. 小節標題
  | 欄 | 欄 |                   ← Markdown 表格
  - 條列                        ← 條列項目
  #### 摘要｜…                  ← 給人審閱，燈箱展開顯示
  #### 明細｜…                  ← 給開發使用，燈箱預設收合
  有 SA 規格的頁面，燈箱會多出「SA 規格」頁籤；沒有的頁面不顯示該頁籤。

另有章節「## 全站共用規則（試做）」（寫法同上，用 #### 分小節），打包為 "_common"，
燈箱在有 SA 規格的頁面底部以收合區塊顯示。

API（`### API01｜…`）同樣有「開發說明」兩段，另以 `**API 規格（…）**` 標記開始介接規格區塊（寫法同 SA 規格，
`####` 小節：介接資訊、傳送欄位、回傳欄位｜…、加解密方式），打包為該 API 的 "api"；「- 對應頁面：」行的頁面 ID
打包為 "pages"。燈箱 API 模式依小節標題分到「傳送欄位／回傳欄位／加解密方式」頁籤與右側「介接資訊」。

說明對照：頁面 SVG 的區塊加 data-note="<標籤>"（標籤同開發說明的【標籤】），燈箱「說明」按鈕依此把說明標在畫面上；
各頁有對應記號的標籤打包為 "anchors"。重新產生時若某條說明原本有對應、現在記號不見了（區塊被刪或拆開），會印出提醒，
該條說明改列為整頁說明。

另打包規格「## 系統架構」章（讀圖說明、圖例、各表格、暫不歸入模組）與 architecture/*.puml 原稿為 "_architecture"，
供系統情境圖／功能架構圖的專屬燈箱（圖說明、對照表、複製語法）使用。

另打包規格「## 系統層規格」章（狀態、引言、六個小節的表格與條列）為 "_system"，供首頁「系統層規格」區塊使用；
"related" 列出每頁相關的列（表格內寫到該頁 ID 的列，以及這些列的業務物件在「狀態與生命週期」的列），
燈箱 SA 規格頁籤底部以收合區塊顯示「系統層規格（本頁相關）」。

另打包可點擊原型的連結為 "_links"（{頁面 ID: [[按鈕文字, 目標頁面 ID]]}）：來源是 SA「明細｜按鈕與導向」動作欄的頁面 ID、
開發說明裡「「按鈕」… → 頁面 ID」的寫法，以及 screens/desc/ 頁面描述中按鈕的 to；燈箱「點按鈕換頁」依此在畫面上加熱區。

另打包網站重建的連結熱區為 "_hotspots"（{SVG 路徑: [[x, y, w, h, 頁面 ID, 文字]]}，來自頁面描述的 hotspots）：燈箱照位置加熱區，點了直接換頁。

另打包 設計者補充.md（頁面以外的設計者補充，"_designer"）與決策清單 D 表（"_decisions"：編號、事項、類別、選項、影響、狀態、決定）；
另打包規格「## 名詞對照」章（本案名詞）與 規範/glossary.md 的共用名詞（系統名詞白話說明、文件工具用語）為 "_glossary"，
供首頁「名詞說明」區塊與燈箱的名詞提示（開發說明、SA 規格、API、架構對照表中的本案名詞加虛線，滑過顯示意思）使用。

用法：
  python3 scripts/dev_notes.py          # 重新產生 assets/dev_notes.js
  python3 scripts/dev_notes.py --check  # 只檢查是否過期（check.py 也會呼叫）
  python3 scripts/dev_notes.py --no-history-migration  # 只打包，保留現有規格與回覆
"""
from __future__ import annotations

import json
import re
import sys

from _common import (DESIGNER_REPLY_RE, MOBILE_KEY, STATES_KEY, STATE_ITEM, MOBILE_NONE, SYSTEM_SECTIONS, note_label, note_markers, screen_files, ANY_ID, ARCH, ARCH_FIGURES,
                     ID_RE, PAGE_ID, ROOT, SPEC, TEXT_MARKER, architecture_spec, designer_reply, expand_ids, read, system_spec)

OUTPUT = ROOT / "assets" / "dev_notes.js"
HEADER = "// 由 scripts/dev_notes.py 產生，請勿手動編輯；規格「開發說明」改動後重新執行。\n"
AI_KEY = "- 開發說明（AI 補充）"
DESIGNER_KEY = "- 開發說明（設計者補充）"
COMMON_HEADING = "## 全站共用規則"
SA_RE = re.compile(r"\*\*SA 規格(?:（[^）]*）)?\*\*$")
API_RE = re.compile(r"\*\*API 規格(?:（[^）]*）)?\*\*$")
PAGES_KEY = "- 對應頁面："


def _cells(line: str) -> list[str]:
    return [c.strip().replace("`", "") for c in line.strip().strip("|").split("|")]


def _sa_add(sa: dict, line: str) -> None:
    """把 SA 規格區塊的一行加入結構：{note, sections:[{title, blocks:[table|list]}]}。"""
    text = line.strip()
    if not text:
        if sa["sections"] and sa["sections"][-1]["blocks"]:
            sa["sections"][-1]["blocks"][-1]["closed"] = True
        return
    if text.startswith("#### "):
        sa["sections"].append({"title": text[5:].strip(), "blocks": []})
        return
    if text.startswith("> ") and not sa["sections"]:
        sa["note"] = (sa.get("note", "") + " " + text[2:]).strip()
        return
    if not sa["sections"]:
        sa["sections"].append({"title": "", "blocks": []})
    blocks = sa["sections"][-1]["blocks"]
    last = blocks[-1] if blocks and not blocks[-1].get("closed") else None
    if text.startswith("|"):
        cells = _cells(text)
        if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
            return
        if last and last["type"] == "table":
            last["rows"].append(cells)
        else:
            blocks.append({"type": "table", "head": cells, "rows": []})
    elif text.startswith("- "):
        if last and last["type"] == "list":
            last["items"].append(text[2:])
        else:
            blocks.append({"type": "list", "items": [text[2:]]})
    else:
        blocks.append({"type": "list", "items": [text]})


def _sa_clean(sa: dict) -> dict:
    for sec in sa["sections"]:
        for block in sec["blocks"]:
            block.pop("closed", None)
    return sa


def parse() -> dict[str, dict]:
    notes: dict[str, dict] = {}
    pid, bucket, sa = None, None, None
    for line in read(SPEC).split("\n"):
        m = re.match(rf"### ({ANY_ID})｜", line)
        if m:
            pid, bucket, sa = m.group(1), None, None
            continue
        if line.startswith("## "):
            pid, bucket, sa = None, None, None
            if line.startswith(COMMON_HEADING):
                sa = notes.setdefault("_common", {}).setdefault("sa", {"sections": []})
            continue
        if not pid:
            if sa is not None and not line.startswith("<a id="):
                _sa_add(sa, line)
            continue
        if line.strip() == TEXT_MARKER:
            sa = None
            continue
        if SA_RE.match(line.strip()) or API_RE.match(line.strip()):
            bucket = None
            key = "sa" if SA_RE.match(line.strip()) else "api"
            sa = notes.setdefault(pid, {"ai": [], "designer": []}).setdefault(key, {"sections": []})
            continue
        if sa is not None:
            if not line.startswith("<a id="):
                _sa_add(sa, line)
            continue
        if line.startswith(MOBILE_KEY):   # 手機版示意圖：路徑或「無相關設計（原因）」
            value = line[len(MOBILE_KEY):].strip()
            path = re.search(r"`(screens/mobile/[^`]+\.svg)`", value)
            notes.setdefault(pid, {"ai": [], "designer": []})["mobile"] = (
                {"svg": path.group(1)} if path else {"none": value or MOBILE_NONE})
            bucket = None
            continue
        if line.startswith(STATES_KEY):   # 頁籤狀態圖：燈箱示意圖上方的切換鈕
            value = line[len(STATES_KEY):].strip()
            d = re.match(r"預設「([^」]*)」", value)
            items = [{"label": m.group(1), "svg": m.group(2)} for m in STATE_ITEM.finditer(value)]
            if items:
                notes.setdefault(pid, {"ai": [], "designer": []})["states"] = {"default": d.group(1) if d else "預設", "items": items}
            bucket = None
            continue
        if line.startswith(PAGES_KEY):
            notes.setdefault(pid, {"ai": [], "designer": []})["pages"] = re.findall(rf"\b{PAGE_ID}\b", line)
            bucket = None
        elif line.startswith(AI_KEY):
            bucket = notes.setdefault(pid, {"ai": [], "designer": []})["ai"]
        elif line.startswith(DESIGNER_KEY):
            bucket = notes.setdefault(pid, {"ai": [], "designer": []})["designer"]
        elif line.startswith("  - ") and bucket is not None:
            bucket.append(line[4:].strip())
        elif bucket is not None and bucket is notes.get(pid, {}).get("designer") and line.startswith("    "):
            m = DESIGNER_REPLY_RE.match(line)   # 設計者補充下一層：AI 處理紀錄（其他內容略過，不中斷清單）
            item = notes[pid]
            if m and bucket:
                log = item.setdefault("designer_ai", [])
                log += [None] * (len(bucket) - len(log))
                log[len(bucket) - 1] = designer_reply(m)
        else:
            bucket = None
    for item in notes.values():
        if "designer_ai" in item:
            item["designer_ai"] += [None] * (len(item["designer"]) - len(item["designer_ai"]))
        for key in ("sa", "api"):
            if key in item:
                _sa_clean(item[key])
    return notes


def architecture_data() -> dict:
    arch = architecture_spec()
    return {
        "guides": {key: arch.guides.get(name, "") for key, name in ARCH_FIGURES.items()},
        "legends": {key: arch.legends.get(name, []) for key, name in ARCH_FIGURES.items()},
        "tables": {k: v for k, v in arch.tables.items() if k and k not in ("讀圖說明", "圖例", "流程圖參與者類別")},
        "excluded": sorted(arch.excluded),
        "sources": {p.stem: p.read_text(encoding="utf-8") for p in sorted(ARCH.glob("*.puml"))},
    }


def system_data() -> dict:
    """規格「系統層規格」章：{status, note, sections:[{title, head, rows, items}], related:{頁面 ID: [[小節, 列序]]}}。"""
    sysspec = system_spec()
    if not sysspec.exists:
        return {}
    order = list(SYSTEM_SECTIONS) + [t for t in sysspec.sections if t not in SYSTEM_SECTIONS]
    sections = [{"title": t, "head": sysspec.sections[t].head, "rows": sysspec.sections[t].rows,
                 "items": sysspec.sections[t].items} for t in order if t in sysspec.sections]
    related: dict[str, list] = {}
    obj_pages: dict[str, set] = {}
    for sec in sections:
        if sec["title"] == "狀態與生命週期":
            continue
        for i, row in enumerate(sec["rows"]):
            ids = [x for x in dict.fromkeys(expand_ids(" ".join(row))) if ID_RE.match(x)]
            for pid in ids:
                related.setdefault(pid, []).append([sec["title"], i])
            if sec["title"] == "業務物件" and len(row) > 1:
                obj_pages[row[1]] = set(ids)
    for sec in sections:
        if sec["title"] != "狀態與生命週期":
            continue
        for i, row in enumerate(sec["rows"]):
            for pid in obj_pages.get(row[0] if row else "", ()):
                related.setdefault(pid, []).append([sec["title"], i])
    return {"status": sysspec.status, "note": sysspec.note, "sections": sections, "related": related}


LINK_VERB = r"(?:→|⇒|導向|前往|回到|返回|進入|開啟|轉至|轉到|連到|帶到|跳到|回)"


def _verb_targets(action: str) -> list[str]:
    """動作文字中「動詞＋頁面 ID」的目標（不含「不經 A08」這類否定，也不含動詞與 ID 之間寫了待確認的）。"""
    found = []
    for m in re.finditer(rf"{LINK_VERB}\s*([^。；，,]{{0,12}}?)\b({PAGE_ID}(?:\s*[、／]\s*{PAGE_ID})*)\b", action):
        if "待確認" in m.group(1) or re.search(r"不經|不會|不$", action[:m.start()][-3:]):
            continue
        found += re.findall(PAGE_ID, m.group(2))
    return found


def _clean_label(text: str) -> str:
    text = re.sub(r"^(?:每列|表格|列表|頁首|頁尾|右上|主要|次要)[：:]", "", text.strip())
    text = re.sub(r"（[^）]*）|\([^)]*\)", "", text)
    m = re.search(r"「([^」]+)」", text)
    if m:
        return m.group(1).strip()
    return re.sub(r"(按鈕|連結|超連結)$", "", text).strip()


def links_data(notes: dict) -> dict:
    """可點擊原型：{頁面 ID: [[按鈕文字, 目標頁面 ID]]}。來源：SA「明細｜按鈕與導向」（動作欄的第一個頁面 ID）、
    開發說明裡「「按鈕」… → 頁面 ID」的寫法、頁面描述（screens/desc/）按鈕的 to。燈箱「點按鈕換頁」依此在畫面文字上加熱區。"""
    from _common import DESC_DIR
    page_re = re.compile(rf"\b({PAGE_ID})\b")
    out: dict[str, list] = {}

    def add(pid: str, label: str, target: str) -> None:
        label = label.strip()
        if label and target != pid and 1 <= len(label) <= 24 and label not in [x[0] for x in out.get(pid, [])]:
            out.setdefault(pid, []).append([label, target])

    for pid, item in notes.items():
        if pid.startswith("_"):
            continue
        for sec in (item.get("sa") or {}).get("sections", []):
            if not sec["title"].startswith("明細｜按鈕與導向"):
                continue
            for b in sec["blocks"]:
                if b["type"] != "table":
                    continue
                for row in b["rows"]:
                    if not row or "〔AI 補" in row[0] or len(row) < 2:
                        continue
                    labels = [x.strip() for x in re.split(r"[／/、]", _clean_label(row[0])) if x.strip()]
                    action = row[-1]
                    plain = [i for i in page_re.findall(action)
                             if not re.search(r"不經|不會", action[:action.find(i)][-4:])]
                    if len(labels) > 1 and len(labels) == len(plain) and "待確認" not in action:
                        for label, target in zip(labels, plain):
                            add(pid, label, target)
                    elif len(labels) == 1:
                        targets = _verb_targets(action) or (plain[:1] if re.match(rf"^\s*{PAGE_ID}\b", action) else [])
                        if targets:
                            add(pid, labels[0], targets[0])
        for line in item.get("ai", []):
            for m in re.finditer(rf"「([^」]{{1,20}})」[^。；「]{{0,30}}?{LINK_VERB}[^。；「]{{0,20}}?\b({PAGE_ID})\b", line):
                add(pid, m.group(1), m.group(2))
    from _common import draft_pages
    for pid, page in draft_pages().items():   # 全自動起稿描述：buttons 寫成 [按鈕文字, "前往 A05"]
        for b in page.get("buttons", []):
            if isinstance(b, (list, tuple)) and len(b) > 1:
                targets = _verb_targets(str(b[1])) or (page_re.findall(str(b[1]))[:1] if re.match(rf"^\s*{PAGE_ID}\b", str(b[1])) else [])
                if targets:
                    add(pid, str(b[0]), targets[0])
    for path in sorted(DESC_DIR.glob("*.json")) if DESC_DIR.exists() else []:
        if path.stem.startswith("_"):
            continue
        try:
            desc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        stack = [desc]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if node.get("to") and node.get("label"):
                    add(path.stem, str(node["label"]), str(node["to"]))
                stack += list(node.values())
            elif isinstance(node, list):
                stack += node
    return out


def hotspots_data() -> dict:
    """網站重建的連結熱區：{SVG 路徑: [[x, y, w, h, 頁面 ID, 文字]]}，來自 screens/desc/ 頁面描述的 hotspots；
    燈箱照位置加熱區，點了直接開該頁（不用比對按鈕文字，圖片連結也能點）。"""
    from _common import DESC_DIR
    out = {}
    for path in sorted(DESC_DIR.glob("*.json")) if DESC_DIR.exists() else []:
        if path.stem.startswith("_"):
            continue
        try:
            desc = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        for svg, spots in (desc.get("hotspots") or {}).items():
            if isinstance(spots, list) and (ROOT / svg).exists():
                out[svg] = [s for s in spots if isinstance(s, list) and len(s) >= 5]
    return out


def glossary_data() -> dict:
    from _common import common_glossary, glossary_exempt, glossary_spec
    common = common_glossary()
    # 每列：統一用詞、意思、也會被說成、不要用、備註，以及燈箱滑過提示要標的別名（「別名不檢查」者不標）
    return {
        "project": [[g.term, g.meaning, "、".join(g.aliases), "、".join(g.avoid), g.note,
                     [a for a in g.aliases if a not in glossary_exempt(g)]] for g in glossary_spec()],
        "system": common["system"],
        "tool": common["tool"],
    }


def add_anchors(notes: dict) -> None:
    files = screen_files()
    for pid, item in notes.items():
        if pid.startswith("_") or pid not in files:
            continue
        labels = {note_label(t) for t in item.get("ai", [])}
        found = [m for m in dict.fromkeys(note_markers(files[pid])) if m in labels]
        if found:
            item["anchors"] = found


def old_anchors() -> dict[str, list[str]]:
    if not OUTPUT.exists():
        return {}
    text = OUTPUT.read_text(encoding="utf-8")
    try:
        data = json.loads(text[text.index("=") + 1:].rstrip().rstrip(";").replace("<\\/", "</"))
    except (ValueError, json.JSONDecodeError):
        return {}
    return {k: v.get("anchors", []) for k, v in data.items() if isinstance(v, dict) and not k.startswith("_")}


def build() -> str:
    notes = parse()
    add_anchors(notes)
    notes["_architecture"] = architecture_data()
    notes["_glossary"] = glossary_data()
    notes["_system"] = system_data()
    # 頁面以外的設計者補充（設計者補充.md）與決策清單，供 scripts/fill.js 在首頁各區、流程、決策與衝突旁顯示與編輯
    from _common import decisions_spec, designer_extra
    notes["_designer"] = designer_extra()
    notes["_decisions"] = [[d.id, d.item, d.category, d.options, d.impact, d.status, d.decided] for d in decisions_spec()[0]]
    notes["_links"] = links_data(notes)
    notes["_hotspots"] = hotspots_data()
    body = json.dumps(notes, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return HEADER + "window.DEV_NOTES=" + body + ";\n"


def is_stale() -> bool:
    return not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != build()


def main() -> int:
    if "--check" in sys.argv:
        if is_stale():
            print("✗ assets/dev_notes.js 已過期，請執行 python3 scripts/dev_notes.py")
            return 1
        print("OK｜assets/dev_notes.js 與規格一致")
        return 0
    if "--no-history-migration" not in sys.argv:
        from fill_apply import migrate_history
        from fill_history import History, lock
        try:
            with lock():
                migrate_history(History())
        except (OSError, ValueError) as exc:
            print(f"✗ 無法整理既有 AI 處理紀錄：{exc}")
            return 1
    before = old_anchors()
    notes = parse()
    add_anchors(notes)
    for pid, labels in before.items():
        now = set(notes.get(pid, {}).get("anchors", []))
        still = {note_label(t) for t in notes.get(pid, {}).get("ai", [])}
        lost = [x for x in labels if x not in now and x in still]
        if lost:
            print(f"提醒｜{pid} 的說明「{'、'.join(lost)}」原本對應的區塊記號不見了（區塊刪除或拆開？），現在列為整頁說明；"
                  f"需要時在 SVG 對應區塊加 data-note=\"{lost[0]}\"")
    OUTPUT.write_text(build(), encoding="utf-8")
    pages = [k for k in parse() if not k.startswith("_")]
    print(f"已更新 {OUTPUT.relative_to(ROOT)}（{len(pages)} 頁）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
