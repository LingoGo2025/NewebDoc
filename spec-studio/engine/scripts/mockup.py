#!/usr/bin/env python3
"""新頁面 SVG 示意圖：依頁面描述（JSON）以元件組合產生初稿。

用法：
  python3 scripts/mockup.py <描述.json>              # 產生 screens/<ID>_<名稱>.svg（檔案已存在時不覆蓋）
  python3 scripts/mockup.py <描述.json> --force      # 覆寫（只用於尚未手動調整過的初稿）
  python3 scripts/mockup.py <描述.json> --out <路徑>  # 輸出到指定檔案（例如暫存目錄預覽）
  python3 scripts/mockup.py <描述.json> --mobile     # 產生手機版 screens/mobile/<ID>_<名稱>.svg（桌機版仍是主要畫面）
  python3 scripts/mockup.py --example backend         # 印出描述範例（backend 或 public）

產生的頁面描述同時保存到 screens/desc/<ID>.json（附 SVG 指紋；--out 時不存），供 sa_draft.py 起稿 SA 與 SD 使用。

只產生「新頁面的初稿」：產生後的修改一律局部編輯 SVG，不重跑本工具覆蓋（避免蓋掉手動調整）。
配色讀 project.json › theme（各區可在 theme › regions 覆寫），各區版型與固定文字讀 project.json › mockup，
標誌讀 project.json › brand。共用選單依網站地圖.md › 共用選單產生 <g data-nav>（與 nav.py 相同）。

頁面描述欄位：
  id, name, desc            頁面 ID、名稱（檔名與標題）、一句說明（SVG <desc>）
  region                    選填；regions › column，預設依 project.json › regions 判斷
  subtitle                  選填；標題下說明，預設同 desc（backend 版型）
  badge, active             選填；右上區域標籤（預設 mockup 設定）、選單反白項目（預設共用選單表）
  hero                      選填（public）：{"eyebrow","title","lead":[…]}
  stats                     選填：[[標籤, 數值, 註記], …] 一排統計卡
  hero                      前台主視覺另可加 search（搜尋框提示字）、cta（按鈕）、art: false（不畫右側插圖）
  rows                      區塊列：[[區塊, 區塊], [區塊]]；同列並排（最多 3 個），區塊可設 flex 調整寬度比例（例：表單 2、說明 1）
區塊 type：list、steps、table、form、kv、text、notice、actions、section、stats，
  以及 filters（一列查詢條件）、tabs（頁籤）、chart（長條圖）、timeline（處理歷程）、cards（卡片牆）、
  summary（明細頁首：標題＋狀態標籤＋重點欄位＋按鈕）、caption（小字註記），
  stepper（多步驟進度）、result（成功／失敗結果）、price（金額明細）、choice（選項卡，例如付款方式、方案）、
  map（地圖＋標記）、tiles（狀態格，例如車位、設備）、media（插圖：車牌辨識畫面、證件、收據、QR Code…）、empty（空狀態）。
  圖示與插圖見 mockup_art.py；cards／list／stats 沒指定 icon 時依文字自動挑選。
  任何區塊可加 devnote（開發說明的【標籤】），輸出為 data-note，燈箱「說明」按鈕依此把說明標在這個區塊上。
版型：project.json › mockup › <column> › layout 為 backend 或 public（桌機版，主要畫面）；需要手機版的頁面另以 --mobile
  產生 390 寬手機版到 screens/mobile/（描述可加 mobile_rows 取代手機版的區塊列）。layout: mobile 仍可用，但一般不把主要畫面設成手機版。
  table 可加 actions（標題列按鈕）、row_actions（每列操作連結）、pager（分頁）；狀態欄自動畫成彩色標籤。
  form／filters 的欄位可寫 "名稱*"（必填）或 [標籤, 提示, 型態]／{label, type, help, options}；
  型態 text、select、date、textarea、upload、radio、checkbox，沒寫時依欄位名稱推測。
內容超過預設高度時畫布自動加高，頁尾跟著下移；文字超出寬度會截斷並提醒。
官網精緻版：project.json › mockup › <column> 加 "style": "site"（public 版型）時，改畫接近正式網站的樣式：
  白色頁首＋共用選單（sitebar／手機版 sitetabs，按鈕取共用選單表「- 右側按鈕：」）、漸層頁首橫幅（麵包屑 crumbs、
  小標 eyebrow、標題、說明、右側圖示 icon）或大主視覺（hero）、圓角陰影卡片與漸層按鈕、多欄頁尾；桌機與 --mobile 都適用。
  描述可加 crumbs（麵包屑，預設 [crumb_home, 頁名]）、eyebrow（英文小標）、icon（右側圖示名稱，預設依頁名推測）。
"""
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
from mockup_blocks import *  # noqa: F401,F403


# ---------- 版型 ----------

