"""SVG 裡的嵌入圖片：圖片資料（base64）集中放在檔尾的 <defs>，內文只用 <use href="#im-…"> 參照。

這樣 AI 局部讀取、修改版面與文字時不會讀到幾萬字的圖片資料；檔尾那一段以 MARK 註解開頭，不用讀。
網站重建（trace_svg.py）產生頁面時寫入；nav.py 更新共用區塊後、rebuild.py 寫共用區塊外觀檔時也用這裡的函式整理。
svg_bundle.py 打包給 index.html 燈箱時，把圖片資料換成 screens/_img/ 的圖檔路徑，不重複打包。
"""
from __future__ import annotations

import hashlib
import re

MARK = "<!-- 以下是嵌入的圖片資料（base64），不用讀：版面與文字都在上方 -->"
DEF_RE = re.compile(r'<image id="(im-[\w-]+)"[^>]*/>')
REF_RE = re.compile(r'href="#(im-[\w-]+)"')


def image_id(uri: str, w: float, h: float) -> str:
    return f"im-{hashlib.sha1(uri.encode('ascii', 'ignore')).hexdigest()[:12]}-{w:g}x{h:g}"


def def_line(iid: str, w: float, h: float, uri: str, fit: bool = False) -> str:
    return (f'<image id="{iid}" width="{w:g}" height="{h:g}"' + (' preserveAspectRatio="xMidYMid meet"' if fit else "")
            + f' href="{uri}"/>')


def split(text: str) -> tuple[str, dict[str, str]]:
    """（MARK 之前的內容, {id: <image …/>}）。沒有 MARK 時整份都是內容。"""
    i = text.find("\n" + MARK)
    if i < 0:
        return text, {}
    return text[:i], {m.group(1): m.group(0) for m in DEF_RE.finditer(text[i:])}


def refs(text: str) -> list[str]:
    return list(dict.fromkeys(REF_RE.findall(text)))


def defs_block(ids: list[str], defs: dict[str, str]) -> str:
    lines = [defs[i] for i in ids if i in defs]
    return ("\n" + MARK + "\n<defs>\n" + "\n".join(lines) + "\n</defs>") if lines else ""


def finalize(svg: str, extra: dict[str, str] | None = None) -> str:
    """整理一份完整 SVG：只留內文有參照的圖片，依參照順序寫在 </svg> 之前。沒有參照也沒有圖片區時原樣回傳。"""
    if "#im-" not in svg and MARK not in svg:
        return svg
    body, own = split(svg)
    body = body.rstrip()
    if body.endswith("</svg>"):
        body = body[: -len("</svg>")].rstrip()
    defs = {**(extra or {}), **own}
    return body + defs_block(refs(body), defs) + "\n</svg>\n"


def missing(svg: str, extra: dict[str, str] | None = None) -> list[str]:
    """內文參照了、但檔尾與 extra 都沒有資料的圖片 id（檢查用）。"""
    body, own = split(svg)
    return [i for i in refs(body) if i not in own and i not in (extra or {})]


# ---------- 打包（svg_bundle.py）：圖片資料換成 screens/_img/ 的圖檔 ----------

DATA_RE = re.compile(r'href="data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=]+)"')
EXT = {"png": "png", "jpeg": "jpg", "gif": "gif", "webp": "webp"}
MIN_EXTERNAL = 3000   # 這個長度以上的圖片資料才換成圖檔（小圖示留在原處）


def externalize(svg: str, folder: str) -> tuple[str, dict[str, str]]:
    """把較大的 data URI 換成 <folder>/<雜湊>.<副檔名>；回傳（新內容, {檔名: base64}）。"""
    files: dict[str, str] = {}

    def sub(m: re.Match) -> str:
        if len(m.group(2)) < MIN_EXTERNAL:
            return m.group(0)
        name = hashlib.sha1(m.group(2).encode("ascii")).hexdigest()[:16] + "." + EXT[m.group(1)]
        files[name] = m.group(2)
        return f'href="{folder}/{name}"'

    return DATA_RE.sub(sub, svg), files
