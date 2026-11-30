#!/usr/bin/env python3
"""法規庫維護工具（維護者用；不花 AI token，直接用 Python 讀全國法規資料庫）。

用法：
  python3 tools/law_lib.py search <關鍵字>              # 查法規名稱、代碼（pcode）、日期，標出已廢止
  python3 tools/law_lib.py fetch <pcode> [--out <資料夾>] # 全部條文存成文字檔（給維護者 grep），只印摘要
  python3 tools/law_lib.py article <pcode> <條號…>        # 印出指定條文（例如 8 19 20-1）
  python3 tools/law_lib.py check                          # 法規庫每張卡的修正日期和線上比對，有修法或廢止就提醒
  python3 tools/law_lib.py validate                       # 檢查法規庫卡片格式
  python3 tools/law_lib.py list                           # 列出法規庫

法規庫在 plugin 的 法規庫/（每部法規一個 JSON，格式見 法規庫/README.md）。專案用 scripts/law_match.py 比對。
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
LIB = KIT / "法規庫"
BASE = "https://law.moj.gov.tw"
UA = {"User-Agent": "Mozilla/5.0 (spec-studio law_lib)"}
TODAY = datetime.date.today().isoformat()

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

TAGS = ["個資收集", "敏感資料", "身分驗證", "未成年", "金流收款", "代收代付", "儲值與點數", "退款", "發票收據",
        "捐款與勸募", "政治獻金", "線上交易", "行銷通知", "廣告與促銷", "電子簽署", "資料保存與刪除", "跨境",
        "資訊安全", "無障礙", "產業特許"]
KINDS = ["法律", "法規命令", "行政規則", "作業規範"]


def get(url: str) -> str:
    """讀網頁；連線被中斷時最多重試 3 次。"""
    import time
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            if i == 2:
                raise
            time.sleep(2 * (i + 1))
    return ""


def _text(s: str) -> str:
    return htmllib.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def roc_to_iso(s: str) -> str:
    m = re.search(r"民國\s*(\d+)\s*年\s*(\d+)\s*月\s*(\d+)\s*日", s)
    return f"{int(m.group(1)) + 1911:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""


def search(kw: str) -> list[dict]:
    page = get(f"{BASE}/Law/LawSearchResult.aspx?ty=ONEBAR&kw={urllib.parse.quote(kw)}")
    out = []
    for m in re.finditer(r'<td>\s*\d+\.</td>\s*<td>(.*?)</td>', page, re.S):
        cell = m.group(1)
        a = re.search(r'title="([^"]+)"[^>]*pcode=([A-Z0-9]+)', cell)
        if not a:
            continue
        out.append({"name": htmllib.unescape(a.group(1)), "pcode": a.group(2), "date": roc_to_iso(cell),
                    "abolished": "label-fei" in cell})
    return out


def law_page(pcode: str) -> dict:
    """法規全文頁 → 名稱、日期、是否廢止、條文 {條號: 內容}。"""
    page = get(f"{BASE}/LawClass/LawAll.aspx?pcode={pcode}")
    flat = re.sub(r"\s+", " ", _text(re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)))
    name = re.search(r"法規名稱：\s*(\S+)", flat)
    cat = re.search(r"法規類別：\s*(\S+\s*＞\s*\S+(?:\s*＞\s*\S+)?)", flat)
    date = re.search(r"(修正日期|公發布日|發布日期)：\s*(民國\s*\d+\s*年\s*\d+\s*月\s*\d+\s*日)", flat)
    arts = {}
    for m in re.finditer(r'<div class="col-no">.*?name="([^"]+)"[^>]*>(.*?)</a>.*?<div class="law-article">(.*?)</div>\s*</div>',
                         page, re.S):
        no = _text(m.group(2)).replace("第", "").replace("條", "").strip()
        lines = [_text(x) for x in re.findall(r"<div class=\"line-[^\"]+\">(.*?)(?=</div>|<div|$)", m.group(3), re.S)]
        arts[no] = "\n".join(x for x in lines if x)
    return {"name": name.group(1) if name else "", "amended": roc_to_iso(date.group(2)) if date else "",
            "date_kind": date.group(1) if date else "", "category": cat.group(1).strip() if cat else "", "abolished": "廢止" in flat[:4000] and "已廢止" in flat,
            "url": f"{BASE}/LawClass/LawAll.aspx?pcode={pcode}", "articles": arts}


def cards() -> list[tuple[Path, dict]]:
    return [(p, json.loads(p.read_text(encoding="utf-8"))) for p in sorted(LIB.glob("*.json"))]


def validate() -> int:
    errs = 0
    ids = set()
    for p, c in cards():
        def bad(msg):
            nonlocal errs
            errs += 1
            print(f"✗ {p.name}：{msg}")
        for k in ("name", "kind", "group", "authority", "tags", "gate", "when", "requirements", "checked"):
            if not c.get(k):
                bad(f"缺少 {k}")
        if c.get("kind") not in KINDS:
            bad(f"kind 只能用 {'、'.join(KINDS)}")
        if not c.get("pcode") and not c.get("source"):
            bad("沒有 pcode 時要寫 source（來源說明，例如主管機關網站或使用者提供的檔案）")
        for t in c.get("tags", []):
            if t not in TAGS:
                bad(f"標籤「{t}」不在 規範/regulations.md 第 5 節")
        for q in c.get("requirements", []):
            if q.get("id") in ids:
                bad(f"要求編號重複：{q.get('id')}")
            ids.add(q.get("id"))
            for k in ("id", "articles", "summary", "scope"):
                if not q.get(k):
                    bad(f"{q.get('id') or '?'} 缺少 {k}")
            if q.get("scope") not in ("page", "project"):
                bad(f"{q.get('id')} 的 scope 只能用 page（逐頁比對）或 project（全案比對）")
            trig = q.get("trigger") or []
            if not trig or (isinstance(trig[0], list) and not all(trig)):
                bad(f"{q.get('id')} 沒有 trigger（觸發關鍵字），或分組裡有空的一組")
            for t in q.get("tags", []):
                if t not in TAGS:
                    bad(f"{q.get('id')} 標籤「{t}」不在 規範/regulations.md 第 5 節")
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
    if cmd == "check":
        changed = 0
        for p, c in cards():
            if not c.get("pcode"):
                print(f"略過｜{c['name']}：不在全國法規資料庫（{c.get('source', '')}），請人工確認")
                continue
            info = law_page(c["pcode"])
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
    if cmd == "list":
        for p, c in cards():
            print(f"{c.get('group')}｜{c['name']}｜{len(c.get('requirements', []))} 條要求｜{'、'.join(c.get('tags', []))}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