def logo(x, y, width) -> str:
    path = ROOT / BRAND.get("logo", "") if BRAND.get("logo") else None
    if not path or not path.exists():
        return ""
    src = path.read_text(encoding="utf-8")
    m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', src)
    vw, vh = (float(m.group(1)), float(m.group(2))) if m else (1000.0, 200.0)
    inner = re.sub(r"<\?xml.*?\?>|<title[^>]*>.*?</title>|<desc[^>]*>.*?</desc>", "", src, flags=re.S)
    inner = inner[inner.index(">", inner.index("<svg")) + 1: inner.rindex("</svg>")].strip()
    return (f'<svg x="{x}" y="{y}" width="{width}" height="{round(width * vh / vw, 1):g}" viewBox="0 0 {vw:g} {vh:g}" '
            f'preserveAspectRatio="xMidYMid meet" data-logo="{path.stem}">{inner}</svg>')


def nav_group(key: str, pid: str, active: str | None, style: str, warnings: list[str]) -> str:
    import nav
    menu = next((m for m in sitemap_menus() if m.key == key), None)
    if menu is None:
        warnings.append(f"共用選單 nav: {key} 尚未在網站地圖.md › 共用選單設定，選單留空")
        return f'<g data-nav="{key}"></g>'
    if active and menu.active.get(pid) != active:
        menu = dataclasses.replace(menu, active={**menu.active, pid: active})
    if pid not in menu.pages:
        warnings.append(f"{pid} 尚未列在共用選單「{menu.title}」的頁面表，之後 nav.py 不會更新它的選單")
    lines = nav.STYLES[style]["render"](menu, pid)
    return f'<g data-nav="{key}">\n' + "\n".join(lines) + "\n</g>"


def layout_rows(desc: dict, L: dict, public: bool, warnings: list[str]):
    rows = list(desc.get("rows", []))
    if desc.get("stats"):
        rows.insert(0, [{"type": "stats", "items": desc["stats"], "big": False}])
    if L["w"] == MOBILE["w"] or L.get("cw", 0) <= 460:   # 手機或置中窄版：每個區塊各占一列
        rows = [[b] for row in rows for b in (row if isinstance(row, list) else [row])]
    placed, y = [], L["top"]
    for row in rows:
        row = row if isinstance(row, list) else [row]
        if len(row) > 3:
            warnings.append("一列最多 3 個區塊，多的已略過")
            row = row[:3]
        for b in row:
            if b.get("type") not in BLOCKS:
                raise SystemExit(f"錯誤｜未知的區塊 type：{b.get('type')}（可用：{'、'.join(BLOCKS)}）")
        row = [{**b, "big": public} if b["type"] == "stats" and "big" not in b else b for b in row]
        flex = [float(b.get("flex", 1)) for b in row]   # 同列寬度比例，例如表單 2：說明 1
        free = L["cw"] - L["gap"] * (len(row) - 1)
        ws = [free * f / sum(flex) for f in flex]
        hs = [BLOCKS[b["type"]][0](b, bw) for b, bw in zip(row, ws)]
        bx = L["x"]
        for i, b in enumerate(row):
            fixed = b["type"] in ("notice", "actions", "section", "tabs", "caption", "filters")
            placed.append((b, bx, y, ws[i], hs[i] if fixed else max(hs)))
            bx += ws[i] + L["gap"]
        y += max(hs) + L["vgap"]
    return placed, y


def hero_art(c: "Canvas", hero: dict, x, y, w, h) -> None:
    """前台主視覺右側：art 為 False（不畫）、插圖種類字串（map、phone、plate…）或 {kind, …選項}；
    沒指定時畫產品預覽卡（preview），內容取自 hero › preview。"""
    spec = hero.get("art", True)
    if spec is False:
        return
    if isinstance(spec, str):
        spec = {"kind": spec}
    elif not isinstance(spec, dict):
        spec = {"kind": "preview"}
    opts = {**(hero.get("preview") or {}), **{k: v for k, v in spec.items() if k != "kind"}}
    opts.setdefault("title", hero.get("title", "")[:14])
    kind = spec.get("kind", "preview")
    if kind == "phone":
        c.add(f'<g data-art="phone">' + art("phone", c.t, x + w - 250, y - 22, 250, h + 44, **opts) + "</g>")
    else:
        c.add(f'<g data-art="{kind}">' + art(kind, c.t, x, y, w, h, **opts) + "</g>")


