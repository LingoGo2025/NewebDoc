"""頁面示意圖：畫布、狀態標籤與各種區塊元件的高度與畫法（由 mockup.py 拆出；指令仍用 mockup.py）"""
from __future__ import annotations

import dataclasses
import html
import json
import math
import re
import sys
from pathlib import Path

from _common import (BRAND, INDEX_COLUMN, MOCKUP, ROOT, SCREENS, Menu, expected_region, region_theme,
                     sitemap_menus)
from mockup_art import ART_KINDS, art, guess_icon, icon, icon_badge

BACKEND = {"w": 1600, "h": 1080, "x": 280, "cw": 1280, "gap": 18, "vgap": 15, "top": 185, "foot": 30}
PUBLIC = {"w": 1440, "h": 1000, "x": 76, "cw": 1288, "gap": 30, "vgap": 28, "top": 116, "foot": 60}
MOBILE = {"w": 390, "h": 844, "x": 16, "cw": 358, "gap": 12, "vgap": 14, "top": 120, "foot": 70}
NARROW = 520   # 區塊寬度小於此值時改用手機排版（表格變卡片、按鈕滿版…）


def narrow(w) -> bool:
    return w < NARROW
# 中性色（不隨品牌變）：標籤、欄位框、表頭、分隔線
LABEL, PLACEHOLDER, FIELD_LINE, TABLE_HEAD, ROW_LINE, DIVIDER = "#778981", "#87958e", "#e0e7e1", "#f3f6f2", "#edf0ed", "#e8ede8"
FOOT_LINE, FOOT_TEXT, SUB_TEXT, CELL_FIRST, CELL = "#e2e9e3", "#99a69f", "#71847c", "#405b53", "#61766f"

EXAMPLES = {
    "backend": {
        "id": "B90", "name": "範例管理頁", "desc": "後台頁面範例：統計卡、表格、表單與清單。",
        "stats": [["待處理", "12", "今日"], ["已完成", "48", "本週"]],
        "rows": [
            [{"type": "table", "title": "資料清單", "columns": ["編號", "名稱", "狀態"],
              "rows": [["N-001", "範例資料", "啟用"], ["N-002", "範例資料", "停用"]]}],
            [{"type": "form", "title": "篩選條件", "fields": [["關鍵字", "請輸入"], ["狀態", "全部"]]},
             {"type": "list", "title": "注意事項", "items": ["一般說明", ["重點說明", "補充一行"]]}],
            [{"type": "actions", "buttons": ["取消", {"label": "儲存", "style": "primary"}]}],
        ],
    },
    "public": {
        "id": "A90", "name": "範例前台頁", "desc": "前台頁面範例：主視覺、統計卡與資訊卡。",
        "hero": {"eyebrow": "副標", "title": "主視覺標題", "lead": ["第一行說明文字。", "第二行說明文字。"]},
        "rows": [
            [{"type": "section", "text": "區塊標題"}],
            [{"type": "stats", "items": [["數字說明", "128"], ["數字說明", "92%"], ["數字說明", "3,240"]]}],
            [{"type": "kv", "title": "資訊卡", "items": [["欄位", "內容"], ["欄位", "內容"], ["欄位", "內容"]]}],
            [{"type": "steps", "title": "步驟", "items": ["第一步", "第二步", "第三步"]},
             {"type": "notice", "text": "提醒文字：標「待確認」的內容尚未定案。", "tone": "warn"}],
        ],
    },
}


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def text_width(s: str, size: float) -> float:
    return sum(size if ord(c) > 0x2E80 else size * (0.3 if c == " " else 0.55) for c in str(s))


class Canvas:
    def __init__(self, theme: dict, warnings: list[str]):
        self.t, self.out, self.warn = theme, [], warnings
        self.site = False   # 官網精緻版（mockup › <column> › style: "site"）：卡片、按鈕改用較接近正式網站的樣式

    def add(self, s: str) -> None:
        self.out.append(s)

    def text(self, x, y, s, size=13, weight=500, fill=None, anchor=None, maxw=None):
        s = str(s)
        if maxw and text_width(s, size) > maxw:
            self.warn.append(f"文字超出寬度已截斷：「{s[:20]}…」")
            while s and text_width(s + "…", size) > maxw:
                s = s[:-1]
            s += "…"
        a = f' text-anchor="{anchor}"' if anchor else ""
        self.add(f'<text x="{x:g}" y="{y:g}" font-size="{size}" font-weight="{weight}" fill="{fill or self.t["text"]}"{a}>{esc(s)}</text>')

    def wrap(self, s: str, size: float, width: float) -> list[str]:
        lines, cur = [], ""
        for ch in str(s):
            if text_width(cur + ch, size) > width and cur:
                lines.append(cur)
                cur = ""
            cur += ch
        return lines + ([cur] if cur else [])

    def card(self, x, y, w, h):
        if self.site:
            self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="20" fill="#ffffff" stroke="#e9efea" filter="url(#sh)"/>')
            return
        self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="16" fill="{self.t["surface"]}" '
                 f'stroke="{self.t["border"]}" filter="url(#sh)"/>')

    def card_head(self, x, y, w, title):
        if self.site:
            self.text(x + 22, y + 32, title, 18, 700, self.t["ink"], maxw=w - 44)
            self.add(f'<line x1="{x + 22:g}" y1="{y + 48:g}" x2="{x + w - 22:g}" y2="{y + 48:g}" stroke="#edf1ee"/>')
            return
        self.text(x + 20, y + 31, title, 17, 800, self.t["heading"], maxw=w - 40)
        self.add(f'<line x1="{x + 20:g}" y1="{y + 48:g}" x2="{x + w - 20:g}" y2="{y + 48:g}" stroke="{DIVIDER}"/>')

    def button(self, x, y, label, primary=False, h=40):
        w = text_width(label, 14) + 40
        if self.site:
            if primary:
                self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h}" rx="{h / 2:g}" fill="url(#gBtn)" filter="url(#shBtn)"/>')
                self.text(x + w / 2, y + h / 2 + 5, label, 14, 700, "#fff", "middle")
            else:
                self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h}" rx="{h / 2:g}" fill="#ffffff" stroke="#cfe0d6" stroke-width="1.2"/>')
                self.text(x + w / 2, y + h / 2 + 5, label, 14, 650, self.t["primary_dark"], "middle")
            return w
        if primary:
            self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h}" rx="{h / 2:g}" fill="{self.t["primary"]}"/>')
            self.text(x + w / 2, y + h / 2 + 5, label, 14, 750, "#fff", "middle")
        else:
            self.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h}" rx="{h / 2:g}" fill="#f0f4ef"/>')
            self.text(x + w / 2, y + h / 2 + 5, label, 14, 700, self.t["nav_active"], "middle")
        return w


# ---------- 狀態標籤（表格、明細頁首共用） ----------

TONES = {
    "ok": ("#e3f4ea", "#1f7a4d", r"啟用|已核准|核准|成功|已付款|完成|正常|有效|已上傳|已開立|營業中|上線|通過|已結案|已處理|已繳費|在場|空位|可停|有空位|已放行|已退款|上架"),
    "warn": ("#fff2d9", "#9a6200", r"待|審核中|處理中|即將|候補|草稿|未讀|排程|部分|使用中|佔用|保留|剩餘|退款中"),
    "bad": ("#fde7e7", "#b3261e", r"停用|失敗|退回|駁回|異常|逾期|取消|作廢|離線|錯誤|拒絕|過期|未繳"),
}


def tone_of(value: str) -> tuple[str, str] | None:
    for fill, ink, pattern in TONES.values():
        if re.search(pattern, value):
            return fill, ink
    return None


def is_status_col(header: str) -> bool:
    return bool(re.search(r"狀態|結果|審核|進度", header))


