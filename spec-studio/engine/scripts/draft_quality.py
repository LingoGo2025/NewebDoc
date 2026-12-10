"""全自動起稿：品質提醒（完整度、出處、情境走查、功能比對、畫面文字）（由 draft_apply.py 拆出；指令仍用 draft_apply.py）"""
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
from draft_write import *  # noqa: F401,F403


# ---------- 品質提醒（--check 時列出；有提醒時預設不寫入） ----------

SCALE_MIN = {"精簡": 12, "標準": 24, "完整": 40}
PAGE_CATS = {"front", "member", "mgr", "cross"}


def page_text(o, seen: set | None = None) -> str:
    """頁面描述裡所有文字（略過 _ 開頭的參照欄位），給法規標籤比對用。"""
    seen = set() if seen is None else seen
    if isinstance(o, str):
        return o
    if id(o) in seen or not isinstance(o, (dict, list, tuple)):
        return ""
    seen.add(id(o))
    items = [v for k, v in o.items() if not str(k).startswith("_")] if isinstance(o, dict) else o   # _region、_node 是工具加的參照
    return " ".join(page_text(x, seen) for x in items)


def quality(dr: Draft) -> list[str]:
    """依 規範/新專案_全自動.md「完整度清單」檢查起稿描述是否太保守或缺漏。"""
    d, w = dr.d, []
    scale = d.get("scale")
    if scale not in SCALE_MIN:
        w.append("缺少 scale（規模：精簡／標準／完整），請依第 4 題填寫")
    elif len(dr.pages) < SCALE_MIN[scale]:
        w.append(f"規模「{scale}」約需 {SCALE_MIN[scale]} 頁以上，目前只有 {len(dr.pages)} 頁：補上各區常見頁面（登入、列表、明細、審核、設定、報表）")
    backends = [r for r in dr.regions if r["prefix"] != "API"]
    for r in dr.regions:
        pages = [p for n in r.get("nodes", []) for p in n.get("pages", [])]
        if r["prefix"] == "API":
            if not r.get("apis"):
                w.append("API 區沒有任何 API：要提供就補上 API，不提供就把 API 區從 regions 拿掉")
            continue
        if not pages:
            w.append(f"{r['name']} 沒有頁面")
            continue
        if r.get("backend") and not any(p.get("kind") == "login" for p in pages):
            w.append(f"{r['name']} 是需要登入的區域，但沒有登入頁（kind: login）")
        lists = [p for p in pages if p.get("kind") in ("list", "dashboard")]
        bare = [p["id"] for p in lists if not p.get("sample")]
        if lists and len(bare) > len(lists) / 2:
            w.append(f"{r['name']} 的列表頁大多沒有 sample（示意資料）：{'、'.join(bare[:6])}；給 3–5 列像真的資料，示意圖才不像草稿")
        detail = [p["id"] for p in pages if p.get("kind") in ("form", "detail") and not p.get("blocks") and len(p.get("fields") or []) < 4]
        if detail:
            w.append(f"{r['name']} 的表單或明細頁欄位太少（少於 4 個）：{'、'.join(detail[:6])}")
    admin = next((r for r in backends if r["column"] == "admin"), None)
    if admin:
        admin_pages = [p for n in admin.get("nodes", []) for p in n.get("pages", [])]
        admin_mods = {p.get("module") for p in admin_pages}
        for p in dr.pages:
            personal = re.search(r"設定|密碼|個人資料|偏好", p["name"])   # 個人設定類表單不需要後台審核頁
            if p["_region"] is not admin and p.get("kind") == "form" and not personal and p.get("module") and p["module"] not in admin_mods:
                w.append(f"{p['id']} {p['name']}（{p['module']}）是申請或交易表單，後台沒有同模組的管理或審核頁")
                admin_mods.add(p["module"])
        if scale in ("標準", "完整"):
            names = " ".join(p["name"] for p in admin_pages)
            if not re.search(r"權限|帳號", names):
                w.append("後台缺少帳號與權限管理頁")
            if not re.search(r"稽核|操作紀錄|日誌", names):
                w.append("後台缺少稽核紀錄頁")
    vague = [p["id"] for p in dr.pages if "待確認" in p.get("desc", "")]
    if dr.pages and len(vague) / len(dr.pages) > 0.3:
        w.append(f"{len(vague)}/{len(dr.pages)} 頁的說明寫了「待確認」（{'、'.join(vague[:8])}…）：一般功能請具體推測並標 AI 起稿，待確認只用在 API、金流、法規、商業政策、費率與期限")
    bad_fields = [f"{p['id']}「{f}」" for p in dr.pages for f in (p.get("fields") or []) + (p.get("columns") or []) if "待確認" in f]
    if bad_fields:
        w.append("欄位名稱夾了「待確認」：" + "、".join(bad_fields[:6]) + "；欄位寫名稱即可，不確定的事寫進該頁 pending")
    for r in dr.regions:
        if r["prefix"] == "API":
            continue
        nodes = r.get("nodes", [])
        n_pages = sum(len(n.get("pages", [])) for n in nodes)
        if n_pages > 6 and len(nodes) < 2:
            w.append(f"{r['name']} 有 {n_pages} 頁卻只有 {len(nodes)} 個節點：每區分 2–5 個節點（節點就是側欄選單項目）")
        for n in nodes:
            if len(n.get("pages", [])) > 6:
                w.append(f"{r['name']}／{n['title']} 有 {len(n['pages'])} 頁，超過 6 頁：拆成多個節點")
    if admin:
        front = [p for p in dr.pages if p["_region"] is not admin]
        linked = [p for p in front if p.get("manage")]
        if front and len(linked) < len(front) / 2:
            w.append(f"前台與會員中心只有 {len(linked)}/{len(front)} 頁寫了 manage（由哪個後台頁管理）：燈箱的「管理頁面」會是空的")
    if dr.pages and sum(1 for p in dr.pages if p.get("similar")) < len(dr.pages) / 4:
        w.append("很少頁面寫 similar（類似頁面）：同節點或功能相近的頁面互相列出，燈箱「相關頁面」才有內容")
    flows = [f for f in dr.flows if not f.get("_auto")]
    if len(flows) < 3:
        w.append(f"跨頁流程只有 {len(flows)} 條，至少寫 3 條主要任務")
    for f in flows:
        n_steps = sum(1 for x in f.get("steps", []) if STEP_RE.match(x))
        if n_steps < 6:
            w.append(f"流程「{f['title']}」只有 {n_steps} 步：寫 6–12 步，含平台服務處理與結果回傳")
    if flows and not any(any(re.match(r"^\s*alt\b", x) for x in f.get("steps", [])) for f in flows):
        w.append("流程都沒有分支：主要流程至少寫一個 alt（成功／失敗或核准／退回），之後補 SA 的驗收條件要用到")
    for f in flows:
        cats = {participant_cat(dr, k, n) for k, n in flow_participants(dr, f)}
        if cats and cats <= PAGE_CATS:
            w.append(f"流程「{f['title']}」只有使用者與頁面，補上處理的平台服務或外部系統")
    bad_cat = sorted({e.get("category", "系統需求") for e in d.get("externals", [])} - {"系統需求", "營運需求"})
    if bad_cat:
        w.append(f"外部系統的需求類別只用「系統需求」「營運需求」兩類（自訂了：{'、'.join(bad_cat)}）；細節寫在交換資料欄")
    name = json.loads(read(ROOT / "project.json")).get("name", "")
    if len(name) > 10 and not d.get("short_name"):
        w.append(f"專案名稱「{name}」較長，示意圖頁首與側欄會被截斷：加 short_name（10 字以內的短品牌名）")
    for e in d.get("externals", []):
        if "是否" in (e.get("data", "") + e.get("status", "")) or "候選" in e.get("name", ""):
            w.append(f"外部系統「{e['name']}」寫成「是否需要」：請寫具體類型，狀態欄寫哪些細節待確認")
    _, law_warns = law_apply.validate(d, {p["id"] for p in dr.pages} | {a["id"] for a in dr.apis})
    w += [f"法規初查｜{x}" for x in law_warns]
    if any(isinstance(r, dict) for r in d.get("regulations", [])):   # 有查證過的清單才比對涵蓋（不能上網時不提醒）
        cov = law_apply.covered_tags(d)
        miss: dict[str, set[str]] = {}
        for pg in dr.pages:
            for tag, words in law_apply.words_tags(page_text(pg)).items():
                if tag not in cov:
                    miss.setdefault(tag, set()).add(f"{pg['id']}（{'、'.join(words)}）")
        for tag, where in sorted(miss.items()):
            w.append(f"法規初查｜頁面涉及「{tag}」但 regulations 沒有涵蓋：{' '.join(sorted(where)[:6])} → "
                     "依 規範/regulations.md 補查，或寫 exempt_tags（附原因）")
    if len(d.get("glossary", [])) < 5:
        w.append(f"glossary（名詞對照）只有 {len(d.get('glossary', []))} 個詞：列出 5 個以上本案特有或容易誤會的名詞（角色、單據、狀態、特有物品），"
                 "附意思與常見別名；同一個說法可能指兩件事時寫在 note，不寫成別名")
    return w