def mobile_chrome(c: "Canvas", desc: dict, preset: dict, pid: str, H: int, warnings: list[str], variant: bool = False) -> None:
    """手機版頁首（品牌、通知、選單）與頁首下方的頁籤列。"""
    t = c.t; W = MOBILE["w"]
    c.add(f'<rect x="0" y="0" width="{W}" height="56" fill="{t["surface"]}"/><line x1="0" y1="55.5" x2="{W}" y2="55.5" stroke="#e6ebe5"/>')
    if desc.get("back"):
        c.text(16, 36, "‹", 26, 500, t["nav_text"])
        c.text(W / 2, 35, desc.get("back") if isinstance(desc.get("back"), str) else desc["name"], 16, 800, t["nav_text"], "middle", maxw=W - 120)
    elif desc.get("brand_text"):   # 頁首改寫文字品牌（例如合作商家自己的網站）
        c.text(16, 35, desc["brand_text"], 17, 800, t["nav_text"], maxw=W - 110)
    else:
        lg = logo(16, 12, 150) if preset.get("brand", "logo") == "logo" else ""
        c.add(lg) if lg else c.text(16, 35, BRAND.get("name", ""), 17, 800, t["nav_text"], maxw=220)
    c.add(icon("bell", W - 82, 16, 22, t["nav_text"]) + icon("menu", W - 44, 16, 22, t["nav_text"]))
    if preset.get("nav") and not variant:
        c.add(nav_group(preset["nav"], pid, desc.get("active"), "tabbar", warnings))
    else:
        # 手機版變體：選單項目取共用選單（只畫不登記，nav.py 不改 screens/mobile/），沒有時用 nav_items
        menu = next((m for m in sitemap_menus() if m.key == preset.get("nav")), None) if preset.get("nav") else None
        items = desc["nav_items"] if "nav_items" in desc else (menu.items if menu else preset.get("nav_items", []))
        active = desc.get("active") or (menu.active.get(pid) if menu else None)
        x = 16.0
        # 反白項目超出畫面時，整列往左捲到看得見（如同手機上滑動頁籤列）
        widths = [text_width(it, 14) + 28 for it in items]
        if active in items:
            k = items.index(active)
            end = 16 + sum(widths[:k + 1]) + 8 * k
            x -= max(0, end - (W - 16))
        c.add('<g data-mobile-nav="1">')
        for item in items:
            on = item == active
            w = text_width(item, 14) + 28
            c.add(f'<rect x="{x:g}" y="66" width="{w:g}" height="32" rx="16" fill="{t["primary"] if on else "#ffffff"}" stroke="{t["primary"] if on else "#dfe6e0"}"/>')
            c.text(x + 14, 87, item, 14, 700 if on else 600, "#fff" if on else t["nav_text"])
            x += w + 8
        c.add("</g>")


# ---------- 官網精緻版（mockup › <column> › style: "site"） ----------

SITE = {"w": 1440, "h": 1000, "x": 120, "cw": 1200, "gap": 24, "vgap": 24, "foot": 210}
SITE_BG, SITE_WARM = "#fbfcf9", "#c7724f"


def site_defs(t: dict) -> str:
    p, pd, dark = t["primary"], t["primary_dark"], t["sidebar"]
    g = lambda i, a, b: f'<linearGradient id="{i}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'
    return ('<filter id="shLg" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="20" stdDeviation="24" flood-color="#163a35" flood-opacity=".16"/></filter>'
            '<filter id="shSm" x="-20%" y="-30%" width="140%" height="170%"><feDropShadow dx="0" dy="3" stdDeviation="5" flood-color="#1e453d" flood-opacity=".08"/></filter>'
            f'<filter id="shBtn" x="-20%" y="-30%" width="140%" height="190%"><feDropShadow dx="0" dy="6" stdDeviation="8" flood-color="{p}" flood-opacity=".26"/></filter>'
            '<linearGradient id="gHero" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#eef6f1"/><stop offset=".55" stop-color="#f6f9f4"/><stop offset="1" stop-color="#fbf3ec"/></linearGradient>'
            f'<linearGradient id="gBtn" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{p}"/><stop offset="1" stop-color="{pd}"/></linearGradient>'
            + g("gIcon", p, pd) + g("gCta", p, dark) +
            '<linearGradient id="gFadeR" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ffffff" stop-opacity="0"/><stop offset="1" stop-color="#ffffff"/></linearGradient>'
            '<linearGradient id="gFadeL" x1="1" y1="0" x2="0" y2="0"><stop offset="0" stop-color="#ffffff" stop-opacity="0"/><stop offset="1" stop-color="#ffffff"/></linearGradient>')


def site_menu(preset: dict, pid: str, active: str | None, style: str, warnings: list[str]) -> str:
    """官網頁首選單：有共用選單（preset › nav）時登記為 <g data-nav>，由 nav.py 維護；否則用 nav_items／buttons 只畫不登記。"""
    if preset.get("nav"):
        return nav_group(preset["nav"], pid, active, style, warnings)
    import nav
    items = preset.get("nav_items", [])
    menu = Menu("", "", style, [pid], items, {pid: active} if active else {}, 0, list(preset.get("buttons", [])), "")
    return "\n".join(nav.STYLES[style]["render"](menu, pid))


def site_badge(c: "Canvas", name: str, cx: float, cy: float, size: float) -> None:
    c.add('<g filter="url(#shSm)">' f'<rect x="{cx - size / 2:g}" y="{cy - size / 2:g}" width="{size:g}" height="{size:g}" rx="{size * .3:g}" fill="url(#gIcon)"/></g>')
    c.add(icon(name, cx - size * .24, cy - size * .24, size * .48, "#ffffff", 2.2))


def site_banner_lines(c: "Canvas", desc: dict, hero: dict | None, mobile: bool):
    title = (hero or {}).get("title") or desc["name"]
    lead = (hero or {}).get("lead") or [desc.get("subtitle", desc.get("desc", ""))]
    tw, lw = (290, 358) if mobile else ((560, 560) if hero else (760, 760))
    ts, ls = (28 if mobile else (46 if hero else 42)), (14 if mobile else 17)
    tl = c.wrap(title, ts, tw)[:3]
    ll = [ln for p in lead[:3] for ln in c.wrap(p, ls, lw)][:4]
    return tl, ll, ts, ls