def badge(c: "Canvas", x, y, label, tone=None, size=11) -> float:
    """在 (x, y 為文字基線) 畫狀態膠囊，回傳寬度。"""
    fill, ink = tone or tone_of(label) or ("#eef2ef", "#5a6f68")
    w = text_width(label, size) + 18
    c.add(f'<rect x="{x:g}" y="{y - size - 4:g}" width="{w:g}" height="{size + 10:g}" rx="{(size + 10) / 2:g}" fill="{fill}"/>')
    c.text(x + 9, y, label, size, 700, ink)
    return w


def small_button(c: "Canvas", x, y, label, primary=False) -> float:
    """卡片標題列右側的小按鈕（右對齊：x 為右緣），回傳寬度。"""
    w = text_width(label, 12) + 26
    if primary:
        c.add(f'<rect x="{x - w:g}" y="{y:g}" width="{w:g}" height="30" rx="8" fill="{c.t["primary"]}"/>')
        c.text(x - w / 2, y + 20, label, 12, 750, "#fff", "middle")
    else:
        c.add(f'<rect x="{x - w:g}" y="{y:g}" width="{w:g}" height="30" rx="8" fill="#fff" stroke="{FIELD_LINE}"/>')
        c.text(x - w / 2, y + 20, label, 12, 700, c.t["nav_active"], "middle")
    return w


def head_actions(c: "Canvas", b, x, y, w) -> None:
    rx = x + w - 20
    for i, label in enumerate(reversed(b.get("actions", []))):
        rx -= small_button(c, rx, y + 13, label, primary=(i == 0)) + 8


# ---------- 區塊：height(block, w) 與 draw(c, block, x, y, w, h) ----------

def _items(b):
    return b.get("items", [])


def _rich_list(b) -> bool:
    """清單項目有 icon、右側文字或 dict 寫法時，改用較高的列（圖示＋主副文＋右側值）。"""
    return bool(b.get("icons")) or any(isinstance(it, dict) or (isinstance(it, (list, tuple)) and len(it) > 2) for it in _items(b))


def h_list(b, w): return 70 + len(_items(b)) * 58 if _rich_list(b) else 80 + len(_items(b)) * 43
def h_steps(b, w): return 80 + len(_items(b)) * 48
def h_table(b, w):
    if narrow(w):   # 手機：每列一張小卡
        return 62 + len(b.get("rows", [])) * 64 + (46 if b.get("pager") else 0)
    return 100 + len(b.get("rows", [])) * 43 + (46 if b.get("pager") else 0)
def _field(f) -> dict:
    """表單欄位：字串、[標籤, 提示, 型態] 或 {label, type, value, help, options}。型態：text、select、date、textarea、upload、radio、checkbox。"""
    if isinstance(f, dict):
        d = dict(f)
    elif isinstance(f, (list, tuple)):
        d = {"label": f[0], "value": f[1] if len(f) > 1 else "", "type": f[2] if len(f) > 2 else ""}
    else:
        d = {"label": f}
    label = str(d.get("label", ""))
    d["required"] = d.get("required") or label.endswith("*")
    d["label"] = label.rstrip("*").strip()
    t = d.get("type") or ""
    if not t:   # 依標籤推測型態
        name = d["label"]
        t = ("textarea" if re.search(r"說明|備註|內容|原因|描述", name) else
             "upload" if re.search(r"檔案|文件|附件|圖片|影本|上傳", name) else
             "date" if re.search(r"日期|期間|起訖|生日|到期", name) else
             "select" if re.search(r"狀態|類型|方案|類別|分類|地區|縣市|場站|停車場|角色|對象|稅別|期別", name) else "text")
    d["type"] = t
    if not d.get("value"):
        d["value"] = {"select": "請選擇", "date": "YYYY-MM-DD", "textarea": "請輸入", "upload": "拖曳檔案到這裡，或點選上傳",
                      "radio": "", "checkbox": "", "switch": ""}.get(t, "請輸入")
    return d


def _form_layout(b, w):
    """回傳 [(field, col, row_y, span)] 與總高度；textarea、upload 佔整列。"""
    cols = 1 if narrow(w) else max(1, b.get("cols", 2 if w > 500 else 1))
    out, col, y = [], 0, 66
    for f in (_field(x) for x in b.get("fields", [])):
        full = f["type"] in ("textarea", "upload") and cols > 1
        hh = 87 + (54 if f["type"] in ("textarea", "upload") else 0) + (16 if f.get("help") else 0)
        if full and col:
            y += 87; col = 0
        out.append((f, 0 if full else col, y, cols if full else 1, hh))
        if full:
            y += hh; col = 0
        else:
            col += 1
            if col == cols:
                y += max(x[4] for x in out[-cols:]); col = 0
    if col:
        y += 87
    return out, cols, y + 12


def h_form(b, w): return _form_layout(b, w)[2]
def h_kv(b, w):
    if narrow(w):
        return (66 if b.get("title") else 20) + len(_items(b)) * 40 + 8
    return 66 + math.ceil(len(_items(b)) / max(1, b.get("cols", 3 if w > 900 else 2 if w > 500 else 1))) * 62 + 10
def h_section(b, w): return 34
def h_actions(b, w):
    n = len(b.get("buttons", []))
    return n * 48 + (n - 1) * 10 if narrow(w) and n else 44


def h_text(b, w):
    lines = sum(len(Canvas({}, []).wrap(p, 14, w - 40)) for p in b.get("paragraphs", []))
    return (66 if b.get("title") else 24) + lines * 24 + 12


def h_notice(b, w):
    return 26 + len(Canvas({}, []).wrap(b.get("text", ""), 13, w - 48)) * 22


def _stat_cols(b, w) -> int:
    n = max(1, len(_items(b)))
    return min(n, 2) if narrow(w) else n


def h_stats(b, w):
    one = 116 if b.get("big", True) else 88
    rows = math.ceil(max(1, len(_items(b))) / _stat_cols(b, w))
    return rows * one + (rows - 1) * 12


def d_list(c, b, x, y, w, h):
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", ""))
    head_actions(c, b, x, y, w)
    if _rich_list(b):   # 圖示＋主文＋副文＋右側值（通知、待辦、紀錄）
        for i, it in enumerate(_items(b)):
            d = it if isinstance(it, dict) else {"title": it[0] if isinstance(it, (list, tuple)) else it,
                                                  "sub": it[1] if isinstance(it, (list, tuple)) and len(it) > 1 else "",
                                                  "right": it[2] if isinstance(it, (list, tuple)) and len(it) > 2 else ""}
            yy = y + 66 + i * 58
            name = d.get("icon") or guess_icon(f"{d.get('title', '')}{d.get('sub', '')}", "info")
            tone = tone_of(str(d.get("right", ""))) if d.get("right") else None
            c.add(icon_badge(name, x + 40, yy + 26, 17, c.t["primary_soft"], c.t["primary"]))
            right_w = text_width(str(d.get("right", "")), 12) + 24 if d.get("right") else 0
            c.text(x + 68, yy + 22, d.get("title", ""), 13, 700, CELL_FIRST, maxw=w - 88 - right_w)
            if d.get("sub"):
                c.text(x + 68, yy + 41, d["sub"], 12, 500, SUB_TEXT, maxw=w - 88 - right_w)
            if d.get("right"):
                if tone and len(str(d["right"])) <= 6:
                    badge(c, x + w - 20 - text_width(str(d["right"]), 11) - 18, yy + 30, d["right"])
                else:
                    c.text(x + w - 20, yy + 30, d["right"], 12, 500, SUB_TEXT, "end")
            if i < len(_items(b)) - 1:
                c.add(f'<line x1="{x + 68:g}" y1="{yy + 56:g}" x2="{x + w - 20:g}" y2="{yy + 56:g}" stroke="{ROW_LINE}"/>')
        return
    for i, it in enumerate(_items(b)):
        yy = y + 78 + i * 43
        c.add(f'<circle cx="{x + 31:g}" cy="{yy - 5:g}" r="4" fill="{c.t["primary"]}"/>')
        if isinstance(it, (list, tuple)):
            c.text(x + 47, yy, it[0], 13, 700, "#49645b", maxw=w - 67)
            if len(it) > 1:
                c.text(x + 47, yy + 17, it[1], 11, 500, SUB_TEXT, maxw=w - 67)
        else:
            c.text(x + 47, yy, it, 13, 500, c.t["text"], maxw=w - 67)


