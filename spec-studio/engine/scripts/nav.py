#!/usr/bin/env python3
"""依「網站地圖.md › 共用選單」表格，批次更新各 SVG 的選單區塊。

用法：
  python3 scripts/nav.py              # 套用所有選單
  python3 scripts/nav.py member       # 只套用 nav: member 這組選單（key 見表格標題的 nav: xxx）
  python3 scripts/nav.py --check      # 只檢查，不寫檔（check.py 也會呼叫）

只替換 <g data-nav="key">…</g> 區塊；第一次執行時會把舊的選單元素包進這個群組。
表格寫「- 手機版樣式：」時，也替換 screens/mobile/ 同 ID 頁面的同名區塊；「- 右側按鈕：」只有 sitebar／sitetabs 會畫。
選單文字有變動的頁面，會自動同步規格中的「畫面文字（依 SVG 順序）」清單。
"""
from __future__ import annotations

import re
import sys

import svg_images
from _common import SCREENS, SPEC, THEME, Menu, mobile_files, read, screen_files, sitemap_menus, state_files, svg_texts

# ---------- 樣式 ----------

ELEMENT = re.compile(r"<(?:text|rect)\b[^>]*?(?:/>|>[^<]*</text>)")


def elements(block: str) -> list[str]:
    """取出選單元素並忽略空白差異（如 ` />` 與 `/>`）。"""
    return [re.sub(r"\s+", " ", re.sub(r"\s*/>", "/>", e)) for e in ELEMENT.findall(block)]


def render_sidebar(menu: Menu, page: str) -> list[str]:
    if len(menu.items) > 14:
        raise ValueError(f"{menu.title}: 側欄最多 14 項，目前 {len(menu.items)} 項")
    out = []
    for i, item in enumerate(menu.items):
        y = 155 + 55 * i
        if menu.active.get(page) == item:
            out.append(f'<rect x="13" y="{y - 27}" width="222" height="44" rx="10" fill="#ffffff" opacity=".14"/>')
            out.append(f'<text x="29" y="{y}" font-size="15" font-weight="700" fill="#fff">{item}</text>')
        else:
            out.append(f'<text x="29" y="{y}" font-size="15" font-weight="500" fill="#c2d2cb">{item}</text>')
    return out


def render_topbar(menu: Menu, page: str) -> list[str]:
    n = len(menu.items)
    step = 115 if n <= 4 else (1190 - 70 - 710) // (n - 1)
    if step < 80:
        raise ValueError(f"{menu.title}: 頂部導覽放不下 {n} 項（與右側按鈕重疊），請縮減項目")
    out = []
    for i, item in enumerate(menu.items):
        x = 710 + step * i
        if menu.active.get(page) == item:
            out.append(f'<text x="{x}" y="48" font-size="15" font-weight="700" fill="{THEME["nav_active"]}">{item}</text>')
        else:
            out.append(f'<text x="{x}" y="48" font-size="15" font-weight="600" fill="{THEME["nav_text"]}">{item}</text>')
    return out


def _tw(s: str, size: float) -> float:
    return sum(size if ord(c) > 0x2E80 else size * (0.3 if c == " " else 0.55) for c in str(s))


def render_tabbar(menu: Menu, page: str) -> list[str]:
    """手機版（mockup layout: mobile）頁首下方的橫向頁籤列；超出畫面寬度的項目被裁切，如同可左右滑動。"""
    out, x = [], 16.0
    for item in menu.items:
        w = _tw(item, 14) + 28
        if menu.active.get(page) == item:
            out.append(f'<rect x="{x:g}" y="66" width="{w:g}" height="32" rx="16" fill="{THEME["primary"]}"/>')
            out.append(f'<text x="{x + 14:g}" y="87" font-size="14" font-weight="700" fill="#fff">{item}</text>')
        else:
            out.append(f'<rect x="{x:g}" y="66" width="{w:g}" height="32" rx="16" fill="#ffffff" stroke="#dfe6e0"/>')
            out.append(f'<text x="{x + 14:g}" y="87" font-size="14" font-weight="600" fill="{THEME["nav_text"]}">{item}</text>')
        x += w + 8
    return out


def _btn_w(label: str, size: float) -> float:
    return _tw(label, size) + 44