def site_banner_height(c: "Canvas", desc: dict, hero: dict | None, mobile: bool) -> int:
    tl, ll, ts, ls = site_banner_lines(c, desc, hero, mobile)
    if mobile:
        h = 64 + len(tl) * 36 + len(ll) * 22 + 26
        return h + (130 if hero and hero.get("cta") else 0)
    if hero:
        text_h = 62 + 108 + len(tl) * 64 + 6 + len(ll) * 30 + 14 + (56 if hero.get("cta") else 0)
        return max(text_h + 70, 520 if hero.get("art", True) is not False else 0)
    return max(300, 170 + len(tl) * 52 + len(ll) * 28 + 30)


def site_chrome(c: "Canvas", desc: dict, preset: dict, pid: str, W: int, mobile: bool, warnings: list[str]) -> None:
    """官網精緻版頁首、頁首橫幅（或主視覺）。"""
    t, hero = c.t, desc.get("hero")
    active = desc.get("active")
    tl, ll, ts, ls = site_banner_lines(c, desc, hero, mobile)
    eyebrow = (hero or {}).get("eyebrow") or desc.get("eyebrow", "")
    badge_icon = desc.get("icon") or guess_icon(desc["name"] + desc.get("desc", ""), "info")
    if mobile:
        bh = site_banner_height(c, desc, hero, True)
        c.add(f'<rect x="0" y="0" width="{W}" height="112" fill="#ffffff"/><line x1="0" y1="64" x2="{W}" y2="64" stroke="#f0f3f0"/>'
              f'<line x1="0" y1="112" x2="{W}" y2="112" stroke="#e3ebe5"/>')
        lg = logo(10, 18, 160) if preset.get("brand", "logo") == "logo" else ""
        c.add(lg) if lg else c.text(16, 40, BRAND.get("name", ""), 17, 800, t["nav_text"], maxw=200)
        c.add(site_menu(preset, pid, active, "sitetabs", warnings))
        c.add(f'<rect x="{W - 36}" y="66" width="36" height="44" fill="url(#gFadeR)"/><rect x="0" y="66" width="14" height="44" fill="url(#gFadeL)"/>')
        y0 = 112
        c.add(f'<g data-block="{"hero" if hero else "banner"}"><rect x="0" y="{y0}" width="{W}" height="{bh}" fill="url(#gHero)"/>')
        c.add(f'<clipPath id="clipBanner"><rect x="0" y="{y0}" width="{W}" height="{bh}"/></clipPath><g clip-path="url(#clipBanner)">'
              f'<circle cx="360" cy="{y0 + 20}" r="90" fill="#e3efe7" opacity=".8"/><circle cx="10" cy="{y0 + bh + 10}" r="60" fill="#f8e3d5" opacity=".6"/></g>')
        site_badge(c, badge_icon, W - 42, y0 + 52, 52)
        if eyebrow:
            c.text(16, y0 + 46, eyebrow, 11, 700, SITE_WARM, maxw=290)
        y = y0 + 86
        for ln in tl:
            c.text(16, y, ln, 28, 700, t["ink"]); y += 36
        y += 2
        for ln in ll:
            c.text(16, y, ln, 14, 500, t["text"]); y += 22
        if hero and hero.get("cta"):
            for k, label in enumerate(hero["cta"][:2]):
                by = y + 10 + k * 60
                if k == 0:
                    c.add(f'<rect x="16" y="{by}" width="358" height="50" rx="25" fill="url(#gBtn)" filter="url(#shBtn)"/>')
                else:
                    c.add(f'<rect x="16" y="{by}" width="358" height="50" rx="25" fill="#ffffff" stroke="#cfe0d6" stroke-width="1.2"/>')
                c.text(195, by + 31, label, 15, 700, "#fff" if k == 0 else t["primary_dark"], "middle", maxw=320)
        c.add("</g>")
        return
    bh = site_banner_height(c, desc, hero, False)
    c.add(f'<rect x="0" y="0" width="{W}" height="84" fill="#ffffff"/><line x1="0" y1="84" x2="{W}" y2="84" stroke="#e3ebe5"/>')
    lg = logo(112, 15, 300) if preset.get("brand", "logo") == "logo" else ""
    c.add(lg) if lg else c.text(120, 52, BRAND.get("name", ""), 22, 800, t["nav_text"], maxw=320)
    c.add(site_menu(preset, pid, active, "sitebar", warnings))
    y0 = 84
    c.add(f'<g data-block="{"hero" if hero else "banner"}"><rect x="0" y="{y0}" width="{W}" height="{bh}" fill="url(#gHero)"/>')
    c.add(f'<clipPath id="clipBanner"><rect x="0" y="{y0}" width="{W}" height="{bh}"/></clipPath><g clip-path="url(#clipBanner)">'
          f'<circle cx="1290" cy="{y0 + 36}" r="200" fill="#e3efe7" opacity=".75"/><circle cx="1420" cy="{y0 + bh}" r="130" fill="#f8e3d5" opacity=".65"/>'
          f'<circle cx="40" cy="{y0 + bh + 30}" r="110" fill="#e3efe7" opacity=".55"/></g>')
    if hero:
        y = y0 + 62
        if eyebrow:
            w = text_width(eyebrow, 14) + 44
            c.add(f'<rect x="120" y="{y}" width="{w:g}" height="34" rx="17" fill="#ffffff" stroke="#d9e8df"/><circle cx="140" cy="{y + 17}" r="5" fill="{SITE_WARM}"/>')
            c.text(154, y + 22, eyebrow, 14, 600, t["primary_dark"])
        y += 108
        for ln in tl:
            c.text(120, y, ln, 46, 700, t["ink"]); y += 64
        y += 6
        for ln in ll:
            c.text(120, y, ln, 17, 500, t["text"]); y += 30
        bx = 120
        for k, label in enumerate(hero.get("cta", [])[:2]):
            bw = text_width(label, 17) + 64
            if k == 0:
                c.add(f'<rect x="{bx}" y="{y + 14}" width="{bw:g}" height="56" rx="28" fill="url(#gBtn)" filter="url(#shBtn)"/>')
            else:
                c.add(f'<rect x="{bx}" y="{y + 14}" width="{bw:g}" height="56" rx="28" fill="#ffffff" stroke="#cfe0d6" stroke-width="1.2"/>')
            c.text(bx + bw / 2, y + 48, label, 17, 650, "#fff" if k == 0 else t["primary_dark"], "middle")
            bx += bw + 16
        if hero.get("art", True) is not False:
            c.add('<g filter="url(#shLg)">')
            hero_art(c, hero, 760, y0 + 90, 540, 360)
            c.add("</g>")
    else:
        crumbs = desc.get("crumbs") or [preset.get("crumb_home", "首頁"), desc["name"]]
        x = 120
        for i, cr in enumerate(crumbs):
            last = i == len(crumbs) - 1
            if i == 0:
                c.add(icon("home", x, y0 + 37, 15, t["muted"], 1.8)); x += 22
            c.text(x, y0 + 50, cr, 14, 600 if last else 400, t["heading"] if last else t["muted"])
            x += text_width(cr, 14) + 12
            if not last:
                c.text(x, y0 + 50, "›", 14, 500, "#a3b3ab"); x += 18
        y = y0 + 112
        if eyebrow:
            c.text(120, y, eyebrow, 13, 700, SITE_WARM); y += 54
        else:
            y += 40
        for ln in tl:
            c.text(120, y, ln, 42, 700, t["ink"]); y += 52
        y -= 10
        for ln in ll:
            c.text(120, y + 4, ln, 17, 500, t["text"]); y += 28
        cx, cy = 1120, y0 + bh / 2
        c.add(f'<circle cx="{cx}" cy="{cy}" r="118" fill="#ffffff" opacity=".55"/><circle cx="{cx}" cy="{cy}" r="84" fill="#ffffff" opacity=".9"/>')
        site_badge(c, badge_icon, cx, cy, 104)
    c.add("</g>")


