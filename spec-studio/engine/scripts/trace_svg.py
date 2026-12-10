"""網站重建：把擷取的版面資料（rebuild_extract.js 的結果）畫成接近現況版面的 SVG。

由 rebuild.py build 呼叫，不單獨執行。產生的 SVG 之後一律局部修改，不重畫覆蓋。
共用區塊（頁首、側欄、頁尾）畫成 <g data-nav="key"> 片段，內容不含 <g>，由 nav.py 的「captured」樣式維護。
"""
from __future__ import annotations

import re
import unicodedata
from xml.sax.saxutils import escape as _esc

FONT = '"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif'


def esc(s: str) -> str:
    return _esc(str(s), {'"': "&quot;"})


def char_w(ch: str, size: float) -> float:
    return size if unicodedata.east_asian_width(ch) in "WF" else size * 0.56


def wrap(s: str, size: float, width: float) -> list[str]:
    lines, cur, w = [], "", 0.0
    for ch in s:
        c = char_w(ch, size)
        if w + c > width + 2 and cur:
            lines.append(cur)
            cur, w = "", 0.0
        cur += ch
        w += c
    if cur:
        lines.append(cur)
    return lines


def last_color(grad: str) -> str | None:
    m = re.findall(r"rgba?\(([^)]+)\)", grad or "")
    if not m:
        m2 = re.findall(r"#[0-9a-fA-F]{6}", grad or "")
        return m2[-1] if m2 else None
    p = [float(x) for x in re.split(r"[ ,/]+", m[-1].strip()) if x][:3]
    return "#" + "".join(f"{int(v):02x}" for v in p)


# ---------- 個資遮蔽 ----------

MASKS = [   # 身分證字號、卡號一律遮蔽
    (re.compile(r"\b[A-Z][12]\d{8}\b"), "A123456789"),
    (re.compile(r"\b\d{4}[- ]\d{4}[- ]\d{4}[- ]\d{1,4}\b"), "4311-1111-1111-1111"),
]
MASKS_DATA = [   # Email、手機只在資料格（表格、清單資料）遮蔽；頁尾的客服信箱、電話是公開資訊，不改
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "user@example.com"),
    (re.compile(r"\b09\d{2}[- ]?\d{3}[- ]?\d{3}\b"), "0912-345-678"),
]
DATA_TAGS = {"td", "dd", "output"}


def mask(text: str, tag: str = "") -> tuple[str, int]:
    n = 0
    for rx, rep in MASKS + (MASKS_DATA if tag in DATA_TAGS else []):
        text, k = rx.subn(rep, text)
        n += k
    return text, n


# ---------- 元素 ----------

