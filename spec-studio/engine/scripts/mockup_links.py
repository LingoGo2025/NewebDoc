#!/usr/bin/env python3
"""逐頁盤點示意圖連結。只讀來源資料，修正後用 sync.py 重產。"""
from __future__ import annotations

import argparse
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from _common import API_RE, PAGE_ID, ROOT, mobile_files, screen_files, sitemap_tree, state_files
from dev_notes import LINK_VERB, _clean_label, hotspots_data, links_data, parse

NAVIGATION = re.compile(rf"{LINK_VERB}|\b{PAGE_ID}\b|待確認")


def unresolved_buttons(note: dict, documented: set[str]) -> list[str]:
    """找出 SA 按鈕表中未能轉成連結的導向候選。"""
    candidates = {}
    for section in (note.get("sa") or {}).get("sections", []):
        if not section["title"].startswith("明細｜按鈕與導向"):
            continue
        for block in section["blocks"]:
            if block["type"] != "table":
                continue
            for row in block["rows"]:
                if len(row) < 2 or "〔AI 補" in row[0] or not NAVIGATION.search(row[-1]):
                    continue
                for label in re.split(r"[／/、]", _clean_label(row[0])):
                    label = label.strip()
                    if label and label not in documented:
                        candidates[label] = None
    return list(candidates)


def inspect_svg(path: Path, links: list, spots: list, targets: set[str], variant: str) -> list[str]:
    try:
        svg = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as error:
        return [f"無法讀取 SVG（{error}）"]

    texts = ["".join(node.itertext()).strip() for node in svg.iter()
             if node.tag.rsplit("}", 1)[-1] == "text"]
    located = {s[5]: s[4] for s in spots if len(s) >= 6 and s[4] in targets}
    issues = []
    for number, spot in enumerate(spots, 1):
        if spot[4] not in targets:
            issues.append(f"第 {number} 個熱區的目標 {spot[4]} 沒有可開啟的示意圖")

    for label, target in links:
        exact = texts.count(label)
        matches = exact or sum(label in value for value in texts)
        if variant != "桌面" and not matches and label not in located:
            continue  # 版型及頁籤可能沒有這個按鈕。
        if target not in targets:
            issues.append(f"「{label}」指向 {target}，目標沒有可開啟的示意圖")
        elif label in located:
            if located[label] != target:
                issues.append(f"「{label}」的熱區指向 {located[label]}，連結資料指向 {target}")
        elif not matches:
            issues.append(f"「{label}」→ {target} 找不到對應文字或熱區")
        elif variant == "手機":
            issues.append(f"「{label}」→ {target} 缺少手機版熱區")
        elif matches > 1:
            issues.append(f"「{label}」→ {target} 對到多處文字，請確認點擊位置")
    return issues


def main() -> int:
    args = argparse.ArgumentParser(description=__doc__)
    args.parse_args()
    pages = dict.fromkeys(button.id for region in sitemap_tree() for node in region.nodes
                          for button in node.buttons if not API_RE.match(button.id))
    desktop, mobile, states = screen_files(), mobile_files(), state_files()
    targets = set(pages).intersection(desktop)
    notes = parse()
    links = links_data(notes)
    hotspots = hotspots_data()
    pending = 0
    images = 0
    for pid in pages:
        files = []
        if pid in desktop:
            files.append(("桌面", desktop[pid]))
        if pid in mobile:
            files.append(("手機", mobile[pid]))
        files.extend(("頁籤", path) for path in states.get(pid, []))
        print(f"{pid}（{len(files)} 張圖）")
        issues = []
        if pid not in desktop:
            issues.append("網站地圖中的頁面缺少桌面示意圖")
        page_links = links.get(pid, [])
        documented = {label for label, _ in page_links}
        for variant, path in files:
            images += 1
            relative = path.relative_to(ROOT).as_posix()
            spots = hotspots.get(relative, [])
            documented.update(s[5] for s in spots if len(s) >= 6 and s[4] in targets)
            findings = inspect_svg(path, page_links, spots, targets, variant)
            status = "、".join(findings) if findings else "已盤點"
            print(f"  {variant} {relative}｜{status}")
            pending += len(findings)
        for label in unresolved_buttons(notes.get(pid, {}), documented):
            issues.append(f"SA 按鈕「{label}」未產生點擊連結，請核對導向")
        for issue in issues:
            print(f"  待查｜{issue}")
        pending += len(issues)
        if files and not documented:
            print("  未記錄按鈕導向，請核對規格與示意圖是否有跨頁操作")

    print(f"共盤點 {len(pages)} 頁、{images} 張示意圖，{pending} 筆待查")
    print("→ 依「規範/mockup.md」的「逐頁補連結」核對規格與示意圖，修正後同步並重跑盤點。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