def site_footer(c: "Canvas", preset: dict, W: int, H: int, mobile: bool) -> None:
    t = c.t
    foot = (preset.get("footer") or ["", ""]) + ["", ""]
    fy = H - (176 if mobile else 170)
    c.add(f'<rect x="0" y="{fy}" width="{W}" height="{H - fy}" fill="#f3f6f1"/><line x1="0" y1="{fy}" x2="{W}" y2="{fy}" stroke="#e3ebe5"/>')
    lg = logo(10 if mobile else 112, fy + (24 if mobile else 30), 150 if mobile else 220) if preset.get("brand", "logo") == "logo" else ""
    c.add(lg) if lg else c.text(16 if mobile else 120, fy + 50, BRAND.get("name", ""), 16, 800, t["nav_text"])
    if mobile:
        c.text(16, fy + 86, foot[1], 13, 500, t["text"], maxw=W - 32)
        c.add(f'<line x1="16" y1="{fy + 106}" x2="{W - 16}" y2="{fy + 106}" stroke="#e1e8e2"/>')
        c.text(16, fy + 134, foot[0], 12, 500, t["muted"], maxw=W - 32)
    else:
        c.text(1320, fy + 60, foot[1], 14, 500, t["text"], "end")
        c.add(f'<line x1="120" y1="{fy + 92}" x2="1320" y2="{fy + 92}" stroke="#e1e8e2"/>')
        c.text(120, fy + 128, foot[0], 14, 500, t["muted"])


