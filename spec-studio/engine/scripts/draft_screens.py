"""全自動起稿：示意圖描述（mockup_desc）與執行外部工具（由 draft_apply.py 拆出；指令仍用 draft_apply.py）"""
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


# ---------- 示意圖 ----------

NAMES = ["王小明", "陳怡君", "林志豪", "張雅婷", "李建宏", "黃美玲"]
STATUS_CYCLE = ["啟用", "待審核", "已完成", "停用", "處理中"]


def sample_value(col: str, i: int, p: dict) -> str:
    """依欄位名稱產生像真的示意資料（AI 沒提供 sample 時使用）。"""
    n = i + 1
    if re.search(r"狀態|結果|進度", col):
        ctx = p.get("name", "")
        cycle = (["待審核", "已核准", "審核中", "退回"] if re.search(r"審核|申請|申辦", ctx) else
                 ["已付款", "待付款", "已付款", "失敗"] if re.search(r"交易|繳費|付款|帳單|訂單|發票", ctx) else
                 ["正常", "異常", "正常", "離線"] if re.search(r"設備|異常|監控|辨識", ctx) else STATUS_CYCLE)
        return cycle[i % len(cycle)]
    if re.search(r"編號|單號|代碼|ID|號碼", col):
        return f"{p['id'][0]}-2611{n:03d}"
    if re.search(r"日期|時間|申請日|到期|建立", col):
        return f"2026-11-{20 - i:02d}" + (f" {9 + i:02d}:{(n * 13) % 60:02d}" if "時間" in col else "")
    if re.search(r"姓名|申請人|聯絡人|操作者|負責人|車主|會員", col):
        return NAMES[i % len(NAMES)]
    if re.search(r"Email|信箱", col, re.I):
        return f"user{n}@example.com"
    if re.search(r"電話|手機", col):
        return f"0912-345-{100 + n * 37:03d}"
    if re.search(r"金額|費用|營收|銷售|合計", col):
        return f"{(n * 1350) % 9000 + 500:,}"
    if re.search(r"數量|張數|筆數|次數|剩餘|已用|在場|車位", col):
        return str((n * 37) % 180 + 12)
    if re.search(r"角色|權限", col):
        return ["管理者", "營運人員", "客服人員"][i % 3]
    if re.search(r"費率|價格|單價|方案費用", col):
        return "待確認"   # 費率不推測
    if re.search(r"地址", col):
        return ["台北市信義區松仁路 100 號", "新北市板橋區文化路一段 25 號", "台中市西屯區台灣大道三段 99 號",
                "高雄市前鎮區中華五路 789 號", "桃園市中壢區中正路 210 號"][i % 5]
    if re.search(r"車牌", col):
        return ["ABC-1234", "BDE-5678", "KLM-2468", "RTY-1357", "NPQ-8642"][i % 5]
    if re.search(r"營業時間|時段", col):
        return ["00:00–24:00", "07:00–23:00", "06:00–24:00"][i % 3]
    if re.search(r"Email|信箱", col, re.I):
        return f"user{n}@example.com"
    return f"{col}{'甲乙丙丁戊己'[i % 6]}"


def table_rows(p: dict, columns: list[str], k: int = 5) -> list[list[str]]:
    if p.get("sample"):
        return [list(map(str, r)) for r in p["sample"]]
    p.setdefault("_defaults", []).append("sample")
    return [[sample_value(c, i, p) for c in columns] for i in range(k)]


PRIMARY_RE = r"送出|付款|確認|儲存|登入|申請|開立|核准|新增|建立|下一步|完成|繳費|查詢"


def arrange_buttons(labels: list[str]) -> list:
    """把主要動作（送出、付款、儲存…）放在最後並標為主按鈕；其他照原順序在左。"""
    if not labels:
        return []
    # 主要動作通常寫在最後：從後往前找；「重新查詢」「已有帳號，登入」這類次要動作不算
    secondary = r"^重新|^已有|^返回|^取消|^上一步|^回"
    k = next((i for i in range(len(labels) - 1, -1, -1) if re.search(PRIMARY_RE, labels[i]) and not re.search(secondary, labels[i])),
             len(labels) - 1)
    rest = [l for i, l in enumerate(labels) if i != k]
    return [*rest, {"label": labels[k], "style": "primary"}]


def _block(spec, kind: str, **defaults) -> dict:
    """頁面描述的補充元件可寫成 list（items）或 dict（完整區塊欄位）。"""
    if isinstance(spec, dict):
        return {"type": kind, **defaults, **spec}
    return {"type": kind, **defaults, "items": spec}