def render_sitebar(menu: Menu, page: str) -> list[str]:
    """官網頂部導覽（1440 寬）：項目靠右排在按鈕左側、目前頁加底線；右側按鈕（- 右側按鈕：）畫在區塊內。"""
    right, gap = 1320, 40
    bw = sum(_btn_w(b, 15) for b in menu.buttons) + 14 * max(0, len(menu.buttons) - 1)
    end = right - bw - (36 if menu.buttons else 0)
    total = sum(_tw(i, 16) for i in menu.items) + gap * (len(menu.items) - 1)
    x = end - total
    if x < 440:
        raise ValueError(f"{menu.title}: 頂部導覽放不下 {len(menu.items)} 項（與標誌重疊），請縮減項目")
    out = []
    for item in menu.items:
        w = _tw(item, 16)
        if menu.active.get(page) == item:
            out.append(f'<text x="{x:g}" y="49" font-size="16" font-weight="600" fill="{THEME["primary"]}">{item}</text>')
            out.append(f'<rect x="{x:g}" y="62" width="{w:g}" height="3" rx="1.5" fill="{THEME["primary"]}"/>')
        else:
            out.append(f'<text x="{x:g}" y="49" font-size="16" font-weight="500" fill="{THEME["nav_text"]}">{item}</text>')
        x += w + gap
    bx = right - bw
    for i, b in enumerate(menu.buttons):
        w = _btn_w(b, 15)
        primary = len(menu.buttons) > 1 and i == len(menu.buttons) - 1
        if primary:
            out.append(f'<rect x="{bx:g}" y="20" width="{w:g}" height="44" rx="22" fill="{THEME["primary"]}"/>')
        else:
            out.append(f'<rect x="{bx:g}" y="20" width="{w:g}" height="44" rx="22" fill="#ffffff" stroke="#cfe0d6" stroke-width="1.2"/>')
        out.append(f'<text x="{bx + w / 2:g}" y="47.4" font-size="15" font-weight="600" fill="{"#ffffff" if primary else THEME["primary_dark"]}" text-anchor="middle">{b}</text>')
        bx += w + 14
    return out


def render_sitetabs(menu: Menu, page: str) -> list[str]:
    """官網手機版（390 寬）：頁首右側按鈕＋頁首下方可左右滑動的文字頁籤，目前頁加底線並捲到看得見。"""
    W, gap, size = 390, 24, 15
    out = []
    bx = W - 16
    for b in reversed(menu.buttons):
        w = _tw(b, 13) + 26
        bx -= w
        out.append(f'<rect x="{bx:g}" y="16" width="{w:g}" height="32" rx="16" fill="#ffffff" stroke="#cfe0d6" stroke-width="1.2"/>')
        out.append(f'<text x="{bx + w / 2:g}" y="36.7" font-size="13" font-weight="600" fill="{THEME["primary_dark"]}" text-anchor="middle">{b}</text>')
        bx -= 8
    xs, x = [], 16.0
    for item in menu.items:
        xs.append(x)
        x += _tw(item, size) + gap
    shift = 0.0
    act = menu.active.get(page)
    if act in menu.items:
        i = menu.items.index(act)
        r = xs[i] + _tw(act, size)
        if r > W - 24:
            shift = r - (W - 24)
    for item, x0 in zip(menu.items, xs):
        x0 -= shift
        if x0 + _tw(item, size) < 0 or x0 > W:
            continue
        w = _tw(item, size)
        if item == act:
            out.append(f'<text x="{x0:g}" y="90" font-size="{size}" font-weight="700" fill="{THEME["primary"]}">{item}</text>')
            out.append(f'<rect x="{x0:g}" y="101" width="{w:g}" height="3" rx="1.5" fill="{THEME["primary"]}"/>')
        else:
            out.append(f'<text x="{x0:g}" y="90" font-size="{size}" font-weight="500" fill="{THEME["nav_text"]}">{item}</text>')
    return out


SHARED = SCREENS / "_shared"   # 網站重建擷取的共用區塊外觀（captured 樣式）


def captured_inner(key: str, mobile: bool = False) -> str | None:
    """screens/_shared/<key>.svg（手機版 <key>.mobile.svg）註解之後、</svg> 之前的內容；內容不含 <g>，也不含檔尾的圖片資料。"""
    path = SHARED / f"{key}{'.mobile' if mobile else ''}.svg"
    if not path.exists():
        return None
    body, _ = svg_images.split(path.read_text(encoding="utf-8"))
    m = re.search(r"-->\n(.*?)\n?(?:</svg>\s*)?$", body, re.S)
    return m.group(1).rstrip("\n") if m else None