def build(desc: dict) -> tuple[str, list[str]]:
    warnings: list[str] = []
    pid, name = desc["id"], desc["name"]
    column = desc.get("region") or INDEX_COLUMN.get(expected_region(pid), "")
    preset = MOCKUP.get(column, {})
    t = region_theme(column)
    layout = desc.get("layout") or preset.get("layout", "backend" if column in ("org", "admin") else "public")
    variant = desc.get("variant") == "mobile"   # 手機版變體（screens/mobile/）
    if variant:
        layout = "mobile"
        if desc.get("mobile_rows"):
            desc = {**desc, "rows": desc["mobile_rows"]}
    mobile = layout == "mobile"
    backend = layout == "backend"
    L = MOBILE if mobile else BACKEND if backend else PUBLIC
    bare = bool(desc.get("bare"))   # 登入、註冊這類獨立頁：不畫側欄與選單，內容置中
    if bare:
        W0 = L["w"]; cw = min(460, W0 - 32)
        L = {"w": W0, "h": 844 if mobile else 900, "x": (W0 - cw) / 2, "cw": cw, "gap": 16, "vgap": 16,
             "top": 150 if mobile else 200, "foot": 60}
    c = Canvas(t, warnings)
    hero = desc.get("hero")
    hero_h = 0
    site = preset.get("style") == "site" and not backend and not bare
    show_title = mobile and not bare and not hero and column != "public" and not desc.get("hide_title", False)
    has_tabs = bool(desc["nav_items"]) if "nav_items" in desc else bool(preset.get("nav") or preset.get("nav_items"))
    if bare:
        pass
    elif site:
        c.site = True
        bh = site_banner_height(c, desc, hero, mobile)
        L = {**MOBILE, "top": 112 + bh + 20, "foot": 220} if mobile else {**SITE, "top": 84 + bh + 40}
    elif mobile:
        top = MOBILE["top"] if has_tabs else 72
        if hero:
            lines = c.wrap(hero.get("title", name), 24, 358 - 40)
            lead = [ln for p in hero.get("lead", [])[:2] for ln in c.wrap(p, 14, 358 - 40)]
            hero_h = 30 + (22 if hero.get("eyebrow") else 0) + len(lines) * 32 + len(lead) * 22 + 78
            top += hero_h + 16
        elif show_title:
            sub_lines = c.wrap(desc.get("subtitle", desc.get("desc", "")), 13, 358)[:2]
            top += 70 + 18 * (len(sub_lines) - 1)
        L = {**L, "top": top}
    elif not backend and hero:
        L = {**L, "top": 116 + 310 + 30}
    placed, end = layout_rows(desc, L, not backend, warnings)
    H = max(L["h"], int(math.ceil(end + L["foot"] + (20 if backend else 0))))
    W = L["w"]
    c.add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="title desc">')
    c.add(f'<title id="title">{esc(name)}</title>')
    c.add(f'<desc id="desc">{esc(desc.get("desc", ""))}</desc>')
    c.add(f'<defs><style>text{{font-family:{t["font"]}}} .muted{{fill:#74877f}}</style>'
          '<filter id="sh" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="3" stdDeviation="5" '
          'flood-color="#1e453d" flood-opacity=".07"/></filter>' + (site_defs(t) if site else "") + '</defs>')
    c.add(f'<rect width="{W}" height="{H}" fill="{SITE_BG if site else t["page_bg"]}"/>')
    if bare:
        c.add(f'<rect width="{W}" height="{min(H, 360 if not mobile else 240)}" fill="{t["sidebar"] if backend else t["primary_soft"]}"/>')
        lg = logo(W / 2 - 110, 60, 220)
        ink = "#fff" if backend else t["nav_text"]
        c.add(lg) if lg else c.text(W / 2, 96 if not mobile else 80, BRAND.get("name", ""), 26 if not mobile else 22, 800, ink, "middle", maxw=W - 40)
        c.text(W / 2, 132 if not mobile else 110, preset.get("label", "") if backend else "", 13, 600, "#a4bcb3" if backend else t["muted"], "middle")
    elif site:
        site_chrome(c, desc, preset, pid, W, mobile, warnings)
    elif mobile:
        mobile_chrome(c, desc, preset, pid, H, warnings, variant)
        if hero:
            hy = MOBILE["top"] if has_tabs else 72
            c.add(f'<g data-block="hero"><rect x="16" y="{hy}" width="358" height="{hero_h}" rx="20" fill="{t["primary_soft"]}"/>')
            yy = hy + 30
            if hero.get("eyebrow"):
                c.text(36, yy, hero["eyebrow"], 12, 750, "#c47b5b", maxw=318); yy += 22
            for ln in c.wrap(hero.get("title", name), 24, 318):
                yy += 32 if yy > hy + 30 or not hero.get("eyebrow") else 30
                c.text(36, yy - 4, ln, 24, 800, t["nav_text"])
            yy += 4
            for p in hero.get("lead", [])[:2]:
                for ln in c.wrap(p, 14, 318):
                    yy += 22
                    c.text(36, yy - 2, ln, 14, 500, "#5c746b")
            by = hy + hero_h - 66
            if hero.get("search"):
                c.add(f'<rect x="32" y="{by:g}" width="326" height="48" rx="24" fill="#fff" stroke="{FIELD_LINE}"/>')
                c.add(icon("search", 48, by + 13, 20, SUB_TEXT))
                c.text(76, by + 30, hero["search"], 13, 500, PLACEHOLDER, maxw=270)
            elif hero.get("cta"):
                labels = hero["cta"][:2]; bw = (326 - 10 * (len(labels) - 1)) / len(labels)
                for k, label in enumerate(labels):
                    c.add(f'<rect x="{32 + k * (bw + 10):g}" y="{by:g}" width="{bw:g}" height="46" rx="23" fill="{t["primary"] if k == 0 else "#fff"}"/>')
                    c.text(32 + k * (bw + 10) + bw / 2, by + 29, label, 14, 750, "#fff" if k == 0 else t["nav_active"], "middle", maxw=bw - 16)
            c.add("</g>")
        elif show_title:
            ty = MOBILE["top"] if has_tabs else 72
            c.text(16, ty + 30, name, 22, 800, t["ink"], maxw=358)
            for i, ln in enumerate(c.wrap(desc.get("subtitle", desc.get("desc", "")), 13, 358)[:2]):
                c.text(16, ty + 52 + i * 18, ln, 13, 500, t["muted"], maxw=358)
    elif backend:
        c.add(f'<rect x="0" y="0" width="248" height="{H}" fill="{t["sidebar"]}"/>')
        c.add(f'<rect x="0" y="0" width="248" height="82" fill="{t["surface"]}"/>')
        lg = logo(14, 9, 220)
        c.add(lg) if lg else c.text(20, 48, BRAND.get("name", ""), 18, 800, t["ink"], maxw=210)
        c.text(20, 71, preset.get("label", ""), 10, 650, "#657870")
        c.text(22, 110, preset.get("sublabel", ""), 12, 600, "#a4bcb3")
        if preset.get("nav"):
            c.add(nav_group(preset["nav"], pid, desc.get("active"), "sidebar", warnings))
        ident = (preset.get("identity") or ["", "", ""]) + ["", "", ""]
        c.add(f'<rect x="18" y="{H - 142}" width="212" height="112" rx="13" fill="#ffffff" opacity=".08"/>')
        c.text(32, H - 108, ident[0], 12, 500, "#b5c9c0"); c.text(32, H - 81, ident[1], 13, 700, "#fff"); c.text(32, H - 53, ident[2], 12, 500, "#d3e4db")
        c.add(f'<rect x="248" y="0" width="1352" height="72" fill="{t["surface"]}"/><line x1="248" y1="71" x2="1600" y2="71" stroke="#e3e9e3"/>')
        c.text(280, 43, preset.get("account", ""), 14, 600, "#536b64")
        c.add(icon("help", 1452, 24, 22, "#6e827a") + icon("bell", 1490, 24, 22, "#6e827a"))
        c.add('<circle cx="1544" cy="36" r="18" fill="#e8f0e9"/>')
        c.text(1544, 41, desc.get("avatar", "王"), 12, 700, "#3e7566", "middle")
        c.text(280, 119, name, 28, 800, t["ink"], maxw=1080)
        c.text(280, 151, desc.get("subtitle", desc.get("desc", "")), 14, 500, t["muted"], maxw=1080)
        badge = desc.get("badge", preset.get("badge", ""))
        if badge:
            c.add(f'<rect x="1375" y="96" width="185" height="36" rx="18" fill="{t["primary_soft"]}"/>')
            c.text(1467, 119, badge, 12, 700, t["primary"], "middle", maxw=170)
    else:
        c.add(f'<rect x="0" y="0" width="{W}" height="82" fill="{t["surface"]}"/><line x1="0" y1="81" x2="{W}" y2="81" stroke="#e6ebe5"/>')
        lg = logo(48, 10, 330) if preset.get("brand", "logo") == "logo" else ""
        c.add(lg) if lg else c.text(48, 50, BRAND.get("name", ""), 20, 800, t["nav_text"], maxw=600)
        if preset.get("nav"):
            c.add(nav_group(preset["nav"], pid, desc.get("active"), "topbar", warnings))
        else:
            for i, item in enumerate(preset.get("nav_items", [])):
                on = item == desc.get("active")
                c.text(710 + 115 * i, 48, item, 15, 700 if on else 600, t["nav_active"] if on else t["nav_text"])
        bx = W - 60
        btns = list(preset.get("buttons", []))
        for i, label in reversed(list(enumerate(btns))):
            bw = text_width(label, 14) + 40
            bx -= bw
            c.button(bx, 20, label, primary=(len(btns) > 1 and i == len(btns) - 1), h=42)
            bx -= 15
        if preset.get("header_note"):
            c.text(W - 48, 47, preset["header_note"], 14, 600, "#627a72", "end")
        if hero:
            c.add(f'<g data-block="hero"><rect x="64" y="116" width="{W - 128}" height="310" rx="26" fill="{t["primary_soft"]}"/>')
            c.text(104, 176, hero.get("eyebrow", ""), 15, 750, "#c47b5b", maxw=W - 300)
            c.text(104, 232, hero.get("title", name), 34, 800, t["nav_text"], maxw=W - 300 if hero.get("art") is False else W - 680)
            text_w = W - 300 if hero.get("art") is False else W - 680
            for i, ln in enumerate(hero.get("lead", [])):
                c.text(104, 275 + 35 * i, ln, 17 if i == 0 else 15, 500, "#5c746b", maxw=text_w)
            if hero.get("search"):
                c.add(f'<rect x="104" y="342" width="560" height="52" rx="26" fill="#fff" stroke="{FIELD_LINE}"/>')
                c.add(icon("search", 124, 356, 22, SUB_TEXT))
                c.text(154, 374, hero["search"], 14, 500, PLACEHOLDER, maxw=380)
                c.button(664 - 118, 348, hero.get("search_button", "搜尋"), True, 40)
            elif hero.get("cta"):
                bx = 104
                for k, label in enumerate(hero["cta"]):
                    bx += c.button(bx, 352, label, k == 0, 44) + 14
            hero_art(c, hero, W - 560, 140, 440, 262)
            c.add("</g>")
    for b, x, y, w, h in placed:
        note = f' data-note="{esc(b["devnote"])}"' if b.get("devnote") else ""   # 說明對照：值是開發說明的【標籤】
        c.add(f'<g data-block="{b["type"]}"{note}>')
        BLOCKS[b["type"]][1](c, b, x, y, w, h)
        c.add("</g>")
    foot = (preset.get("footer") or ["", ""]) + ["", ""]
    if bare:
        c.text(W / 2, H - 24, foot[0], 11, 500, FOOT_TEXT, "middle", maxw=W - 32)
    elif site:
        site_footer(c, preset, W, H, mobile)
    elif mobile:
        c.add(f'<line x1="16" y1="{H - 44}" x2="{W - 16}" y2="{H - 44}" stroke="{FOOT_LINE}"/>')
        c.text(W / 2, H - 20, foot[0], 11, 500, FOOT_TEXT, "middle", maxw=W - 32)
    elif backend:
        c.add(f'<line x1="280" y1="{H - 30}" x2="1560" y2="{H - 30}" stroke="{FOOT_LINE}"/>')
        c.text(280, H - 8, foot[0], 11, 500, FOOT_TEXT); c.text(1560, H - 8, foot[1], 11, 500, FOOT_TEXT, "end")
    else:
        c.add(f'<line x1="72" y1="{H - 37}" x2="{W - 72}" y2="{H - 37}" stroke="{FOOT_LINE}"/>')
        c.text(72, H - 14, foot[0], 12, 500, "#98a69f"); c.text(W - 72, H - 14, foot[1], 12, 500, "#98a69f", "end")
    c.add("</svg>")
    if H > L["h"]:
        warnings.append(f"內容較多，畫布高度由 {L['h']} 加高為 {H}")
    return "<?xml version='1.0' encoding='utf-8'?>\n" + "\n".join(c.out) + "\n", warnings