# ---------- 資料起稿：參考資料與出處 ----------

def quality_refs(dr: Draft) -> tuple[list[str], list[str]]:
    """使用者放了參考資料時，確認起稿描述列出讀過的檔案、摘要已寫完、主要內容有標出處。"""
    import refs as _refs
    d, w, h = dr.d, [], []
    files = [p.relative_to(_refs.REFS).as_posix() for p in _refs.ref_files()] if _refs.REFS.is_dir() else []
    listed = [str(x.get("file", "")) for x in d.get("refs", []) if isinstance(x, dict)]
    if files and not listed:
        w.append(f"參考資料/ 有 {len(files)} 個檔案，但起稿描述沒有 refs：資料起稿要列出讀過的檔案，"
                 "並在 answers、rules、頁面、pending 寫 source（見 規範/新專案_全自動.md「資料起稿」）")
    if not listed:
        return w, h
    names = set(files) | {Path(f).name for f in files}
    missing = [f for f in listed if f not in names]
    if missing:
        w.append("refs 列的檔案不在 參考資料/：" + "、".join(missing[:6]) + "（寫 參考資料/ 底下的相對路徑或檔名）")
    unlisted = [f for f in files if f not in listed and Path(f).name not in listed]
    if unlisted:
        h.append(f"參考資料/ 有 {len(unlisted)} 個檔案沒列進 refs：{'、'.join(unlisted[:6])}；用不到的也寫一行並在 about 說明原因")
    if not _refs.SUMMARY.exists():
        w.append("還沒有 參考資料/_資料摘要.md：先執行 python3 scripts/refs.py，讀完資料後填寫摘要")
    elif _refs.TODO in _refs.SUMMARY.read_text(encoding="utf-8"):
        w.append("參考資料/_資料摘要.md 還有〔待填〕：寫完摘要再起稿（python3 scripts/refs.py --check）")
    sources = [answer_parts(a)[2] for a in d.get("answers", [])] + [rule_parts(r)[1] for r in d.get("rules", [])]
    sources += [_source(p.get("source")) for p in dr.pages] + [_source(b.get("source")) for b in d.get("benchmark", [])]
    sources += [_source(x.get("source")) for x in d.get("pending", []) if isinstance(x, dict)]
    sources = [x for x in sources if x]
    if not sources:
        w.append("有 refs 但沒有任何項目寫 source：answers 第三欄、rules、頁面、benchmark、pending 依資料寫的要標出處，"
                 "審閱時才分得出哪些來自資料、哪些是 AI 推測")
    else:
        unknown = sorted({x for x in sources if not any(Path(f).stem in x for f in listed)})
        if unknown:
            h.append("有些 source 對不到 refs 的檔名：" + "、".join(unknown[:5]))
    return w, h


