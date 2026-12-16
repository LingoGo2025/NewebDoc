#!/usr/bin/env python3
"""法規庫維護工具（維護者用；不花 AI token，直接用 Python 讀全國法規資料庫）。

用法：
  python3 tools/law_lib.py search <關鍵字>              # 查法規名稱、代碼（pcode）、日期，標出已廢止
  python3 tools/law_lib.py fetch <pcode> [--out <資料夾>] # 全部條文存成文字檔（給維護者 grep），只印摘要
  python3 tools/law_lib.py article <pcode> <條號…>        # 印出指定條文（例如 8 19 20-1）
  python3 tools/law_lib.py check                          # 法規庫每張卡的修正日期和線上比對，有修法或廢止就提醒
  python3 tools/law_lib.py validate                       # 檢查法規庫卡片格式
  python3 tools/law_lib.py list                           # 列出法規庫
  python3 tools/law_lib.py sort                           # 卡片依組別、名稱重新排序，並更新入門頁的法規庫清單（新增卡片後執行）
  python3 tools/law_lib.py page                           # 只更新入門頁（index.html）的法規庫清單
  python3 tools/law_lib.py promote <專案資料夾> <法規名稱> --group <組別>   # 把專案的本案法規（法規/專案法規庫.json）收進工具組法規庫

法規庫在 plugin 的 法規庫/法規庫.json（所有卡片在同一個檔案，格式見 法規庫/README.md）。
全國法規資料庫以外，check 也能比對財政部主管法規共用系統（law-out.mof.gov.tw）的修正日期。專案用 scripts/law_match.py 比對。
"""
from __future__ import annotations

import datetime
import html as htmllib
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "engine" / "scripts"))
from law_fetch import (BASE, GROUPS, KINDS, TAGS, TODAY, UA, get, law_page, mof_page, roc_to_iso, search,  # noqa: E402,F401
                       validate_card, _text)
LIB = KIT / "法規庫"
LIB_FILE = LIB / "法規庫.json"   # 所有卡片在同一個檔案（GitHub 網頁上傳有檔案數上限）

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

def cards() -> list[tuple[str, dict]]:
    """[(卡片名稱, 卡片)]，依 GROUPS 與名稱排序。"""
    data = json.loads(LIB_FILE.read_text(encoding="utf-8"))
    return [(c["name"], c) for c in data["laws"]]


def save(laws: list[dict]) -> None:
    """依組別、名稱排序後寫回法規庫.json（維護者改完卡片可用 validate 檢查）。"""
    laws = sorted(laws, key=lambda c: (GROUPS.index(c["group"]) if c["group"] in GROUPS else 99, c["name"]))
    data = {"_說明": "法規庫：所有專案共用的內建法規卡片（格式見同資料夾 README.md）。專案用 scripts/law_match.py 比對；"
                    "維護用 tools/law_lib.py。內容是 AI 初步研究，不是法律意見。",
            "laws": laws}
    LIB_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


PAGE = KIT / "index.html"   # 入門頁：<!-- [laws] --> … <!-- [/laws] --> 之間由 page_block() 產生


def page_block() -> str:
    """入門頁的法規庫區塊：各組法規名稱（標籤），與「完整清單」燈箱裡的表格。"""
    esc = htmllib.escape
    laws = [c for _, c in cards()]
    groups = [g for g in GROUPS if any(c["group"] == g for c in laws)] + \
             sorted({c["group"] for c in laws} - set(GROUPS))
    short = {"法律": "法律", "法規命令": "命令", "行政規則": "規則", "作業規範": "規範"}
    out = ['<div class="lawgroups">']
    for g in groups:
        items = sorted((c for c in laws if c["group"] == g),   # 法律在前，再來命令、規則、規範
                       key=lambda c: (KINDS.index(c["kind"]) if c["kind"] in KINDS else 9, len(c["name"])))
        rows = "".join(f'<li title="{esc(c["name"])}"><span class="lawname">{esc(c["name"])}</span>'
                       f'<span class="lawkind">{esc(short.get(c["kind"], c["kind"]))}</span></li>' for c in items)
        out.append(f'<div class="lawgroup"><div class="lawgroup-head"><h3>{esc(g)}</h3><span>{len(items)} 部</span></div>'
                   f'<ul class="lawlist">{rows}</ul></div>')
    out.append("</div>")
    rows = []
    for c in laws:
        src = (f'<a href="{esc(c["url"])}" target="_blank" rel="noopener">查看</a>' if c.get("url") else "使用者提供")
        rows.append(f"<tr><td>{esc(c['group'])}</td><td>{esc(c['name'])}</td><td>{esc(c['kind'])}</td>"
                    f"<td>{esc(c.get('amended') or '—')}</td><td>{len(c['requirements'])}</td><td>{src}</td></tr>")
    out.append('<dialog class="lb" id="dlg-laws" aria-labelledby="dlg-laws-title"><div class="lb-head">'
               f'<h2 id="dlg-laws-title">內建法規庫（{len(laws)} 部）</h2><button type="button" class="lb-close" aria-label="關閉">×</button></div>'
               '<div class="lb-body"><p>AI 做法規可行性初查與功能比對時直接使用這些卡片，不上網查。內容是 AI 依官方來源整理的初步研究，不是法律意見；'
               '修正日期由維護工具定期和官方網站比對。</p><div class="tablewrap"><table><thead><tr><th>組別</th><th>法規</th><th>類別</th>'
               '<th>修正日期</th><th>設計要求</th><th>來源</th></tr></thead><tbody>' + "".join(rows) + "</tbody></table></div></div></dialog>")
    return "\n".join(out)