def d_steps(c, b, x, y, w, h):
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", ""))
    for i, it in enumerate(_items(b)):
        yy = y + 77 + i * 48
        c.add(f'<circle cx="{x + 32:g}" cy="{yy - 5:g}" r="11" fill="{c.t["primary_soft"]}"/>')
        c.text(x + 32, yy - 1, i + 1, 10, 800, c.t["primary"], "middle")
        main, sub = (it[0], it[1] if len(it) > 1 else "") if isinstance(it, (list, tuple)) else (it, "")
        c.text(x + 54, yy, main, 13, 700 if sub else 500, "#49645b" if sub else c.t["text"], maxw=w - 74)
        if sub:
            c.text(x + 54, yy + 17, sub, 11, 500, SUB_TEXT, maxw=w - 74)


def d_table_narrow(c, b, x, y, w, h):
    """手機版表格：第一欄當標題、狀態欄放右側標籤，其餘欄位合成一行摘要。"""
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", ""))
    head_actions(c, b, x, y, w)
    cols = list(b.get("columns", []))
    for i, row in enumerate(b.get("rows", [])):
        row = [str(v) for v in row]
        yy = y + 62 + i * 64
        st = next((j for j, hd in enumerate(cols) if j > 0 and j < len(row) and (is_status_col(hd) or (tone_of(row[j]) and len(row[j]) <= 5))), None)
        bw = text_width(row[st], 11) + 18 if st is not None else 0
        c.text(x + 20, yy + 24, row[0] if row else "", 14, 700, CELL_FIRST, maxw=w - 60 - bw)
        if st is not None:
            badge(c, x + w - 20 - bw, yy + 24, row[st])
        rest = "・".join(v for j, v in enumerate(row[1:], 1) if j != st and v)
        c.text(x + 20, yy + 46, rest, 12, 500, SUB_TEXT, maxw=w - 54)
        c.text(x + w - 18, yy + 46, "›", 16, 600, "#a3b0aa", "end")
        c.add(f'<line x1="{x + 20:g}" y1="{yy + 62:g}" x2="{x + w - 20:g}" y2="{yy + 62:g}" stroke="{ROW_LINE}"/>')
    if b.get("pager"):
        total = b["pager"] if isinstance(b["pager"], str) else f"共 {len(b.get('rows', []))} 筆"
        c.text(x + w / 2, y + h - 18, f"{total}・載入更多", 12, 600, c.t["primary"], "middle")


def d_table(c, b, x, y, w, h):
    if narrow(w):
        return d_table_narrow(c, b, x, y, w, h)
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", ""))
    head_actions(c, b, x, y, w)
    cols = list(b.get("columns", [])); acts = b.get("row_actions", [])
    if acts:
        cols.append("操作")
    n = max(1, len(cols)); cw = (w - 40) / n
    c.add(f'<rect x="{x + 20:g}" y="{y + 60:g}" width="{w - 40:g}" height="31" rx="5" fill="{TABLE_HEAD}"/>')
    for j, hd in enumerate(cols):
        c.text(x + 30 + j * cw, y + 81, hd, 11, 700, SUB_TEXT, maxw=cw - 16)
    yy = y + 119
    for row in b.get("rows", []):
        for j, val in enumerate(list(row)[:len(b.get("columns", []))]):
            hd = cols[j] if j < len(cols) else ""
            if j > 0 and (is_status_col(hd) or (tone_of(str(val)) and len(str(val)) <= 5)):
                badge(c, x + 30 + j * cw, yy, val)
            else:
                c.text(x + 30 + j * cw, yy, val, 12, 600 if j == 0 else 500, CELL_FIRST if j == 0 else CELL, maxw=cw - 16)
        if acts:
            ax = x + 30 + (n - 1) * cw
            for a in acts:
                c.text(ax, yy, a, 12, 700, c.t["primary"])
                ax += text_width(a, 12) + 14
        c.add(f'<line x1="{x + 20:g}" y1="{yy + 13:g}" x2="{x + w - 20:g}" y2="{yy + 13:g}" stroke="{ROW_LINE}"/>')
        yy += 43
    if b.get("pager"):
        total = b["pager"] if isinstance(b["pager"], str) else f"共 {len(b.get('rows', []))} 筆"
        c.text(x + 24, y + h - 22, total, 12, 500, SUB_TEXT)
        px = x + w - 24
        for i, label in enumerate(reversed(["‹", "1", "2", "3", "›"])):
            on = label == "1"
            px -= 30
            c.add(f'<rect x="{px:g}" y="{y + h - 40:g}" width="26" height="26" rx="6" fill="{c.t["primary"] if on else "#fff"}" '
                  f'stroke="{c.t["primary"] if on else FIELD_LINE}"/>')
            c.text(px + 13, y + h - 22, label, 12, 700, "#fff" if on else SUB_TEXT, "middle")


def d_form(c, b, x, y, w, h):
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", ""))
    head_actions(c, b, x, y, w)
    layout, cols, _ = _form_layout(b, w)
    gap = 15; fw1 = (w - 40 - gap * (cols - 1)) / cols
    for f, col, fy0, span, _hh in layout:
        fx = x + 20 + col * (fw1 + gap); fw = fw1 * span + gap * (span - 1); fy = y + fy0
        t = f["type"]
        if not (t == "checkbox" and not f.get("options")):
            c.text(fx, fy + 12, f["label"], 11, 700, LABEL, maxw=fw - 12)
        if f["required"] and not (t == "checkbox" and not f.get("options")):
            c.text(fx + text_width(f["label"], 11) + 2, fy + 12, "*", 12, 800, "#c0392b")
        if t == "switch":
            c.add(f'<rect x="{fx:g}" y="{fy + 26:g}" width="44" height="24" rx="12" fill="{c.t["primary"]}"/>'
                  f'<circle cx="{fx + 32:g}" cy="{fy + 38:g}" r="9" fill="#fff"/>')
            c.text(fx + 56, fy + 43, f.get("value") if f.get("value") not in ("請輸入", "") else "已啟用", 12, 600, CELL)
        elif t == "checkbox" and not f.get("options"):   # 單一勾選（同意條款、記住車牌）：標籤寫在方框旁
            c.add(f'<rect x="{fx:g}" y="{fy + 30:g}" width="16" height="16" rx="4" fill="{c.t["primary"]}" stroke="{c.t["primary"]}"/>'
                  f'<path d="M{fx + 4:g} {fy + 38:g} l3 3 l6 -6" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"/>')
            c.text(fx + 24, fy + 43, f["label"], 12, 600, CELL, maxw=fw - 24)
        elif t in ("radio", "checkbox"):
            ox = fx
            for k, opt in enumerate(f.get("options") or ["選項一", "選項二"]):
                if t == "radio":
                    c.add(f'<circle cx="{ox + 8:g}" cy="{fy + 38:g}" r="8" fill="#fff" stroke="{c.t["primary"] if k == 0 else FIELD_LINE}" stroke-width="2"/>')
                    if k == 0:
                        c.add(f'<circle cx="{ox + 8:g}" cy="{fy + 38:g}" r="4" fill="{c.t["primary"]}"/>')
                else:
                    c.add(f'<rect x="{ox:g}" y="{fy + 30:g}" width="16" height="16" rx="4" fill="{c.t["primary"] if k == 0 else "#fff"}" stroke="{c.t["primary"] if k == 0 else FIELD_LINE}"/>')
                c.text(ox + 24, fy + 43, opt, 12, 600, CELL)
                ox += text_width(opt, 12) + 50
        elif t == "upload":
            c.add(f'<rect x="{fx:g}" y="{fy + 19:g}" width="{fw:g}" height="94" rx="10" fill="{c.t["primary_soft"]}" '
                  f'stroke="{c.t["primary"]}" stroke-dasharray="6 5" opacity=".9"/>')
            c.text(fx + fw / 2, fy + 62, "⇪", 20, 700, c.t["primary"], "middle")
            c.text(fx + fw / 2, fy + 88, f["value"], 12, 600, c.t["primary_dark"], "middle", maxw=fw - 30)
        else:
            hh = 94 if t == "textarea" else 40
            c.add(f'<rect x="{fx:g}" y="{fy + 19:g}" width="{fw:g}" height="{hh}" rx="7" fill="#fff" stroke="{FIELD_LINE}"/>')
            c.text(fx + 10, fy + 44, f["value"], 12, 500, PLACEHOLDER, maxw=fw - 40)
            if t == "select":
                c.text(fx + fw - 14, fy + 44, "▾", 12, 700, SUB_TEXT, "end")
            elif t == "date":
                c.add(f'<rect x="{fx + fw - 28:g}" y="{fy + 31:g}" width="14" height="14" rx="3" fill="none" stroke="{SUB_TEXT}"/>'
                      f'<line x1="{fx + fw - 28:g}" y1="{fy + 36:g}" x2="{fx + fw - 14:g}" y2="{fy + 36:g}" stroke="{SUB_TEXT}"/>')
        if f.get("help"):
            c.text(fx, fy + 19 + (94 if t in ("textarea", "upload") else 40) + 17, f["help"], 11, 500, SUB_TEXT, maxw=fw)


