#!/usr/bin/env python3
"""一致性檢查：只列出問題，全部通過時只印一行。

用法：
  python3 scripts/check.py          # 錯誤（✗）與提醒（!）都列
  python3 scripts/check.py --errors # 只列錯誤

檢查項目：
  1. SVG 檔名：每個頁面 ID 恰有一個 SVG
  2. 規格：每頁有標題、錨點、正確 SVG 路徑；「對應流程」連結指向存在的流程段落
  3. 規格畫面文字清單是否與 SVG 一致（不一致時提示 sync 指令）
  4. 網站地圖.md：每個 ID 在各區（project.json › regions）中恰有一個按鈕、所屬區域正確、區域頁數表正確
  5. index.html：網站地圖按鈕唯一且在正確欄位、各欄「共 n 頁」、SVG 路徑、標題；不得殘留已移除的圖庫元素
  6. 流程：PUML／SVG 成對；PUML、規格、index.html 的頁面清單與標題一致；
     多頁流程有 @order 且與 @pages 相符；頁面圖例、樣式區塊與 index.html 流程資料已同步；
     不用 !theme；每個參與者都列在規格「流程圖參與者類別」表；
     流程 SVG 含所有 @pages 頁面 ID（否則視為尚未重新渲染）
  7. 共用選單：SVG 與「網站地圖.md › 共用選單」一致
  8. 用語檢查：依 project.json › term_rules，SVG 畫面不得出現指定用語（例：非賣品不得出現購物車、售價等商品用語）
  9. 網站地圖節點標題：Markdown 與 index.html 是否一致
 10. assets/svg_sources.js（燈箱選取文字用）是否與 SVG 一致
 11. assets/dev_notes.js（燈箱「開發說明」頁籤）是否與規格一致、各頁是否有 AI 補充與 SA 規格區塊；
     各 API 有「API 規格」區塊（介接資訊、傳送欄位、回傳欄位、加解密方式）與 AI 補充，index.html 有 API 模式頁籤
 12. 系統架構圖：architecture/ 的 PUML／SVG 成對、SVG 不比 PUML 舊；規格與 index.html 引用的架構圖檔存在；
     每個頁面 ID 都歸入規格「系統架構 › 業務模組」（「暫不歸入模組」除外）、表內 ID 存在；
     功能架構圖的業務模組與入口層頁面和規格一致；每張架構圖有讀圖說明與圖例（圖例不畫在圖內、
     規格圖例的色碼都用在圖上、圖上方塊的底色都列在圖例）；流程參與者不得使用規格「名詞對照」的別名（舊專案為「統一名稱」表）；
     名詞對照表：統一用詞不重複、同一個別名不對應兩個統一用詞、別名不是其他統一用詞；
     規格、網站地圖與頁面 SVG（含手機版）出現別名或「不要用」的詞時提醒（名詞對照與更新紀錄章不檢查；備註寫「別名不檢查」者略過）
 13. assets/inventory.js（「文件內容與完整度」燈箱）是否與目前檔案一致；index.html 有載入該檔與燈箱
 新專案訪談中（規格有「〔待訪談第 n 階段〕」標記）時，該階段才會補的項目只列提醒，例如第 6 階段前頁面未歸入業務模組。
 全自動起稿後（「〔AI 起稿・第 n 階段〕」標記）提醒尚未審閱的位置。
 已補 SA（試做或完成）的頁面：11 個小節都有內容、關鍵規則編號用本頁 ID、驗收條件有 AC 編號。
 設計者補充還沒併入、回填或核對刪除結果時提醒，也列出已回填的待確認事項
 16. AI 入口檔（AGENTS.md、CLAUDE.md 等，ai_entry.py 產生）與 專案規則.md、規範/README.md 是否存在且一致
 15. 引擎與 plugin（project.json › kit）：本機工具組比專案新、或 GitHub 有新版（kit_version.py，一天最多查一次）時提醒（只提醒，不算錯誤）
 17. 相關法規（規範/regulations.md）：本案法規庫（法規/專案法規庫.json）卡片格式與條文已下載；法規庫比對（law_match.py）有可能未符合的要求時提醒；設計要求的條號都有官方來源、影響頁面存在（法規有沒有修正不主動檢查，使用者要求時用 law_add.py update）；
     頁面規格提到的涉及功能標籤（law_apply.TAG_KEYWORDS）法規清單沒有涵蓋、也沒寫在「不需補查的標籤」時提醒；
     已有頁面但還沒有法規清單時提醒做初查
 18. 系統層規格（規範/spec-writing.md「系統層規格」）：規格有本章與六個小節；待補時，已有頁面補了 SA 就提醒先補系統層；
     已補（試做或完成）時：各小節有內容、表頭固定、OBJ／NT／JOB 編號連續不重複、寫到的頁面 ID 存在、
     狀態表的業務物件在業務物件表內、「可轉到」是同一物件的狀態、權限表角色在使用者表或名詞對照內、每個業務模組都在權限表、
     已補 SA 頁面「資料寫入」開頭的業務物件與初始狀態都在系統層規格內
 19. 決策清單（規範/spec-writing.md「決策清單」）：D 編號格式、不重複、狀態與類別合法、已決定的有寫決定；規格引用的 D 編號存在；
     本章還有條列待確認時提醒轉換（decisions.py --migrate）；已補 SA 頁面的「本頁待確認」影響兩頁以上卻沒引用 D 編號、或引用已決定的 D 時提醒
 20. 頁面描述（screens/desc/）對應的頁面存在；驗收劇本.md、export/sa.json 已產生過時是否過期
 21. SD/（規範/sd.md）：引用的追溯編號都存在、已補 SA 頁面的驗收條件都在測試計畫、還有多少「〔AI 補」
 14. index.html 網站地圖區塊與專案設定（index_build.py 產生）是否與網站地圖.md、project.json 一致；
     網站地圖每個按鈕有「說明」子項；規格「外部系統」表的需求類別都列在「外部系統需求類別」表
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import nav
from flow_sync import DECL_RE, participant_category, synced_source
import svg_bundle
import dev_notes
import inventory
import index_build
import ai_entry
import law_apply
import law_match
from interview_status import markers as interview_markers, review_markers
from _common import (ADMIN_REGIONS, MOBILE_KEY, MOBILE_NONE, STATES_KEY, STATE_ITEM, mobile_files, state_files, note_label, note_markers, API_RE, ARCH, ARCH_FIGURES, CONFIG, FLOWS, FUNCTIONAL_FIGURE, INDEX_COLUMN, PAGE_RE, flow_palette, arch_label,
                     architecture_spec, expected_region, norm_name, INDEX, REGIONS, ROOT, SITEMAP, flow_list,
                     index_flow_data, index_refs, read, screen_files, screen_name,
                     duplicate_screen_ids, sitemap_buttons, sitemap_menus, sitemap_nodes,
                     spec_sections, svg_texts, glossary_spec, SYSTEM_ID_PREFIX, SYSTEM_SECTIONS, ID_RE, expand_ids,
                     split_cell, system_spec, DECISION_CATEGORIES, DECISION_STATES, decisions_spec, SPEC)

# 區域歸屬（expected_region、INDEX_COLUMN）與用語檢查規則（term_rules）都讀自 project.json
TERM_RULES = CONFIG.get("term_rules", [])
SITEMAP_NAME = SITEMAP.name

NAMES = {k: screen_name(v) for k, v in screen_files().items()}
API_IDS = {s.key for s in spec_sections() if API_RE.match(s.key)}   # 規格「## API 介接」章的 API
errors: list[str] = []
warns: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def warn(msg: str) -> None:
    warns.append(msg)


def check_screens(files: dict[str, Path]) -> None:
    for pid, names in duplicate_screen_ids().items():
        err(f"[SVG] {pid} 有多個檔案：{'、'.join(names)}")


def check_spec(files: dict[str, Path], sections) -> None:
    by_key = {}
    for s in sections:
        by_key.setdefault(s.key, []).append(s)
    anchors = {s.anchor for s in sections}
    for pid, path in files.items():
        found = by_key.get(pid, [])
        if len(found) != 1:
            err(f"[規格] {pid} 頁面段落數量為 {len(found)}（應為 1）")
            continue
        s = found[0]
        if s.anchor != pid.lower():
            err(f"[規格] {pid} 錨點為 {s.anchor}（應為 {pid.lower()}）")
        rel = f"screens/{path.name}"
        if rel not in s.body:
            err(f"[規格] {pid} 的 SVG 畫面原稿路徑不是 {rel}")
        if not s.text_list:
            warn(f"[規格] {pid} 沒有畫面文字清單")
    for s in sections:
        for target in re.findall(r"\]\(#([^)]+)\)", s.body):
            if target not in anchors:
                err(f"[規格] {s.key} 連到不存在的段落 #{target}")
        for path in re.findall(r"`((?:screens|flows|architecture)/[^`]+\.(?:svg|puml))`", s.body):
            if not (ROOT / path).exists():
                err(f"[規格] {s.key} 引用的檔案不存在：{path}")
    for pid in [k for k in by_key if PAGE_RE.match(k)]:
        if pid not in files:
            err(f"[規格] {pid} 有規格段落但沒有 SVG")


def check_states(files: dict[str, Path], sections) -> None:
    """頁籤狀態圖：規格「- 頁籤狀態圖：」寫的檔案要存在；screens/states/ 的檔案要有規格與桌機版頁面。"""
    states = state_files()
    listed: set[str] = set()
    for s in sections:
        line = next((ln for ln in s.body.split("\n") if ln.startswith(STATES_KEY)), None)
        if line is None:
            continue
        for m in STATE_ITEM.finditer(line):
            listed.add(m.group(2))
            if not (ROOT / m.group(2)).exists():
                err(f"[頁籤狀態圖] {s.key} 規格寫了 {m.group(2)}，但檔案不存在")
    for pid, paths in states.items():
        for f in paths:
            rel = f"screens/states/{f.name}"
            if pid not in files:
                err(f"[頁籤狀態圖] {rel} 沒有對應的桌機版頁面")
            elif rel not in listed:
                warn(f"[頁籤狀態圖] {rel} 規格 {pid} 的「- 頁籤狀態圖：」沒有列出（加上，或刪除檔案）")


def check_mobile(files: dict[str, Path], sections) -> None:
    """手機版示意圖：每頁寫「- 手機版示意圖：」（SVG 路徑，或「無相關設計（原因）」）；檔案與規格一致。
    只有系統管理頁（regions › column 為 admin，例如 MGR），以及網站重建判斷「現有網站沒有手機版面」的頁面可以寫「無相關設計」，其他頁面都要有手機版。"""
    mobile = mobile_files()
    by_key = {s.key: s for s in sections}
    missing, todo, need = [], [], []
    for pid in files:
        s = by_key.get(pid)
        if not s:
            continue
        line = next((ln for ln in s.body.split("\n") if ln.startswith(MOBILE_KEY)), None)
        if line is None:
            missing.append(pid)
            continue
        value = line[len(MOBILE_KEY):].strip()
        path = re.search(r"`(screens/mobile/[^`]+\.svg)`", value)
        if path:
            if pid not in mobile:
                err(f"[手機版] {pid} 規格寫了 {path.group(1)}，但檔案不存在")
            elif path.group(1) != f"screens/mobile/{mobile[pid].name}":
                err(f"[手機版] {pid} 規格路徑是 {path.group(1)}，實際檔案是 screens/mobile/{mobile[pid].name}")
            elif mobile[pid].name.split("_", 1)[1] != files[pid].name.split("_", 1)[1]:
                err(f"[手機版] {pid} 手機版檔名與桌機版不同：{mobile[pid].name}")
        elif value.startswith(MOBILE_NONE):
            if pid in mobile:
                err(f"[手機版] {pid} 規格寫「無相關設計」，但有 screens/mobile/{mobile[pid].name}")
            elif expected_region(pid) not in ADMIN_REGIONS and "現有網站沒有手機版面" not in value:
                need.append(pid)   # 網站重建判斷現有網站沒有手機版面的頁面例外（規範/網站重建.md）
        else:
            todo.append(pid)
    for pid in mobile:
        if pid not in files:
            err(f"[手機版] screens/mobile/{mobile[pid].name} 沒有對應的桌機版頁面")
    if missing:
        warn(f"[手機版] {len(missing)} 頁沒有標示手機版（規格加「- 手機版示意圖：」，寫 SVG 路徑或「無相關設計（原因）」）："
             + " ".join(missing[:12]) + (" …" if len(missing) > 12 else ""))
    if todo:
        warn(f"[手機版] {len(todo)} 頁手機版待補：" + " ".join(todo[:12]) + (" …" if len(todo) > 12 else ""))
    if need:
        warn(f"[手機版] {len(need)} 頁不是系統管理頁，卻寫「無相關設計」（只有系統管理頁可以不做手機版）→ "
             "mockup.py <描述.json> --mobile 補上：" + " ".join(need[:12]) + (" …" if len(need) > 12 else ""))


def check_text_lists(files, sections) -> None:
    stale = [s.key for s in sections if s.key in files and s.text_list
             and s.text_list != svg_texts(files[s.key])]
    if stale:
        warn(f"[畫面文字] 規格清單與 SVG 不一致：{' '.join(stale)}"
             f" → python3 scripts/sync_screen_text.py {' '.join(stale)}")


def check_sitemap(files) -> None:
    buttons = sitemap_buttons()
    seen: dict[str, list[str]] = {}
    for region, items in buttons.items():
        for pid, _, line in items:
            seen.setdefault(pid, []).append(f"{region} L{line}")
            if expected_region(pid) != region:
                err(f"[{SITEMAP_NAME}] {pid} 列在「{region}」（應在「{expected_region(pid)}」）L{line}")
    for pid, where in seen.items():
        if len(where) > 1:
            err(f"[{SITEMAP_NAME}] {pid} 按鈕重複：{'、'.join(where)}")
    all_ids = set(files) | API_IDS
    for pid in sorted(all_ids - set(seen)):
        err(f"[{SITEMAP_NAME}] {pid} 沒有網站地圖按鈕")
    for pid in sorted(set(seen) - all_ids):
        err(f"[{SITEMAP_NAME}] 按鈕 {pid} 找不到對應的 SVG／流程圖")
    # 「全站區域」表格頁數
    text = read(SITEMAP)
    for region in REGIONS:   # 頁數欄不是純數字（如 API「2 API＋1 頁」）的列不比對
        m = re.search(rf"^\| {re.escape(region)} \|[^|]*\| (\d+) \|", text, re.M)
        actual = len(buttons[region])
        if m and int(m.group(1)) != actual:
            err(f"[{SITEMAP_NAME}] 全站區域表「{region}」寫 {m.group(1)} 張，實際按鈕 {actual} 個")


def check_index(files) -> None:
    html = read(INDEX)
    refs = index_refs(html)
    # 網站地圖欄位範圍
    cols = [(m.start(), m.group(1)) for m in re.finditer(r'class="mapcolumn ([a-z]+)-map"', html)]
    col_end = html.find('<details', html.find('id="sitemap"'))  # 網站地圖區塊之後的下一個折疊區塊
    def column_of(pos: int) -> str | None:
        name = None
        for start, col in cols:
            if pos >= start:
                name = col
        return name if cols and cols[0][0] <= pos < (col_end if col_end > 0 else len(html)) else None
    map_refs = [r for r in refs if r["class"] == "screen-ref"]
    seen: dict[str, int] = {}
    for r in map_refs:
        pid = r["screen-id"]
        seen[pid] = seen.get(pid, 0) + 1
        col = column_of(r["pos"])
        want = INDEX_COLUMN.get(expected_region(pid))
        if col != want:
            err(f"[index.html] 網站地圖 {pid} 位於 {col} 欄（應在 {want}）")
        src = r.get("svg") or r.get("image", "")
        if src and not (ROOT / src).exists():
            err(f"[index.html] {pid} 連到不存在的檔案：{src}")
    for pid, n in seen.items():
        if n > 1:
            err(f"[index.html] 網站地圖 {pid} 按鈕重複 {n} 次")
    for pid in sorted((set(files) | API_IDS) - set(seen)):
        err(f"[index.html] 網站地圖缺少 {pid} 按鈕")
    # 頁面按鈕的 SVG 路徑與標題（原圖庫卡片的檢查，圖庫已移除，改對網站地圖按鈕檢查）
    per_col: dict[str, int] = {}
    for r in map_refs:
        pid = r["screen-id"]
        path = files.get(pid)
        if not path:
            continue
        col = column_of(r["pos"])
        per_col[col] = per_col.get(col, 0) + 1
        if r.get("svg") != f"screens/{path.name}":
            err(f"[index.html] 網站地圖 {pid} 的 SVG 路徑為 {r.get('svg')}（應為 screens/{path.name}）")
        if r.get("title") != f"{pid} {screen_name(path)}":
            warn(f"[index.html] 網站地圖 {pid} 標題「{r.get('title')}」與檔名「{screen_name(path)}」不同")
    # 地圖欄位標題的「共 n 頁」
    for col, n in per_col.items():
        m = re.search(rf'class="mapcolumn {col}-map"><header[^>]*><h3>[^<]*<span class="area-count">共 (\d+) 頁', html)
        if m and int(m.group(1)) != n:
            err(f"[index.html] {col} 地圖欄位寫 {m.group(1)} 頁，實際 {n} 頁")
    if re.search(r'class="(?:[^"]*\s)?(?:preview|tab-panel|galleryfold)(?:\s[^"]*)?"', html):
        err("[index.html] 仍有已移除的頁面示意圖圖庫元素（preview／tab-panel／galleryfold）")


def check_flows(sections) -> None:
    palette = flow_palette()
    flows = {f["key"]: f for f in flow_list()}
    for f in flows.values():
        svg = FLOWS / f"{f['key']}.svg"
        if not svg.exists():
            err(f"[流程] {f['key']}.puml 沒有對應 SVG")
        else:
            svg_text_all = svg.read_text(encoding="utf-8")
            missing = [p for p in f["pages"] if p not in svg_text_all]
            if missing:
                err(f"[流程] {f['key']}.svg 缺少頁面 {','.join(missing)}，SVG 可能過期 → plantuml -tsvg flows/{f['key']}.puml")
    spec = {s.anchor[5:]: s for s in sections if s.anchor.startswith("flow-")}
    for key, f in flows.items():
        s = spec.get(key)
        if not s:
            err(f"[流程] {key} 在規格中沒有 #flow-{key} 段落")
            continue
        m = re.search(r"^- (?:涵蓋)?頁面：(.+)$", s.body, re.M)
        spec_pages = [p for p in re.split(r"[,、\s。]+", m.group(1)) if p] if m else []
        if spec_pages != f["pages"]:
            err(f"[流程] {key} 頁面不一致：規格 {','.join(spec_pages)}｜PUML {','.join(f['pages'])}")
        if s.heading != f["title"]:
            err(f"[流程] {key} 標題不一致：規格「{s.heading}」｜PUML「{f['title']}」")
        flat = [x for step in f["order"] for x in step]
        if len(f["pages"]) > 1 and not flat:
            err(f"[流程] {key} 有多個頁面，但沒有 @order")
        elif flat and sorted(flat) != sorted(f["pages"]):
            err(f"[流程] {key} @order 與 @pages 的頁面不一致：{','.join(flat)}｜{','.join(f['pages'])}")
        if synced_source(f, NAMES, palette) != f["source"]:
            err(f"[流程] {key} 的頁面圖例或樣式過期 → python3 scripts/flow_sync.py（並重新渲染 SVG）")
        if re.search(r"^!theme ", f["source"], re.M):
            err(f"[流程] {key} 不可用 !theme，樣式由 flow_sync.py 產生")
        for kind, name, _alias in DECL_RE.findall(f["source"]):
            if participant_category(kind, name, palette[1]) not in palette[0]:
                err(f"[流程] {key} 的參與者「{name}」未列在規格「系統架構 › 流程圖參與者類別」→ 加進表後執行 flow_sync.py")
    for key in spec:
        if key not in flows:
            err(f"[流程] 規格有 #flow-{key}，但沒有 flows/{key}.puml")
    data = {d["key"]: d for d in index_flow_data()}
    for key, f in flows.items():
        d = data.get(key)
        if not d:
            err(f"[index.html] 流程資料缺少 {key}")
            continue
        if d.get("order", []) != ["|".join(step) for step in f["order"]]:
            err(f"[index.html] 流程 {key} 的 order 與 PUML 不一致 → python3 scripts/flow_sync.py")
        if d.get("pages") != f["pages"] or d.get("title") != f["title"]:
            err(f"[index.html] 流程 {key} 的標題／頁面與 PUML 不一致")
        elif d.get("source", "").strip() != f["source"].strip():
            warn(f"[index.html] 流程 {key} 內嵌的 PlantUML 原始碼與 flows/{key}.puml 不同")
    for key in data:
        if key not in flows:
            err(f"[index.html] 流程資料 {key} 沒有對應 PUML")


def check_nav() -> None:
    problems, _, _ = nav.run([], write=False)
    for p in problems:
        err(f"[選單] {p}")


def check_terms(files) -> None:
    """project.json › term_rules：畫面出現指定用語時提醒；同一行含 allow_pattern（如否定詞）則略過。"""
    for rule in TERM_RULES:
        allow = rule.get("allow_pattern")
        for pid, path in files.items():
            for t in svg_texts(path):
                hit = [w for w in rule["terms"] if w in t]
                if hit and not (allow and re.search(allow, t)):
                    warn(f"[{rule['label']}] {pid} 出現限制用語「{'、'.join(hit)}」：{t[:40]}")


def check_nodes() -> None:
    md = sitemap_nodes()
    html = read(INDEX)
    for region in REGIONS:
        col = INDEX_COLUMN[region]
        m = re.search(rf'class="mapcolumn {col}-map">(.*?)(?=class="mapcolumn |<details )', html, re.S)
        if not m:
            continue
        html_nodes = re.findall(r'<div class="mapnode"><strong>([^<]+)</strong>', m.group(1))
        if md[region] != html_nodes:
            only_md = [n for n in md[region] if n not in html_nodes]
            only_html = [n for n in html_nodes if n not in md[region]]
            if only_md or only_html:
                warn(f"[節點標題] {region}：Markdown 有「{'、'.join(only_md) or '—'}」｜"
                     f"index.html 有「{'、'.join(only_html) or '—'}」")
            else:
                warn(f"[節點標題] {region}：節點順序不同")


def check_bundle() -> None:
    if svg_bundle.is_stale():
        err("[SVG 打包] assets/svg_sources.js 已過期，請執行 python3 scripts/svg_bundle.py")
    # 網站重建的頁面把圖片資料放在檔尾（svg_images.py）：內文參照的圖片要找得到
    import svg_images
    shared = nav.shared_defs()
    for path in sorted((ROOT / "screens").glob("*.svg")) + sorted((ROOT / "screens" / "mobile").glob("*.svg")):
        text = path.read_text(encoding="utf-8")
        if "#im-" in text:
            lost = svg_images.missing(text, shared)
            if lost:
                err(f"[SVG 圖片] {path.relative_to(ROOT).as_posix()}：{len(lost)} 張圖片的資料不在檔尾（{lost[0]} 等）"
                    "→ 重新產生該頁（rebuild.py build）或執行 nav.py 補上")


PENDING_STAGES = set(interview_markers())   # 新專案訪談中尚未完成的階段（沒有標記時為空）


SA_SECTIONS = ["摘要｜頁面目的與入口", "摘要｜關鍵規則", "摘要｜已定案", "摘要｜本頁待確認", "明細｜基本資訊", "明細｜欄位規格",
               "明細｜按鈕與導向", "明細｜畫面狀態", "明細｜本頁錯誤文案", "明細｜資料寫入", "明細｜驗收條件"]


def check_sa(sections) -> None:
    """已補 SA（試做或完成）的頁面：11 個小節都有內容、BR 編號用本頁 ID、有驗收條件（寫法見 spec-writing.md）。"""
    for s in sections:
        if not PAGE_RE.match(s.key):
            continue
        m = re.search(r"\*\*SA 規格(（試做）)?\*\*", s.body)
        if not m:
            continue
        sa = s.body[m.end():]
        parts = re.split(r"^#### (.+)$", sa, flags=re.M)
        found = {parts[i].split("（")[0].strip(): parts[i + 1] for i in range(1, len(parts) - 1, 2)}
        empty = [h for h in SA_SECTIONS if not re.search(r"^\s*[|-]\s*\S", found.get(h, ""), re.M)]
        if empty:
            warn(f"[SA] {s.key} 的 SA 規格有 {len(empty)} 個小節沒有內容：{'、'.join(e.split('｜')[1] for e in empty)}")
        # 只看「摘要｜關鍵規則」表第一欄（本頁定義的規則）；其他地方引用別頁的 BR 是合法的追溯引用
        wrong = sorted(set(re.findall(r"^\| BR-([A-Z]+\d+)-", found.get("摘要｜關鍵規則", ""), re.M)) - {s.key})
        if wrong:
            warn(f"[SA] {s.key} 的關鍵規則編號用了其他頁的 ID：{'、'.join(wrong)}（應為 BR-{s.key}-01…）")
        if "明細｜驗收條件" in found and not re.search(r"^\| AC\d+", found["明細｜驗收條件"], re.M):
            warn(f"[SA] {s.key} 的驗收條件沒有 AC 編號的條目")
        todo = sa.count("〔AI 補")
        if todo:
            warn(f"[SA] {s.key} 還有 {todo} 處「〔AI 補：…〕」沒補完（sa_draft.py 起稿留下的，逐項換成內容）")


def check_project_laws() -> None:
    """本案法規庫（法規/專案法規庫.json，law_add.py 維護）：卡片格式、條文已下載、要求編號不和工具組重複。"""
    import json as _json
    lib = ROOT / "法規" / "專案法規庫.json"
    if not lib.exists():
        return
    import law_add
    import law_fetch
    try:
        cards = _json.loads(lib.read_text(encoding="utf-8")).get("laws", [])
    except ValueError as e:
        err(f"[本案法規] 法規/專案法規庫.json 不是合法的 JSON：{e}")
        return
    mine = {c.get("name") for c in cards}   # 本案版本取代的內建法規不算重複
    ids = {q["id"] for c in law_match.load_kit_library() if c["name"] not in mine for q in c.get("requirements", [])}
    for c in cards:
        for e in law_fetch.validate_card(c, ids, law_add.GROUPS):
            err(f"[本案法規] {c.get('name', '?')}：{e}")
        if c.get("pcode") and not law_add.text_file(c["pcode"]):
            warn(f"[本案法規] {c['name']} 的條文沒有下載到 法規/條文/ → python3 scripts/law_add.py fetch {c['pcode']}")


def check_regulations(sections) -> None:
    """相關法規章：來源、影響頁面、查詢日期，以及頁面涉及但清單沒有涵蓋的標籤。"""
    import datetime
    check_project_laws()
    d = law_apply.parse_spec(read(ROOT / CONFIG["files"]["spec"]))
    pages = {s.key for s in sections if re.fullmatch(r"[A-Z]+\d+", s.key)}
    regs = d["regulations"]
    if not regs:
        if pages and law_apply.chapter_lines(read(ROOT / CONFIG["files"]["spec"])):
            warn("[法規] 規格「相關法規」章還沒有法規清單 → 依 規範/regulations.md 第 3 節做法規初查（不能上網時列法規領域）")
        return
    for name, q in d.get("_orphans", []):
        err(f"[法規] 設計要求「{name}」{q.get('articles') or ''}不在法規清單或未查證：沒有官方來源就不寫設計要求與條號（規範/regulations.md 第 1 節）")
    stale, today = [], datetime.date.today()
    for r in regs:
        if isinstance(r, str):
            continue
        for q in r.get("requirements", []):
            miss = [x for x in q.get("pages", []) if re.fullmatch(r"[A-Z]+\d+", x) and x not in pages]
            if miss:
                warn(f"[法規] 「{r['name']}」{q.get('articles') or ''}的影響頁面不存在：{'、'.join(miss)}（頁面改名或刪除了？）")
            if q.get("articles") and not r.get("url") and r.get("verdict") != "使用者提供":
                err(f"[法規] 「{r['name']}」沒有官方來源卻寫了條號 {q['articles']}（規範/regulations.md 第 1 節）")
        if r.get("checked") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["checked"]):
            warn(f"[法規] 「{r['name']}」的查詢日期格式不對：{r['checked']}")
    if not law_apply.verified(d):
        warn("[法規] 法規清單只有未查證的法規領域 → 能上網時依 規範/regulations.md 第 3 節查證")
        return
    if law_match.load_library():
        gaps = law_match.all_gaps(law_match.project_results())
        if gaps:
            warn(f"[法規] 法規庫比對：{len(gaps)} 條要求可能未符合（{'、'.join(q['id'] for _, q, _ in gaps[:6])}）"
                 " → python3 scripts/law_match.py --gaps，確認後補寫或依 regulations.md 第 10 節提醒")
    for tag, hit in sorted(law_apply.uncovered(d, law_apply.tag_hits(sections)).items()):
        words = sorted({w for ws in hit.values() for w in ws})
        warn(f"[法規] 頁面提到「{'、'.join(words)}」（{tag}：{' '.join(sorted(hit)[:8])}{' …' if len(hit) > 8 else ''}），"
             "法規清單沒有涵蓋 → 依 規範/regulations.md 第 10 節提醒使用者並補查，或寫進「不需補查的標籤」")


def check_review() -> None:
    """全自動起稿後尚未審閱的內容（〔AI 起稿・第 n 階段〕標記）只提醒，不算錯誤。"""
    review = review_markers()
    if review:
        n = sum(len(v) for v in review.values())
        warn(f"[起稿] {n} 處 AI 起稿待審閱（第 {'、'.join(str(i) for i in sorted(review))} 階段）→ python3 scripts/interview_status.py")


def check_architecture(files) -> None:
    for puml in sorted(ARCH.glob("*.puml")):
        svg = puml.with_suffix(".svg")
        if not svg.exists():
            err(f"[架構圖] {puml.name} 沒有對應 SVG → plantuml -tsvg architecture/{puml.name}")
        elif svg.stat().st_mtime < puml.stat().st_mtime:
            warn(f"[架構圖] {svg.name} 比 PUML 舊，可能未重新渲染 → plantuml -tsvg architecture/{puml.name}")
    for path in sorted(set(re.findall(r'"(architecture/[^"]+\.svg)"', read(INDEX)))):
        if not (ROOT / path).exists():
            err(f"[架構圖] index.html 引用的檔案不存在：{path}")
    arch = architecture_spec()
    for puml in sorted(ARCH.glob("*.puml")):
        name = ARCH_FIGURES.get(puml.stem)
        if not name:
            err(f"[架構圖] {puml.name} 未登記在 project.json › architecture.figures（圖名對照）")
        elif not arch.guides.get(name):
            err(f"[架構圖] 規格「系統架構 › 讀圖說明」缺少「{name}」")
        if not name:
            continue
        src = read(puml).upper()
        if re.search(r"^\s*LEGEND\b", src, re.M):
            err(f"[架構圖] {puml.name} 不可在圖內放 legend，圖例改寫在規格「系統架構 › 圖例」（燈箱右側顯示）")
        legend = arch.legends.get(name, [])
        if not legend:
            err(f"[架構圖] 規格「系統架構 › 圖例」缺少「{name}」")
        listed = {item["fill"].upper() for item in legend}
        for item in legend:
            for color in (item["fill"], item["line"]):
                if color and color.upper().lstrip("#") not in src:
                    err(f"[架構圖] 規格圖例「{name}」的色碼 {color} 未用在 {puml.name}")
        for fill in sorted(set(re.findall(r"(#[0-9A-F]{6});LINE:", src)) - listed):
            err(f"[架構圖] {puml.name} 的方塊底色 {fill} 未列在規格「系統架構 › 圖例」")
    pages = set(files) | API_IDS
    covered = {pid for _, ids in arch.modules for pid in ids}
    uncovered = sorted(pages - covered - arch.excluded)
    if uncovered and 6 in PENDING_STAGES:
        warn(f"[架構] {len(uncovered)} 頁尚未歸入業務模組（訪談第 6 階段未完成）")
        uncovered = []
    for pid in uncovered:
        err(f"[架構] {pid} 未歸入任何業務模組 → 規格「系統架構 › 業務模組」與 architecture/{FUNCTIONAL_FIGURE}.puml")
    for name, ids in arch.modules:
        for pid in sorted(set(ids) - pages):
            err(f"[架構] 業務模組「{name}」列了不存在的頁面 {pid}")
    puml = ARCH / f"{FUNCTIONAL_FIGURE}.puml"
    if FUNCTIONAL_FIGURE and puml.exists():
        boxes = re.findall(r'rectangle "([^"]+)" as ([EM])\d+', read(puml))
        drawn = {}
        entry: set[str] = set()
        for label, kind in boxes:
            name, ids = arch_label(label)
            if kind == "M":
                drawn[name] = set(ids)
            else:
                entry |= set(ids)
        for name, ids in arch.modules:
            got = drawn.pop(norm_name(name), None)
            if got is None:
                err(f"[架構] 功能架構圖缺少業務模組「{name}」")
            elif got != set(ids):
                err(f"[架構] 功能架構圖「{name}」的頁面與規格不同（圖多 {' '.join(sorted(got - set(ids))) or '—'}／圖少 {' '.join(sorted(set(ids) - got)) or '—'}）")
        for name in drawn:
            err(f"[架構] 功能架構圖有規格沒有的業務模組「{name}」")
        if entry != pages:
            err(f"[架構] 功能架構圖入口層頁面與實際不同（圖多 {' '.join(sorted(entry - pages)) or '—'}／圖少 {' '.join(sorted(pages - entry)) or '—'}）")
    for f in flow_list():
        for label in re.findall(r'^(?:participant|actor|database|queue|collections) "([^"]+)"', f["source"], re.M):
            if label in arch.aliases:
                warn(f"[架構] 流程 {f['key']} 參與者「{label}」請改用統一用詞「{arch.aliases[label]}」（規格「名詞對照」）")


ID_DIGITS = int(CONFIG["ids"].get("digits", 2))
SYSTEM_END_STATES = {"結束", "（結束）", "終止", "—", "-", "無"}


def check_system(sections) -> None:
    """規格「系統層規格」章（寫法見 spec-writing.md「系統層規格」）。"""
    sysspec = system_spec()
    if not sysspec.exists:
        warn("[系統層] 規格沒有「系統層規格」章：執行 python3 scripts/system_context.py --skeleton 加入待補骨架（初版保留待補）")
        return
    missing = [t for t in SYSTEM_SECTIONS if t not in sysspec.sections]
    if missing:
        warn(f"[系統層] 「系統層規格」章缺少小節：{'、'.join(missing)}（標題固定，見 spec-writing.md）")
    notes = dev_notes.parse()
    sa_pages = [k for k, v in notes.items() if not k.startswith("_") and PAGE_RE.match(k)
                and any(sec["blocks"] for sec in (v.get("sa") or {}).get("sections", []))]
    if not sysspec.filled:
        filled = [s.key for s in sections if PAGE_RE.match(s.key) and re.search(r"\*\*SA 規格(（試做）)?\*\*", s.body)]
        if filled:
            warn(f"[系統層] 已有 {len(filled)} 頁補了 SA（{'、'.join(filled[:6])}{'…' if len(filled) > 6 else ''}），"
                 "系統層規格仍待補；下次補 SA 時先補系統層（spec-writing.md「系統層規格」）")
        return
    known = {s.key for s in sections}
    for title in SYSTEM_SECTIONS:
        t = sysspec.sections.get(title)
        if not t:
            continue
        if not t.rows and not t.items:
            warn(f"[系統層] 「{title}」沒有內容（沒有時寫一行原因，例如「本案沒有排程作業」）")
            continue
        fixed = SYSTEM_SECTIONS[title]
        if t.rows and t.head[:len(fixed)] != fixed:
            warn(f"[系統層] 「{title}」表頭應為「{'｜'.join(fixed)}{'｜<角色…>' if title == '角色權限' else ''}」，目前是「{'｜'.join(t.head)}」")
        prefix = SYSTEM_ID_PREFIX.get(title)
        if prefix and t.rows:
            ids = [r[0] for r in t.rows]
            bad = [i for i in ids if not re.fullmatch(rf"{prefix}-\d{{2}}", i)]
            if bad:
                warn(f"[系統層] 「{title}」編號應為 {prefix}-01 起：{'、'.join(bad[:5])}")
            dup = sorted({i for i in ids if ids.count(i) > 1})
            if dup:
                err(f"[系統層] 「{title}」編號重複：{'、'.join(dup)}")
            expect = [f"{prefix}-{n:02d}" for n in range(1, len(ids) + 1)]
            if not bad and not dup and ids != expect:
                warn(f"[系統層] 「{title}」編號不連續或沒照順序（應為 {expect[0]}～{expect[-1]}）")
        for r in t.rows:
            ref = " ".join(r[1:] if title != "角色權限" else r[1:2])
            # 像頁面 ID 的字（英文字首＋位數同 project.json › ids）都要存在；SA 的 F、E、Q、AC 編號不算
            gone = [i for i in dict.fromkeys(expand_ids(ref)) if i not in known and
                    re.fullmatch(rf"[A-Z]{{1,4}}\d{{{ID_DIGITS}}}", i) and re.match(r"[A-Z]+", i).group() not in ("F", "E", "Q", "AC")]
            if gone:
                warn(f"[系統層] 「{title}」{r[0]} 寫到不存在的頁面：{'、'.join(gone)}")
    objects = sysspec.objects()
    states = sysspec.states()
    for obj, sts in states.items():
        if obj not in objects:
            warn(f"[系統層] 狀態表的業務物件「{obj}」不在業務物件表")
        dup = sorted({x for x in sts if sts.count(x) > 1})
        if dup:
            warn(f"[系統層] 「{obj}」的狀態重複：{'、'.join(dup)}")
    for r in sysspec.rows("狀態與生命週期"):
        targets = [x.strip() for x in split_cell(re.sub(r"（[^）]*）|\([^)]*\)", "", r.get("可轉到", "")))]
        wrong = [x for x in targets if x and x not in SYSTEM_END_STATES and x not in states.get(r["業務物件"], [])]
        if wrong:
            warn(f"[系統層] 「{r['業務物件']}．{r['狀態']}」可轉到的「{'、'.join(wrong)}」不是這個物件的狀態")
    arch = architecture_spec()
    perm = sysspec.sections.get("角色權限")
    if perm and perm.rows:
        users = "｜".join("｜".join(r) for r in arch.tables.get("使用者", {}).get("rows", []))
        terms = {g.term for g in glossary_spec()}
        unknown = [x for x in sysspec.roles() if x not in users and x.split("（")[0] not in terms]
        if unknown:
            warn(f"[系統層] 權限表的角色「{'、'.join(unknown)}」不在使用者表或名詞對照")
        funcs = "｜".join(r[0] for r in perm.rows)
        covered = {i for r in perm.rows if len(r) > 1 for i in expand_ids(r[1])}
        lost = [m for m, ids in arch.modules if m not in funcs and not set(ids) <= covered]
        if lost:
            warn(f"[系統層] 權限表沒有涵蓋業務模組：{'、'.join(lost)}")
        blank = [r[0] for r in perm.rows if any(not c for c in (r + [""] * len(perm.head))[2:len(perm.head)])]
        if blank:
            warn(f"[系統層] 權限表有空白儲存格（沒有權限寫「—」）：{'、'.join(blank[:5])}")
    aliases = arch.aliases
    for pid in sa_pages:
        for sec in notes[pid]["sa"]["sections"]:
            if not sec["title"].startswith("明細｜資料寫入"):
                continue
            for b in sec["blocks"]:
                if b["type"] != "table" or len(b["head"]) < 3:
                    continue
                for row in b["rows"]:
                    m = re.match(r"^([^：:，、（(]{1,20})[：:]", row[1] if len(row) > 1 else "")
                    if not m:
                        continue
                    obj = aliases.get(m.group(1).strip(), m.group(1).strip())
                    if obj not in objects:
                        warn(f"[系統層] {pid} 資料寫入的「{obj}」不在系統層的業務物件表")
                        continue
                    init = (row[2] if len(row) > 2 else "").split("（")[0].strip()
                    if init and states.get(obj) and init not in states[obj] and init not in SYSTEM_END_STATES:
                        warn(f"[系統層] {pid} 資料寫入的初始狀態「{init}」不在「{obj}」的狀態表")


def check_uat() -> None:
    import uat
    if uat.is_stale():
        warn("[驗收劇本] 驗收劇本.md 已過期（規格、走查或流程改過）→ python3 scripts/uat.py 或 sync.py")
    import subprocess
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("export_sa.py")), "--check"], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        warn("[匯出] export/sa.json 已過期（規格改過）→ python3 scripts/export_sa.py 或 sync.py")


TRACE_REF = re.compile(r"\b(BR-[A-Z]+\d+-\d+|[A-Z]+\d{2}-(?:F|E|Q|AC)\d+|OBJ-\d+|NT-\d+|JOB-\d+|D-\d{3}|C(?:F|B|E|AC)-\d+)\b")


def check_sd() -> None:
    sd = ROOT / "SD"
    if not sd.exists():
        return
    import export_sa
    data = export_sa.build()
    trace = set(data["trace"])
    texts = {p.name: read(p) for p in sorted(sd.glob("*.md"))}
    for name, text in texts.items():
        gone = sorted({m for m in TRACE_REF.findall(text) if m not in trace})
        if gone:
            warn(f"[SD] {name} 引用了 SA 沒有的追溯編號：{'、'.join(gone[:8])}{'…' if len(gone) > 8 else ''}")
    tests = texts.get("09_測試計畫.md", "")
    acs = [k for k in trace if re.match(r"^[A-Z]+\d{2}-AC\d+$", k)]
    missing = [k for k in acs if k not in tests]
    if missing:
        warn(f"[SD] 測試計畫沒有涵蓋 {len(missing)} 條驗收條件：{'、'.join(missing[:8])}（sd_init.py --only 09 --force 或手動補）")
    todo = sum(t.count("〔AI 補") for t in texts.values())
    if todo:
        warn(f"[SD] SD/ 還有 {todo} 處「〔AI 補：…〕」沒補完")


def check_rebuild(files) -> None:
    """網站重建（rebuild.py）：清單裡已產生示意圖的頁面要還在；擷取資料只放 重建/，不進 screens/。"""
    import json
    sites = CONFIG.get("rebuild", {}).get("sites", [])
    for s in sites:
        p = ROOT / "重建" / s.get("key", "") / "pages.json"
        if not p.exists():
            continue
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            err(f"[網站重建] 重建/{s['key']}/pages.json 格式錯誤")
            continue
        gone = [x["id"] for x in st.get("pages", []) if x.get("svg_sha") and not x.get("skip") and x.get("id") not in files]
        if gone:
            warn(f"[網站重建] {s['key']}：清單中已產生示意圖的頁面找不到 SVG（改 ID 或刪除後用 rebuild.py set 同步）：{' '.join(gone[:12])}")
        todo = sum(1 for x in st.get("pages", []) if x.get("status") in ("待登入", "待手動"))
        if todo:
            warn(f"[網站重建] {s['key']}：還有 {todo} 頁待登入或待手動擷取（rebuild.py status {s['key']}）")


def check_desc(sections) -> None:
    """screens/desc/：頁面描述 JSON 的 ID 要有對應的頁面。"""
    from _common import DESC_DIR
    known = {s.key for s in sections}
    for p in sorted(DESC_DIR.glob("*.json")) if DESC_DIR.exists() else []:
        if not p.stem.startswith("_") and p.stem not in known:
            warn(f"[頁面描述] screens/desc/{p.name} 沒有對應的頁面（頁面刪除或改 ID 時一併刪除或改名）")


def check_decisions(sections) -> None:
    text = read(SPEC)
    rows, bullets, start = decisions_spec(text)
    if not start:
        return
    if bullets and not rows:
        warn(f"[決策] 「尚待確認」章還是條列（{len(bullets)} 條）：執行 python3 scripts/decisions.py --migrate 轉成 D 編號表")
    elif bullets:
        warn(f"[決策] 「尚待確認」章在 D 編號表外還有 {len(bullets)} 條條列，請用 decisions.py --add 併入表格")
    ids = [r.id for r in rows]
    for r in rows:
        if not re.fullmatch(r"D-\d{3}", r.id):
            warn(f"[決策] 編號格式應為 D-001：{r.id}")
        if r.status not in DECISION_STATES:
            warn(f"[決策] {r.id} 的狀態「{r.status}」應為 {'、'.join(DECISION_STATES)}")
        if r.category not in DECISION_CATEGORIES:
            warn(f"[決策] {r.id} 的類別「{r.category}」不在 {'、'.join(DECISION_CATEGORIES)}")
        if r.status in ("已決定", "不適用") and r.decided in ("", "—"):
            warn(f"[決策] {r.id} 標「{r.status}」但沒有寫決定內容與日期")
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        err(f"[決策] D 編號重複：{'、'.join(dup)}")
    missing = sorted(set(re.findall(r"\bD-\d{3}\b", text)) - set(ids))
    if missing:
        err(f"[決策] 規格引用了決策清單沒有的編號：{'、'.join(missing)}")
    decided = {r.id for r in rows if r.status != "待確認"}
    for s in sections:
        if not PAGE_RE.match(s.key) or not re.search(r"\*\*SA 規格(（試做）)?\*\*", s.body):
            continue
        m = re.search(r"#### 摘要｜本頁待確認\n(.*?)(?=\n#### |\Z)", s.body, re.S)
        for ln in (m.group(1).split("\n") if m else []):
            if not re.match(r"^\| Q\d+", ln):
                continue
            refs = set(re.findall(r"D-\d{3}", ln))
            if refs & decided:
                warn(f"[決策] {s.key} 的本頁待確認還引用已決定的 {'、'.join(sorted(refs & decided))}（decisions.py --apply 會自動移除；手動決定時請一併刪除）")
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            pages = {i for i in expand_ids(cells[2] if len(cells) > 2 else "") if ID_RE.match(i)} | {s.key}
            if not refs and len(pages) >= 2:
                warn(f"[決策] {s.key} {cells[0]} 影響 {len(pages)} 頁，應放進決策清單並改引用 D 編號（decisions.py --collect）")


def check_glossary() -> None:
    """規格「名詞對照」表的一致性：別名只能對應一個統一用詞（有歧義的說法應寫在備註）。"""
    seen: dict[str, int] = {}
    owner: dict[str, str] = {}
    terms = glossary_spec()
    names = {g.term for g in terms}
    for g in terms:
        if g.term in seen:
            err(f"[名詞對照] 統一用詞「{g.term}」重複（規格第 {seen[g.term]}、{g.line} 行）")
        seen.setdefault(g.term, g.line)
        if not g.meaning:
            warn(f"[名詞對照] 「{g.term}」沒有寫意思（規格第 {g.line} 行）")
        for a in g.aliases:
            if a in names and a != g.term:
                err(f"[名詞對照] 「{a}」是統一用詞，不能同時是「{g.term}」的別名（規格第 {g.line} 行）")
            elif a in owner and owner[a] != g.term:
                err(f"[名詞對照] 別名「{a}」同時對應「{owner[a]}」與「{g.term}」；有歧義的說法請改寫在備註（規格第 {g.line} 行）")
            owner.setdefault(a, g.term)
    check_glossary_usage(terms)


GLOSS_SKIP_CHAPTERS = ("## 名詞對照", "## 更新紀錄")
NEGATION_RE = re.compile(r"不|非|無|未|改稱|不用|不要用")


def _gloss_text(path) -> list[str]:
    """規格或網站地圖的各行，略過名詞對照與更新紀錄章。"""
    lines, skip = [], False
    for ln in read(path).split("\n"):
        if ln.startswith("## "):
            skip = ln.strip() in GLOSS_SKIP_CHAPTERS
        if not skip:
            lines.append(ln)
    return lines


def _count_word(text: str, word: str, longer: list[str]) -> int:
    """word 出現次數，不計入含有它的較長統一用詞或別名（例如「簡訊」不算「簡訊服務」裡的）。"""
    for other in longer:
        text = text.replace(other, "")
    return text.count(word)


def check_glossary_usage(terms) -> None:
    """名詞對照的別名與「不要用」的詞出現在規格、網站地圖、頁面 SVG 時提醒（每個詞一行，列出數量與頁面）。"""
    from _common import SPEC, glossary_exempt
    if not terms:
        return
    sources = {"規格": _gloss_text(SPEC), "網站地圖": _gloss_text(SITEMAP)}
    screens = {}
    for pid, path in screen_files().items():
        screens[pid] = " ".join(svg_texts(path))
    for pid, path in mobile_files().items():
        screens[pid] = screens.get(pid, "") + " " + " ".join(svg_texts(path))
    vocab = [g.term for g in terms] + [a for g in terms for a in g.aliases + g.avoid]
    for g in terms:
        exempt = glossary_exempt(g)
        for word, kind in [(a, "alias") for a in g.aliases if a not in exempt] + [(v, "avoid") for v in g.avoid]:
            longer = sorted({w for w in vocab if word in w and w != word}, key=len, reverse=True)
            where = []
            for name, lines in sources.items():
                if kind == "avoid":
                    lines = [ln for ln in lines if not NEGATION_RE.search(ln)]
                n = _count_word("\n".join(lines), word, longer)
                if n:
                    where.append(f"{name} {n} 處")
            pages = sorted(pid for pid, text in screens.items() if _count_word(text, word, longer))
            if pages:
                where.append("畫面 " + "、".join(pages[:8]) + ("…" if len(pages) > 8 else ""))
            if not where:
                continue
            if kind == "alias":
                warn(f"[名詞對照] 「{word}」是「{g.term}」的別名，請改用統一用詞：{'；'.join(where)}"
                     f"（確定要保留時在名詞對照備註寫「別名不檢查：「{word}」…」）")
            else:
                warn(f"[名詞對照] 出現不要用的詞「{word}」（請用「{g.term}」）：{'；'.join(where)}")


def check_dev_notes(files) -> None:
    if dev_notes.is_stale():
        err("[開發說明] assets/dev_notes.js 已過期，請執行 python3 scripts/dev_notes.py")
    notes = dev_notes.parse()
    for pid in files:
        if not notes.get(pid, {}).get("ai"):
            warn(f"[開發說明] {pid} 缺少「開發說明（AI 補充）」")
        if "sa" not in notes.get(pid, {}):
            warn(f"[SA 規格] {pid} 缺少「SA 規格」區塊（可先放兩層式空白骨架，見 AGENTS.md）")
    for pid, path in files.items():   # 說明對照記號：要對得到同頁開發說明的【標籤】
        marks = note_markers(path)
        labels = {note_label(t) for t in notes.get(pid, {}).get("ai", [])}
        orphan = [m for m in dict.fromkeys(marks) if m not in labels]
        if orphan:
            warn(f"[說明對照] {pid} 的 SVG 有 data-note「{'、'.join(orphan)}」，但開發說明沒有同名【標籤】（標籤改名了？）")
        dup = sorted({m for m in marks if marks.count(m) > 1})
        if dup:
            warn(f"[說明對照] {pid} 的 SVG 有重複的 data-note「{'、'.join(dup)}」，燈箱只會用第一個")
    for pid in sorted(API_IDS):
        titles = [s["title"] for s in notes.get(pid, {}).get("api", {}).get("sections", [])]
        if not titles:
            err(f"[API 規格] {pid} 缺少「**API 規格**」區塊（介接資訊、傳送欄位、回傳欄位｜…、加解密方式）")
            continue
        for need, ok in (("介接資訊", "介接資訊" in titles), ("傳送欄位", "傳送欄位" in titles),
                         ("回傳欄位｜…", any(x.startswith("回傳欄位") for x in titles)),
                         ("加解密方式", any(x.startswith("加解密") for x in titles))):
            if not ok:
                warn(f"[API 規格] {pid} 缺少小節「{need}」")
        if not notes.get(pid, {}).get("ai"):
            warn(f"[開發說明] {pid} 缺少「開發說明（AI 補充）」")
    html = read(INDEX)
    for needle in ('id="lightbox-tab-api-request"', 'id="lightbox-tab-api-response"', 'id="lightbox-tab-api-crypto"', 'id="lightbox-api-info"'):
        if needle not in html:
            err(f"[API 規格] index.html 燈箱缺少 API 模式元素 {needle}")


def check_index_build() -> None:
    errors, stale = index_build.status()
    for e in errors:
        err("[網站地圖產生] " + e)
    if stale and not errors:
        err("[網站地圖產生] index.html 網站地圖或專案設定未同步，請執行 python3 scripts/index_build.py")
    tables = architecture_spec().tables
    ext, cat = tables.get("外部系統"), tables.get("外部系統需求類別")
    if ext and ext["head"] and "需求類別" in ext["head"]:
        i = ext["head"].index("需求類別")
        known = {r[0] for r in (cat or {}).get("rows", [])}
        for row in ext["rows"]:
            if i < len(row) and row[i] and row[i] not in known:
                err(f"[外部系統] 需求類別「{row[i]}」未列在規格「系統架構 › 外部系統需求類別」表")


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0"))


def check_kit() -> None:
    kit = CONFIG.get("kit") or {}
    if not kit.get("path"):
        return
    path = (ROOT / Path(kit["path"]).expanduser()).resolve()   # 支援 ~ 開頭（例如 ~/NewebDoc/spec-studio）
    # 版本號：VERSION（看得見的檔案，手動上傳 GitHub 也不會漏）；舊版工具組只有 .claude-plugin/plugin.json
    version_file, manifest = path / "VERSION", path / ".claude-plugin" / "plugin.json"
    if version_file.exists():
        latest = version_file.read_text(encoding="utf-8").strip()
    elif manifest.exists():
        import json
        latest = json.loads(manifest.read_text(encoding="utf-8")).get("version", "")
    else:
        warn(f"[引擎] 找不到 plugin：{kit['path']}（project.json › kit.path）")
        return
    try:   # 一天最多連 GitHub 一次（kit_version.py），連不上就略過
        import kit_version
        r = kit_version.check()
    except Exception:   # noqa: BLE001
        r = {"state": ""}
    if r["state"] == "有新版":
        warn(f"[引擎] GitHub 有新版 {r['remote']}（本機工具組 {r['kit']}、本專案 {r['project']}）→ "
             "完成使用者的請求後，問一句要不要更新（入門頁「更新工具組」流程）")
    elif _ver(latest) > _ver(CONFIG.get("engine_version", "")):
        warn(f"[引擎] plugin 有新版 {latest}（本專案 {CONFIG.get('engine_version', '未標示')}）→ "
             f"python3 {kit['path']}/tools/upgrade_project.py . --dry-run")


def check_ai_entry() -> None:
    if not ai_entry.RULES.exists():
        err("[AI 入口] 找不到 專案規則.md（專案專屬規則檔）")
        return
    if not (ROOT / "規範" / "README.md").exists():
        err("[AI 入口] 找不到 規範/README.md（共用設計規範）")
    bad = ai_entry.stale()
    if bad:
        err(f"[AI 入口] {'、'.join(bad)} 未同步 → python3 scripts/ai_entry.py")


def check_conflicts() -> None:
    """衝突檢查：assets/conflicts.js 要是最新的；有待確認的衝突時提醒（處理方式見 規範/衝突檢查.md）。"""
    import conflicts
    data = conflicts.merge(conflicts.load(), conflicts.scan())
    if not conflicts.OUTPUT.exists() or conflicts.OUTPUT.read_text(encoding="utf-8") != conflicts.build_js(data) \
            or conflicts.load()["items"] != data["items"]:
        err("[衝突] assets/conflicts.js 已過期，請執行 python3 scripts/conflicts.py")
    pending = [i for i in data["items"] if i["status"] == conflicts.OPEN]
    if pending:
        warn(f"[衝突] 有 {len(pending)} 項待確認的衝突（{'、'.join(i['id'] for i in pending[:8])}{'…' if len(pending) > 8 else ''}）："
             "python3 scripts/conflicts.py --list，可在「開啟設計文件」工具列的「衝突檢查」逐項回覆")
    html = INDEX.read_text(encoding="utf-8")
    for needle, label in (('src="assets/conflicts.js"', "載入 assets/conflicts.js"),
                          ('id="conflict-dialog"', "「衝突檢查」燈箱")):
        if needle not in html:
            err(f"[衝突] index.html 缺少{label}（執行 upgrade_project.py 換新版 index.html）")


def check_versions() -> None:
    """版本差異：燈箱資料要是最新的；有還沒存版的修改時提醒（見 規範/版本差異.md）。"""
    import versions
    if not versions.OUTPUT.exists() or versions.OUTPUT.read_text(encoding="utf-8") != versions.build_js():
        err("[版本差異] assets/versions.js 已過期，請執行 python3 scripts/versions.py")
    count = versions.unsaved()
    if count:
        warn(f"[版本差異] 有 {count} 處修改還沒存版，請執行 python3 scripts/sync.py")
    page = INDEX.read_text(encoding="utf-8")
    for needle, label in (('src="assets/versions.js"', "載入 assets/versions.js"), ('id="version-dialog"', "「版本差異」燈箱")):
        if needle not in page:
            err(f"[版本差異] index.html 缺少{label}（執行 upgrade_project.py 換新版 index.html）")


def check_fill() -> None:
    """檢查設計者補充的併入、回填與刪除核對進度。"""
    import fill_apply
    try:
        counts = fill_apply.review_counts(*fill_apply.review())
        missing = fill_apply.missing_history_refs()
    except (OSError, ValueError) as exc:
        err(f"[設計者補充] 無法對帳：{exc}")
        return
    if any(counts.values()):
        warn(f"[設計者補充] {fill_apply.review_summary(counts)}。"
             "請執行 python3 scripts/fill_apply.py --check --all 查看全案逐條結果")
    if missing:
        err(f"[設計者補充] 找不到 AI 處理紀錄：{'、'.join(missing)}")


def check_inventory() -> None:
    if inventory.is_stale():
        err("[完整度] assets/inventory.js 已過期，請執行 python3 scripts/inventory.py")
    html = INDEX.read_text(encoding="utf-8")
    for needle, label in (('src="assets/inventory.js"', "載入 assets/inventory.js"),
                          ('id="inventory-dialog"', "「文件內容與完整度」燈箱")):
        if needle not in html:
            err(f"[完整度] index.html 缺少{label}")


def main() -> int:
    only_errors = "--errors" in sys.argv
    files = screen_files()
    sections = spec_sections()
    check_screens(files)
    check_spec(files, sections)
    check_text_lists(files, sections)
    check_mobile(files, sections)
    check_states(files, sections)
    check_sitemap(files)
    check_index(files)
    check_flows(sections)
    check_nav()
    check_terms(files)
    check_nodes()
    check_bundle()
    check_dev_notes(files)
    check_architecture(files)
    check_glossary()
    check_inventory()
    if 'src="scripts/review.js"' not in INDEX.read_text(encoding="utf-8") or not (ROOT / "scripts" / "review.js").is_file():
        err("[工具列] 缺少審閱工具列（執行 upgrade_project.py 更新專案引擎）")
    check_conflicts()
    check_versions()
    check_fill()
    check_index_build()
    check_kit()
    check_ai_entry()
    check_review()
    check_sa(sections)
    check_regulations(sections)
    check_system(sections)
    check_decisions(sections)
    check_desc(sections)
    check_rebuild(files)
    check_uat()
    check_sd()
    for e in errors:
        print("✗ " + e)
    if not only_errors:
        for w in warns:
            print("! " + w)
    summary = f"{len(files)} 張頁面 SVG、{len(flow_list())} 個流程：錯誤 {len(errors)}、提醒 {len(warns)}"
    print(("OK｜" if not errors else "") + summary)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