def shared_defs(mobile: bool | None = None) -> dict[str, str]:
    """共用區塊外觀檔檔尾的圖片資料（頁面裡的共用區塊只放參照）。mobile=None：桌機與手機版都收。"""
    out: dict[str, str] = {}
    if SHARED.exists():
        for f in sorted(SHARED.glob("*.svg")):
            if mobile is None or f.name.endswith(".mobile.svg") == mobile:
                out.update(svg_images.split(f.read_text(encoding="utf-8"))[1])
    return out


def _captured(mobile: bool):
    def render(menu: Menu, page: str) -> list[str]:
        inner = captured_inner(menu.key, mobile)
        if inner is None:
            raise ValueError(f"找不到共用區塊外觀 screens/_shared/{menu.key}{'.mobile' if mobile else ''}.svg")
        return [inner]
    return render


STYLES = {
    "captured": {   # 網站重建：外觀取自 screens/_shared/，各頁一致
        "render": _captured(False),
        "legacy": re.compile(r"(?!x)x"),
        "allowed": re.compile(r"(?!x)x"),
    },
    "captured-mobile": {
        "render": _captured(True),
        "legacy": re.compile(r"(?!x)x"),
        "allowed": re.compile(r"(?!x)x"),
    },
    "sidebar": {
        "render": render_sidebar,
        # 舊版（未包 <g>）：從第一個選單項目到「目前身分」框之前
        "legacy": re.compile(r'(?:<rect x="13" [^>]*/>\s*)?<text x="29" y="155".*?(?=\s*<rect x="18" y="938")', re.S),
        "allowed": re.compile(r'^<(?:text x="29"|rect x="13")'),
    },
    "topbar": {
        "render": render_topbar,
        # 舊版：從第一個導覽文字到右側 CTA 按鈕之前
        "legacy": re.compile(r'<text x="710" y="48".*?(?=\s*<rect x="1210" y="20")', re.S),
        "allowed": re.compile(r'^<text x="\d+" y="48"'),
    },
    "sitebar": {
        "render": render_sitebar,
        "legacy": re.compile(r"(?!x)x"),   # 只認 <g data-nav>
        "allowed": re.compile(r"(?!x)x"),
    },
    "sitetabs": {
        "render": render_sitetabs,
        "legacy": re.compile(r"(?!x)x"),
        "allowed": re.compile(r"(?!x)x"),
    },
    "tabbar": {
        "render": render_tabbar,
        "legacy": re.compile(r"(?!x)x"),   # 新樣式，沒有舊版
        "allowed": re.compile(r"(?!x)x"),
    },
}


def locate(svg: str, menu: Menu, style_name: str | None = None) -> tuple[int, int] | None:
    m = re.search(rf'<g data-nav="{menu.key}">.*?</g>', svg, re.S)
    if m:
        return m.span()
    style = STYLES[style_name or menu.style]
    m = style["legacy"].search(svg)
    if not m:
        return None
    if not all(style["allowed"].match(e) for e in ELEMENT.findall(m.group(0))):
        return None
    return m.span()


def build(menu: Menu, page: str, style: str | None = None) -> str:
    lines = STYLES[style or menu.style]["render"](menu, page)
    return f'<g data-nav="{menu.key}">\n' + "\n".join(lines) + "\n</g>"


def validate(menu: Menu) -> list[str]:
    errors = []
    if menu.style not in STYLES:
        errors.append(f"{menu.title}: 未知樣式 {menu.style!r}（可用：{', '.join(STYLES)}）")
    if menu.mobile_style and menu.mobile_style not in STYLES:
        errors.append(f"{menu.title}: 未知手機版樣式 {menu.mobile_style!r}（可用：{', '.join(STYLES)}）")
    for pid in menu.active:
        if pid not in menu.pages:
            errors.append(f"{menu.title}: 反白頁面 {pid} 不在套用頁面內")
    if menu.style in ("sidebar", "tabbar"):
        missing = [p for p in menu.pages if p not in menu.active]
        if missing:
            errors.append(f"{menu.title}: 以下頁面沒有指定反白項目：{' '.join(missing)}")
    for style, mobile in ((menu.style, False), (menu.mobile_style, True)):
        if style not in ("captured", "captured-mobile"):
            continue
        inner = captured_inner(menu.key, mobile)
        if inner is None:
            errors.append(f"{menu.title}: 找不到外觀檔 screens/_shared/{menu.key}{'.mobile' if mobile else ''}.svg")
        elif not mobile:
            shown = "".join(re.findall(r"<text[^>]*>([^<]*)</text>", inner)).replace("&amp;", "&")
            lost = [i for i in menu.items if i.replace(" ", "") not in shown.replace(" ", "")]
            if lost:
                errors.append(f"{menu.title}: 表格的選單項目不在外觀檔裡（改了表格要一併改 screens/_shared/{menu.key}.svg）：{'、'.join(lost)}")
    return errors