def d_kv(c, b, x, y, w, h):
    if narrow(w):   # 手機：標籤在左、內容在右
        c.card(x, y, w, h)
        yy = y + 20
        if b.get("title"):
            c.card_head(x, y, w, b["title"]); yy = y + 66
        for i, (k, v) in enumerate(_items(b)):
            kw = min(text_width(k, 13), w * .38)
            c.text(x + 20, yy + i * 40 + 16, k, 13, 600, SUB_TEXT, maxw=w * .38)
            c.text(x + w - 20, yy + i * 40 + 16, v, 14 if text_width(v, 14) <= w - 56 - kw else 12, 700, c.t["nav_text"], "end", maxw=w - 56 - kw)
            if i < len(_items(b)) - 1:
                c.add(f'<line x1="{x + 20:g}" y1="{yy + i * 40 + 30:g}" x2="{x + w - 20:g}" y2="{yy + i * 40 + 30:g}" stroke="{ROW_LINE}"/>')
        return
    c.card(x, y, w, h)
    if b.get("title"):
        c.text(x + 30, y + 42, b["title"], 20, 800, c.t["nav_text"], maxw=w - 60)
    cols = max(1, b.get("cols", 3 if w > 900 else 2 if w > 500 else 1)); cw = (w - 60) / cols
    for i, (k, v) in enumerate(_items(b)):
        cx = x + 30 + (i % cols) * cw; cy = y + 86 + (i // cols) * 62
        c.text(cx, cy, k, 14, 600, SUB_TEXT, maxw=cw - 20)
        c.text(cx, cy + 28, v, 16, 700, c.t["nav_text"], maxw=cw - 20)


def d_text(c, b, x, y, w, h):
    c.card(x, y, w, h)
    yy = y + 24
    if b.get("title"):
        c.card_head(x, y, w, b["title"]); yy = y + 66
    for p in b.get("paragraphs", []):
        for line in c.wrap(p, 14, w - 40):
            yy += 24
            c.text(x + 20, yy - 6, line, 14, 500, c.t["text"])


def d_notice(c, b, x, y, w, h):
    warn = b.get("tone") == "warn"
    bg, line, fg = ("#fff6e6", "#ecd2a6", "#8a5a1c") if warn else (c.t["primary_soft"], c.t["border"], c.t["primary_dark"])
    c.add(f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="12" fill="{bg}" stroke="{line}"/>')
    for i, ln in enumerate(c.wrap(b.get("text", ""), 13, w - 48)):
        c.text(x + 24, y + 30 + i * 22, ln, 13, 600, fg)


def d_actions(c, b, x, y, w, h):
    btns = [bt if isinstance(bt, dict) else {"label": bt} for bt in b.get("buttons", [])]
    if narrow(w):   # 手機：滿版按鈕，主要動作在最上面
        btns = sorted(btns, key=lambda bt: bt.get("style") != "primary")
        for i, bt in enumerate(btns):
            by = y + i * 58; prim = bt.get("style") == "primary"
            c.add(f'<rect x="{x:g}" y="{by:g}" width="{w:g}" height="48" rx="24" fill="{c.t["primary"] if prim else "#fff"}" '
                  f'stroke="{c.t["primary"] if prim else FIELD_LINE}"/>')
            c.text(x + w / 2, by + 30, bt["label"], 15, 750, "#fff" if prim else c.t["nav_active"], "middle")
        return
    widths = [text_width(bt["label"], 14) + 40 for bt in btns]
    bx = x + w - sum(widths) - 12 * (len(btns) - 1) if b.get("align", "right") == "right" else x
    for bt, bw in zip(btns, widths):
        c.button(bx, y + 2, bt["label"], bt.get("style") == "primary")
        bx += bw + 12


def d_section(c, b, x, y, w, h):
    c.text(x, y + 26, b.get("text", ""), 23, 800, c.t["nav_text"], maxw=w)


def d_stats(c, b, x, y, w, h):
    items = _items(b); n = _stat_cols(b, w); big = b.get("big", True); one = 116 if big else 88
    gap = 12 if narrow(w) else (16 if not big else 30); sw = (w - gap * (n - 1)) / n
    for i, it in enumerate(items):
        sx = x + (i % n) * (sw + gap); sy = y + (i // n) * (one + 12)
        c.card(sx, sy, sw, one)
        name = it[3] if len(it) > 3 else guess_icon(str(it[0]), "")
        if not big:   # 後台統計卡：標籤、數值、右側註記、右上圖示
            c.text(sx + 18, sy + 29, it[0], 13, 600, SUB_TEXT, maxw=sw - (66 if name else 36))
            room = sw - 36 - (34 if name and sw > 150 else 0)   # 右上有圖示時，數值不可壓到圖示
            c.text(sx + 18, sy + 59, it[1], 22 if text_width(str(it[1]), 22) <= room else 17, 800, c.t["primary"], maxw=sw - 36)
            if name and sw > 150:
                c.add(icon_badge(name, sx + sw - 30, sy + 28, 15, c.t["primary_soft"], c.t["primary"]))
            if len(it) > 2 and it[2]:
                below = narrow(w) or (name and sw > 150)   # 窄卡片或有圖示時，註記放數值下方，避免重疊
                c.text(sx + sw - 12 if not narrow(w) else sx + 18, sy + 78 if narrow(w) else (sy + 76 if below else sy + 59), it[2], 11, 500,
                       "#8a9891", None if narrow(w) else "end", maxw=sw - 30)
        else:         # 前台大數字卡：數值在上、說明在下
            c.text(sx + 25, sy + 52, it[1], 29 if sw > 200 else 24, 800, c.t["primary"], maxw=sw - 40)
            c.text(sx + 25, sy + 86, it[0], 15 if sw > 200 else 13, 600, "#71847d", maxw=sw - 50)


# ---------- 加強元件：查詢列、頁籤、圖表、歷程、卡片、明細頁首、註記 ----------

def h_filters(b, w): return 64 if narrow(w) else 92


def d_filters(c, b, x, y, w, h):
    """一列查詢條件＋查詢／重設按鈕。fields 同表單欄位寫法。"""
    fields = [_field(f) for f in b.get("fields", [])][:5]
    if narrow(w):   # 手機：一個搜尋框＋篩選按鈕
        first = fields[0]["label"] if fields else "關鍵字"
        c.add(f'<rect x="{x:g}" y="{y + 8:g}" width="{w - 96:g}" height="46" rx="23" fill="#fff" stroke="{FIELD_LINE}"/>')
        c.add(icon("search", x + 16, y + 21, 20, SUB_TEXT))
        c.text(x + 44, y + 36, f"搜尋{first}", 13, 500, PLACEHOLDER, maxw=w - 150)
        c.add(f'<rect x="{x + w - 86:g}" y="{y + 8:g}" width="86" height="46" rx="23" fill="#fff" stroke="{FIELD_LINE}"/>')
        c.add(icon("settings", x + w - 74, y + 21, 18, c.t["nav_active"]))
        c.text(x + w - 50, y + 36, "篩選", 13, 700, c.t["nav_active"])
        return
    c.card(x, y, w, h)
    btn_w = 190
    n = max(1, len(fields)); gap = 14; fw = (w - 40 - btn_w - gap * n) / n
    for i, f in enumerate(fields):
        fx = x + 20 + i * (fw + gap)
        c.text(fx, y + 28, f["label"], 11, 700, LABEL, maxw=fw)
        c.add(f'<rect x="{fx:g}" y="{y + 36:g}" width="{fw:g}" height="38" rx="7" fill="#fff" stroke="{FIELD_LINE}"/>')
        c.text(fx + 10, y + 60, f["value"], 12, 500, PLACEHOLDER, maxw=fw - 34)
        if f["type"] in ("select", "date"):
            c.text(fx + fw - 12, y + 60, "▾", 12, 700, SUB_TEXT, "end")
    rx = x + w - 20
    rx -= small_button(c, rx, y + 40, "重設") + 8
    small_button(c, rx, y + 40, b.get("submit", "查詢"), primary=True)


def h_tabs(b, w): return 46


def d_tabs(c, b, x, y, w, h):
    """頁籤列：items 為 [名稱] 或 [名稱, 數量]；active 為選中的索引（預設 0）。"""
    c.add(f'<line x1="{x:g}" y1="{y + h - 1:g}" x2="{x + w:g}" y2="{y + h - 1:g}" stroke="{FIELD_LINE}"/>')
    tx = x
    for i, it in enumerate(_items(b)):
        label, count = (it[0], it[1] if len(it) > 1 else None) if isinstance(it, (list, tuple)) else (it, None)
        on = i == b.get("active", 0)
        tw = text_width(label, 14) + (text_width(str(count), 11) + 22 if count is not None else 0) + 28
        if tx + tw > x + w + 1:
            break
        c.text(tx + 14, y + 28, label, 14, 800 if on else 600, c.t["primary"] if on else SUB_TEXT)
        if count is not None:
            cx = tx + 14 + text_width(label, 14) + 8
            c.add(f'<rect x="{cx:g}" y="{y + 14:g}" width="{text_width(str(count), 11) + 14:g}" height="19" rx="9.5" '
                  f'fill="{c.t["primary_soft"] if on else "#eef2ef"}"/>')
            c.text(cx + 7, y + 28, count, 11, 700, c.t["primary"] if on else SUB_TEXT)
        if on:
            c.add(f'<rect x="{tx:g}" y="{y + h - 3:g}" width="{tw:g}" height="3" rx="1.5" fill="{c.t["primary"]}"/>')
        tx += tw + 6


def h_chart(b, w): return 290


def d_chart(c, b, x, y, w, h):
    """長條圖：labels 與 values 等長；unit 為數值單位（選填）。"""
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", ""))
    labels, values = b.get("labels", []), [float(v) for v in b.get("values", [])]
    if not values:
        return
    top = max(values) or 1
    left, bottom, ch = x + 50, y + h - 40, h - 120
    for k in range(4):
        gy = bottom - ch * k / 3
        c.add(f'<line x1="{left:g}" y1="{gy:g}" x2="{x + w - 24:g}" y2="{gy:g}" stroke="{ROW_LINE}"/>')
        c.text(left - 8, gy + 4, f"{top * k / 3:,.0f}", 10, 500, SUB_TEXT, "end")
    n = len(values); slot = (x + w - 24 - left) / n; bw = min(38, slot * .55)
    for i, (lab, v) in enumerate(zip(labels, values)):
        bh = ch * v / top; bx = left + slot * i + (slot - bw) / 2
        c.add(f'<rect x="{bx:g}" y="{bottom - bh:g}" width="{bw:g}" height="{bh:g}" rx="5" fill="{c.t["primary"]}" '
              f'opacity="{.55 + .45 * (i == n - 1):g}"/>')
        c.text(bx + bw / 2, bottom + 18, lab, 11, 600, SUB_TEXT, "middle", maxw=slot - 4)
    if b.get("unit"):
        c.text(x + w - 24, y + 31, b["unit"], 11, 600, SUB_TEXT, "end")


def h_timeline(b, w): return 72 + len(_items(b)) * (74 if narrow(w) else 58)


def d_timeline(c, b, x, y, w, h):
    """處理歷程：items 為 [時間, 標題, 說明]，第一筆為最新。"""
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", "處理歷程"))
    items = _items(b); step = 74 if narrow(w) else 58
    for i, it in enumerate(items):
        it = list(it) + ["", "", ""]
        yy = y + 82 + i * step
        if i < len(items) - 1:
            c.add(f'<line x1="{x + 31:g}" y1="{yy + 4:g}" x2="{x + 31:g}" y2="{yy + step - 4:g}" stroke="{FIELD_LINE}" stroke-width="2"/>')
        c.add(f'<circle cx="{x + 31:g}" cy="{yy - 4:g}" r="7" fill="{c.t["primary"] if i == 0 else "#fff"}" stroke="{c.t["primary"]}" stroke-width="2"/>')
        if narrow(w):   # 手機：時間放在說明下方
            c.text(x + 50, yy, it[1], 13, 700, CELL_FIRST, maxw=w - 70)
            c.text(x + 50, yy + 19, it[2], 12, 500, SUB_TEXT, maxw=w - 70)
            c.text(x + 50, yy + 37, it[0], 11, 500, "#9aa7a1")
            continue
        c.text(x + 50, yy, it[1], 13, 700, CELL_FIRST, maxw=w - 230)
        c.text(x + w - 20, yy, it[0], 11, 500, SUB_TEXT, "end")
        c.text(x + 50, yy + 19, it[2], 12, 500, SUB_TEXT, maxw=w - 70)


def h_cards(b, w):
    if narrow(w):
        n = len(_items(b))
        return (40 if b.get("title") else 0) + n * 96 + (n - 1) * 12
    cols = b.get("cols", 3 if w > 900 else 2 if w > 500 else 1)
    rows = math.ceil(len(_items(b)) / max(1, cols))
    return (40 if b.get("title") else 0) + rows * 268 + (rows - 1) * 20


def _card_item(it) -> dict:
    return it if isinstance(it, dict) else {"title": it[0], "meta": it[1] if len(it) > 1 else "", "tag": it[2] if len(it) > 2 else ""}


def _card_art_opts(d: dict) -> dict:
    return {k: v for k, v in d.items() if k not in ("title", "meta", "tag", "button", "icon", "art", "stat")}


def d_cards(c, b, x, y, w, h):
    """卡片牆（前台常用）：items 為 {title, meta, tag, button} 或 [標題, 說明, 標籤]；上方是圖片示意區。"""
    yy = y
    if b.get("title"):
        c.text(x, y + 24, b["title"], 20, 800, c.t["nav_text"], maxw=w); yy += 40
    if narrow(w):   # 手機：橫式小卡（圖示、標題、說明、右側數字或箭頭）
        for i, it in enumerate(_items(b)):
            d = _card_item(it); cy = yy + i * 108
            c.card(x, cy, w, 96)
            name = d.get("icon") or guess_icon(f"{d.get('title', '')}{d.get('meta', '')}", "home")
            c.add(icon_badge(name, x + 40, cy + 48, 22, c.t["primary_soft"], c.t["primary"]))
            stat = d.get("stat")
            rw = 70 if stat else 24
            c.text(x + 76, cy + 40, d.get("title", ""), 15, 800, c.t["nav_text"], maxw=w - 96 - rw)
            c.text(x + 76, cy + 62, d.get("meta", ""), 12, 500, SUB_TEXT, maxw=w - 96 - rw)
            if d.get("tag"):
                c.text(x + 76, cy + 80, d["tag"], 11, 700, c.t["primary"], maxw=w - 96 - rw)
            if stat:
                c.text(x + w - 18, cy + 46, stat[0], 20, 800, c.t["primary"], "end")
                c.text(x + w - 18, cy + 64, stat[1] if len(stat) > 1 else "", 11, 600, SUB_TEXT, "end")
            else:
                c.text(x + w - 18, cy + 54, "›", 20, 600, "#a3b0aa", "end")
        return
    cols = max(1, b.get("cols", 3 if w > 900 else 2 if w > 500 else 1)); gap = 20
    cw = (w - gap * (cols - 1)) / cols
    for i, it in enumerate(_items(b)):
        d = _card_item(it)
        cx = x + (i % cols) * (cw + gap); cy = yy + (i // cols) * (268 + gap)
        c.card(cx, cy, cw, 268)
        c.add(f'<path d="M{cx:g} {cy + 16:g} q0 -16 16 -16 h{cw - 32:g} q16 0 16 16 v124 h{-cw:g} z" fill="{c.t["primary_soft"]}"/>')
        if d.get("art") in ART_KINDS:   # 指定插圖（地圖、車輛、收據…）
            c.add(f'<g data-art="{d["art"]}">' + art(d["art"], c.t, cx + 1, cy + 1, cw - 2, 139, **_card_art_opts(d)) + "</g>")
        else:   # 圖示＋重點數字
            name = d.get("icon") or guess_icon(f"{d.get('title', '')}{d.get('meta', '')}", "home")
            c.add(icon_badge(name, cx + 50, cy + 84, 28, c.t["surface"], c.t["primary"]))
            if d.get("stat"):
                st = d["stat"]
                c.text(cx + cw - 22, cy + 88, st[0], 30, 800, c.t["primary"], "end")
                c.text(cx + cw - 22, cy + 112, st[1] if len(st) > 1 else "", 12, 600, c.t["primary_dark"], "end")
        if d.get("tag"):
            badge(c, cx + 16, cy + 30, d["tag"], (c.t["surface"], c.t["primary"]))
        c.text(cx + 18, cy + 172, d.get("title", ""), 16, 800, c.t["nav_text"], maxw=cw - 36)
        for k, ln in enumerate(c.wrap(d.get("meta", ""), 12, cw - 36)[:2]):
            c.text(cx + 18, cy + 196 + k * 19, ln, 12, 500, SUB_TEXT)
        if d.get("button"):
            c.text(cx + 18, cy + 250, d["button"] + " →", 13, 750, c.t["primary"])


def h_summary(b, w):
    if narrow(w):
        return 92 + len(b.get("meta", [])) * 34 + (58 if b.get("actions") else 0)
    return 132


def d_summary(c, b, x, y, w, h):
    """明細頁首：title、status（狀態標籤）、meta（[[欄位, 值]…] 一列）、actions（右側按鈕）。"""
    if narrow(w):   # 手機：標題、狀態、欄位逐列、按鈕在下方
        c.card(x, y, w, h)
        c.text(x + 20, y + 38, b.get("title", ""), 18, 800, c.t["nav_text"], maxw=w - 40)
        if b.get("status"):
            badge(c, x + 20, y + 68, b["status"], size=12)
        for i, (k, v) in enumerate(b.get("meta", [])):
            yy = y + 104 + i * 34
            c.text(x + 20, yy, k, 13, 600, SUB_TEXT, maxw=w * .38)
            c.text(x + w - 20, yy, v, 14, 700, CELL_FIRST, "end", maxw=w * .55)
        acts = b.get("actions", [])
        if acts:
            bw = (w - 40 - 10 * (len(acts) - 1)) / len(acts); by = y + h - 56
            for i, label in enumerate(acts):
                prim = i == len(acts) - 1
                c.add(f'<rect x="{x + 20 + i * (bw + 10):g}" y="{by:g}" width="{bw:g}" height="40" rx="20" '
                      f'fill="{c.t["primary"] if prim else "#fff"}" stroke="{c.t["primary"] if prim else FIELD_LINE}"/>')
                c.text(x + 20 + i * (bw + 10) + bw / 2, by + 25, label, 13, 750, "#fff" if prim else c.t["nav_active"], "middle", maxw=bw - 12)
        return
    c.card(x, y, w, h)
    c.text(x + 26, y + 44, b.get("title", ""), 22, 800, c.t["nav_text"], maxw=w - 360)
    if b.get("status"):
        badge(c, x + 34 + text_width(b.get("title", ""), 22), y + 41, b["status"], size=12)
    meta = b.get("meta", [])
    mw = (w - 52) / max(1, len(meta))
    for i, (k, v) in enumerate(meta):
        c.text(x + 26 + i * mw, y + 84, k, 11, 600, SUB_TEXT, maxw=mw - 16)
        c.text(x + 26 + i * mw, y + 108, v, 14, 700, CELL_FIRST, maxw=mw - 16)
    rx = x + w - 24
    for i, label in enumerate(reversed(b.get("actions", []))):
        rx -= small_button(c, rx, y + 22, label, primary=(i == 0)) + 8


def h_caption(b, w): return 18


def d_caption(c, b, x, y, w, h):
    c.text(x + w if b.get("align") == "right" else x, y + 13, b.get("text", ""), 11, 500, "#98a69f",
           "end" if b.get("align") == "right" else None, maxw=w)


# ---------- 流程與真實感元件：步驟、結果、金額、選項、地圖、狀態格、插圖、空狀態 ----------

def h_stepper(b, w): return 64 if narrow(w) else 78


def d_stepper(c, b, x, y, w, h):
    """多步驟進度：items 為步驟名稱，current 為目前步驟索引（0 起算）。"""
    items = [str(i) for i in _items(b)]; cur = int(b.get("current", 0)); n = max(1, len(items))
    c.card(x, y, w, h)
    if narrow(w):
        c.text(x + 20, y + 26, f"步驟 {cur + 1}／{n}", 11, 700, SUB_TEXT)
        c.text(x + 20 + text_width(f"步驟 {cur + 1}／{n}", 11) + 10, y + 26, items[cur] if items else "", 14, 800, c.t["nav_text"], maxw=w - 120)
        c.add(f'<rect x="{x + 20:g}" y="{y + 40:g}" width="{w - 40:g}" height="6" rx="3" fill="{TABLE_HEAD}"/>'
              f'<rect x="{x + 20:g}" y="{y + 40:g}" width="{(w - 40) * (cur + 1) / n:g}" height="6" rx="3" fill="{c.t["primary"]}"/>')
        return
    sw = (w - 40) / n
    for i, label in enumerate(items):
        cx = x + 20 + i * sw + 18; cy = y + 39
        done, on = i < cur, i == cur
        if i < n - 1:
            lx = cx + 26 + text_width(label, 14)
            c.add(f'<line x1="{lx:g}" y1="{cy:g}" x2="{x + 20 + (i + 1) * sw + 2:g}" y2="{cy:g}" stroke="{c.t["primary"] if done else FIELD_LINE}" stroke-width="2"/>')
        if done:
            c.add(f'<circle cx="{cx:g}" cy="{cy:g}" r="14" fill="{c.t["primary"]}"/>'
                  f'<path d="M{cx - 6:g} {cy:g} l4 4 l8 -8" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')
        else:
            c.add(f'<circle cx="{cx:g}" cy="{cy:g}" r="14" fill="{c.t["primary"] if on else "#fff"}" stroke="{c.t["primary"] if on else FIELD_LINE}" stroke-width="2"/>')
            c.text(cx, cy + 5, i + 1, 13, 800, "#fff" if on else SUB_TEXT, "middle")
        c.text(cx + 22, cy + 5, label, 14, 800 if on else 600, c.t["nav_text"] if (on or done) else SUB_TEXT, maxw=sw - 50)


RESULT_TONE = {"ok": ("check", "#e3f4ea", "#1f7a4d"), "bad": ("x", "#fde7e7", "#b3261e"),
               "warn": ("alert", "#fff2d9", "#9a6200"), "info": ("info", None, None)}


def _result_lines(c, b, w):
    return c.wrap(b.get("text", ""), 14, min(w - 80, 560))


def h_result(b, w):
    lines = len(_result_lines(Canvas({}, []), b, w))
    n = len(b.get("items", []))
    btn = len(b.get("buttons", []))
    return (150 + lines * 24 + (n * 36 + 30 if n else 0) + ((btn * 58 if narrow(w) else 60) if btn else 0) + 26)


def d_result(c, b, x, y, w, h):
    """結果頁主體：tone（ok／bad／warn／info）、title、text、items（[[欄位, 值]]）、buttons（最後一個為主按鈕）。"""
    name, fill, ink = RESULT_TONE.get(b.get("tone", "ok"), RESULT_TONE["ok"])
    fill, ink = fill or c.t["primary_soft"], ink or c.t["primary"]
    c.card(x, y, w, h)
    cx = x + w / 2
    c.add(f'<circle cx="{cx:g}" cy="{y + 68:g}" r="44" fill="{fill}" opacity=".55"/>' + icon_badge(b.get("icon") or name, cx, y + 68, 32, fill, ink))
    c.text(cx, y + 142, b.get("title", ""), 22 if not narrow(w) else 19, 800, c.t["nav_text"], "middle", maxw=w - 40)
    yy = y + 150
    for ln in _result_lines(c, b, w):
        yy += 24
        c.text(cx, yy, ln, 14, 500, c.t["text"], "middle")
    items = b.get("items", [])
    if items:
        bw = min(w - 40, 520); bx = cx - bw / 2; by = yy + 20
        c.add(f'<rect x="{bx:g}" y="{by:g}" width="{bw:g}" height="{len(items) * 36 + 14:g}" rx="12" fill="{c.t["page_bg"]}"/>')
        for i, (k, v) in enumerate(items):
            c.text(bx + 18, by + 31 + i * 36, k, 13, 600, SUB_TEXT, maxw=bw * .4)
            c.text(bx + bw - 18, by + 31 + i * 36, v, 14, 750, CELL_FIRST, "end", maxw=bw * .56)
        yy = by + len(items) * 36 + 14
    btns = b.get("buttons", [])
    if btns:
        labels = [bt["label"] if isinstance(bt, dict) else bt for bt in btns]
        if narrow(w):
            for i, label in enumerate(reversed(labels)):
                prim = i == 0; by = yy + 22 + i * 58
                c.add(f'<rect x="{x + 20:g}" y="{by:g}" width="{w - 40:g}" height="48" rx="24" fill="{c.t["primary"] if prim else "#fff"}" stroke="{c.t["primary"] if prim else FIELD_LINE}"/>')
                c.text(cx, by + 30, label, 15, 750, "#fff" if prim else c.t["nav_active"], "middle")
        else:
            total = sum(text_width(l, 14) + 40 for l in labels) + 12 * (len(labels) - 1)
            bx = cx - total / 2
            for i, label in enumerate(labels):
                bx += c.button(bx, yy + 24, label, i == len(labels) - 1, 44) + 12


def h_price(b, w):
    note = len(Canvas({}, []).wrap(b.get("note", ""), 11, w - 40)[:3]) if b.get("note") else 0
    return 66 + len(_items(b)) * 36 + 62 + (12 + note * 17 if note else 0)


def d_price(c, b, x, y, w, h):
    """金額明細：items（[[項目, 金額]]）、total（[標籤, 金額]）、note（小字）。"""
    c.card(x, y, w, h); c.card_head(x, y, w, b.get("title", "金額明細"))
    yy = y + 84
    for k, v in _items(b):
        c.text(x + 20, yy, k, 14, 500, c.t["text"], maxw=w * .55)
        c.text(x + w - 20, yy, v, 14, 650, CELL_FIRST, "end")
        yy += 36
    c.add(f'<line x1="{x + 20:g}" y1="{yy - 16:g}" x2="{x + w - 20:g}" y2="{yy - 16:g}" stroke="{DIVIDER}" stroke-dasharray="5 4"/>')
    tot = b.get("total") or ["應付金額", ""]
    c.text(x + 20, yy + 18, tot[0], 15, 800, c.t["nav_text"])
    c.text(x + w - 20, yy + 20, tot[1], 26, 800, c.t["primary"], "end")
    for i, ln in enumerate(c.wrap(b.get("note", ""), 11, w - 40)[:3] if b.get("note") else []):
        c.text(x + 20, yy + 52 + i * 17, ln, 11, 500, SUB_TEXT)


def _choice_cols(b, w):
    return 1 if narrow(w) else max(1, b.get("cols", min(len(_items(b)), 3) if w > 700 else 1))


def h_choice(b, w):
    rows = math.ceil(len(_items(b)) / _choice_cols(b, w))
    return (66 if b.get("title") else 16) + rows * 80 + (rows - 1) * 12 + 18


def d_choice(c, b, x, y, w, h):
    """選項卡（付款方式、方案、時段）：items 為 {title, meta, icon, right} 或 [標題, 說明, 右側]；selected 為選中索引。"""
    c.card(x, y, w, h)
    top = y + 16
    if b.get("title"):
        c.card_head(x, y, w, b["title"]); top = y + 66
    cols = _choice_cols(b, w); gap = 12; ow = (w - 40 - gap * (cols - 1)) / cols
    for i, it in enumerate(_items(b)):
        d = it if isinstance(it, dict) else {"title": it[0], "meta": it[1] if len(it) > 1 else "", "right": it[2] if len(it) > 2 else ""}
        ox = x + 20 + (i % cols) * (ow + gap); oy = top + (i // cols) * 92
        on = i == b.get("selected", 0)
        c.add(f'<rect x="{ox:g}" y="{oy:g}" width="{ow:g}" height="80" rx="12" fill="{c.t["primary_soft"] if on else "#fff"}" '
              f'stroke="{c.t["primary"] if on else FIELD_LINE}" stroke-width="{2 if on else 1}"/>')
        c.add(f'<circle cx="{ox + 24:g}" cy="{oy + 40:g}" r="9" fill="#fff" stroke="{c.t["primary"] if on else FIELD_LINE}" stroke-width="2"/>')
        if on:
            c.add(f'<circle cx="{ox + 24:g}" cy="{oy + 40:g}" r="4.5" fill="{c.t["primary"]}"/>')
        name = d.get("icon") or guess_icon(f"{d.get('title', '')}{d.get('meta', '')}", "card")
        c.add(icon(name, ox + 44, oy + 28, 24, c.t["primary"] if on else SUB_TEXT))
        rw = text_width(str(d.get("right", "")), 13) + 16 if d.get("right") else 0
        c.text(ox + 80, oy + 36, d.get("title", ""), 14, 750, CELL_FIRST, maxw=ow - 96 - rw)
        c.text(ox + 80, oy + 56, d.get("meta", ""), 12, 500, SUB_TEXT, maxw=ow - 96 - rw)
        if d.get("right"):
            c.text(ox + ow - 16, oy + 46, d["right"], 13, 750, c.t["primary"] if on else CELL, "end")


def h_map(b, w):
    mh = b.get("height", 260 if narrow(w) else 380)
    return (66 if b.get("title") else 16) + mh + (34 if b.get("legend", True) else 0) + 16


def d_map(c, b, x, y, w, h):
    """地圖＋標記：pins 為 [[標記文字, 名稱, 狀態]]（狀態含「滿」紅色、「剩／少」橘色）；search 為地圖上的搜尋框提示字。"""
    c.card(x, y, w, h)
    top = y + 16
    if b.get("title"):
        c.card_head(x, y, w, b["title"]); head_actions(c, b, x, y, w); top = y + 64
    mh = b.get("height", 260 if narrow(w) else 380)
    c.add(art("map", c.t, x + 16, top, w - 32, mh, pins=b.get("pins"), streets=b.get("streets"), selected=b.get("selected", 0)))
    if b.get("search"):
        sw_ = min(w - 110, 380)
        c.add(f'<rect x="{x + 30:g}" y="{top + 14:g}" width="{sw_:g}" height="40" rx="20" fill="#fff" stroke="{FIELD_LINE}" filter="url(#sh)"/>')
        c.add(icon("search", x + 44, top + 24, 18, SUB_TEXT))
        c.text(x + 70, top + 39, b["search"], 13, 500, PLACEHOLDER, maxw=sw_ - 56)
    if b.get("legend", True):
        lx = x + 20; ly = top + mh + 26
        for label, color in (b.get("legend_items") or [["有空位", c.t["primary"]], ["即將額滿", "#d98a1c"], ["已滿", "#c0392b"]]):
            c.add(f'<circle cx="{lx + 5:g}" cy="{ly - 4:g}" r="5" fill="{color}"/>')
            c.text(lx + 15, ly, label, 12, 600, SUB_TEXT)
            lx += text_width(label, 12) + 36


def _tile_cols(b, w):
    return max(1, b.get("cols", max(3, int((w - 40) / (82 if narrow(w) else 96)))))


def h_tiles(b, w):
    rows = math.ceil(len(_items(b)) / _tile_cols(b, w))
    return (66 if b.get("title") else 16) + rows * 64 + (34 if b.get("legend", True) else 0) + 8


def d_tiles(c, b, x, y, w, h):
    """狀態格（車位、設備、座位）：items 為 [[名稱, 狀態]]，依狀態上色（可用／使用中／異常…）。"""
    c.card(x, y, w, h)
    top = y + 16
    if b.get("title"):
        c.card_head(x, y, w, b["title"]); head_actions(c, b, x, y, w); top = y + 64
    cols = _tile_cols(b, w); gap = 10; tw = (w - 40 - gap * (cols - 1)) / cols
    seen = {}
    for i, it in enumerate(_items(b)):
        label, status = (list(it) + [""])[:2]
        fill, ink = tone_of(str(status)) or ("#eef2ef", "#5a6f68")
        seen.setdefault(str(status), (fill, ink))
        tx = x + 20 + (i % cols) * (tw + gap); ty = top + (i // cols) * 64
        c.add(f'<rect x="{tx:g}" y="{ty:g}" width="{tw:g}" height="54" rx="10" fill="{fill}" stroke="{ink}" stroke-opacity=".25"/>')
        c.text(tx + 12, ty + 23, label, 13, 800, ink, maxw=tw - 20)
        c.text(tx + 12, ty + 42, status, 11, 600, ink, maxw=tw - 20)
    if b.get("legend", True):
        lx = x + 20; ly = y + h - 18
        for status, (fill, ink) in list(seen.items())[:5]:
            c.add(f'<rect x="{lx:g}" y="{ly - 11:g}" width="14" height="14" rx="4" fill="{fill}" stroke="{ink}" stroke-opacity=".4"/>')
            c.text(lx + 20, ly, status, 12, 600, SUB_TEXT)
            lx += text_width(status, 12) + 44


def _media_split(b, w):
    return bool(b.get("side")) and not narrow(w) and w > 640


def h_media(b, w):
    ah = b.get("height", 230 if narrow(w) else 280)
    side = len(b.get("side", []))
    body = ah if _media_split(b, w) else ah + (side * 40 + 10 if side else 0)
    return (66 if b.get("title") else 16) + body + (30 if b.get("caption") else 0) + 16


def d_media(c, b, x, y, w, h):
    """插圖區：art 為 plate（車牌辨識畫面）、car、receipt、qr、document、id_card、map、phone、preview；
    side 為旁邊的資訊列 [[欄位, 值]]；caption 為圖說。其餘欄位傳給插圖（例如 plate、stamp、camera、score）。"""
    c.card(x, y, w, h)
    top = y + 16
    if b.get("title"):
        c.card_head(x, y, w, b["title"]); head_actions(c, b, x, y, w); top = y + 64
    ah = b.get("height", 230 if narrow(w) else 280)
    opts = {k: v for k, v in b.items() if k not in ("type", "title", "art", "side", "caption", "flex", "height", "actions", "art_title")}
    if b.get("art_title"):   # 插圖內的標題（例如預覽卡的活動名稱）
        opts["title"] = b["art_title"]
    split = _media_split(b, w)
    aw = (w - 32) * .52 if split else w - 32
    c.add(f'<g data-art="{b.get("art", "preview")}">' + art(b.get("art", "preview"), c.t, x + 16, top, aw, ah, **opts) + "</g>")
    side = b.get("side", [])
    if side:
        sx, sy, sw = (x + 16 + aw + 24, top + 6, w - 32 - aw - 24) if split else (x + 20, top + ah + 10, w - 40)
        for i, (k, v) in enumerate(side):
            yy = sy + i * 40 + 24
            c.text(sx, yy, k, 13, 600, SUB_TEXT, maxw=sw * .4)
            tone = tone_of(str(v)) if len(str(v)) <= 6 else None
            if tone:
                badge(c, sx + sw - text_width(str(v), 11) - 18, yy, v)
            else:
                c.text(sx + sw, yy, v, 14, 700, CELL_FIRST, "end", maxw=sw * .58)
            c.add(f'<line x1="{sx:g}" y1="{yy + 14:g}" x2="{sx + sw:g}" y2="{yy + 14:g}" stroke="{ROW_LINE}"/>')
    if b.get("caption"):
        c.text(x + 20, y + h - 18, b["caption"], 12, 500, SUB_TEXT, maxw=w - 40)


def h_empty(b, w): return 250


def d_empty(c, b, x, y, w, h):
    """空狀態：icon、title、text、button。"""
    c.card(x, y, w, h)
    cx = x + w / 2
    c.add(icon_badge(b.get("icon") or guess_icon(b.get("title", ""), "search"), cx, y + 70, 34, c.t["page_bg"], SUB_TEXT))
    c.text(cx, y + 136, b.get("title", "目前沒有資料"), 17, 800, c.t["nav_text"], "middle", maxw=w - 40)
    c.text(cx, y + 162, b.get("text", ""), 13, 500, SUB_TEXT, "middle", maxw=w - 40)
    if b.get("button"):
        bw = text_width(b["button"], 14) + 40
        c.button(cx - bw / 2, y + 186, b["button"], True, 40)


BLOCKS = {
    "list": (h_list, d_list), "steps": (h_steps, d_steps), "table": (h_table, d_table), "form": (h_form, d_form),
    "kv": (h_kv, d_kv), "text": (h_text, d_text), "notice": (h_notice, d_notice), "actions": (h_actions, d_actions),
    "section": (h_section, d_section), "stats": (h_stats, d_stats),
    "filters": (h_filters, d_filters), "tabs": (h_tabs, d_tabs), "chart": (h_chart, d_chart),
    "timeline": (h_timeline, d_timeline), "cards": (h_cards, d_cards), "summary": (h_summary, d_summary),
    "caption": (h_caption, d_caption),
    "stepper": (h_stepper, d_stepper), "result": (h_result, d_result), "price": (h_price, d_price),
    "choice": (h_choice, d_choice), "map": (h_map, d_map), "tiles": (h_tiles, d_tiles), "media": (h_media, d_media),
    "empty": (h_empty, d_empty),
}


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
