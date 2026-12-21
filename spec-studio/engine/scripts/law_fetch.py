"""法規下載與卡片檢查（工具組 tools/law_lib.py 與專案 scripts/law_add.py 共用）：直接讀全國法規資料庫，不花 AI token。

全國法規資料庫：https://law.moj.gov.tw（search 查名稱與代碼、law_page 讀全文與修正日期）；
財政部主管法規共用系統：law-out.mof.gov.tw（mof_page 只讀名稱與修正日期）。
卡片格式見工具組 法規庫/README.md；validate_card 檢查一張卡片。
"""
from __future__ import annotations

import datetime
import html as htmllib
import re
import urllib.parse
import urllib.request

BASE = "https://law.moj.gov.tw"
UA = {"User-Agent": "Mozilla/5.0 (spec-studio law)"}
TODAY = datetime.date.today().isoformat()
GROUPS = ["通用", "金流支付", "發票收據", "捐款"]   # 工具組法規庫的組別；專案法規庫另可用「本案」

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


def mof_page(url: str) -> dict:
    """財政部主管法規共用系統（law-out.mof.gov.tw）的法規頁 → 名稱、修正日期。"""
    flat = re.sub(r"\s+", " ", _text(re.sub(r"<script.*?</script>|<style.*?</style>", "", get(url), flags=re.S)))
    name = re.search(r"法規名稱：\s*(\S+)", flat)
    date = (re.search(r"(修正日期)：\s*(民國\s*\d+\s*年\s*\d+\s*月\s*\d+\s*日)", flat)       # 有修正日期就用它
            or re.search(r"(公發布日)：\s*(民國\s*\d+\s*年\s*\d+\s*月\s*\d+\s*日)", flat))
    return {"name": name.group(1) if name else "", "amended": roc_to_iso(date.group(2)) if date else "",
            "date_kind": date.group(1) if date else "", "abolished": "廢止" in (name.group(1) if name else "")}




class Offline(Exception):
    """連不上全國法規資料庫（離線、公司網路或 AI 工具沙盒擋住）。"""


def validate_card(c: dict, seen_ids: set[str] | None = None, groups: list[str] | None = None) -> list[str]:
    """一張卡片的格式問題（空清單表示通過）；seen_ids 會加入這張卡片的要求編號，用來檢查跨卡片重複。"""
    errs: list[str] = []
    ids = seen_ids if seen_ids is not None else set()
    bad = errs.append
    for k in ("name", "kind", "group", "authority", "tags", "gate", "when", "requirements", "checked"):
        if not c.get(k):
            bad(f"缺少 {k}")
    if groups and c.get("group") not in groups:
        bad(f"group 只能用 {'、'.join(groups)}")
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
        if not q.get("evidence"):
            bad(f"{q.get('id')} 沒有 evidence（符合跡象的關鍵字）")
        for t in q.get("tags", []):
            if t not in TAGS:
                bad(f"{q.get('id')} 標籤「{t}」不在 規範/regulations.md 第 5 節")
    return errs