def save_desc(desc: dict, svg: Path, mobile: bool) -> None:
    """保存頁面描述到 screens/desc/<ID>.json（附 SVG 指紋，之後可判斷示意圖是否已手改）；SA 起稿與 SD 會讀它。"""
    from _common import DESC_DIR, file_sha
    DESC_DIR.mkdir(parents=True, exist_ok=True)
    path = DESC_DIR / f"{desc['id']}.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not mobile or not data:
        keep = {k: v for k, v in data.items() if k in ("_mobile_sha",)}
        data = {k: v for k, v in desc.items() if k != "variant"}
        data.update(keep)
    data["_sha" if not mobile else "_mobile_sha"] = file_sha(svg)
    data["_說明"] = "mockup.py 產生 SVG 時保存的頁面描述；SVG 手改後以 SVG 與規格為準（_sha 不符即表示已手改）。"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    args = sys.argv[1:]
    if "--example" in args:
        kind = args[args.index("--example") + 1] if len(args) > args.index("--example") + 1 else "backend"
        print(json.dumps(EXAMPLES.get(kind, EXAMPLES["backend"]), ensure_ascii=False, indent=2))
        return 0
    files = [a for a in args if not a.startswith("--") and (args.index(a) == 0 or args[args.index(a) - 1] != "--out")]
    if len(files) != 1:
        print(__doc__)
        return 2
    desc = json.loads(Path(files[0]).read_text(encoding="utf-8"))
    for key in ("id", "name"):
        if not desc.get(key):
            print(f"錯誤｜頁面描述缺少 {key}")
            return 1
    mobile = "--mobile" in args or desc.get("variant") == "mobile"
    if mobile:
        desc["variant"] = "mobile"
    svg, warnings = build(desc)
    folder = SCREENS / "mobile" if mobile else SCREENS
    out = Path(args[args.index("--out") + 1]) if "--out" in args else folder / f"{desc['id']}_{desc['name']}.svg"
    existing = [p for p in folder.glob(f"{desc['id']}_*.svg") if p != out] if "--out" not in args else []
    if existing:
        print(f"錯誤｜{desc['id']} 已有 SVG：{existing[0].name}（同一 ID 只能有一張）")
        return 1
    if out.exists() and "--force" not in args:
        print(f"錯誤｜{out.name} 已存在，不覆蓋；修改請局部編輯 SVG（確定是未調整過的初稿才加 --force）")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")
    print(f"已產生｜{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")
    for w in warnings:
        print("提醒｜" + w)
    if "--out" not in args:
        save_desc(desc, out, mobile)
    if "--out" not in args and mobile:
        print(f"接著：規格該頁寫「- 手機版示意圖：`screens/mobile/{out.name}`」→ svg_bundle.py → dev_notes.py → check.py")
    elif "--out" not in args:
        print("接著：規格加該頁段落（含「**畫面文字（依 SVG 順序）**」標題）→ sync_screen_text.py "
              f"{desc['id']} → 網站地圖.md 加按鈕 → index_build.py → svg_bundle.py → check.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
