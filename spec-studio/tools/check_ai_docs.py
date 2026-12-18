#!/usr/bin/env python3
"""檢查維護工作區的 AI 入口大小與同步狀態。

SA_Skill 的 AGENTS.md、CLAUDE.md、GEMINI.md 為跨平台實體副本（不使用 symlink），
因此在發版時檢查三份內容一致且容量有餘裕。一般安裝位置沒有維護者入口檔時略過。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SOFT_LIMIT = 8 * 1024
HARD_LIMIT = 16 * 1024
ENTRY_NAMES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")


def main() -> int:
    ap = argparse.ArgumentParser(description="檢查 AI 入口檔的容量與同步狀態")
    ap.add_argument("--workspace", type=Path, help="維護工作區根目錄；預設為工具組的上兩層")
    args = ap.parse_args()
    root = (args.workspace or Path(__file__).resolve().parents[2]).expanduser().resolve()
    present = [root / name for name in ENTRY_NAMES if (root / name).is_file()]
    if not present:
        print(f"略過｜{root} 沒有維護者 AI 入口檔")
        return 0

    failed = False
    warned = False
    print(f"AI 入口文件｜{root}")
    for path in present:
        size = path.stat().st_size
        if size >= HARD_LIMIT:
            print(f"錯誤｜{path.name} {size} bytes，達 16 KiB 安全上限；拆到對應文件並留下結論與連結")
            failed = True
        elif size >= SOFT_LIMIT:
            print(f"提醒｜{path.name} {size} bytes，超過 8 KiB 建議值；確認沒有塞入可拆分的細節")
            warned = True
        else:
            print(f"OK｜{path.name} {size} bytes")

    if len(present) > 1:
        canonical = present[0].read_bytes()
        different = [p.name for p in present[1:] if p.read_bytes() != canonical]
        if different:
            print(f"錯誤｜AI 入口副本不一致：{present[0].name} 與 {', '.join(different)}")
            failed = True
        else:
            print("OK｜AI 入口副本內容一致")
    if failed:
        return 1
    if warned:
        print("提醒｜發版前請依 維護協作.md 的路由表拆分超長內容")
    return 0


if __name__ == "__main__":
    sys.exit(main())