# ---------- 第二輪品質提醒：情境走查、功能比對、結果頁、畫面文字 ----------

JOURNEY_MIN = {"精簡": 3, "標準": 5, "完整": 7}
BENCH_MIN = {"精簡": 6, "標準": 10, "完整": 14}
TXN_RE = r"付款|繳費|支付|申請|預約|報名|訂購|購買|儲值|續約|退款"
PLACEHOLDER_RE = r"示意|服務[一二三]|選項[一二三]|範例資料|Lorem|XXX|○○|名稱[甲乙丙]"
CORE_DEFAULTS = {"fields", "notes", "result", "hero_art", "cards", "sample", "columns", "timeline"}


def visible_texts(desc: dict) -> list[tuple[str, str]]:
    """頁面描述中會出現在畫面上的文字（略過 caption 與設定鍵）：回傳 [(位置, 文字)]。"""
    skip = {"type", "art", "icon", "layout", "style", "align", "tone", "kind", "id", "region", "flex", "cols", "current",
            "selected", "step", "screen", "seed"}
    out: list[tuple[str, str]] = []

    def walk(x, where):
        if isinstance(x, dict):
            if x.get("type") == "caption":
                return
            for k, v in x.items():
                if k not in skip:
                    walk(v, f"{where}.{k}" if where else k)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v, where)
        elif isinstance(x, str):
            out.append((where, x))
    walk({k: v for k, v in desc.items() if k not in ("id", "name", "desc")}, "")
    return out