class Painter:
    def __init__(self, vw: int, images: dict[str, str], masking: bool = True):
        self.vw = vw
        self.images = images          # 圖片網址 → data URI（只有小圖）
        self.masking = masking
        self.masked = 0

    def draw(self, e: list, dy: int = 0) -> str:
        k, x, y, w, h = e[:5]
        y -= dy
        if x >= self.vw or x + w <= 0:
            return ""
        if x + w > self.vw:
            w = self.vw - x
        if k == "b":
            bg, bc, rad, bimg, src = e[5:10]
            bbc = e[10] if len(e) > 10 else None
            out = []
            fill = last_color(src) if bimg == "grad" else bg
            r = min(rad, h / 2, w / 2)
            if fill or bc:
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}"' + (f' rx="{r:g}"' if r else "")
                           + f' fill="{fill or "none"}"' + (f' stroke="{bc}"' if bc else "") + "/>")
            if bbc:
                out.append(f'<rect x="{x}" y="{y + h - 1}" width="{w}" height="1" fill="{bbc}"/>')
            if bimg == "img":
                uri = self.images.get(src)
                if uri:
                    out.append(f'<image x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid meet" href="{uri}"/>')
                elif w * h >= 2500:
                    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#e9edf2" opacity="0.85"/>'
                               f'<text x="{x + 12}" y="{y + 22}" font-size="12" fill="#8a96a3">背景圖</text>')
            return "".join(out)
        if k == "i":
            alt, src = e[5], e[6]
            uri = self.images.get(src)
            if uri:
                return f'<image x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid meet" href="{uri}"/>'
            label = alt or (src.rsplit("/", 1)[-1].split("?")[0] if "/" in src else src) or "圖片"
            fs = 11 if w >= 60 else 9
            return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#eef1f4" stroke="#cfd6dd" stroke-dasharray="4 3"/>'
                    + (f'<text x="{x + w / 2:g}" y="{y + h / 2 + 4:g}" font-size="{fs}" fill="#8a96a3" text-anchor="middle">{esc(label[:24])}</text>'
                       if w >= 40 and h >= 16 else ""))
        if k == "v":
            xml, color = e[5], e[6]
            if color:
                xml = xml.replace("currentColor", color)
            import base64
            uri = "data:image/svg+xml;base64," + base64.b64encode(xml.encode("utf-8")).decode()
            return f'<image x="{x}" y="{y}" width="{w}" height="{h}" href="{uri}"/>'
        if k == "o":
            color = e[5] or "#888888"
            s = min(w, h)
            return f'<rect x="{x + (w - s) / 2:g}" y="{y + (h - s) / 2:g}" width="{s}" height="{s}" rx="{s / 4:g}" fill="{color}" opacity="0.55"/>'
        if k == "f":
            typ, ph, bg, bc, rad = e[5:10]
            color = e[10] if len(e) > 10 else None
            if typ in ("checkbox", "radio"):
                s = min(w, h, 18)
                return f'<rect x="{x}" y="{y}" width="{s}" height="{s}" rx="{s / 2 if typ == "radio" else 3:g}" fill="#fff" stroke="{bc or "#999"}"/>'
            button = typ in ("submit", "button", "reset", "image")
            out = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}"' + (f' rx="{rad}"' if rad else "")
                   + f' fill="{bg or "#ffffff"}" stroke="{bc or "#cccccc"}"/>')
            if ph:
                if button:
                    out += (f'<text x="{x + w / 2:g}" y="{y + h / 2 + 5:g}" font-size="14" fill="{color or "#333333"}" '
                            f'text-anchor="middle">{esc(ph)}</text>')
                else:
                    out += f'<text x="{x + 10}" y="{y + h / 2 + 5:g}" font-size="14" fill="#9aa0a6">{esc(ph)}</text>'
            if typ == "select":
                out += f'<path d="M{x + w - 20} {y + h / 2 - 2:g} l5 5 l5 -5" fill="none" stroke="#888" stroke-width="1.5"/>'
            return out
        if k == "t":
            s, size, bold, color, lines, tag, align = e[5:12]
            if self.masking:
                s, n = mask(s, tag)
                self.masked += n
            n = max(1, lines or 1)
            rows = wrap(s, size, w) if n > 1 else [s]
            if n > 1 and len(rows) > n:   # 估算字寬偏寬時，合併成實際行數
                rows = wrap(s, size, w * len(rows) / n)
            lh = h / max(n, len(rows))
            anchor = {"c": "middle", "r": "end"}.get(align or "", "")
            tx = x + w / 2 if anchor == "middle" else (x + w if anchor == "end" else x)
            out = []
            for i, row in enumerate(rows):
                by = y + lh * i + lh / 2 + size * 0.36
                out.append(f'<text x="{tx:g}" y="{by:.1f}" font-size="{size}"' + (' font-weight="700"' if bold else "")
                           + f' fill="{color or "#333333"}"' + (f' text-anchor="{anchor}"' if anchor else "") + f">{esc(row)}</text>")
            return "".join(out)
        return ""


def inside(e: list, box: list) -> bool:
    x, y, w, h = e[1:5]
    bx, by, bw, bh = box
    return x >= bx - 2 and y >= by - 2 and x + w <= bx + bw + 2 and y + h <= by + bh + 2


def ordered(cap: dict) -> list:
    """依瀏覽器的上下層排序（cap["z"]：每項一串數字，逐位比較、小的先畫；相同時照網頁順序）。舊的擷取資料沒有 z，照原順序。"""
    els, z = cap["els"], cap.get("z")
    if not z or len(z) != len(els):
        return els
    return [els[i] for i in sorted(range(len(els)), key=lambda i: z[i])]


def fragment(cap: dict, box: list, painter: Painter) -> str:
    """共用區塊的內容：以區塊左上角為原點（y 平移），不含 <g>。"""
    return "\n".join(filter(None, (painter.draw(e, dy=box[1]) for e in ordered(cap) if inside(e, box))))


def nav_block(key: str, inner: str) -> str:
    """與 nav.py captured 樣式產生的區塊完全相同。"""
    return f'<g data-nav="{key}">\n{inner}\n</g>'


def render_page(cap: dict, title: str, source: str, painter: Painter, shared: list[tuple[str, list, str]],
                vw: int = 1440) -> str:
    """shared：[(key, 區塊方框, 片段內容)]，片段由呼叫端讀自 screens/_shared/ 以確保全站一致。"""
    H = int(min(cap["size"][1], 12000))
    body = []
    for e in ordered(cap):
        if any(inside(e, box) for _, box, _ in shared):
            continue
        if e[2] > H:
            continue
        body.append(painter.draw(e))
    parts = [f'<rect width="{vw}" height="{H}" fill="{cap.get("bodyBg") or "#ffffff"}"/>',
             '<g id="content">', *filter(None, body), "</g>"]
    for key, box, inner in shared:
        parts.append(f'<g transform="translate(0,{box[1]})">{nav_block(key, inner)}</g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw}" height="{H}" viewBox="0 0 {vw} {H}" font-family="{esc(FONT)}">\n'
            f"<title>{esc(title)}</title>\n<desc>{esc(source)}</desc>\n" + "\n".join(parts) + "\n</svg>\n")
