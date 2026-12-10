"""網站重建：把擷取的版面資料（rebuild_extract.js 的結果）畫成接近現況版面的 SVG。

由 rebuild.py build 呼叫，不單獨執行。產生的 SVG 之後一律局部修改，不重畫覆蓋。
共用區塊（頁首、側欄、頁尾）畫成 <g data-nav="key"> 片段，內容不含 <g>，由 nav.py 的「captured」樣式維護。
"""
from __future__ import annotations

import re
import unicodedata
from xml.sax.saxutils import escape as _esc

import svg_images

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
    def __init__(self, vw: int, images: dict[str, str], masking: bool = True, crops: dict[int, tuple] | None = None):
        self.vw = vw
        self.images = images          # 圖片網址 → data URI（舊的擷取資料：只有小圖）
        self.crops = crops or {}      # id(元素) → (data URI, x, y, w, h)：瀏覽器截圖裁下的實際畫面
        self.masking = masking
        self.masked = 0
        self.defs: dict[str, str] = {}   # 圖片資料，寫在 SVG 檔尾（svg_images.MARK 之後）
        self.filters: set[str] = set()   # 已定義的陰影濾鏡

    def image(self, x: float, y: float, w: float, h: float, uri: str, fit: bool = False) -> str:
        iid = svg_images.image_id(uri, w, h)
        self.defs.setdefault(iid, svg_images.def_line(iid, w, h, uri, fit))
        return f'<use href="#{iid}" x="{x:g}" y="{y:g}"/>'

    def shadow(self, sh: list, out: list[str]) -> str:
        """陰影濾鏡：第一次用到時就地定義（<defs> 很短，不影響讀檔）。"""
        dx, dyy, blur, color, op = sh
        fid = f"sh-{dx:g}-{dyy:g}-{blur:g}-{color.lstrip('#')}-{op:g}".replace(".", "_")
        if fid not in self.filters:
            self.filters.add(fid)
            out.append(f'<defs><filter id="{fid}" x="-25%" y="-25%" width="150%" height="150%"><feDropShadow dx="{dx:g}" dy="{dyy:g}" '
                       f'stdDeviation="{blur / 2:g}" flood-color="{color}" flood-opacity="{op:g}"/></filter></defs>')
        return fid

    def crop(self, e: list, dy: int) -> str:
        c = self.crops.get(id(e))
        return self.image(c[1], c[2] - dy, c[3], c[4], c[0]) if c else ""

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
            op = e[11] if len(e) > 11 else 1   # 背景色透明度（半透明遮罩）
            brd = e[12] if len(e) > 12 else None   # 框線：四邊一致 [寬, 虛線]；不一致 [[邊, 寬, 色, 虛線], …]
            sh = e[13] if len(e) > 13 else None    # 陰影 [dx, dy, 模糊, 色, 透明度]
            out = []
            shot = self.crop(e, dy)
            fill = None if shot else (last_color(src) if bimg == "grad" else bg)
            r = min(rad, h / 2, w / 2)
            rx = f' rx="{r:g}"' if r else ""
            if sh and (fill or shot) and (not fill or op >= 1):
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}"{rx} fill="{fill or "#ffffff"}" filter="url(#{self.shadow(sh, out)})"/>')
            if shot:
                out.append(shot)
            uniform = bool(bc) and not (brd and isinstance(brd[0], list))
            sw, dash = (brd[0], brd[1]) if uniform and brd else (1, 0)
            if fill or uniform:
                inset = sw / 2 if uniform and sw > 1 else 0
                out.append(f'<rect x="{x + inset:g}" y="{y + inset:g}" width="{max(w - 2 * inset, 0):g}" height="{max(h - 2 * inset, 0):g}"{rx}'
                           + f' fill="{fill or "none"}"' + (f' fill-opacity="{op:g}"' if fill and op < 1 else "")
                           + (f' stroke="{bc}"' + (f' stroke-width="{sw:g}"' if sw != 1 else "") + dash_attr(dash, sw) if uniform else "") + "/>")
            if brd and isinstance(brd[0], list):
                out.extend(side_line(x, y, w, h, *b) for b in brd)
            if bbc:
                out.append(f'<rect x="{x}" y="{y + h - 1}" width="{w}" height="1" fill="{bbc}"/>')
            if bimg == "img" and not shot:
                uri = self.images.get(src)
                if uri:
                    out.append(self.image(x, y, w, h, uri, fit=True))
                elif w * h >= 2500:
                    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#e9edf2" opacity="0.85"/>'
                               f'<text x="{x + 12}" y="{y + 22}" font-size="12" fill="#8a96a3">背景圖</text>')
            return "".join(out)
        if k == "i":
            shot = self.crop(e, dy)
            if shot:
                return shot
            alt, src = e[5], e[6]
            uri = self.images.get(src)
            if uri:
                return self.image(x, y, w, h, uri, fit=True)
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
            shot = self.crop(e, dy)
            if shot:
                return shot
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
            under = e[12] if len(e) > 12 else 0
            weight = 700 if bold == 1 else (bold if bold else 0)   # 0 一般、1 粗體、其他照實際字重（500、600）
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
                out.append(f'<text x="{tx:g}" y="{by:.1f}" font-size="{size}"' + (f' font-weight="{weight}"' if weight else "")
                           + (' text-decoration="underline"' if under else "")
                           + f' fill="{color or "#333333"}"' + (f' text-anchor="{anchor}"' if anchor else "") + f">{esc(row)}</text>")
            return "".join(out)
        return ""