def _default(p: dict, what: str) -> None:
    p.setdefault("_defaults", [])
    if what not in p["_defaults"]:
        p["_defaults"].append(what)


def mockup_desc(p: dict) -> dict:
    """依頁面 kind 組出接近真實產品的版面。描述可加：sample、stats、tabs、chart、timeline、cards、notes，
    以及 stepper＋step（多步驟進度）、price（金額明細）、choices（付款方式等選項）、media（插圖：車牌畫面、證件…）、
    map（地圖＋標記）、tiles（狀態格）、hero_art／preview（首頁主視覺右側）、result（結果頁）。工具用預設內容補的地方記在 _defaults。"""
    p["_defaults"] = []
    kind = p.get("kind", "detail")
    out = {"id": p["id"], "name": p["name"], "desc": p["desc"]}
    for key in ("layout", "back", "bare"):
        if p.get(key):
            out[key] = p[key]
    if p.get("mobile_blocks"):   # 手機版另外的版面（不寫就用桌機版的區塊，工具自動改成單欄）
        out["mobile_rows"] = p["mobile_blocks"]
    if not p["_region"].get("backend"):
        out["active"] = p.get("active") or p["_node"]["title"]
    if p.get("blocks"):
        out["rows"] = p["blocks"]
        if backend_region(p):
            out["subtitle"] = p["desc"]
        return out
    backend = backend_region(p)
    if not p.get("fields") and kind in ("form", "detail", "result"):
        _default(p, "fields")
    fields = p.get("fields") or ["名稱*", "類型", "說明"]
    if not p.get("columns") and kind in ("list", "dashboard"):
        _default(p, "columns")
    columns = p.get("columns") or ["編號", "名稱", "狀態", "更新時間"]
    caption = [{"type": "caption", "text": "AI 起稿示意：版面、欄位與資料皆為示意，待審閱。", "align": "right"}]
    buttons = [b[0] if isinstance(b, (list, tuple)) else b for b in p.get("buttons", [])]
    stepper = ([{"type": "stepper", "items": p["stepper"], "current": max(0, int(p.get("step", 1)) - 1)}]
               if p.get("stepper") else [])
    extra_rows = []
    if p.get("tiles"):
        extra_rows.append([_block(p["tiles"], "tiles", title="狀態總覽")])
    if kind == "landing":
        out["hero"] = {"eyebrow": p.get("eyebrow") or p["_region"]["name"], "title": p.get("headline") or p["name"],
                       "lead": [p["desc"]] + ([p["lead"]] if p.get("lead") else [])}
        if p.get("hero_art") is not None:
            out["hero"]["art"] = p["hero_art"]
        if p.get("preview"):
            out["hero"]["preview"] = p["preview"]
        if p.get("hero_art") is None and not p.get("preview"):
            _default(p, "hero_art")
        if p.get("search"):
            out["hero"]["search"] = p["search"]
        else:
            out["hero"]["cta"] = buttons[:2] or ["立即使用", "了解更多"]
        if not p.get("cards") and not p.get("items"):
            _default(p, "cards")
        items = p.get("cards") or [{"title": it if isinstance(it, str) else it[0],
                                    "meta": "" if isinstance(it, str) else (it[1] if len(it) > 1 else ""),
                                    "button": "了解更多"} for it in (p.get("items") or ["服務一", "服務二", "服務三"])]
        rows = []
        if p.get("map"):
            rows.append([_block(p["map"], "map") if isinstance(p["map"], dict) else {"type": "map", "pins": p["map"]}])
        rows += [[{"type": "section", "text": p.get("section") or "服務特色"}], [{"type": "cards", "items": items[:6]}]]
        if p.get("stats"):
            rows.append([{"type": "stats", "items": p["stats"]}])
        if p.get("steps"):
            rows.append([{"type": "steps", "title": "如何使用", "items": p["steps"]},
                         {"type": "list", "title": "常見問題", "items": p.get("faq") or ["如何開始使用？", "有哪些方案？", "如何聯絡客服？"]}])
        out["rows"] = rows + extra_rows + [caption]
    elif kind == "list":
        rows = []
        if p.get("tabs"):
            rows.append([{"type": "tabs", "items": p["tabs"]}])
        if not p.get("filters"):
            _default(p, "filters")
        rows.append([{"type": "filters", "fields": p.get("filters") or ["關鍵字", "狀態", "日期區間"]}])
        rows += extra_rows
        readonly = re.search(r"審核|紀錄|記錄|事件|報表|稽核|查詢|監控|日誌|對帳|交易|通知", p["name"])
        admin = p["_region"]["column"] == "admin"
        acts = p.get("table_actions") or ((["匯出"] if readonly else ["匯出", "+ 新增"]) if admin else [])
        table = {"type": "table", "title": p.get("table_title") or p["name"], "columns": columns,
                 "rows": table_rows(p, columns), "actions": acts,
                 "row_actions": p.get("row_actions") or (["檢視", "編輯"] if backend else ["查看"]),
                 "pager": p.get("total") or f"共 {len(p.get('sample') or [0] * 5) * 25 + 3} 筆"}
        if p.get("map"):
            mp = _block(p["map"], "map") if isinstance(p["map"], dict) else {"type": "map", "pins": p["map"]}
            rows.append([{**mp, "flex": 1}, {**table, "flex": 1}])
        else:
            rows.append([table])
        if p.get("stats"):
            out["stats"] = p["stats"]
        out["rows"] = rows + [caption]
    elif kind == "form":
        side_items = p.get("notes") or p.get("steps")
        if not side_items and not p.get("price"):
            _default(p, "notes")
            side_items = ["必填欄位標示 *", "送出前可再次檢查資料", "送出後可在列表查看處理進度"]
        if p.get("price"):
            side = {**_block(p["price"], "price", title="金額明細"), "flex": 1}
        else:
            side = {"type": "steps" if p.get("steps") else "list", "title": "填寫說明" if not p.get("steps") else "申請流程",
                    "items": side_items, "flex": 1}
        form = {"type": "form", "title": p.get("form_title") or p["name"], "fields": fields, "cols": 2, "flex": 2}
        rows = [stepper] if stepper else []
        if p.get("media"):
            rows.append([{**_block(p["media"], "media"), "flex": 2}, side])
            rows.append([form])
        else:
            rows.append([form, side])
        if p.get("choices"):
            rows.append([_block(p["choices"], "choice", title="付款方式")])
        acts = buttons or ["取消", p.get("submit", "送出")]
        out["rows"] = rows + extra_rows + [[{"type": "actions", "buttons": arrange_buttons(acts)}], caption]
    elif kind == "dashboard":
        if not p.get("stats"):
            _default(p, "stats")
        out["stats"] = p.get("stats") or [[s, sample_value("數量", i, p), "本月"] for i, s in
                                          enumerate(p.get("items") or ["待處理", "本月新增", "累計"])][:4]
        if not p.get("chart"):
            _default(p, "chart")
        chart = p.get("chart") or {"title": "近 6 個月趨勢", "labels": ["6月", "7月", "8月", "9月", "10月", "11月"],
                                   "values": [42, 55, 48, 63, 71, 86]}
        if not p.get("todo"):
            _default(p, "todo")
        todo = {"type": "list", "title": "待辦事項", "items": p.get("todo") or [["待審核申請", "3 筆待處理"], ["異常通知", "1 筆未處理"],
                                                                         ["本週到期", "5 筆即將到期"]], "flex": 1}
        out["rows"] = [[{"type": "chart", **chart, "flex": 2}, todo], *extra_rows,
                       [{"type": "table", "title": p.get("table_title") or "最近資料", "columns": columns,
                         "rows": table_rows(p, columns, 4), "row_actions": ["檢視"]}], caption]
    elif kind == "login":
        login_fields = p.get("fields") or ["帳號*", "密碼*"]
        brand = {"type": "text", "title": p.get("welcome") or "歡迎回來",
                 "paragraphs": [p["desc"], p.get("lead") or "登入後即可使用完整服務。"], "flex": 1}
        links = p.get("links") or ["忘記密碼"]
        out["bare"] = True   # 登入頁不顯示側欄與選單
        out["rows"] = [[brand], [{"type": "form", "title": p["name"], "fields": login_fields, "cols": 1}],
                       [{"type": "actions", "buttons": [*links, {"label": p.get("submit", "登入"), "style": "primary"}]}], caption]
    elif kind == "text":
        out["rows"] = [[{"type": "text", "title": p["name"], "paragraphs": [p["desc"]] + list(p.get("paragraphs", [])), "flex": 2},
                        {"type": "list", "title": "相關連結", "items": p.get("items") or ["常見問題", "聯絡客服", "服務條款"], "flex": 1}],
                       caption]
    elif kind == "result":
        res = dict(p.get("result") or {})
        if not p.get("result"):
            _default(p, "result")
        pairs = [f if isinstance(f, (list, tuple)) else [f.rstrip("*"), sample_value(f.rstrip("*"), 0, p)] for f in fields]
        block = {"type": "result", "tone": res.get("tone", "ok"), "title": res.get("title") or p["name"],
                 "text": res.get("text") or p["desc"], "items": pairs, "buttons": buttons or ["回首頁"]}
        rows = [stepper] if stepper else []
        rows.append([block])
        if p.get("notes"):
            rows.append([{"type": "list", "title": p.get("notes_title", "接下來"), "items": p["notes"]}])
        out["rows"] = rows + extra_rows + [caption]
    else:   # detail
        pairs = [f if isinstance(f, (list, tuple)) else [f.rstrip("*"), sample_value(f.rstrip("*"), 0, p)] for f in fields]
        status = p.get("status") or next((v for k, v in pairs if re.search(r"狀態", k)), "處理中")
        summary = {"type": "summary", "title": p.get("record") or f"{p['name']}｜{sample_value('編號', 0, p)}", "status": status,
                   "meta": pairs[:4], "actions": buttons or (["返回", "編輯"] if backend else ["返回"])}
        rows = [stepper] if stepper else []
        rows.append([summary])
        rest = pairs[4:]
        if p.get("media"):
            md = _block(p["media"], "media", title="影像與資料")
            md.setdefault("side", rest)
            rows.append([md] + ([{**_block(p["price"], "price", title="金額明細"), "flex": .7}] if p.get("price") else []))
        else:
            if rest:   # 頁首已顯示前 4 個欄位，其餘放詳細資料
                rows.append([{"type": "kv", "title": "詳細資料", "items": rest, "cols": 3}]
                            + ([{**_block(p["price"], "price", title="金額明細"), "flex": .6}] if p.get("price") else []))
            elif p.get("price"):
                rows.append([_block(p["price"], "price", title="金額明細")])
        rows += extra_rows
        if not p.get("timeline"):
            _default(p, "timeline")
        timeline = p.get("timeline") or [["2026-11-20 14:32", "狀態更新", "由系統更新狀態"], ["2026-11-18 09:10", "建立", "建立資料"]]
        rows.append([{"type": "timeline", "items": timeline}])
        if p.get("actions_bottom"):
            rows.append([{"type": "actions", "buttons": arrange_buttons(p["actions_bottom"])}])
        out["rows"] = rows + [caption]
    if backend and not out.get("layout") == "mobile":
        out["subtitle"] = p["desc"]
    tag_notes(p, out)
    return out


