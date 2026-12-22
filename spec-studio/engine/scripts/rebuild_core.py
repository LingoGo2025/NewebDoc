"""網站重建：常數、站台設定與擷取清單、網址判斷（由 rebuild.py 拆出；指令仍用 rebuild.py）"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse, urlunparse

import _cdp
from _common import (CONFIG, CONFIG_PATH, MOBILE_DIR, MOBILE_KEY, PAGE_RE, REGIONS, ROOT, SCREENS, SITEMAP, SPEC, _DIGITS,
                     expected_region, file_sha, read, screen_files, sitemap_buttons, spec_sections)

WORK = ROOT / "重建"
SHARED = SCREENS / "_shared"
DESC = SCREENS / "desc"
EXTRACT = (Path(__file__).resolve().parent / "rebuild_extract.js").read_text(encoding="utf-8")
TODAY = datetime.date.today().isoformat()
VW, MW = 1440, 390
DANGER = re.compile(r"logout|log-out|signout|sign-out|logoff|delete|remove|destroy|cancel|unsubscribe|reset|"
                    r"登出|刪除|移除|取消|退訂|註銷|重設", re.I)
# 帶編號的連結（後台常見）才另外檢查動作字詞：網址最後一段或 act／action 參數是動詞、或連結文字像執行動作，就略過
ACTION_VERBS = {"approve", "reject", "deny", "confirm", "enable", "disable", "activate", "deactivate", "send", "resend",
                "submit", "verify", "void", "refund", "freeze", "unfreeze", "lock", "unlock", "charge", "capture", "settle",
                "execute", "exec", "trigger", "retry", "renotify", "publish", "unpublish", "toggle", "save", "revoke",
                "suspend", "terminate", "kill", "close"}
ACTION_NOUNS = {"setting", "settings", "list", "page", "manage", "management", "search", "query", "record", "records",
                "log", "logs", "history", "detail", "details", "info", "report", "view", "form", "edit", "index",
                "center", "show", "status"}
ACTION_KEYS = {"act", "action", "op", "operation", "do", "mode", "cmd", "command", "method"}
ACTION_TEXT = re.compile(r"審核|核准|核可|駁回|退件|停用|啟用|開通|凍結|解凍|解鎖|鎖定|寄送|發送|重寄|重送|重發|補發|送出|提交|確認|"
                         r"付款|扣款|請款|撥款|退款|作廢|執行|觸發|同意|拒絕|發布|發佈|上架|下架|結案|關閉|"
                         r"\b(?:approve|reject|confirm|resend|send|submit|enable|disable|activate|deactivate|void|refund|execute)\b", re.I)
ACTION_TEXT_SAFE = re.compile(r"查詢|列表|清單|管理|紀錄|記錄|明細|設定|說明|報表|資訊|內容|詳情|檢視|查看|下載|範例|規則|狀態|歷程|"
                              r"須知|條款|申請|\b(?:list|search|history|settings?|details?|view|report)\b", re.I)
FILE_EXT = re.compile(r"\.(pdf|zip|rar|7z|docx?|xlsx?|pptx?|csv|jpe?g|png|gif|svg|webp|mp4|mp3|exe|dmg|apk|ipa)$", re.I)
STATUSES = ["已讀", "同型", "待讀", "待登入", "待手動", "轉址", "略過", "錯誤"]
MOBILE_TODO = "待補（網站重建：桌機版確認後執行 rebuild.py crawl {key} --mobile 與 build {key} --mobile）"


# ---------- 設定與清單 ----------

def sites() -> list[dict]:
    return CONFIG.get("rebuild", {}).get("sites", [])


def is_compare(site: dict) -> bool:
    """上線對照用的站台：只讀來和既有規格比，不編號、不產生示意圖與規格。"""
    return site.get("purpose") == "compare"


def no_compare(site: dict, what: str) -> None:
    if is_compare(site):
        raise SystemExit(f"錯誤｜站台 {site['key']} 是上線對照用（--compare），不{what}；已有的頁面、示意圖、規格不動。"
                         "對照步驟見 規範/上線對照.md（python3 scripts/next.py --task 上線對照）")


# 測試環境常見的網址字樣：twww、tmgr（前面加 t）、test、staging、dev、uat、qa、sit、sandbox…；本機與 .test 網域也算
TEST_HOST = re.compile(r"(?:^|[.\-_])(?:test|testing|tst|stg|stage|staging|dev|develop|uat|qa|sit|sandbox|sbx|preview|beta|demo|"
                       r"pre|preprod|lab)\d*(?=$|[.\-_])", re.I)


def looks_like_test(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith((".localhost", ".test", ".local")):
        return True
    if re.fullmatch(r"t(?:www|mgr|admin|api|web|m|shop|member|core|portal)\d*", host.split(".")[0]):
        return True
    return bool(TEST_HOST.search(host))


PROD_RISK = ("正式站常有防護會擋自動讀取，可能讀到一半被擋而失敗（不會繞過防護）；"
             "也有資安疑慮：大量自動存取可能觸發防火牆或資安告警、在網站留下大量存取紀錄，也可能讀到真實的客戶資料")


def site_of(key: str) -> dict:
    for s in sites():
        if s.get("key") == key:
            return s
    raise SystemExit(f"錯誤｜project.json › rebuild › sites 沒有站台「{key}」（先執行 rebuild.py add）")


def profile() -> Path:
    return _cdp.profile_dir(str(ROOT.resolve()))


def state_path(key: str) -> Path:
    return WORK / key / "pages.json"


def load_state(key: str) -> dict:
    p = state_path(key)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"site": key, "pages": [], "external": {}, "groups": {}}


def save_state(key: str, st: dict) -> None:
    p = state_path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    st["updated"] = datetime.datetime.now().isoformat(timespec="seconds")
    p.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def cap_dir(key: str) -> Path:
    return WORK / key / "_擷取"


def safe_name(s: str) -> str:
    s = (s or "").replace("/", "／").replace(":", "：").replace("|", "｜")
    s = re.sub(r'[\\*?"<>#]', "", s).strip()
    s = re.sub(r"\s+", " ", s)
    return s[:24]


def load_cap(key: str, page: dict, mobile: bool = False) -> dict | None:
    f = page.get("file")
    if not f:
        return None
    p = cap_dir(key) / (f.replace(".json", ".m.json") if mobile else f)
    if not p.exists():
        return None
    cap = json.loads(p.read_text(encoding="utf-8"))
    extra: set[str] = set()
    if page.get("tab_of"):   # 頁籤的獨立頁面：自己的擷取資料沒有頁籤組，用原頁的頁籤名稱（兄弟頁籤、預設頁籤）
        par = _tab_parent(key, page["tab_of"])
        extra = {x for t in par.get("tabs", []) for x in (t.get("key"), t.get("label")) if x} | set(par.get("tabs_default", [])) | {page.get("tab", "")}
    return drop_tab_panels(cap, extra)


_PARENTS: dict[tuple[str, float], dict] = {}


def _tab_parent(key: str, url: str) -> dict:
    """原頁在 pages.json 的那一筆（依檔案修改時間快取，load_cap 逐頁呼叫時不重讀）。"""
    sp = state_path(key)
    stamp = sp.stat().st_mtime if sp.exists() else 0.0
    if (key, stamp) not in _PARENTS:
        _PARENTS.clear()
        _PARENTS[(key, stamp)] = {q["url"]: q for q in load_state(key)["pages"]}
    return _PARENTS[(key, stamp)].get(url) or {}


CODE_LIKE = re.compile(r"[{};]|^\s*[.#$]\S*\s*[({]|\$\(|\bfunction\b|=>|document\.")   # 誤抓到的樣式表、程式碼文字


def drop_tab_panels(cap: dict, extra: set[str] | frozenset = frozenset()) -> dict:
    """已擷取成頁籤畫面的分頁籤，不再列進「點開才看得到」。網站的分頁名稱常帶副標（「物流商店資料查詢：物流服務使用現況」），
    擷取時的標記也可能沒落在同一個元素上，所以這裡再依頁籤名稱比一次（名稱取「：」「（」之前）。
    也拿掉誤抓到樣式表、程式碼文字的項目（「.inline { display:…」「$(document).on(…」）。"""
    norm_ = lambda x: re.sub(r"\s+", "", x or "")  # noqa: E731
    labels = {norm_(t.get("label", "")) for g in cap.get("tabs") or [] for t in g.get("tabs", [])} | {norm_(x) for x in extra if x}
    hid = (cap.get("sem") or {}).get("hidden") or {}
    if hid.get("panels"):
        hid["panels"] = [x for x in hid["panels"] if norm_(re.split(r"[：（]", x)[0]) not in labels and not CODE_LIKE.search(x)]
    return cap


# ---------- 網址 ----------

def hash_route(fragment: str) -> bool:
    """以 # 切換畫面的網站（#/member、#!/order）：# 後面是路徑，要當成不同頁面；一般錨點（#top）不算。"""
    return bool(re.match(r"!?/", fragment or ""))


def norm(url: str) -> str:
    u = urlparse(url)
    path = re.sub(r"/{2,}", "/", u.path or "/")   # 連結寫成 //website/… 時和 /website/… 是同一頁
    return urlunparse((u.scheme, u.netloc.lower(), path, "", u.query, u.fragment if hash_route(u.fragment) else ""))


def route(url: str) -> str:
    """路徑＋查詢＋畫面路由（# 後面的路徑），用於排除規則與判斷。"""
    u = urlparse(url)
    return (u.path or "/") + ("?" + u.query if u.query else "") + ("#" + u.fragment if hash_route(u.fragment) else "")


def in_scope(site: dict, url: str) -> bool:
    s, u = urlparse(site["url"]), urlparse(url)
    if u.scheme not in ("http", "https") or u.netloc.lower() != s.netloc.lower():
        return False
    base = s.path.rsplit("/", 1)[0] + "/" if s.path else "/"
    return (u.path or "/").startswith(base)


def owner(url: str, compare: bool = False) -> str | None:
    """網址屬於哪個站台：多個站台都涵蓋時，取起始路徑最長（最明確）的那個。
    上線對照用的站台和重建用的站台各算各的（對照的新系統可能和當初重建的網站同網域）。"""
    hits = [s for s in sites() if in_scope(s, url) and is_compare(s) == compare]
    if not hits:
        return None
    return max(hits, key=lambda s: len(urlparse(s["url"]).path.rsplit("/", 1)[0]))["key"]


def id_like(v: str) -> bool:
    """網址裡的編號或加密參數（123、2026-12-03、UUID、post_data_=9f3c19…）：同型判斷時視為「*」。"""
    if not v:
        return False
    v = unquote(v)
    return bool(re.fullmatch(r"[\d,.-]+", v) or re.fullmatch(r"[0-9a-fA-F-]{16,}", v)
                or (len(v) >= 8 and re.search(r"\d{4,}", v))
                or (len(v) >= 16 and re.fullmatch(r"[A-Za-z0-9+/=_%.~-]+", v) and len(re.findall(r"\d", v)) >= 3
                    and max(map(len, re.findall(r"[A-Za-z]+", v) or [""])) <= 10))


def words(s: str) -> list[str]:
    """拆成英文單字：approveOrder、approve_order、approve-order 都拆出 approve。"""
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", s or "")]


def danger(url: str, text: str = "") -> str:
    """可能改資料或登出的連結（只讀不寫）。回傳原因，安全時回傳空字串。"""
    r = route(url)
    if DANGER.search(r) or DANGER.search(text or ""):
        return "可能會改變資料或登出（只讀不寫）"
    # 帶編號的動作連結（後台常見：/approve?post_data_=…、/user/123/disable）；不帶編號的多半是選單頁，不擋
    u = urlparse(url)
    q = parse_qsl(u.query, keep_blank_values=True)
    segs = [s for s in re.split(r"[/#!]", (u.path or "") + "/" + (u.fragment if hash_route(u.fragment) else "")) if s]
    if not (q or any(id_like(s) for s in segs)):
        return ""
    last = next((s for s in reversed(segs) if not id_like(s)), "")
    action = words(last) + [w for k, v in q if k.lower() in ACTION_KEYS for w in words(v)]
    if any(w in ACTION_VERBS for w in action) and not any(w in ACTION_NOUNS for w in words(last)):
        return f"帶編號的動作連結 {last}（可能會改資料，只讀不寫）"
    t = re.sub(r"\s+", "", text or "")
    if t and ACTION_TEXT.search(t) and not ACTION_TEXT_SAFE.search(t):
        return f"連結文字「{t[:12]}」像是執行動作（可能會改資料，只讀不寫）"
    return ""


def download(url: str) -> str:
    u = urlparse(url)
    if FILE_EXT.search(u.path) or any(FILE_EXT.search(unquote(v)) for _, v in parse_qsl(u.query)):
        return "檔案下載"
    return ""   # 網址看不出來的下載（download_file?id=…）在開啟時偵測（capture 的 DownloadSkipped）


def excluded(site: dict, url: str, text: str = "") -> str:
    r = route(url)
    for ex in site.get("exclude", []):
        if ex and ex in r:
            return f"符合排除規則 {ex}"
    return download(url) or danger(url, text)


def group_key(url: str) -> str:
    u = urlparse(url)
    star = lambda s: "*" if id_like(s) else s  # noqa: E731
    key = "/".join(star(s) for s in (u.path or "/").split("/"))
    q = sorted((k, "*" if id_like(v) else v) for k, v in parse_qsl(u.query, keep_blank_values=True))
    if q:
        key += "?" + "&".join(f"{k}={v}" if v else k for k, v in q)
    if hash_route(u.fragment):
        f = urlparse(u.fragment)
        key += "#" + "/".join(star(s) for s in f.path.split("/"))
        fq = sorted((k, "*" if id_like(v) else v) for k, v in parse_qsl(f.query, keep_blank_values=True))
        key += ("?" + "&".join(f"{k}={v}" for k, v in fq)) if fq else ""
    return key


def variant_key(url: str) -> str:
    """只差最後一碼的代碼參數（logistic?ctns／?ctnc／?ctnb、?cat=A01／A02）：同型判斷時把最後一碼視為「?」。
    只看查詢參數（路徑不動）；3 碼以上才算，語系這類 2 碼參數（?tw／?en）不併。"""
    u = urlparse(url)
    q = parse_qsl(u.query, keep_blank_values=True)
    if not q:
        return ""
    cut = lambda v: v[:-1] + "?" if len(v) >= 3 else v  # noqa: E731
    return (u.path or "/") + "?" + "&".join(sorted(f"{k}={cut(v)}" if v else cut(k) for k, v in q))


def parent_of(url: str) -> str:
    """上一層路徑（不分大小寫）：版面結構相同的同型頁只在同一層裡找。"""
    r = route(url).split("?")[0]
    return r.rsplit("/", 1)[0].lower()


def struct_sig(cap: dict) -> str:
    """版面結構指紋：每個元素的種類與水平位置、寬度（文字只看所在元素與起點，不看內容與長度）。
    內容不同但版型完全相同的頁面（/product/red-shirt、/product/blue-pants）指紋相同；元素少於 5 個的不比。"""
    els = cap.get("els") or []
    if len(els) < 5:
        return ""
    sk = [("t", e[10] if len(e) > 10 else "", e[1] // 10) if e[0] == "t" else (e[0], e[1] // 10, e[3] // 10) for e in els]
    return hashlib.sha1(json.dumps(sk).encode()).hexdigest()[:12]


VIA_RANK = {"m": 0, "a": 1, "j": 1, "f": 1, "q": 2, "s": 3}
VIA_NAME = {"m": "選單", "a": "連結", "j": "點擊換頁", "f": "框架", "q": "查詢表單", "s": "sitemap"}


def read_order(p: dict, i: int) -> tuple:
    """讀取順序：選單與共用區塊的連結先讀，路徑淺的先讀，其次照發現順序；sitemap 才有的最後讀。"""
    u = urlparse(p["url"])
    depth = len([x for x in re.split(r"[/#!]", (u.path or "") + ("/" + u.fragment if hash_route(u.fragment) else "")) if x]) + (1 if u.query else 0)
    via = "m" if p.get("link_text") == "起始頁" else p.get("via", "a")
    return VIA_RANK.get(via, 1), depth, i


def fetch_sitemap(site: dict) -> tuple[list[str], str]:
    """讀網站的 sitemap.xml（robots.txt 有寫 Sitemap 就用它）。只讀取，失敗不影響爬蟲。回傳（網址, 說明）。"""
    import ssl
    import urllib.request
    s = urlparse(site["url"])
    root = f"{s.scheme}://{s.netloc}"
    ctx = ssl.create_default_context()

    def get(u: str) -> str:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "screen-spec-kit"}), timeout=8, context=ctx) as r:
            if "html" in (r.headers.get("Content-Type") or ""):
                return ""
            return r.read(5_000_000).decode("utf-8", "replace")
    maps = []
    try:
        maps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", get(root + "/robots.txt"))
    except Exception:  # noqa: BLE001
        pass
    maps = maps or [root + "/sitemap.xml"]
    urls, seen, err = [], set(), ""
    while maps and len(seen) < 6:
        m = maps.pop(0)
        if m in seen:
            continue
        seen.add(m)
        try:
            text = get(m)
        except Exception as e:  # noqa: BLE001
            err = why_failed(e)
            continue
        locs = [unquote(x.strip()).replace("&amp;", "&") for x in re.findall(r"<loc>\s*([^<]+?)\s*</loc>", text)]
        if "<sitemapindex" in text:
            maps += locs
        else:
            urls += locs
    if not urls:
        return [], f"沒有 sitemap（{err}）" if err else "沒有 sitemap"
    return urls[:5000], f"sitemap 列 {len(urls)} 個網址"


def page_index(st: dict) -> dict[str, dict]:
    return {p["url"]: p for p in st["pages"]}


def resolve(st: dict, ref: str) -> dict:
    if ref.startswith("#") and ref[1:].isdigit():
        i = int(ref[1:]) - 1
        if 0 <= i < len(st["pages"]):
            return st["pages"][i]
    for p in st["pages"]:
        if p.get("id") == ref or p["url"] == ref or p["url"] == norm(ref):
            return p
    raise SystemExit(f"錯誤｜找不到頁面 {ref}（用 status 看序號）")
NET_ERRORS = {"ERR_NAME_NOT_RESOLVED": "找不到這個網域", "ERR_CONNECTION_REFUSED": "連線被拒絕",
              "ERR_CONNECTION_RESET": "連線被中斷", "ERR_CONNECTION_TIMED_OUT": "連線逾時", "ERR_TIMED_OUT": "連線逾時",
              "ERR_INTERNET_DISCONNECTED": "沒有網路連線", "ERR_CERT": "網站憑證有問題", "ERR_SSL": "加密連線失敗",
              "ERR_TOO_MANY_REDIRECTS": "轉址次數太多", "ERR_BLOCKED": "被瀏覽器或網站擋下", "ERR_ACCESS_DENIED": "沒有存取權限"}


def why_failed(e: Exception) -> str:
    """讀取失敗的原因，寫成使用者看得懂的話（原始訊息放括號）。"""
    msg = str(e) or e.__class__.__name__
    for k, v in NET_ERRORS.items():
        if k in msg:
            return f"{v}（{msg[:80]}）"
    if isinstance(e, _cdp.LoadTimeout):
        return msg
    if isinstance(e, TimeoutError):
        return f"瀏覽器回應逾時（{msg[:80]}）"
    return msg[:200]
MOBILE_YES, MOBILE_NO = "有", "無"
MOBILE_NO_LINE = "無相關設計（現有網站沒有手機版面：{why}；網站重建 {date} 判斷）"


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