def quality_screens(dr: Draft) -> tuple[list[str], list[str]]:
    """依實際會畫出的頁面描述檢查畫面品質：佔位文字、待確認進畫面、表格假資料、預設版型。回傳 (提醒, 建議)。"""
    w, hints = [], []
    placeholder, pending, bad_rows, header_cells = [], [], [], []
    core_ids = journey_pages(dr)
    core_default, other_default = [], []
    for p in dr.pages:
        desc = mockup_desc(p)
        for where, t in visible_texts(desc):
            if re.search(PLACEHOLDER_RE, t):
                placeholder.append(f"{p['id']}「{t[:14]}」")
            if "待確認" in t and not re.search(r"rows", where):
                pending.append(f"{p['id']}「{t[:14]}」")
        for row in desc.get("rows", []):
            for b in (row if isinstance(row, list) else [row]):
                if b.get("type") != "table":
                    continue
                cols = b.get("columns", [])
                for r in b.get("rows", []):
                    vals = [str(v) for v in r]
                    if len(vals) >= 3 and len(set(vals)) == 1:
                        bad_rows.append(f"{p['id']}（整列都是「{vals[0][:10]}」）")
                    for hd, v in zip(cols, vals):
                        if v == hd or re.fullmatch(rf"{re.escape(hd)}[甲乙丙丁戊己]", v):
                            header_cells.append(f"{p['id']}「{hd}」")
                        if "待確認" in v and not re.search(r"費率|收費|價格|方案費|標準", hd):
                            pending.append(f"{p['id']} 表格「{hd}」")
        used = [x for x in p.get("_defaults", []) if x in CORE_DEFAULTS]
        if used:
            (core_default if p["id"] in core_ids else other_default).append(f"{p['id']}（{'、'.join(used)}）")
    no_opts = [f"{p['id']}「{(f.get('label') if isinstance(f, dict) else f[0])}」" for p in dr.pages for f in (p.get("fields") or [])
                if (isinstance(f, dict) and f.get("type") == "radio" and not f.get("options"))
                or (isinstance(f, (list, tuple)) and len(f) > 2 and f[2] == "radio")]
    if no_opts:
        w.append("單選欄位沒有選項，畫面會出現「選項一、選項二」：" + "、".join(no_opts[:6]) +
                 "；改寫成 {\"label\": …, \"type\": \"radio\", \"options\": [\"1 個月\", \"3 個月\"]}")
    if placeholder:
        w.append("畫面上有佔位文字（示意、服務一、範例…）：" + "、".join(dict.fromkeys(placeholder[:8])) +
                 "；改成像真的內容（真實感的名稱、編號、數字），「AI 起稿示意」註記工具會自動加")
    if pending:
        w.append("「待確認」出現在畫面文案或表格：" + "、".join(dict.fromkeys(pending[:8])) +
                 "；畫面寫成真實網站的樣子，不確定的事寫進該頁 pending（費率、收費標準欄位例外）")
    if bad_rows:
        w.append("表格 sample 有整列相同的值：" + "、".join(dict.fromkeys(bad_rows[:6])) + "；每列是一筆資料、每欄是一個欄位")
    if header_cells:
        w.append("表格欄位沒有給 sample，工具只能填「欄名＋甲乙丙」：" + "、".join(dict.fromkeys(header_cells[:8])))
    if core_default:
        w.append("情境走查經過的頁面仍用工具預設內容：" + "、".join(core_default[:8]) +
                 "；主要流程的頁面要給完整欄位、示意資料，並用 stepper／price／choices／media／map 或 blocks 畫出真實版面")
    if other_default:
        hints.append("以下頁面有部分內容是工具預設（可接受，審閱時再補）：" + "、".join(other_default[:10]))
    return w, hints


def journey_pages(dr: Draft) -> set[str]:
    ids = set()
    for j in dr.d.get("journeys", []):
        ids |= set(re.findall(r"\b[A-Z]+\d{2}\b", " ".join(map(str, j.get("steps", []) + j.get("exceptions", [])))))
    return ids