def update_page() -> bool:
    """改寫入門頁的法規庫區塊；有變更回傳 True。"""
    if not PAGE.exists():
        return False
    html = PAGE.read_text(encoding="utf-8")
    new, n = re.subn(r"(<!-- \[laws\] -->).*?(<!-- \[/laws\] -->)",
                     lambda m: m.group(1) + "\n" + page_block() + "\n" + m.group(2), html, flags=re.S)
    if n and new != html:
        PAGE.write_text(new, encoding="utf-8")
        return True
    return False


def validate() -> int:
    errs = 0
    ids = set()
    names = [n for n, _ in cards()]
    for n in {n for n in names if names.count(n) > 1}:
        errs += 1
        print(f"✗ 法規名稱重複：{n}")
    for p, c in cards():
        for e in validate_card(c, ids):
            errs += 1
            print(f"✗ {p}：{e}")
    if PAGE.exists() and page_block() not in PAGE.read_text(encoding="utf-8"):
        print("! 入門頁的法規庫清單不是最新 → python3 tools/law_lib.py page")
    print(f"{'OK｜' if not errs else ''}法規庫 {len(cards())} 部：錯誤 {errs}")
    return 1 if errs else 0


def main() -> int:
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return 2
    cmd = a[0]
    if cmd == "search" and len(a) > 1:
        for r in search(" ".join(a[1:])):
            print(f"{r['pcode']}｜{r['name']}｜{r['date']}{'｜已廢止' if r['abolished'] else ''}")
        return 0
    if cmd == "fetch" and len(a) > 1:
        info = law_page(a[1])
        out = Path(a[a.index("--out") + 1]) if "--out" in a else Path(".")
        out.mkdir(parents=True, exist_ok=True)
        f = out / f"{a[1]}_{info['name']}.txt"
        f.write_text("\n\n".join(f"第 {k} 條\n{v}" for k, v in info["articles"].items()), encoding="utf-8")
        print(f"{info['name']}｜{info['date_kind']} {info['amended']}｜{info['category']}｜{len(info['articles'])} 條"
              f"{'｜已廢止' if info['abolished'] else ''}｜{f}")
        return 0
    if cmd == "article" and len(a) > 2:
        info = law_page(a[1])
        print(f"{info['name']}（{info['date_kind']} {info['amended']}）")
        for no in a[2:]:
            print(f"\n第 {no} 條\n{info['articles'].get(no, '（找不到這一條）')}")
        return 0
    if cmd == "promote" and len(a) > 2:
        proj = Path(a[1]).resolve() / "法規" / "專案法規庫.json"
        group = a[a.index("--group") + 1] if "--group" in a else ""
        name = " ".join(x for x in a[2:] if not x.startswith("--") and x != group)
        if not proj.exists():
            print(f"錯誤｜找不到 {proj}")
            return 1
        card = next((c for c in json.loads(proj.read_text(encoding="utf-8")).get("laws", []) if c["name"] == name), None)
        if not card:
            print(f"錯誤｜專案法規庫沒有「{name}」")
            return 1
        if group not in GROUPS:
            print(f"錯誤｜用 --group 指定工具組的組別：{'、'.join(GROUPS)}")
            return 1
        card = {k: v for k, v in card.items() if k != "origin"}
        card["group"] = group
        laws = [c for _, c in cards() if c["name"] != name]
        ids = {q["id"] for c in laws for q in c.get("requirements", [])}
        errs = validate_card(card, ids, GROUPS)
        if errs:
            print("✗ " + "；".join(errs))
            return 1
        save(laws + [card])
        update_page()
        print(f"已收進工具組法規庫｜{name}（{group}）→ 在 CHANGELOG.md 寫一行，release_kit.py 發版；原專案保留本案卡片（同名時以本案為準），可用 law_add.py remove 改用工具組的")
        return 0
    if cmd == "check":
        changed = 0
        for p, c in cards():
            if c.get("pcode"):
                info = law_page(c["pcode"])
            elif "law-out.mof.gov.tw" in c.get("url", ""):
                info = mof_page(c["url"])
            else:
                print(f"略過｜{c['name']}：沒有可自動比對的官方網頁（{c.get('source', '')}），請人工確認")
                continue
            if info["abolished"]:
                changed += 1
                print(f"✗ {c['name']}：線上顯示已廢止")
            elif info["amended"] != c.get("amended"):
                changed += 1
                print(f"! {c['name']}：線上 {info['date_kind']} {info['amended']}，法規庫記錄 {c.get('amended')} → 重看卡片條文後更新 amended、checked")
        print(f"法規庫 {len(cards())} 部：{changed} 部需要更新")
        return 1 if changed else 0
    if cmd == "validate":
        return validate()
    if cmd == "sort":
        save([c for _, c in cards()])
        print(f"已排序｜法規庫 {len(cards())} 部" + ("；入門頁法規庫清單已更新" if update_page() else ""))
        return 0
    if cmd == "page":
        print("已更新入門頁法規庫清單" if update_page() else "入門頁法規庫清單已是最新")
        return 0
    if cmd == "list":
        for p, c in cards():
            print(f"{c.get('group')}｜{c['name']}｜{len(c.get('requirements', []))} 條要求｜{'、'.join(c.get('tags', []))}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
