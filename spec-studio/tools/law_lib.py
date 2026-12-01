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
LIB = KIT / "法規庫"
LIB_FILE = LIB / "法規庫.json"   # 所有卡片在同一個檔案（GitHub 網頁上傳有檔案數上限）
GROUPS = ["通用", "金流支付", "發票收據", "捐款"]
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


def mof_page(url: str) -> dict:
    """財政部主管法規共用系統（law-out.mof.gov.tw）的法規頁 → 名稱、修正日期。"""
    flat = re.sub(r"\s+", " ", _text(re.sub(r"<script.*?</script>|<style.*?</style>", "", get(url), flags=re.S)))
    name = re.search(r"法規名稱：\s*(\S+)", flat)
    date = (re.search(r"(修正日期)：\s*(民國\s*\d+\s*年\s*\d+\s*月\s*\d+\s*日)", flat)       # 有修正日期就用它
            or re.search(r"(公發布日)：\s*(民國\s*\d+\s*年\s*\d+\s*月\s*\d+\s*日)", flat))
    return {"name": name.group(1) if name else "", "amended": roc_to_iso(date.group(2)) if date else "",
            "date_kind": date.group(1) if date else "", "abolished": "廢止" in (name.group(1) if name else "")}


def validate() -> int:
    errs = 0
    ids = set()
    names = [n for n, _ in cards()]
    for n in {n for n in names if names.count(n) > 1}:
        errs += 1
        print(f"✗ 法規名稱重複：{n}")
    for p, c in cards():
        def bad(msg):
            nonlocal errs
            errs += 1
            print(f"✗ {p}：{msg}")
        for k in ("name", "kind", "group", "authority", "tags", "gate", "when", "requirements", "checked"):
            if not c.get(k):
                bad(f"缺少 {k}")
        fe = c.get("feasibility") or {}
        if fe.get("verdict") not in ("可行", "有條件可行", "高風險", "無法判斷") or not fe.get("reason"):
            bad("feasibility 要有 verdict（可行／有條件可行／高風險／無法判斷）與 reason（一句條件說明）")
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