def quality_flow(dr: Draft) -> tuple[list[str], list[str]]:
    """流程想得夠不夠多：情境走查、功能範圍比對、結果頁、註冊與忘記密碼、例外流程、手機版。"""
    d, w, hints = dr.d, [], []
    scale = d.get("scale") if d.get("scale") in JOURNEY_MIN else "標準"
    journeys = d.get("journeys", [])
    if len(journeys) < JOURNEY_MIN[scale]:
        w.append(f"情境走查（journeys）只有 {len(journeys)} 條，規模「{scale}」至少 {JOURNEY_MIN[scale]} 條：每個角色列出最常做的任務，"
                 "從進入網站一路寫到完成（含結果頁），頁面清單依走查補齊")
    for j in journeys:
        pages = re.findall(r"\b[A-Z]+\d{2}\b", " ".join(map(str, j.get("steps", []))))
        if len(pages) < 3:
            w.append(f"情境「{j.get('task')}」只經過 {len(pages)} 頁：寫出每一步看到的畫面（步驟以頁面 ID 開頭）")
        if not j.get("exceptions"):
            w.append(f"情境「{j.get('task')}」沒有寫例外（exceptions）：查無資料、失敗、逾時、資料不符時畫面怎麼呈現")
    roles = {r["name"] for r in d.get("roles", [])}
    covered = {j.get("role") for j in journeys}
    missing = sorted(roles - covered)
    if journeys and missing:
        w.append("以下角色沒有情境走查：" + "、".join(missing))
    jp = journey_pages(dr)
    loose = [p["id"] for p in dr.pages if not backend_region(p) and p.get("kind") in ("form", "result") and p["id"] not in jp]
    if journeys and loose:
        w.append("前台的表單或結果頁沒有出現在任何情境走查：" + "、".join(loose[:8]))
    bench = d.get("benchmark", [])
    if len(bench) < BENCH_MIN[scale]:
        w.append(f"功能範圍比對（benchmark）只有 {len(bench)} 項，至少 {BENCH_MIN[scale]} 項：列出同類成熟產品常見的功能，"
                 "逐項標第一版／之後／不做，第一版的功能要對應到頁面")
    for b in bench:
        if b.get("scope") == "第一版" and not b.get("pages"):
            w.append(f"功能「{b.get('feature')}」標為第一版，但沒有對應頁面（pages）")
    # 交易或申請表單要有結果頁
    results = [p for p in dr.pages if p.get("kind") == "result"]
    for p in dr.pages:
        if backend_region(p) and p["_region"]["column"] == "admin":
            continue
        label = p["name"] + " ".join(str(b) for b in p.get("buttons", []))
        if p.get("kind") == "form" and re.search(TXN_RE, label):
            if not any(r.get("module") == p.get("module") for r in results):
                w.append(f"{p['id']} {p['name']} 送出後沒有結果頁：加一頁 kind: result（成功與失敗狀態），同一個 module")
    # 註冊與忘記密碼
    for r in dr.regions:
        if r["column"] in ("admin", "api"):
            continue
        pages = [p for n in r.get("nodes", []) for p in n.get("pages", [])]
        if any(p.get("kind") == "login" for p in pages) and not d.get("auth_note"):
            names = " ".join(p["name"] for p in dr.pages if not (backend_region(p) and p["_region"]["column"] == "admin"))
            lack = [x for x, pat in (("註冊", r"註冊|開通帳號"), ("忘記密碼", r"忘記密碼|重設密碼")) if not re.search(pat, names)]
            if lack:
                w.append(f"{r['name']} 有登入頁，但沒有{'、'.join(lack)}頁；若用第三方登入或簡訊驗證，寫在 auth_note 說明")
    # 例外流程
    flows = [f for f in dr.flows if not f.get("_auto")]
    with_else = [f for f in flows if any(re.match(r"^\s*else\b", x) for x in f.get("steps", []))]
    need = 1 if scale == "精簡" else 2
    if flows and len(with_else) < need:
        w.append(f"有失敗或例外分支（alt … else）的流程只有 {len(with_else)} 條，至少 {need} 條：付款失敗、審核退回、設備辨識失敗、逾時")
    # 手機版
    off = [p["id"] for p in dr.pages if p.get("mobile") is False and p["_region"].get("column") != "admin"]
    if off:
        hints.append(f"{'、'.join(off[:6])} 寫了 mobile: false，但只有系統管理頁可以不做手機版，已照常產生手機版")
    return w, hints


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