def run(keys: list[str], write: bool) -> tuple[list[str], list[str], list[str]]:
    """回傳 (錯誤或差異訊息, 已變更的頁面 ID, 已同步畫面文字的頁面 ID)。"""
    menus = sitemap_menus()
    if keys:
        unknown = set(keys) - {m.key for m in menus}
        if unknown:
            return [f"找不到選單：{', '.join(sorted(unknown))}"], []
        menus = [m for m in menus if m.key in keys]
    files = screen_files()
    problems, changed, resync = [], [], []
    for menu in menus:
        errs = validate(menu)
        problems += errs
        if menu.style not in STYLES or (errs and write):
            continue  # 表格有誤時不寫檔；檢查模式仍逐頁比對
        for page in menu.pages:
            path = files.get(page)
            if not path:
                problems.append(f"{menu.title}: 找不到 {page} 的 SVG")
                continue
            svg = read(path)
            span = locate(svg, menu)
            if not span:
                problems.append(f"{menu.title}: {page} 找不到可辨識的選單區塊（樣式不同？需手動處理）")
                continue
            old_block = svg[span[0]:span[1]]
            new_block = build(menu, page)
            if old_block == new_block:
                continue
            if not write:
                if elements(old_block) != elements(new_block):
                    problems.append(f"{menu.title}: {page} 選單與表格不一致（執行 nav.py {menu.key} 更新）")
            else:
                before = svg_texts(path)
                path.write_text(svg_images.finalize(svg[:span[0]] + new_block + svg[span[1]:], shared_defs()), encoding="utf-8")
                changed.append(page)
                if svg_texts(path) != before:
                    resync.append(page)
        for page in menu.pages:   # 頁籤狀態圖：和原頁同一個選單區塊，一併更新
            for path in state_files().get(page, []):
                svg = read(path)
                span = locate(svg, menu)
                if not span:
                    continue
                new_block = build(menu, page)
                if svg[span[0]:span[1]] == new_block:
                    continue
                if not write:
                    if elements(svg[span[0]:span[1]]) != elements(new_block):
                        problems.append(f"{menu.title}: {page} 頁籤狀態圖 {path.name} 選單與表格不一致（執行 nav.py {menu.key} 更新）")
                else:
                    path.write_text(svg_images.finalize(svg[:span[0]] + new_block + svg[span[1]:], shared_defs()), encoding="utf-8")
                    changed.append(page + "（頁籤狀態圖）")
        if not menu.mobile_style or menu.mobile_style not in STYLES:
            continue
        mfiles = mobile_files()
        for page in menu.pages:
            path = mfiles.get(page)
            if not path:
                continue   # 沒有手機版的頁面由 check.py 的手機版檢查回報
            svg = read(path)
            span = locate(svg, menu, menu.mobile_style)
            if not span:
                problems.append(f"{menu.title}: {page} 手機版找不到 <g data-nav=\"{menu.key}\">（需手動加入）")
                continue
            old_block = svg[span[0]:span[1]]
            new_block = build(menu, page, menu.mobile_style)
            if old_block == new_block:
                continue
            if not write:
                if elements(old_block) != elements(new_block):
                    problems.append(f"{menu.title}: {page} 手機版選單與表格不一致（執行 nav.py {menu.key} 更新）")
            else:
                path.write_text(svg_images.finalize(svg[:span[0]] + new_block + svg[span[1]:], shared_defs()), encoding="utf-8")
                changed.append(page + "（手機版）")
    if write and resync:
        from sync_screen_text import update_page
        doc = read(SPEC)
        for page in resync:
            doc = update_page(doc, page)
        SPEC.write_text(doc, encoding="utf-8")
    return problems, changed, resync


def main() -> int:
    args = sys.argv[1:]
    check = "--check" in args
    keys = [a for a in args if not a.startswith("--")]
    try:
        problems, changed, resync = run(keys, write=not check)
    except ValueError as error:
        print(f"錯誤：{error}", file=sys.stderr)
        return 1
    if check:
        for p in problems:
            print(p)
        print("選單一致" if not problems else f"共 {len(problems)} 項不一致")
        return 1 if problems else 0
    for p in problems:
        print("略過：" + p)
    print(f"已更新 {len(changed)} 張 SVG：{' '.join(changed) or '無'}")
    if resync:
        print(f"已同步規格畫面文字：{' '.join(resync)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
