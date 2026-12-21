#!/usr/bin/env python3
"""在指定頁面儲存標有「AI 代填」的提案，供使用者在燈箱審閱。

  python3 scripts/propose.py note A02 "補充的內容"
  python3 scripts/propose.py design A02 /暫存/提案.svg --title "提案名稱" --description "調整方向"

design 支援 SVG／PNG。兩種寫入都只建立提案，正式處理見 規範/修改專案.md。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from _common import ANY_ID, ROOT, screen_files
from fill_apply import designer_block, docs, one_line, write
from fill_history import lock

ASSETS = ROOT / "assets"
NOTES = ASSETS / "ai_note_proposals.js"
PREFIX = "window.AI_NOTE_PROPOSALS="


def load_notes() -> dict:
    if not NOTES.exists():
        return {}
    content = NOTES.read_text(encoding="utf-8").strip()
    if not content.startswith(PREFIX) or not content.endswith(";"):
        raise ValueError(f"讀不到 {NOTES.name} 的資料")
    items = json.loads(content[len(PREFIX):-1])
    if not isinstance(items, dict) or not all(isinstance(rows, list) for rows in items.values()):
        raise ValueError(f"{NOTES.name} 的資料格式有誤")
    return items


def note(page: str, text: str, record_id: str, created: str) -> None:
    text = one_line(text)
    if not text:
        raise ValueError("請填寫補充內容")
    with lock():
        items = load_notes()
        items.setdefault(page, []).append({"id": record_id, "text": text, "created": created})
        payload = json.dumps(items, ensure_ascii=False).replace("<", "\\u003c")
        ASSETS.mkdir(exist_ok=True)
        write(NOTES, PREFIX + payload + ";\n")


def design(page: str, path: Path, title: str, description: str, record_id: str, created: str) -> None:
    title, description = one_line(title), description.strip()
    if not title or len(title) > 80 or len(description) > 2000:
        raise ValueError("請填寫設計稿名稱（最多 80 字），說明最多 2000 字")
    kind = path.suffix.lower().lstrip(".")
    limits = {"svg": 10 << 20, "png": 64 << 20}
    if kind not in limits:
        raise ValueError("請提供 SVG 或 PNG 設計稿")
    with path.open("rb") as file:
        data = file.read(limits[kind] + 1)
    if len(data) > limits[kind]:
        raise ValueError(f"{kind.upper()} 設計稿超過大小上限")
    if kind == "svg":
        if b"<!DOCTYPE" in data or ET.fromstring(data).tag != "{http://www.w3.org/2000/svg}svg":
            raise ValueError("請提供有效的 SVG")
    elif len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("請提供有效的 PNG")

    folder = ASSETS / ".designs" / page
    incoming = folder / ".ai_proposals"
    incoming.mkdir(parents=True, exist_ok=True)
    image = folder / f"{record_id}.{kind}"
    record = {"id": record_id, "title": title, "description": description, "format": kind, "created": created}
    file = image.open("xb")
    try:
        with file:
            file.write(data)
        # 寫完圖片才公布提案，App 會把它加入既有設計稿清單。
        write(incoming / f"{record_id}.json", json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        image.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    kinds = parser.add_subparsers(dest="kind", required=True)
    supplement = kinds.add_parser("note", help="新增待審閱的設計者補充")
    supplement.add_argument("page")
    supplement.add_argument("text")
    drawing = kinds.add_parser("design", help="新增待審閱的設計稿")
    drawing.add_argument("page")
    drawing.add_argument("image", type=Path)
    drawing.add_argument("--title", required=True)
    drawing.add_argument("--description", default="")
    args = parser.parse_args()

    try:
        if not re.fullmatch(ANY_ID, args.page) or not designer_block(docs()["spec"], args.page):
            raise ValueError(f"規格找不到頁面 {args.page}")
        record_id = uuid.uuid4().hex
        created = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        if args.kind == "note":
            note(args.page, args.text, record_id, created)
            tab = "設計者補充"
        else:
            if not re.fullmatch(r"[A-Z][A-Z0-9_-]{0,31}", args.page) or args.page not in screen_files() or re.match(r"API\d", args.page):
                raise ValueError(f"{args.page} 沒有可供預覽的設計稿頁籤")
            design(args.page, args.image.expanduser(), args.title, args.description, record_id, created)
            tab = "設計稿"
        print(f"已儲存｜{args.page}｜{tab}｜AI 代填・待審閱｜{record_id}")
        return 0
    except (OSError, ValueError, ET.ParseError) as exc:
        print(f"錯誤｜無法儲存提案：{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