def dash_attr(dash: int, width: float = 1) -> str:
    if dash == 1:
        return f' stroke-dasharray="{4 * width:g} {3 * width:g}"'
    if dash == 2:
        return f' stroke-dasharray="{width:g} {2 * width:g}" stroke-linecap="round"'
    return ""


def side_line(x: float, y: float, w: float, h: float, side: str, width: float, color: str, dash: int) -> str:
    """單邊框線（四邊不一致時）。實線畫成細長矩形，虛線、點線畫成線段。"""
    if not dash:
        box = {"t": (x, y, w, width), "b": (x, y + h - width, w, width), "l": (x, y, width, h), "r": (x + w - width, y, width, h)}[side]
        return f'<rect x="{box[0]:g}" y="{box[1]:g}" width="{box[2]:g}" height="{box[3]:g}" fill="{color}"/>'
    m = width / 2
    x1, y1, x2, y2 = {"t": (x, y + m, x + w, y + m), "b": (x, y + h - m, x + w, y + h - m),
                      "l": (x + m, y, x + m, y + h), "r": (x + w - m, y, x + w - m, y + h)}[side]
    return (f'<line x1="{x1:g}" y1="{y1:g}" x2="{x2:g}" y2="{y2:g}" stroke="{color}" stroke-width="{width:g}"'
            + dash_attr(dash, width) + "/>")


def inside(e: list, box: list) -> bool:
    x, y, w, h = e[1:5]
    bx, by, bw, bh = box
    return x >= bx - 2 and y >= by - 2 and x + w <= bx + bw + 2 and y + h <= by + bh + 2


def ordered(cap: dict) -> list:
    """依瀏覽器的上下層排序（cap["z"]：每項一串數字，逐位比較、小的先畫；同一層再依 cap["ph"] 先畫區塊底色、後畫文字與圖片；相同時照網頁順序）。舊的擷取資料沒有 z，照原順序。"""
    els, z, ph = cap["els"], cap.get("z"), cap.get("ph")
    if not z or len(z) != len(els):
        return els
    if not ph or len(ph) != len(els):   # 繪製階段（同一層先畫區塊底色、再畫文字與圖片）；舊資料沒有就照網頁順序
        ph = [0] * len(els)
    return [els[i] for i in sorted(range(len(els)), key=lambda i: (z[i], ph[i]))]


def fragment(cap: dict, box: list, painter: Painter) -> str:
    """共用區塊的內容：以區塊左上角為原點（y 平移），不含 <g>。"""
    return "\n".join(filter(None, (painter.draw(e, dy=box[1]) for e in ordered(cap) if inside(e, box))))


def nav_block(key: str, inner: str) -> str:
    """與 nav.py captured 樣式產生的區塊完全相同。"""
    return f'<g data-nav="{key}">\n{inner}\n</g>'


def render_page(cap: dict, title: str, source: str, painter: Painter, shared: list[tuple[str, list, str]],
                vw: int = 1440, shared_defs: dict[str, str] | None = None) -> str:
    """shared：[(key, 區塊方框, 片段內容)]，片段由呼叫端讀自 screens/_shared/ 以確保全站一致；
    shared_defs：共用區塊外觀檔裡的圖片資料（片段只放參照）。圖片資料一律寫在檔尾。"""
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
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{vw}" height="{H}" viewBox="0 0 {vw} {H}" font-family="{esc(FONT)}">\n'
           f"<title>{esc(title)}</title>\n<desc>{esc(source)}</desc>\n" + "\n".join(parts) + "\n</svg>\n")
    return svg_images.finalize(svg, {**(shared_defs or {}), **painter.defs})
