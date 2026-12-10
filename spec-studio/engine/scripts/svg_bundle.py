#!/usr/bin/env python3
"""把 screens/*.svg、screens/mobile/*.svg（手機版）、screens/states/*.svg（頁籤狀態圖）、flows/*.svg 與 architecture/*.svg 原始碼打包成 assets/svg_sources.js。

index.html 以 <script src> 載入這份檔案，燈箱就能把 SVG 內嵌進頁面、選取與複製文字；
直接雙擊開檔（file://）時瀏覽器會擋 fetch，但不會擋 <script src>。
SVG 裡較大的嵌入圖片（網站重建截下的實際畫面）不重複打包：寫成 screens/_img/ 的圖檔，打包內容改用路徑參照
（燈箱把 SVG 內嵌進 index.html，相對路徑以 index.html 為準）；不再用到的圖檔一併刪除。

用法：
  python3 scripts/svg_bundle.py          # 重新產生 assets/svg_sources.js
  python3 scripts/svg_bundle.py --check  # 只檢查是否過期（check.py 也會呼叫）

任何頁面、流程或架構圖 SVG 有改動（含 plantuml 重新渲染、nav.py 更新選單）後都要重跑。
"""
from __future__ import annotations

import base64
import json
import sys

import svg_images
from _common import ARCH, FLOWS, ROOT

SCREENS = ROOT / "screens"
OUTPUT = ROOT / "assets" / "svg_sources.js"
IMG_DIR = SCREENS / "_img"
HEADER = "// 由 scripts/svg_bundle.py 產生，請勿手動編輯；SVG 改動後重新執行。\n"


def build_all() -> tuple[str, dict[str, str]]:
    """（打包內容, {screens/_img 檔名: base64}）。"""
    files = (sorted(SCREENS.glob("*.svg")) + sorted((SCREENS / "mobile").glob("*.svg")) + sorted((SCREENS / "states").glob("*.svg"))
             + sorted(FLOWS.glob("*.svg"))
             + sorted(ARCH.glob("*.svg")))
    data, images = {}, {}
    for p in files:
        text, found = svg_images.externalize(p.read_text(encoding="utf-8"), IMG_DIR.relative_to(ROOT).as_posix())
        data[p.relative_to(ROOT).as_posix()] = text
        images.update(found)
    body = json.dumps(data, ensure_ascii=False, indent=0, separators=(",", ":"))
    # 避免 SVG 內容裡的 </script> 之類字串影響載入
    body = body.replace("</", "<\\/")
    return HEADER + "window.SVG_SOURCES=" + body + ";\n", images


def build() -> str:
    return build_all()[0]


def is_stale() -> bool:
    content, images = build_all()
    if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
        return True
    have = {f.name for f in IMG_DIR.glob("*")} if IMG_DIR.exists() else set()
    return have != set(images)


def write_images(images: dict[str, str]) -> None:
    if images:
        IMG_DIR.mkdir(parents=True, exist_ok=True)
    for name, b64 in images.items():
        f = IMG_DIR / name
        if not f.exists():
            f.write_bytes(base64.b64decode(b64))
    if IMG_DIR.exists():
        for f in IMG_DIR.glob("*"):
            if f.name not in images:
                f.unlink()
        if not any(IMG_DIR.iterdir()):
            IMG_DIR.rmdir()


def main() -> int:
    if "--check" in sys.argv:
        if is_stale():
            print("✗ assets/svg_sources.js 已過期，請執行 python3 scripts/svg_bundle.py")
            return 1
        print("OK｜assets/svg_sources.js 與 SVG 一致")
        return 0
    content, images = build_all()
    write_images(images)
    OUTPUT.write_text(content, encoding="utf-8")
    print(f"已更新 {OUTPUT.relative_to(ROOT)}（{len(content.encode('utf-8')) // 1024} KB）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