def tag_notes(p: dict, out: dict) -> None:
    """說明對照：工具產生的開發說明【主要欄位】【操作】對應到畫面區塊（data-note）；自訂 blocks 由描述自己寫 devnote。"""
    has_fields = bool(p.get("fields") or p.get("columns"))
    has_ops = bool(p.get("buttons") or p.get("row_actions") or p.get("table_actions"))
    field_types = ("form", "table", "summary")
    done = set()
    for row in out.get("rows", []):
        for b in (row if isinstance(row, list) else [row]):
            if b.get("devnote"):
                continue
            if has_fields and "主要欄位" not in done and b.get("type") in field_types:
                b["devnote"] = "主要欄位"; done.add("主要欄位")
            elif has_ops and "操作" not in done and b.get("type") == "actions":
                b["devnote"] = "操作"; done.add("操作")


def page_mobile(p: dict) -> bool:
    """這一頁要不要手機版：系統管理區（column admin）以外一律要；系統管理區不做。"""
    return p["_region"].get("column") != "admin"


def mobile_line(p: dict) -> str:
    if page_mobile(p):
        return f"`screens/mobile/{p['id']}_{p['name']}.svg`"
    return f"無相關設計（{p['_region']['name']}是系統管理頁，以桌機操作為主）"


def backend_region(p: dict) -> bool:
    return bool(p["_region"].get("backend"))


# ---------- 執行工具 ----------

def run(args: list[str], label: str) -> bool:
    r = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout + r.stderr).strip().splitlines()
    tail = out[-1] if out else "（無輸出）"
    print(f"  {label}：{tail}")
    if r.returncode != 0:
        print("\n".join("    " + x for x in out[-15:]))
    return r.returncode == 0


def find_plantuml() -> str:
    hit = shutil.which("plantuml")
    if hit:
        return hit
    cfg = json.loads(read(ROOT / "project.json"))
    kit = Path(cfg.get("kit", {}).get("path", "")).expanduser()
    kit = kit if kit.is_absolute() else (ROOT / kit)
    for cand in (kit.parent / "env" / "bin" / "plantuml.cmd", kit.parent / "env" / "bin" / "plantuml"):
        if cand.exists():
            return str(cand)
    return ""


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
