#!/usr/bin/env python3
"""網站重建：讀現有網站（建議用測試站），反向產生頁面規格與接近現況版面的 SVG 示意圖；
也可以讀上線後的新系統，和既有規格對照（上線對照，--compare；對照用 compare.py）。規範見 規範/網站重建.md、規範/上線對照.md。

不需要安裝套件：只用 Python 標準函式庫，加上電腦上已有的 Chrome 或 Edge。只讀不寫：只前往連結，
不送出表單、不點按鈕；登入一律由使用者自己在瀏覽器視窗操作。

用法（<站台> 是 project.json › rebuild › sites 的 key）：
  python3 scripts/rebuild.py --doctor                           # 檢查找不找得到 Chrome／Edge
  python3 scripts/rebuild.py add <站台> <網址> --region <區域> [--name 名稱] [--login] [--limit 100] [--exclude /logout ...]
       [--compare]                                                # 上線對照用：只讀來和既有規格比，不編號、不產生示意圖
       [--production-ok]                                          # 網址看不出是測試站時，使用者已知風險仍要讀
  python3 scripts/rebuild.py crawl <站台> [--limit N] [--no-mobile]  # 探索並擷取（無視窗；已用 login 開視窗時沿用它）；
                                                                  # 每頁也以手機寬度（390、手機 User-Agent）讀一次，判斷有沒有手機版面
       [--max-minutes 8] [--max-pages N] [--verbose]              # 分批：預設每次最多 8 分鐘，進度存檔，再執行 crawl 接著讀；
                                                                  # 背景執行要一次讀完時加 --max-minutes 0
  python3 scripts/rebuild.py crawl <站台> --update               # 網站改版後重新擷取，列出新增、變動、消失的頁面
  python3 scripts/rebuild.py crawl <站台> --mobile               # 只重新判斷與擷取手機版（已讀頁面全部重做）
  python3 scripts/rebuild.py login <站台>                        # 開有視窗的瀏覽器，請使用者自己登入或操作到要擷取的畫面
  python3 scripts/rebuild.py snap <站台> --name <頁面名稱>       # 擷取有視窗瀏覽器目前的畫面（不點擊、不送出）
  python3 scripts/rebuild.py status [<站台>] [--full]            # 摘要（依路徑分組計數＋要留意的頁面；--full 逐頁列出）
  python3 scripts/rebuild.py summary <站台>                      # 全站摘要：選單樹、分組、頁名、欄位、按鈕、表格、點開才看得到的內容（確認題與編號用）
  python3 scripts/rebuild.py show <站台> <#序號|頁面ID|網址> [--brief]  # 單頁內容（--brief 只列標題、欄位、按鈕、表格、點開才看得到的內容，約 200 token）
  python3 scripts/rebuild.py plan <站台> [--full]                # 為已讀頁面編頁面 ID 與名稱（之後可用 set 修改）
  python3 scripts/rebuild.py set <站台> <#序號|ID|網址> [--id A05] [--name 名稱] [--desc 說明] [--skip] [--include]
  python3 scripts/rebuild.py draft <站台>                        # 產生起稿描述片段（新專案搭配 draft_apply.py）
  python3 scripts/rebuild.py build <站台> [--no-mobile] [--dry-run]  # 產生 SVG、規格段落、網站地圖按鈕、共用選單，最後執行 sync.py；
                                                                  # 有手機版面的頁面一併產生 screens/mobile/，沒有的規格寫「無相關設計（現有網站沒有手機版面）」
  python3 scripts/rebuild.py build <站台> --mobile               # 只產生手機版

擷取資料放在 重建/<站台>/（pages.json 清單與 _擷取/ 原始資料，不放進 index.html）；
瀏覽器設定檔（含登入狀態）放在專案外 ~/.screen-spec-kit/browser/，不進專案。
"""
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
IMG_MAX_W, IMG_MAX_H, IMG_MAX_BYTES = 400, 200, 60_000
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


def load_cap(key: str, page: dict, mobile: bool = False) -> dict | None:
    f = page.get("file")
    if not f:
        return None
    p = cap_dir(key) / (f.replace(".json", ".m.json") if mobile else f)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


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


# ---------- 擷取 ----------

# 字型最多等 3 秒：document.fonts.ready 要等整頁（含一直載不完的圖片）載完才結束
SETTLE = ("new Promise(async r=>{try{await Promise.race([document.fonts.ready,new Promise(s=>setTimeout(s,3000))])}catch(e){}"
          "const h=()=>Math.max(document.documentElement.scrollHeight,document.body?document.body.scrollHeight:0);"
          "for(let y=0;y<h()&&y<15000;y+=700){scrollTo(0,y);await new Promise(s=>setTimeout(s,90))}"
          "scrollTo(0,0);setTimeout(r,150)})")
LOAD_WAIT, SETTLE_WAIT, AFTER_SCROLL_WAIT = 30, 15, 6   # 秒：載入完成事件、畫面穩定、捲動後再穩定
MAX_RESTARTS = 3          # 一次 crawl 最多重開瀏覽器幾次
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


class Reader:
    """讀取用的瀏覽器：桌機分頁＋（需要時）手機分頁；當掉時 restart() 重開。
    沿用 login 開著的有視窗瀏覽器（已登入），否則啟動無視窗瀏覽器。"""

    def __init__(self) -> None:
        self.restarts = 0
        self._open()

    def _open(self) -> None:
        self.sess = _cdp.Session(profile())
        self.tab = self.sess.tab
        self.tab.setup(VW, 1000)
        self._mobile: _cdp.Tab | None = None

    @property
    def attached(self) -> bool:
        return self.sess.attached

    def mobile_tab(self) -> _cdp.Tab:
        if self._mobile is None:
            self._mobile = self.sess.extra_tab()
            self._mobile.setup(MW, 844, mobile=True)
        return self._mobile

    def restart(self, why: str) -> None:
        self.restarts += 1
        print(f"！瀏覽器出問題（{why}），重新開啟（第 {self.restarts} 次）")
        try:
            self.sess.close()
        except Exception:  # noqa: BLE001
            pass
        self._open()

    def close(self) -> None:
        self.sess.close()


def open_page(tab: _cdp.Tab, url: str | None, lenient: bool = False) -> list[str]:
    """前往網址並等畫面穩定（網路請求完成、內容不再變動、沒有「載入中」），再捲動一次讓延遲載入的內容出現。
    載入完成事件逾時：第一次丟出 LoadTimeout（呼叫端重試）；lenient（重試）時網頁已可讀就照樣擷取並註記。
    回傳注意事項（內容可能不完整的原因）。"""
    warn = []
    if url:
        r = tab.navigate(url, timeout=LOAD_WAIT)
        if r.get("loadTimeout"):
            try:
                state = tab.evaluate("document.readyState", timeout=10)
            except Exception:  # noqa: BLE001
                state = "loading"
            if not lenient or state == "loading":
                raise _cdp.LoadTimeout(f"等了 {LOAD_WAIT} 秒網頁還沒載入完成")
            warn.append(f"載入逾時 {LOAD_WAIT} 秒（部分資源一直沒載完），內容可能不完整")
    tab.settle(SETTLE_WAIT)
    tab.evaluate(SETTLE, timeout=60)
    late = tab.settle(AFTER_SCROLL_WAIT)
    if late:
        warn.append(late)
    return warn


def img_ext(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "png"
    if data.startswith(b"\xff\xd8"):
        return "jpg"
    if data.startswith(b"GIF8"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if b"<svg" in data[:500]:
        return "svg"
    return ""


def grab_images(tab: _cdp.Tab, cap: dict, key: str) -> dict[str, str]:
    """顯示尺寸在 400×200 以內、檔案 60KB 以內的圖片（Logo、圖示）存到 _擷取/img/；大圖只畫灰框。"""
    out, tried = {}, set()
    folder = cap_dir(key) / "img"
    for e in cap["els"]:
        src = e[6] if e[0] == "i" else (e[9] if e[0] == "b" and e[8] == "img" else "")
        if not src or not src.startswith("http") or src in tried or e[3] > IMG_MAX_W or e[4] > IMG_MAX_H:
            continue
        tried.add(src)
        data = tab.resource(src)
        if not data or len(data) > IMG_MAX_BYTES:
            continue
        ext = img_ext(data)
        if not ext:
            continue
        name = hashlib.sha1(data).hexdigest()[:12] + "." + ext
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
        out[src] = name
    return out


def capture(tab: _cdp.Tab, key: str, url: str | None, file: str, mobile: bool = False, lenient: bool = False,
            ready: list[str] | None = None) -> dict:
    """擷取一頁。ready：已經 open_page 過（傳入它的注意事項），不再等待。"""
    warn = ready if ready is not None else open_page(tab, url, lenient)
    cap = tab.evaluate(EXTRACT, timeout=60)
    if not isinstance(cap, dict):
        raise RuntimeError("擷取程式沒有回傳資料")
    if tab.dialogs:
        cap["sem"]["dialogs"] = tab.dialogs[:5]   # 跳出過的確認框（已自動按取消）
    if warn:
        cap["warn"] = warn
    cap["img"] = grab_images(tab, cap, key) if (cap.get("status") or 200) < 400 else {}
    cap["captured"] = datetime.datetime.now().isoformat(timespec="seconds")
    folder = cap_dir(key)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (file.replace(".json", ".m.json") if mobile else file)).write_text(json.dumps(cap, ensure_ascii=False), encoding="utf-8")
    return cap


# 手機版判斷：以 390 寬、手機 User-Agent 開啟後量版面。沒有 width=device-width 的 viewport 設定，
# 或文件寬度超過畫面 1.25 倍（桌機版面被縮小或要左右捲動），就視為「沒有手機版面」，不產生手機版示意圖。
PROBE = ("(()=>{const m=document.querySelector('meta[name=viewport]');"
         "return {vp:m?m.getAttribute('content')||'':'',iw:window.innerWidth,"
         "sw:Math.max(document.documentElement.scrollWidth,document.body?document.body.scrollWidth:0),url:location.href}})()")
MOBILE_YES, MOBILE_NO = "有", "無"
MOBILE_NO_LINE = "無相關設計（現有網站沒有手機版面：{why}；網站重建 {date} 判斷）"


def mobile_verdict(probe: dict) -> tuple[str, str]:
    vp = (probe.get("vp") or "").replace(" ", "").lower()
    width = max(probe.get("iw") or 0, probe.get("sw") or 0)
    if "width=device-width" not in vp:
        return MOBILE_NO, "沒有手機版 viewport 設定，手機會顯示縮小的桌機版面"
    if width > MW * 1.25:
        return MOBILE_NO, f"手機寬度下版面仍有 {width}px 寬，要左右捲動"
    return MOBILE_YES, ""


def capture_mobile(tab: _cdp.Tab, key: str, p: dict, lenient: bool = False) -> str:
    """以手機寬度讀一頁：有手機版面就存 .m.json；沒有就只記錄原因。回傳 有／無。"""
    warn = open_page(tab, p["url"], lenient)
    probe = tab.evaluate(PROBE) or {}
    verdict, why = mobile_verdict(probe)
    mfile = cap_dir(key) / p["file"].replace(".json", ".m.json")
    p["mobile"], p["mobile_why"] = verdict, why
    final = norm(probe.get("url") or p["url"])
    if urlparse(final).netloc != urlparse(p["url"]).netloc:
        p["mobile_url"] = final   # 手機版是另一個網址（例如 m. 開頭），照樣擷取
    else:
        p.pop("mobile_url", None)
    if verdict == MOBILE_YES:
        capture(tab, key, None, p["file"], mobile=True, ready=warn)
    elif mfile.exists():
        mfile.unlink()
    return verdict


def mobile_pass(rd: Reader, key: str, st: dict, pages: list[dict], deadline: float | None = None) -> int:
    """另開手機分頁逐頁判斷與擷取（手動擷取的畫面略過，要時由使用者再操作一次）。
    逾時重試一次、瀏覽器當掉就重開。到 deadline 就停，回傳還沒判斷的頁數（下次 crawl 接著做）。"""
    todo = [p for p in pages if not p.get("manual")]
    if not todo:
        return 0
    yes = no = fail = 0
    for n, p in enumerate(todo):
        if deadline and time.time() > deadline:
            left = len(todo) - n
            print(f"手機版判斷：本次做了 {n} 頁，還有 {left} 頁（時間到，下次 crawl 接著做）")
            return left
        err = None
        for attempt in (1, 2):
            try:
                verdict = capture_mobile(rd.mobile_tab(), key, p, lenient=attempt == 2)
                yes, no, err = yes + (verdict == MOBILE_YES), no + (verdict != MOBILE_YES), None
                break
            except _cdp.BrowserCrashed as e:
                err = e
                if rd.restarts >= MAX_RESTARTS:
                    break
                rd.restart(str(e))
            except Exception as e:  # noqa: BLE001
                err = e
                time.sleep(2)
        if err:
            fail += 1
            p["mobile"], p["mobile_why"] = "", f"手機版讀取失敗：{why_failed(err)[:120]}"
        save_state(key, st)
        if isinstance(err, _cdp.BrowserCrashed) and rd.restarts >= MAX_RESTARTS:
            print(f"瀏覽器重開 {MAX_RESTARTS} 次仍不穩定，手機版判斷先停（下次 crawl 接著做）")
            return len(todo) - n - 1
    print(f"手機版判斷：有手機版面 {yes} 頁、沒有 {no} 頁" + (f"、讀取失敗 {fail} 頁" if fail else ""))
    return 0


XV = 2   # 擷取方式版本（2：0.41 起讀 iframe、樣式表文字、上下層）；版本不同的指紋不互相比對


def content_hash(cap: dict) -> str:
    texts = [e[5] for e in cap["els"] if e[0] == "t"]
    return hashlib.sha1(json.dumps([texts, len(cap["els"])], ensure_ascii=False).encode()).hexdigest()[:12]


LOGIN_URL = re.compile(r"login|signin|sign_in|sign-in|logon|auth|sso|登入", re.I)
LOGIN_WORD = re.compile(r"登入|log ?in|sign ?in", re.I)
ERROR_PAGE = re.compile(r"\b(?:403|404|500|502|503)\b|not found|forbidden|找不到|不存在|頁面錯誤|發生錯誤|系統錯誤|系統異常|錯誤頁|"
                        r"無權限|沒有權限|權限不足|已過期|逾時|error|exception", re.I)
LOGIN_STREAK = 3   # 連續幾頁被轉到登入頁就暫停（登入可能已過期）
SILENT_STREAK = 2   # 連續幾頁網站沒有回應就停（網站暫時連不上時不要整站記成錯誤）


def inline_login(site: dict, url: str, cap: dict) -> bool:
    """網址沒變，頁面卻顯示登入框（有些網站登入過期不轉址）。登入頁本身不算。"""
    sem = cap["sem"]
    if not (site.get("login") and sem.get("password")) or LOGIN_URL.search(route(url)):
        return False
    return any(LOGIN_WORD.search(t) for t in [sem.get("title", "")] + [h for _, h in sem.get("h", [])] + sem.get("buttons", []))


def suspect_error(cap: dict) -> str:
    """HTTP 200 但內容像錯誤頁：標題或大標題有 404、找不到、沒有權限等字樣，且頁面文字很少。"""
    sem = cap["sem"]
    heads = [sem.get("title", "")] + [h for _, h in sem.get("h", [])[:3]]
    hit = next((t for t in heads if ERROR_PAGE.search(t or "")), "")
    texts = sum(1 for e in cap["els"] if e[0] == "t")
    return f"疑似錯誤頁（「{hit[:30]}」，文字 {texts} 段）" if hit and texts < 80 else ""


def limit_hint(st: dict, limit: int) -> list[str]:
    """到上限時：列出待讀最多的網址路徑，供判斷是不是同型或不需要（AI 不用自己找規律）。"""
    cnt: dict[str, list[int]] = {}
    for p in st["pages"]:
        if p["status"] in ("待讀", "已讀") and not p.get("manual"):
            u = urlparse(p["url"])
            folder = (u.path or "/").rsplit("/", 1)[0] + "/"
            c = cnt.setdefault(folder, [0, 0])
            c[0 if p["status"] == "已讀" else 1] += 1
    top = sorted(((k, v) for k, v in cnt.items() if v[1]), key=lambda kv: -kv[1][1])[:5]
    lines = [f"已達頁數上限 {limit}，停止。待讀最多的路徑（可能是同型或不需要的頁面）："]
    lines += [f"  {k}　已讀 {r}、待讀 {w}" for k, (r, w) in top]
    lines.append("→ 先問使用者：這些要全部讀嗎？不用就把路徑加到 project.json › rebuild › sites › exclude；"
                 "要讀就 crawl --limit 調高。不要自己猜。")
    return lines


def next_file(st: dict) -> str:
    used = [int(p["file"][:4]) for p in st["pages"] if p.get("file", "")[:4].isdigit()]
    return f"{(max(used) if used else 0) + 1:04d}.json"


def cmd_crawl(a) -> int:
    site = site_of(a.site)
    st = load_state(a.site)
    idx = page_index(st)
    if a.mobile:
        return crawl_mobile(site, st)
    start = norm(site["url"])
    if start not in idx:
        st["pages"].insert(0, {"url": start, "status": "待讀", "link_text": "起始頁"})
        idx = page_index(st)
    upd = a.update or bool(st.get("updating"))   # 重新擷取分批做時，下次 crawl 接著做，不重來
    if a.update and not st.get("updating"):
        st["updating"] = datetime.datetime.now().isoformat(timespec="seconds")
        for p in st["pages"]:
            if p["status"] in ("已讀", "錯誤") and not p.get("manual"):
                p["prev_hash"], p["prev_xv"], p["status"] = p.get("hash"), p.get("xv", 1), "待讀"
    elif upd:
        print(f"接續 {st['updating']} 開始、還沒做完的重新擷取")
    # 上次因為連線、逾時、瀏覽器問題讀不到的頁面（網站暫時連不上等）：這次再讀一次；HTTP 4xx／5xx 是網站回的錯誤，不重讀
    retry = [p for p in st["pages"] if p["status"] == "錯誤" and not p.get("manual") and not (p.get("note") or "").startswith("HTTP")]
    for p in retry:
        p.update(status="待讀", retried=True)
        p.pop("note", None)
    if retry:
        print(f"重讀上次讀取失敗的 {len(retry)} 頁（連線或逾時）")
    limit = a.limit or site.get("limit", 100)
    do_mobile = not a.no_mobile and site.get("mobile", True)
    pace = 0.3
    if site.get("production"):   # 使用者確認過仍要讀看不出是測試站的網址：放慢，減少對網站的負擔
        pace = 1.5
        print(f"提醒｜{urlparse(site['url']).hostname} 看不出是測試站（使用者已確認要讀）：每頁間隔 {pace:g} 秒；被擋就停，不繞過；"
              "擷取資料可能含真實資料，表格的 Email、手機已遮蔽，其他內容不外傳")
    t0 = time.time()
    deadline = t0 + a.max_minutes * 60 if a.max_minutes else None
    rd = Reader()
    if rd.attached:
        st["pages"] = [dict(p, status="待讀") if p["status"] == "待登入" else p for p in st["pages"]]
        print("沿用已開著的瀏覽器視窗（已登入的狀態）")
    if "sitemap" not in st:   # 第一次 crawl：sitemap.xml 列的網址也排進待讀（最後讀）
        found, why = fetch_sitemap(site)
        added = 0
        for href in found:
            u = norm(href)
            if u not in idx and owner(u, is_compare(site)) == site["key"]:
                p2 = {"url": u, "status": "待讀", "link_text": "（sitemap）", "via": "s"}
                st["pages"].append(p2)
                idx[u] = p2
                added += 1
        st["sitemap"] = {"note": why, "added": added, "out": sum(1 for h in found if owner(norm(h), is_compare(site)) != site["key"])}
        if found:
            print(f"{why}：本站台範圍內新增 {added} 頁待讀" + (f"；{st['sitemap']['out']} 個不在本站台範圍（例如正式站網址），不讀" if st["sitemap"]["out"] else ""))
    groups: dict[str, str] = {}
    bodies: dict[tuple[str, str], str] = {}   # （路徑, 內容指紋）→ 網址：網址規則認不出的同型（內容完全相同）
    lowers: dict[str, str] = {}               # 小寫網址 → 網址：只差大小寫的網址（/Page/ 與 /page/）
    variants: dict[str, str] = {}             # 代碼只差最後一碼 → 網址
    structs: dict[tuple[str, str], str] = {}  # （上一層路徑, 版面結構指紋）→ 網址：用文字當網址的同型頁

    def remember(p: dict) -> None:
        url = p["url"]
        groups.setdefault(group_key(url), url)
        lowers.setdefault(route(url).lower(), url)
        if variant_key(url):
            variants.setdefault(variant_key(url), url)
        if p.get("hash"):
            bodies.setdefault((urlparse(url).path.lower(), p["hash"]), url)
        if p.get("struct"):
            structs.setdefault((parent_of(url), p["struct"]), url)
    for p in st["pages"]:
        if p["status"] == "已讀" and not p.get("manual"):
            remember(p)
    dl_groups = {group_key(p["url"]) for p in st["pages"] if p["status"] == "略過" and p.get("download")}
    read_n = sum(p["status"] == "已讀" for p in st["pages"])
    tried, login_hits, streak, stop, mobile_left, done_now = 0, 0, 0, "", 0, 0
    silent: list[dict] = []   # 連續「網站沒有回應」的頁面：網站暫時連不上時停下，頁面維持待讀

    def budget_stop(why: str) -> str:
        left = sum(p["status"] == "待讀" for p in st["pages"])
        return (f"本次先讀到這裡（{why}）：已讀 {read_n} 頁" + (f"、待讀 {left} 頁" if left else "")
                + (f"、手機版還有 {mobile_left} 頁沒判斷" if mobile_left else "")
                + f" → 再執行 python3 scripts/rebuild.py crawl {a.site}{' --update' if upd else ''} 接著讀（進度都已存檔）；"
                  f"要一次讀完就在背景執行並加 --max-minutes 0")

    def triage(p: dict) -> bool:
        """不用開網頁就能判斷的：排除、可能改資料、檔案下載、同型。判斷了就回傳 True。"""
        if p.get("include"):
            return False
        url, gk = p["url"], group_key(p["url"])
        why = excluded(site, url, p.get("link_text", ""))
        if why:
            p.update(status="略過", note=why, **({"download": True} if why.startswith("檔案下載") else {}))
        elif p.get("id"):   # 已編號的頁面（重新擷取時）不改判同型
            return False
        elif gk in groups and groups[gk] != url:
            p.update(status="同型", same_as=groups[gk], group=gk)
        elif lowers.get(route(url).lower(), url) != url:
            p.update(status="同型", same_as=lowers[route(url).lower()], group=gk, note="網址只差大小寫")
        elif variant_key(url) and variants.get(variant_key(url), url) != url:
            p.update(status="同型", same_as=variants[variant_key(url)], group=gk, note="網址參數只差最後一碼")
        elif gk in dl_groups:
            p.update(status="略過", note="檔案下載（同樣式的網址開啟時是下載）", download=True)
        else:
            return False
        return True
    try:
        while True:
            queue = sorted((q for q in enumerate(st["pages"]) if q[1]["status"] == "待讀"), key=lambda q: read_order(q[1], q[0]))
            queue = [q for _, q in queue]
            if not queue:
                break
            p = queue[0]
            url = p["url"]
            if triage(p):
                continue
            gk = group_key(url)
            if read_n >= limit:
                for q in queue:   # 不用開網頁就能分的（略過、同型）先分好，上限建議才準
                    triage(q)
                stop = "\n".join(limit_hint(st, limit))
                break
            if deadline and time.time() > deadline:
                stop = budget_stop(f"已讀 {a.max_minutes:g} 分鐘")
                break
            if a.max_pages and tried >= a.max_pages:
                stop = budget_stop(f"本次上限 {a.max_pages} 頁")
                break
            tried += 1
            new_file = not p.get("file")
            file = p.get("file") or next_file(st)
            cap, err = None, None
            try:
                for attempt in (1, 2):   # 失敗重試一次；重試時載入逾時但網頁已可讀就照樣擷取並註記
                    try:
                        cap = capture(rd.tab, a.site, url, file, lenient=attempt == 2)
                        break
                    except _cdp.BrowserCrashed as e:
                        err = e
                        if rd.restarts >= MAX_RESTARTS:
                            break
                        rd.restart(str(e))
                    except _cdp.DownloadSkipped:
                        raise
                    except Exception as e:  # noqa: BLE001
                        err = e
                        if attempt == 1:
                            print(f"… #{st['pages'].index(p) + 1} 讀取失敗（{why_failed(e)}），重試一次")
                            time.sleep(2)
            except _cdp.DownloadSkipped as e:
                p.update(status="略過", note=str(e), download=True)
                dl_groups.add(gk)
                save_state(a.site, st)
                continue
            if cap is None:
                if isinstance(err, _cdp.BrowserCrashed) and rd.restarts >= MAX_RESTARTS:
                    stop = (f"瀏覽器重開 {MAX_RESTARTS} 次仍不穩定（{err}），先暫停；這一頁維持待讀。"
                            f"請使用者關掉其他佔資源的程式後，再執行 crawl {a.site} 接著讀")
                    break
                if isinstance(err, _cdp.SiteNoResponse):
                    silent.append(p)
                    if len(silent) >= SILENT_STREAK:
                        for q in silent:
                            q.update(status="待讀")
                            q.pop("note", None)
                        save_state(a.site, st)
                        stop = (f"網站連續 {len(silent)} 頁沒有回應（{err}），可能暫時連不上、需要 VPN 或公司內網；瀏覽器本身正常。"
                                f"這些頁面維持待讀 → 請使用者確認瀏覽器打得開 {site['url']} 後，再執行 crawl {a.site}{' --update' if upd else ''} 接著讀")
                        break
                else:
                    silent.clear()
                p.update(status="錯誤", note=f"{why_failed(err)}（已重試 1 次）")
                save_state(a.site, st)
                continue
            silent.clear()

            def drop() -> None:   # 不算已讀的頁面：擷取檔不留
                if new_file:
                    (cap_dir(a.site) / file).unlink(missing_ok=True)

            final = norm(cap["url"])
            http = cap.get("status") or 0
            if final != url or inline_login(site, url, cap):
                drop()
                if cap["sem"].get("password"):
                    p.update(status="待登入", note=f"被轉到登入頁 {final}" if final != url else "頁面顯示登入框（登入可能已過期）")
                    login_hits += 1
                    streak += 1
                else:
                    p.update(status="轉址", same_as=final)
                if final != url and final not in idx and in_scope(site, final):
                    p2 = {"url": final, "status": "待讀", "link_text": "（轉址目的）", "from": url}
                    st["pages"].append(p2)
                    idx[final] = p2
                save_state(a.site, st)
                if streak >= LOGIN_STREAK:
                    stop = (f"連續 {streak} 頁被轉到登入頁，登入可能已過期，先暫停 → 執行 python3 scripts/rebuild.py login {a.site}，"
                            f"請使用者在開啟的視窗重新登入後回覆，再執行 crawl（會從這裡接著讀）")
                    break
                continue
            streak = 0
            if http >= 400:
                drop()
                p.update(status="錯誤", note=f"HTTP {http}")
                save_state(a.site, st)
                continue
            if cap.get("ctype") and "html" not in cap["ctype"]:
                drop()
                p.update(status="略過", note=f"不是網頁（{cap['ctype']}）", download=True)
                dl_groups.add(gk)
                save_state(a.site, st)
                continue
            h, sig = content_hash(cap), struct_sig(cap)
            twin = bodies.get((urlparse(url).path.lower(), h))
            # 上線對照要逐頁比，版面相同但內容不同的頁面（例如兩個說明頁）不併成同型
            alike = structs.get((parent_of(url), sig)) if sig and not is_compare(site) else None
            if not p.get("include") and not p.get("id") and not p.get("prev_hash") and ((twin and twin != url) or (alike and alike != url)):
                drop()
                p.update(status="同型", same_as=twin if twin and twin != url else alike, group=gk,
                         note="內容與該頁完全相同" if twin and twin != url else "版面結構與該頁相同（網址用文字區分的同類頁面）")
                save_state(a.site, st)
                continue
            p.update(status="已讀", file=file, title=cap["sem"]["title"], hash=h, group=gk, captured=cap["captured"],
                     login_page=bool(cap["sem"].get("password")), xv=XV)
            if sig:
                p["struct"] = sig
            for k in ("note", "suspect", "dialogs", "warn") + (("mobile", "mobile_why") if do_mobile else ()):
                p.pop(k, None)   # 手機版待重新判斷（分批時下次 crawl 接著做）
            if cap.get("warn"):
                p["warn"] = cap["warn"]
            if suspect_error(cap):
                p["suspect"] = suspect_error(cap)
            if cap["sem"].get("dialogs"):
                p["dialogs"] = cap["sem"]["dialogs"]
            remember(p)
            read_n += 1
            for href, text, *kind in cap["links"]:
                u, via = norm(href), (kind[0] if kind else "a")
                if u in idx:
                    q = idx[u]   # 之後在選單裡看到的連結：提前讀
                    if q["status"] == "待讀" and VIA_RANK.get(via, 1) < VIA_RANK.get(q.get("via", "a"), 1):
                        q["via"] = via
                    continue
                who = owner(u, is_compare(site))
                if who == site["key"]:
                    p2 = {"url": u, "status": "待讀", "link_text": text, "from": url, **({"via": via} if via != "a" else {})}
                    st["pages"].append(p2)
                    idx[u] = p2
                else:
                    other = who
                    host = urlparse(u).netloc
                    if other:   # 連到其他站台（第二波等）：build 時由網站地圖與流程接上
                        bucket, name = st.setdefault("cross", {}), other
                    elif host == urlparse(site["url"]).netloc:
                        bucket, name = st.setdefault("outside", {}), urlparse(u).path.rsplit("/", 1)[0] + "/"
                    else:
                        bucket, name = st["external"], host
                    ext = bucket.setdefault(name, {"count": 0, "sample": u, "from": url})
                    ext["count"] += 1
            done_now += 1
            if a.verbose:
                print(f"✓ #{st['pages'].index(p) + 1} {cap['sem']['title'][:30]}  {len(cap['els'])} 元素"
                      + ("（內容可能不完整）" if cap.get("warn") else ""))
            elif done_now % 10 == 0:   # 省 token：每 10 頁一行進度
                left = sum(q["status"] == "待讀" for q in st["pages"])
                print(f"… 已讀 {read_n} 頁（本次 {done_now} 頁，待讀 {left} 頁，{(time.time() - t0) / 60:.1f} 分鐘）", flush=True)
            save_state(a.site, st)
            time.sleep(pace)
        if do_mobile and not stop:
            mobile_left = mobile_pass(rd, a.site, st, [p for p in st["pages"] if p["status"] == "已讀" and not p.get("skip")
                                                      and p.get("mobile") not in (MOBILE_YES, MOBILE_NO)], deadline)
            if mobile_left:
                stop = budget_stop(f"已讀 {a.max_minutes:g} 分鐘" if deadline and time.time() > deadline else "瀏覽器不穩定")
    finally:
        rd.close()
        save_state(a.site, st)
    if upd and not stop:
        changed = [p for p in st["pages"] if p.get("prev_hash") and p["status"] == "已讀" and p.get("hash") != p["prev_hash"]
                   and p.get("prev_xv", 1) == p.get("xv", 1)]
        rebased = sum(1 for p in st["pages"] if p.get("prev_hash") and p["status"] == "已讀" and p.get("prev_xv", 1) != p.get("xv", 1))
        if rebased:
            print(f"（工具的擷取方式已更新：{rebased} 頁這次只重新記錄，無法和上次比對是否變動；下次 --update 起照常比對）")
        gone = [p for p in st["pages"] if p.get("prev_hash") and p["status"] in ("錯誤", "轉址", "待登入")]
        print(f"重新擷取完成｜變動 {len(changed)} 頁：{' '.join(p.get('id') or p['url'] for p in changed) or '無'}；"
              f"讀不到 {len(gone)} 頁：{' '.join(p.get('id') or p['url'] for p in gone) or '無'}")
        for p in changed:
            p["changed"] = True
        st.pop("updating", None)
        save_state(a.site, st)
    print_status(a.site)
    if stop:
        print("\n" + stop)
        if login_hits and streak < LOGIN_STREAK:
            print(f"另有 {login_hits} 頁需要登入（status 的「待登入」）")
    elif login_hits:
        print(f"\n有 {login_hits} 頁需要登入 → 執行 python3 scripts/rebuild.py login {a.site}，請使用者在開啟的視窗登入後回覆，再執行 crawl")
    elif not upd and not any(p.get("id") for p in st["pages"]) and not is_compare(site):
        print("\n【讀完先停】先回報上面的摘要，並提示使用者：接下來要編頁面 ID、名稱並整理確認題，這一步定了之後很難改；"
              "目前用的是較快、較省的模型時，建議先換成較強的模型（或調高思考程度）再回覆「繼續」。問完就停（網站重建.md 第 4 節第 3 步）。")
    return 0


def crawl_mobile(site: dict, st: dict) -> int:
    pages = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("skip")]
    if not pages:
        print("沒有已讀的頁面（先執行 crawl）")
        return 1
    rd = Reader()
    try:
        mobile_pass(rd, site["key"], st, pages)
    finally:
        rd.close()
        save_state(site["key"], st)
    print(f"→ 執行 rebuild.py build {site['key']}（有手機版面的頁面會一併產生手機版）")
    return 0


def cmd_login(a) -> int:
    site = site_of(a.site)
    prof = profile()
    port = _cdp.running_port(prof)
    if port:
        print("瀏覽器視窗已經開著，請在那個視窗操作")
        return 0
    port, _ = _cdp.launch(prof, headed=True)
    tab = _cdp.Tab(_cdp.page_targets(port)[0]["webSocketDebuggerUrl"])
    tab.send("Page.enable")
    try:
        tab.navigate(a.url or site["url"])
    except Exception:  # noqa: BLE001
        pass
    tab.close()
    print(f"已開啟瀏覽器視窗：{a.url or site['url']}\n請使用者在視窗中自己登入（或操作到要擷取的畫面），完成後回覆；"
          f"AI 再執行 crawl 或 snap。視窗保持開著，crawl 會沿用它的登入狀態。")
    return 0


def cmd_snap(a) -> int:
    site = site_of(a.site)
    st = load_state(a.site)
    port = _cdp.running_port(profile())
    if not port:
        print(f"錯誤｜沒有開著的瀏覽器視窗：先執行 rebuild.py login {a.site}，請使用者操作到要擷取的畫面")
        return 1
    sess = _cdp.Session(profile())
    try:
        tab = sess.current_tab()
        tab.send("Page.enable")
        file = next_file(st)
        cap = capture(tab, a.site, None, file)
        tab.close()
    finally:
        sess.close()
    url = norm(cap["url"]) + f"#snap:{a.name}"
    old = page_index(st).get(url)
    p = old or {"url": url}
    if not old:
        st["pages"].append(p)
    p.update(status="已讀", manual=True, file=p.get("file") or file, title=cap["sem"]["title"], hash=content_hash(cap),
             name=a.name, captured=cap["captured"], group=f"snap:{a.name}")
    if old and old.get("file") and old["file"] != file:
        (cap_dir(a.site) / file).replace(cap_dir(a.site) / old["file"])
    save_state(a.site, st)
    print(f"已擷取目前畫面：#{st['pages'].index(p) + 1} {a.name}（{len(cap['els'])} 元素）→ 之後 plan 會為它編頁面 ID")
    return 0


# ---------- 共用區塊 ----------

def region_kind(r: list) -> str:
    tag, x, y, w, h = r[:5]
    if tag == "footer":
        return "footer"
    if tag in ("aside",) or (tag == "nav" and x < 400 and h > 300 and w < 400):
        return "side"
    if tag in ("header", "nav") and y < 220:
        return "header"
    return ""


def region_sig(r: list) -> str:
    return hashlib.sha1(f"{r[5]}|{round(r[3] / 20)}|{round(r[4] / 10)}".encode()).hexdigest()[:10]


def shared_blocks(st: dict, key: str, mobile: bool = False) -> tuple[list[dict], dict[str, list]]:
    """偵測共用區塊：同一種位置（頁首、側欄、頁尾）內容與大小相同、出現在 2 頁以上（且至少 30%）的區域。
    回傳 ([{key, kind, sig, pages, box, rep, links}], {頁面 url: [(menu key, box)]})。"""
    caps = {}
    for p in st["pages"]:
        if p["status"] == "已讀" and not p.get("skip"):
            c = load_cap(key, p, mobile)
            if c:
                caps[p["url"]] = c
    count: dict[tuple, list] = {}
    for url, c in caps.items():
        for r in c["regions"]:
            kind = region_kind(r)
            if kind:
                count.setdefault((kind, region_sig(r)), []).append((url, r))
    need = max(2, int(len(caps) * 0.3 + 0.999))
    blocks = []
    for kind in ("header", "side", "footer"):
        cands = sorted(((sig, hits) for (k, sig), hits in count.items() if k == kind and len({u for u, _ in hits}) >= need),
                       key=lambda x: -len(x[1]))
        for n, (sig, hits) in enumerate(cands[:3]):
            mk = f"{key}-{kind}" + (f"-{n + 1}" if n else "")
            rep_url, rep_r = hits[0]
            links = []
            for text, _, vis in rep_r[6]:
                if vis and text not in [l[0] for l in links]:
                    links.append([text, vis])
            hidden = [t for t, _, vis in rep_r[6] if not vis]
            blocks.append({"key": mk, "kind": kind, "sig": sig, "pages": sorted({u for u, _ in hits}, key=list(caps).index),
                           "box": rep_r[1:5], "rep": rep_url, "links": [l[0] for l in links],
                           "hidden": list(dict.fromkeys(hidden))[:40], "tree": rep_r[7] if len(rep_r) > 7 else []})
    per_page: dict[str, list] = {}
    for b in blocks:
        for url in b["pages"]:
            r = next(r for r in caps[url]["regions"] if region_kind(r) == b["kind"] and region_sig(r) == b["sig"])
            boxes = per_page.setdefault(url, [])
            if not any(_contains(o[1], r[1:5]) or _contains(r[1:5], o[1]) for o in boxes):
                boxes.append((b["key"], r[1:5]))
    return blocks, per_page


def all_shared(mobile: bool = False) -> tuple[dict[str, dict], dict[str, dict[str, list]]]:
    """全部站台的共用區塊：各站自己偵測到的，加上跨站沿用（其他站台已有內容與大小相同的區塊，
    例如第二波只讀了一頁，頁首頁尾與第一波相同）。回傳 ({menu key: 區塊（含 site）}, {站台: {url: [(key, 方框)]}})。"""
    menus, per_site, sigmap = {}, {}, {}
    states = {s["key"]: load_state(s["key"]) for s in sites() if not is_compare(s)}   # 對照用站台不產生共用區塊
    for k, st in states.items():
        blocks, per_page = shared_blocks(st, k, mobile)
        for b in blocks:
            b["site"] = k
            menus[b["key"]] = b
            sigmap.setdefault((b["kind"], b["sig"]), b["key"])
        per_site[k] = per_page
    for k, st in states.items():
        for p in st["pages"]:
            if p["status"] != "已讀" or p.get("skip"):
                continue
            cap = load_cap(k, p, mobile)
            if not cap:
                continue
            boxes = per_site[k].setdefault(p["url"], [])
            for r in cap["regions"]:
                kind = region_kind(r)
                mk = sigmap.get((kind, region_sig(r))) if kind else None
                if mk and menus[mk]["site"] != k and not any(o[0] == mk or _contains(o[1], r[1:5]) or _contains(r[1:5], o[1]) for o in boxes):
                    boxes.append((mk, r[1:5]))
    return menus, per_site


def _contains(a: list, b: list) -> bool:
    return a[0] <= b[0] + 2 and a[1] <= b[1] + 2 and a[0] + a[2] >= b[0] + b[2] - 2 and a[1] + a[3] >= b[1] + b[3] - 2


# ---------- 摘要 ----------

def mobile_tag(p: dict) -> str:
    m = p.get("mobile")
    if m in (True, MOBILE_YES):
        return "｜手機版：有" + (f"（{p['mobile_url']}）" if p.get("mobile_url") else "")
    if m == MOBILE_NO:
        return "｜手機版：無"
    return "｜手機版：未判斷" + (f"（{p['mobile_why']}）" if p.get("mobile_why") else "")


def folder(url: str) -> str:
    """分組用的路徑資料夾（不含查詢）：/website/Page/content/xxx → /website/Page/content/。"""
    r = route(url).split("?")[0]
    return r.rsplit("/", 1)[0] + "/"


def flags(p: dict) -> list[str]:
    """需要使用者或 AI 留意的標記。"""
    out = []
    if p.get("suspect"):
        out.append(p["suspect"])
    if p.get("warn"):
        out.append(f"注意：{p['warn'][-1]}")
    if p.get("dialogs"):
        out.append(f"跳出確認框 {len(p['dialogs'])} 次（已按取消）")
    if p.get("changed"):
        out.append("有變動")
    return out


def print_status(key: str | None = None, full: bool = False) -> None:
    """站台摘要。預設精簡（依路徑分組計數＋要留意的頁面）；full 逐頁列出。"""
    keys = [key] if key else [s["key"] for s in sites()]
    if not keys:
        print("還沒有站台（rebuild.py add <站台> <網址> --region <區域>）")
    for k in keys:
        site = site_of(k)
        st = load_state(k)
        pages = st["pages"]
        cnt = {s: sum(p["status"] == s for p in pages) for s in STATUSES}
        print(f"■ {k}｜{site.get('name', '')}｜{site['url']}｜區域 {site.get('region')}｜第 {site.get('wave', 1)} 波"
              + ("｜需登入" if site.get("login") else ""))
        print("  頁面：" + "、".join(f"{s} {n}" for s, n in cnt.items() if n) + (f"；外站 {len(st['external'])} 個網域" if st["external"] else ""))
        same = {}
        for p in pages:
            if p["status"] == "同型":
                same[p["same_as"]] = same.get(p["same_as"], 0) + 1
        why: dict[str, int] = {}
        for p in pages:
            if p["status"] == "同型":
                n = (p.get("note") or "網址規則").split("（")[0].replace("內容與該頁完全相同", "內容相同").replace("版面結構與該頁相同", "版面結構相同")
                why[n] = why.get(n, 0) + 1
        if len(why) > 1 or (why and "網址規則" not in why):
            print("  同型依據：" + "、".join(f"{k} {v}" for k, v in why.items()))
        via: dict[str, int] = {}
        for p in pages:
            if p["status"] == "已讀" and p.get("via") in ("j", "f", "q", "s"):
                via[VIA_NAME[p["via"]]] = via.get(VIA_NAME[p["via"]], 0) + 1
        sm = st.get("sitemap") or {}
        if via or sm.get("added") or sm.get("out"):
            print("  連結以外找到的頁面：" + ("、".join(f"{k} {v} 頁" for k, v in via.items()) or "無")
                  + (f"｜{sm['note']}，範圍內 {sm['added']} 頁" + (f"、範圍外 {sm['out']} 個不讀" if sm.get("out") else "") if sm.get("note", "").startswith("sitemap") else ""))
        if not full:
            grp: dict[str, list[int]] = {}
            for p in pages:
                if p["status"] in ("已讀", "同型"):
                    g = grp.setdefault(folder(p["url"]), [0, 0])
                    g[0 if p["status"] == "已讀" else 1] += 1
            ided = sum(1 for p in pages if p["status"] == "已讀" and p.get("id"))
            rows = [f"{f}（{n}" + (f"＋同型 {m}" if m else "") + "）" for f, (n, m) in grp.items()]
            if rows:
                print(f"  已讀分組（已編號 {ided} 頁）：" + "、".join(rows[:12]) + (f"…等 {len(rows)} 組" if len(rows) > 12 else ""))
            marked = [(i, p) for i, p in enumerate(pages, 1) if p["status"] == "已讀" and flags(p)]
            for i, p in marked[:12]:
                print(f"  ！#{i} {(p.get('name') or p.get('title') or '')[:20]}｜{route(p['url'])[:50]}｜{'；'.join(flags(p))}")
            if len(marked) > 12:
                print(f"  ！…另 {len(marked) - 12} 頁有標記（status --full 看全部）")
        for i, p in enumerate(pages, 1):
            if p["status"] != "已讀" or not full:
                continue
            path = route(p["url"])
            tag = (f"{p['id']} {p.get('name', '')}" if p.get("id") else "（未編號）") + ("｜略過" if p.get("skip") else "")
            extra = (f"｜同型 {same[p['url']]} 頁" if p["url"] in same else "") + ("｜手動" if p.get("manual") else "") \
                + ("｜登入頁" if p.get("login_page") else "") + ("｜有變動" if p.get("changed") else "") + mobile_tag(p) \
                + (f"｜{p['suspect']}" if p.get("suspect") else "") + (f"｜注意：{p['warn'][-1]}" if p.get("warn") else "") + (f"｜跳出確認框 {len(p['dialogs'])} 次（已按取消）" if p.get("dialogs") else "")
            print(f"  #{i} {tag}｜{(p.get('title') or '')[:28]}｜{path[:60]}{extra}")
        for s in ("待登入", "待手動", "錯誤", "待讀"):
            rows = [f"#{i} {route(p['url'])[:60]}" + (f"（{p['note'][:60]}）" if p.get("note") else "")
                    for i, p in enumerate(pages, 1) if p["status"] == s]
            n_show = 8 if full else 5
            if rows:
                print(f"  {s}：" + "；".join(rows[:n_show]) + (f" …共 {len(rows)} 頁" if len(rows) > n_show else ""))
        skipped = [(i, p) for i, p in enumerate(pages, 1) if p["status"] == "略過"]
        if skipped:
            kinds: dict[str, list] = {}
            for i, p in skipped:
                note = p.get("note", "")
                kind = ("檔案下載" if p.get("download") or note.startswith("檔案下載") else
                        "排除規則" if note.startswith("符合排除規則") else "可能改資料" if "只讀不寫" in note else "其他")
                kinds.setdefault(kind, []).append((i, p))
            print("  略過：" + "、".join(f"{k} {len(v)} 頁" for k, v in kinds.items()))
            risky = kinds.get("可能改資料", []) + kinds.get("其他", [])
            for i, p in risky[:20]:   # 這類要讓使用者看過：誤擋時 set <站台> #序號 --include 放回來
                print(f"    #{i} {route(p['url'])[:70]}（{p.get('note', '')}）")
            if len(risky) > 20:
                print(f"    …另 {len(risky) - 20} 頁")
        if st.get("cross"):
            print("  連到其他站台：" + "、".join(f"{k}（{v['count']} 個連結）" for k, v in st["cross"].items()))
        if st.get("outside"):
            print("  同網域、在範圍外（未讀）：" + "、".join(f"{h}（{v['count']}）" for h, v in list(st["outside"].items())[:6])
                  + "；要納入時另加站台，或把起始網址改到上層")
        if st["external"]:
            print("  外站（不讀）：" + "、".join(f"{h}（{v['count']}）" for h, v in list(st["external"].items())[:8]))
        read = [p for p in pages if p["status"] == "已讀" and not p.get("skip")]
        yes = sum(p.get("mobile") in (True, MOBILE_YES) for p in read)
        no = [p for p in read if p.get("mobile") == MOBILE_NO]
        if read:
            print(f"  手機版：有手機版面 {yes} 頁、沒有 {len(no)} 頁、未判斷 {len(read) - yes - len(no)} 頁"
                  + (f"（沒有的原因：{no[0].get('mobile_why', '')}）" if no else ""))
        blocks, _ = shared_blocks(st, k)
        if blocks:
            print("  共用區塊：" + "；".join(f"{b['key']} {len(b['pages'])} 頁（{'、'.join(b['links'][:6])}）" for b in blocks))
        if not full:
            print(f"  → 逐頁清單 status {k} --full；全站摘要（分組、頁名、欄位與按鈕）summary {k}；單頁 show {k} #序號 --brief")


def field_text(f: dict) -> str:
    return (f["label"] or f.get("group") or f["placeholder"] or f["name"] or f["type"])[:20] + ("*" if f.get("required") else "")


def rule_text(rules: dict | None) -> str:
    """欄位驗證規則（網頁上的 maxlength、pattern、min／max、檔案類型、格式）寫成一句話。"""
    if not rules:
        return ""
    out = []
    if rules.get("format"):
        out.append({"email": "Email 格式", "tel": "電話格式", "number": "數字", "date": "日期", "url": "網址格式",
                    "datetime-local": "日期時間", "month": "年月", "time": "時間"}.get(rules["format"], rules["format"]))
    if rules.get("minlength") and rules.get("maxlength"):
        out.append(f"{rules['minlength']}～{rules['maxlength']} 字")
    elif rules.get("maxlength"):
        out.append(f"最多 {rules['maxlength']} 字")
    elif rules.get("minlength"):
        out.append(f"至少 {rules['minlength']} 字")
    if rules.get("min") or rules.get("max"):
        out.append(f"範圍 {rules.get('min', '')}～{rules.get('max', '')}")
    if rules.get("pattern"):
        out.append(f"格式規則 {rules['pattern'][:40]}")
    if rules.get("accept"):
        out.append(f"檔案 {rules['accept'][:40]}")
    return "；".join(out)


HIDDEN_NAMES = {"modals": "彈窗", "panels": "其他分頁籤", "collapsed": "摺疊內容", "menus": "下拉選單", "messages": "提示訊息"}


def hidden_text(hidden: dict | None, per: int = 3) -> str:
    """畫面上看不到（要點開才出現）的內容摘要。"""
    if not hidden:
        return ""
    return "；".join(f"{HIDDEN_NAMES.get(k, k)} {len(v)}：" + "、".join(x[:30] for x in v[:per]) + ("…" if len(v) > per else "")
                    for k, v in hidden.items() if v)


def tree_text(tree: list, kids: int = 6) -> str:
    """選單樹：第一層（子選單前幾項）。"""
    return "；".join(f"{n or '（無名稱）'}" + (f"（{'、'.join(k[0] for k in sub[:kids])}{'…' if len(sub) > kids else ''}）" if sub else "")
                    for n, _, sub in tree[:20])


def table_text(t: dict) -> str:
    from trace_svg import mask
    out = "/".join(t.get("columns", [])[:10]) + f"（{t.get('rows', 0)} 列"
    if t.get("pager"):
        out += f"，{t['pager'][:30]}"
    out += "）"
    if t.get("actions"):
        out += "；每列：" + "、".join(t["actions"][:4])
    if t.get("filters"):
        out += "；查詢條件：" + "、".join(t["filters"][:6])
    if t.get("sample"):
        out += "；範例：" + " | ".join(mask(c, "td")[0] for c in t["sample"][0][:6])
    return out


GENERIC_LINK = re.compile(r"^(更多|了解更多|查看更多|看更多|more|read more|詳細|詳情|檢視|查看|前往|點此|點我|這裡|here|>+|›+|»|→|\.+)$", re.I)
STEP_WORD = re.compile(r"^\s*(立即|馬上|免費|我要)?(下一步|繼續|開始|申請|申辦|註冊|登入|結帳|付款|購買|確認|前往|填寫|送出|加入|"
                       r"next|continue|start|apply|sign|checkout)\S{0,3}\s*$", re.I)   # 連結文字以動作開頭（「付款查詢專區」不算）


def link_graph(key: str, st: dict, caps: dict | None = None, every_text: bool = False) -> list[tuple[str, str, str, str, str]]:
    """頁面之間的連結：[(來源網址, 連結文字, 目的網址, 來源種類, 上下文)]，上下文是同一列第一格或清單項目的文字。只算內容裡的連結（選單與共用區塊另有選單樹），
    目的是同型或轉址時換成代表頁；只連到已讀頁面，同一對頁面只記第一個連結文字（every_text：每個不同的文字都記，上線對照比按鈕用）。"""
    idx = page_index(st)

    def rep(u: str) -> dict | None:
        q, hops = idx.get(norm(u)), 0
        while q and q["status"] in ("同型", "轉址") and q.get("same_as") and hops < 3:
            q, hops = idx.get(q["same_as"]), hops + 1
        return q if q and q["status"] == "已讀" and not q.get("skip") else None
    read = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("skip")]
    caps = {p["url"]: (caps or {}).get(p["url"]) or load_cap(key, p) or {} for p in read}
    # 沒用 header／nav 標記的側欄選單（後台常見）：同一個「文字→目的」出現在很多頁，就當成選單，不算頁面之間的連結
    freq: dict[tuple[str, str], int] = {}
    for p in read:
        for pair in {((text or "").strip(), norm(href)) for href, text, *rest in caps[p["url"]].get("links", []) if (rest[0] if rest else "a") != "m"}:
            freq[pair] = freq.get(pair, 0) + 1
    common = max(3, len(read) * 0.3)
    out, seen = [], set()
    for p in read:
        for href, text, *rest in caps[p["url"]].get("links", []):
            k = rest[0] if rest else "a"
            if k == "m" or freq.get(((text or "").strip(), norm(href)), 0) >= common:
                continue
            q = rep(href)
            pair = (p["url"], q["url"], (text or "").strip() if every_text else "") if q else None
            if not q or q["url"] == p["url"] or pair in seen:
                continue
            seen.add(pair)
            out.append((p["url"], (text or "").strip(), q["url"], k, rest[1] if len(rest) > 1 else ""))
    return out


def incoming_names(edges: list) -> dict[str, str]:
    """別頁連過來時最常用的連結文字（「了解更多」這類通用文字不算）：標題重複的頁面用它當名稱。
    同一個連結文字連到不同頁面（表格每列都叫「嵌入網址」）時，前面加上下文（同一列第一格：「7-11 ibon 嵌入網址」）。"""
    targets: dict[str, set] = {}
    for _, text, to, *_ in edges:
        targets.setdefault(re.sub(r"\s+", " ", text).strip(), set()).add(to)
    cnt: dict[str, dict[str, int]] = {}
    for _, text, to, _, ctx in edges:
        t = re.sub(r"\s+", " ", text).strip()
        if ctx and (len(targets.get(t, ())) > 1 or GENERIC_LINK.match(t) or not t):
            t = f"{ctx} {t}".strip() if t and not GENERIC_LINK.match(t) else ctx
        if 2 <= len(t) <= 24 and not GENERIC_LINK.match(t):
            cnt.setdefault(to, {})[t] = cnt.setdefault(to, {}).get(t, 0) + 1
    return {u: max(c, key=c.get) for u, c in cnt.items()}


def flow_chains(edges: list, limit: int = 8) -> list[list[tuple[str, str]]]:
    """可能的操作流程：沿著「申請、下一步、登入…」這類連結串起來的頁面（至少 3 頁）。回傳 [[(網址, 連結文字), …]]。"""
    nxt: dict[str, list[tuple[str, str]]] = {}
    for src, text, to, *_ in edges:
        if STEP_WORD.search(text or ""):
            nxt.setdefault(src, []).append((to, text))
    targets = {to for v in nxt.values() for to, _ in v}
    chains = []
    for start in [u for u in nxt if u not in targets] + [u for u in nxt if u in targets]:
        chain, cur = [(start, "")], start
        while cur in nxt and len(chain) < 8:
            step = next(((to, t) for to, t in nxt[cur] if to not in {c for c, _ in chain}), None)
            if not step:
                break
            chain.append(step)
            cur = step[0]
        if len(chain) >= 3 and not any(set(u for u, _ in chain) <= set(u for u, _ in c) for c in chains):
            chains.append(chain)
        if len(chains) >= limit:
            break
    return chains


def page_labels(read: list, caps: dict, core, edges: list) -> dict[str, str]:
    """頁名：網頁標題去掉全站前後綴；標題重複（例如整站都叫「○○平台」）時依序改用頁面大標題、別頁連過來的連結文字。"""
    t0 = {p["url"]: core(p.get("title", "")).strip() for _, p in read}
    dup = {t for t in t0.values() if list(t0.values()).count(t) > 1}
    h1 = {p["url"]: next((x for tag, x in (caps.get(p["url"]) or {}).get("sem", {}).get("h", []) if tag in ("h1", "h2") and x), "")
          for _, p in read if not t0[p["url"]] or t0[p["url"]] in dup}
    hdup = {h for h in h1.values() if h and list(h1.values()).count(h) > 1}
    inc = incoming_names(edges)
    out = {}
    for _, p in read:
        u, t = p["url"], t0[p["url"]]
        if not t or t in dup:
            h = h1.get(u, "")
            t = (h if h and h not in hdup else "") or inc.get(u) or h or p.get("link_text", "") or t
        out[u] = t[:20]
    return out


SEARCH_WORD = re.compile(r"查詢|搜尋|搜索|search|篩選", re.I)
SUBMIT_WORD = re.compile(r"送出|儲存|存檔|確認|確定|申請|新增|建立|下一步|登入|註冊|更新|上傳|修改|提交|變更|付款|結帳|寄送|發送|"
                         r"submit|save|confirm|apply|next|sign|register|update|upload|send", re.I)


def site_buttons(caps) -> set[str]:
    """出現在一半以上頁面的按鈕（頁首的登入、註冊）：不是該頁表單自己的按鈕。"""
    caps = list(caps)
    freq: dict[str, int] = {}
    for c in caps:
        for b in set((c.get("sem") or {}).get("buttons", [])):
            freq[b] = freq.get(b, 0) + 1
    return {b for b, n in freq.items() if n >= max(3, len(caps) / 2)}


def suggest_captures(cap: dict, has_next: bool = False, common: set | frozenset = frozenset()) -> list[str]:
    """網址到不了、但頁面裡看得出來的畫面：建議請使用者操作到該畫面後 snap 補擷取。
    has_next：本頁有「下一步、確認…」連結連到已讀頁面（後續步驟已經讀到），多步驟就不再建議。"""
    sem = cap.get("sem") or {}
    out = []
    fields = [f for f in sem.get("fields", []) if f.get("type") not in ("hidden",)]
    btns = [re.sub(r"\s+", "", b) if re.fullmatch(r"(\S\s)+\S", b or "") else b   # 「確 認 送 出」→「確認送出」
            for b in sem.get("buttons", []) if b not in common]
    tables = [t for t in sem.get("tables", []) if t.get("columns")]
    filters = {x for t in tables for x in t.get("filters", [])}
    form = [f for f in fields if (f.get("label") or f.get("group") or f.get("name")) not in filters]
    # 頁首的「登入、註冊」在前面，表單自己的按鈕在後面：取最後一個像送出的按鈕
    sub = next((b for b in reversed(btns) if b and SUBMIT_WORD.search(b) and not SEARCH_WORD.search(b) and not DANGER.search(b)
                and not re.search(r"登出|取消|返回|清除|重設|重新", b)), "")
    msgs = (sem.get("hidden") or {}).get("messages", [])
    if form and sub and not sem.get("password"):
        out.append(f"按「{sub[:10]}」後的畫面（成功、錯誤提示" + (f"，例如「{msgs[0][:16]}」" if msgs else "") + "）")
    elif form and any(SEARCH_WORD.search(b) for b in btns):
        if not tables:
            out.append("查詢結果（有資料、查無資料）")
    elif len(form) >= 2 and not sem.get("password") and not btns:
        out.append(f"填寫 {len(form)} 個欄位後送出的畫面（成功、錯誤提示）")
    for t in tables:
        if not t.get("rows"):
            out.append(f"列表「{'/'.join(t['columns'][:3])}」有資料的狀態")
    hid = sem.get("hidden") or {}
    act = lambda x: "個欄位）" in x  # noqa: E731   有欄位的彈窗、分頁籤是另一個操作畫面；純說明的只計數
    short = lambda x: re.split(r"[（：]", x)[0][:20]  # noqa: E731
    for m in [m for m in hid.get("modals", []) if act(m)][:3]:
        out.append(f"彈窗「{short(m)}」" + (f"（{m.split('（')[1].split('）')[0]}）" if "（" in m else ""))
    for x in [x for x in hid.get("panels", []) if act(x)][:3]:
        out.append(f"分頁籤「{short(x)}」")
    info = sum(1 for m in hid.get("modals", []) if not act(m)) + sum(1 for x in hid.get("panels", []) if not act(x))
    if info and out:
        out.append(f"另有說明用的彈窗或分頁籤 {info} 個")
    st = sem.get("steps") if not has_next and form else None
    if st and st.get("items"):
        cur = st.get("current", 0)
        rest = st["items"][cur + 1:]
        if rest:
            out.append("多步驟的後續步驟：" + "、".join(x[:12] for x in rest[:5]))
    elif st and st.get("text"):
        out.append(f"多步驟的其他步驟（頁面上有「{st['text'][:16]}」）")
    return out


def cmd_summary(a) -> int:
    """全站摘要：依路徑分組，每組列頁名、主要欄位、按鈕、表格欄位；加上選單項目（含隱藏的子選單）。
    給確認題與編號用，取代逐頁 show（全站約 1–3k token）。"""
    st = load_state(a.site)
    pages = st["pages"]
    read = [(i, p) for i, p in enumerate(pages, 1) if p["status"] == "已讀" and not p.get("skip")]
    if not read:
        print("還沒有已讀的頁面（先 crawl）")
        return 1
    core = title_core([p.get("title", "") for _, p in read])
    caps = {p["url"]: load_cap(a.site, p) or {} for _, p in read}
    # 出現在一半以上頁面的按鈕、欄位（頁首的登入、搜尋等）不逐組重複列
    freq: dict[str, int] = {}
    for c in caps.values():
        sem = c.get("sem", {})
        for x in set(sem.get("buttons", [])) | {field_text(f) for f in sem.get("fields", [])}:
            freq[x] = freq.get(x, 0) + 1
    common = {x for x, n in freq.items() if n >= max(3, len(read) / 2)}
    same = {}
    for p in pages:
        if p["status"] == "同型":
            same[p["same_as"]] = same.get(p["same_as"], 0) + 1
    cnt = {s: sum(p["status"] == s for p in pages) for s in STATUSES}
    print(f"■ {a.site} 全站摘要｜" + "、".join(f"{s} {n}" for s, n in cnt.items() if n)
          + f"｜已編號 {sum(1 for _, p in read if p.get('id'))} 頁")
    blocks, _ = shared_blocks(st, a.site)
    for b in blocks:
        if b.get("tree") and any(sub for _, _, sub in b["tree"]):
            print(f"選單樹 {b['key']}：" + tree_text(b["tree"]))
        else:
            print(f"選單 {b['key']}：" + "、".join(b["links"][:40])
                  + (f"｜隱藏的子選單：{'、'.join(b['hidden'][:30])}" if b.get("hidden") else ""))
    if common:
        print("全站共通（各組不重列）：" + "、".join(sorted(common)[:15]))
    edges = link_graph(a.site, st, caps)
    label = page_labels(read, caps, core, edges)
    ref = {p["url"]: (f"{p['id']} {p.get('name', '')}" if p.get("id") else f"#{i} {label[p['url']]}") for i, p in read}

    groups: dict[str, list] = {}
    for i, p in read:
        groups.setdefault(folder(p["url"]), []).append((i, p))
    for g, items in groups.items():
        print(f"[{g}] {len(items)} 頁" + (f"＋同型 {sum(same.get(p['url'], 0) for _, p in items)}"
                                          if any(p["url"] in same for _, p in items) else ""))
        names = []
        for i, p in items:
            names.append(ref[p["url"]] + (f"(+{same[p['url']]})" if p["url"] in same else "") + ("！" if flags(p) else ""))
        print("  頁：" + "、".join(names))
        flds, btns, cols, hid = [], [], [], {}
        for _, p in items:
            sem = caps[p["url"]].get("sem", {})
            for k, v in (sem.get("hidden") or {}).items():
                hid.setdefault(k, [])
                hid[k] += [x for x in v if x not in hid[k]]
            for x in (field_text(f) for f in sem.get("fields", [])):
                if x not in common and x not in flds and not x.strip("*").isdigit():
                    flds.append(x)
            for x in sem.get("buttons", []):
                if x and x not in common and x not in btns:
                    btns.append(x)
            for t in sem.get("tables", []):
                c = table_text(t) if t.get("columns") else ""
                if c and c not in cols:
                    cols.append(c)
        if flds:
            print("  欄位：" + "、".join(flds[:12]) + (f"…等 {len(flds)} 個" if len(flds) > 12 else ""))
        if btns:
            print("  按鈕：" + "、".join(btns[:12]) + (f"…等 {len(btns)} 個" if len(btns) > 12 else ""))
        if cols:
            print("  表格：" + "｜".join(cols[:3]) + (f"…等 {len(cols)} 個" if len(cols) > 3 else ""))
        if hid:
            print("  點開才看得到：" + hidden_text(hid))
    if a.links:
        print(f"頁面之間（內容裡的連結，選單除外）{len(edges)} 個：")
        by: dict[str, list[str]] = {}
        for src, text, to, *_ in edges:
            by.setdefault(src, []).append(f"「{text[:12] or '圖片連結'}」→{ref[to].split(' ')[0]}")
        for src, items in by.items():
            print(f"  {ref[src]}：" + "、".join(items))
    else:
        chains = flow_chains(edges)
        print(f"頁面之間：內容裡的連結 {len(edges)} 個（summary {a.site} --links 逐條）"
              + ("；流程線索：" + "｜".join(" → ".join((f"「{t[:8]}」" if t else "") + ref[u] for u, t in c) for c in chains) if chains else ""))
    nexts = {src for src, text, *_ in edges if STEP_WORD.search(text or "")}
    kinds: dict[str, list[str]] = {}   # 同一種建議（例如「查詢結果」）合併列出頁面
    for _, p in read:
        for x in suggest_captures(caps[p["url"]], p["url"] in nexts, common):
            if not x.startswith("另有"):
                kinds.setdefault(x, []).append(ref[p["url"]].split(" ")[0] if p.get("id") else ref[p["url"]])
    if kinds:
        rows = [f"{k}：{'、'.join(v[:6])}" + (f"…共 {len(v)} 頁" if len(v) > 6 else "") for k, v in kinds.items()]
        print("建議補擷取（網址到不了；確認題問要不要補，要補用 login＋snap）：" + "；".join(rows[:12])
              + (f"；…另 {len(rows) - 12} 項" if len(rows) > 12 else ""))
    marked = [(i, p) for i, p in read if flags(p)]
    if marked:
        print("！要留意：" + "；".join(f"#{i} {'、'.join(flags(p))}" for i, p in marked[:10]) + (" …" if len(marked) > 10 else ""))
    print(f"→ 單頁細節 show {a.site} #序號 --brief（約 200 token）；完整 show {a.site} #序號")
    return 0


def print_page_links(key: str, st: dict, p: dict, cap: dict, brief: bool = False) -> None:
    """單頁的連出、連入（內容裡的連結）與建議補擷取。"""
    edges = link_graph(key, st)
    num = {q["url"]: i for i, q in enumerate(st["pages"], 1)}
    ref = lambda u: (page_index(st)[u].get("id") or f"#{num[u]}")  # noqa: E731
    out = [f"「{t[:12] or '圖片連結'}」→{ref(to)}" for src, t, to, *_ in edges if src == p["url"]]
    inc = [f"{ref(src)}「{t[:12] or '圖片連結'}」" for src, t, to, *_ in edges if to == p["url"]]
    n = 8 if brief else 20
    if out:
        print("連到：" + "、".join(out[:n]) + (f"…共 {len(out)} 個" if len(out) > n else ""))
    if inc:
        print("從這些頁連過來：" + "、".join(inc[:n]) + (f"…共 {len(inc)} 個" if len(inc) > n else ""))
    allcaps = [load_cap(key, q) or {} for q in st["pages"] if q["status"] == "已讀" and not q.get("skip")]
    sg = suggest_captures(cap, any(src == p["url"] and STEP_WORD.search(t or "") for src, t, *_ in edges), site_buttons(allcaps))
    if sg:
        print("建議補擷取：" + "、".join(sg))


def cmd_show(a) -> int:
    st = load_state(a.site)
    p = resolve(st, a.ref)
    cap = load_cap(a.site, p)
    if not cap:
        print(f"{a.ref} 還沒有擷取資料（狀態：{p['status']}）")
        return 1
    if a.brief:   # 精簡：標題、欄位、按鈕、表格欄位、標記，不列內容文字（約 200 token）
        sem = cap["sem"]
        print(f"{p.get('id', '')} {p.get('name', '')}｜{sem['title'][:40]}｜{route(p['url'])[:70]}")
        if sem["h"]:
            print("標題：" + "｜".join(s[:30] for _, s in sem["h"][:5]))
        if sem["fields"]:
            print("欄位：" + "、".join(field_text(f) + f"({f['type']}" + (f"，{rule_text(f.get('rules'))}" if f.get("rules") else "")
                                      + (f"：{'/'.join(f['options'][:5])}" if f.get("options") and f["type"] in ("radio", "checkbox") else "") + ")"
                                      for f in sem["fields"][:15])
                  + (f"…共 {len(sem['fields'])} 個" if len(sem["fields"]) > 15 else ""))
        if sem["buttons"]:
            print("按鈕：" + "、".join(b[:16] for b in sem["buttons"][:12]))
        for t in [t for t in sem["tables"] if t.get("columns")][:2]:
            print("表格：" + table_text(t))
        if sem.get("hidden"):
            print("點開才看得到：" + hidden_text(sem["hidden"]))
        print_page_links(a.site, st, p, cap, brief=True)
        if flags(p):
            print("！" + "；".join(flags(p)))
        return 0
    _, per_page = shared_blocks(st, a.site)
    boxes = [b for _, b in per_page.get(p["url"], [])]
    from trace_svg import inside
    print(f"{p.get('id', '')} {p.get('name', '')}｜{cap['sem']['title']}｜{p['url']}｜{cap['size'][0]}×{cap['size'][1]}")
    print("標題：" + "｜".join(f"{t} {s}" for t, s in cap["sem"]["h"][:12]))
    texts = []
    for e in cap["els"]:
        if e[0] == "t" and not any(inside(e, b) for b in boxes) and e[5] not in texts:
            texts.append(e[5])
    body = "／".join(texts)
    print("內容文字：" + (body[:900] + "…" if len(body) > 900 else body))
    if cap["sem"]["fields"]:
        print("欄位：" + "；".join(f"{field_text(f).rstrip('*')}（{f['type']}{'，必填' if f['required'] else ''}"
                                 + (f"，{rule_text(f.get('rules'))}" if f.get("rules") else "")
                                 + (f"，選項 {'/'.join(f['options'][:6])}" if f.get('options') else "") + "）" for f in cap["sem"]["fields"][:25]))
    if cap["sem"]["buttons"]:
        print("按鈕：" + "、".join(cap["sem"]["buttons"][:20]))
    for t in [t for t in cap["sem"]["tables"] if t.get("columns")][:4]:
        print(f"表格：{t['caption']} " + table_text(t))
    if cap["sem"].get("hidden"):
        print("點開才看得到：" + hidden_text(cap["sem"]["hidden"], per=8))
    if cap["sem"].get("frames"):
        print("內嵌頁面：" + "、".join(f"{s or '（無網址）'}" + ("" if ok else "（跨網域，未讀）") for s, ok in cap["sem"]["frames"][:5]))
    print_page_links(a.site, st, p, cap)
    imgs = [e for e in cap["els"] if e[0] in ("i", "v")]
    print(f"圖片 {len(imgs)} 張（已存小圖 {len(cap.get('img', {}))}）｜共用區塊：{'、'.join(k for k, _ in per_page.get(p['url'], [])) or '無'}")
    return 0


# ---------- 編號 ----------

def site_region(site: dict, url: str) -> dict:
    reg = site.get("region")
    if isinstance(reg, dict):
        path = urlparse(url).path
        for prefix in sorted(reg, key=len, reverse=True):
            if path.startswith(prefix):
                reg = reg[prefix]
                break
        else:
            reg = next(iter(reg.values()))
    for r in CONFIG["regions"]:
        if reg in (r.get("name"), r.get("column")):
            return r
    raise SystemExit(f"錯誤｜站台 {site['key']} 的區域「{reg}」不在 project.json › regions（可用：{'、'.join(REGIONS)}）")


def used_ids() -> set[str]:
    ids = {s.key for s in spec_sections()} | set(screen_files())
    for s in sites():
        ids |= {p["id"] for p in load_state(s["key"])["pages"] if p.get("id")}
    return ids


def title_core(titles: list[str]) -> callable:
    """去掉全站共同的標題前後綴（例如「｜藍新金流服務平台」）。"""
    seps = r"\s*[|｜\-–—_:：]\s*"
    parts = [re.split(seps, t) for t in titles if t]
    common = {}
    for ps in parts:
        if len(ps) > 1:
            for x in (ps[0], ps[-1]):
                common[x] = common.get(x, 0) + 1
    noise = {x for x, n in common.items() if n >= max(2, len(parts) // 3)}

    def core(t: str) -> str:
        ps = [x for x in re.split(seps, t or "") if x and x not in noise]
        return ps[0] if ps else (t or "")
    return core


def safe_name(s: str) -> str:
    s = (s or "").replace("/", "／").replace(":", "：").replace("|", "｜")
    s = re.sub(r'[\\*?"<>#]', "", s).strip()
    s = re.sub(r"\s+", " ", s)
    return s[:24]


def cmd_plan(a) -> int:
    site = site_of(a.site)
    no_compare(site, "編頁面 ID")
    st = load_state(a.site)
    used = used_ids()
    core = title_core([p.get("title", "") for p in st["pages"] if p["status"] == "已讀"])
    names = {p.get("name") for p in st["pages"] if p.get("id")}
    inc = incoming_names(link_graph(a.site, st))
    todo = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("id") and not p.get("skip")]
    base = {p["url"]: p.get("name") or safe_name(core(p.get("title", ""))) or safe_name(p.get("link_text", "")) or "未命名頁面" for p in todo}
    clash = {n for n in base.values() if list(base.values()).count(n) > 1}   # 這次要編的頁面彼此同名：每一頁都改用能區分的名稱
    n_new = 0
    for p in st["pages"]:
        if p["status"] != "已讀" or p.get("id") or p.get("skip"):
            continue
        r = site_region(site, p["url"])
        prefix = r["prefix"]
        num = 1
        while f"{prefix}{num:0{_DIGITS}d}" in used:
            num += 1
        pid = f"{prefix}{num:0{_DIGITS}d}"
        used.add(pid)
        name = base[p["url"]]
        if name in names or name in clash or name == safe_name(site.get("name", "")):
            cap = load_cap(a.site, p) or {}
            h1 = next((s for t, s in cap.get("sem", {}).get("h", []) if t in ("h1", "h2")), "")
            alt = next((x for x in (safe_name(h1), safe_name(inc.get(p["url"], "")), safe_name(p.get("link_text", ""))) if x and x not in names and x not in clash), "")
            name = alt or f"{name}{num}"
        names.add(name)
        p.update(id=pid, name=name, region=r["name"])
        n_new += 1
    save_state(a.site, st)
    print(f"新編號 {n_new} 頁（ID 依區域字首；名稱取自網頁標題，去掉全站共同的前後綴）")
    if a.full:
        for i, p in enumerate(st["pages"], 1):
            if p.get("id"):
                print(f"  #{i} {p['id']}｜{p['name']}｜{p['region']}｜{route(p['url'])[:50]}" + ("｜略過" if p.get("skip") else ""))
    else:
        by_reg: dict[str, list[str]] = {}
        for p in st["pages"]:
            if p.get("id") and p["status"] == "已讀":
                by_reg.setdefault(p.get("region", ""), []).append(p["id"])
        for reg, ids in by_reg.items():
            ids = sorted(ids)
            print(f"  {reg}：{ids[0]}～{ids[-1]} 之間 {len(ids)} 頁" if len(ids) > 1 else f"  {reg}：{ids[0]}")
        dup = [n for n in {p.get("name") for p in st["pages"] if p.get("id")} if n and sum(q.get("name") == n for q in st["pages"]) > 1]
        if dup:
            print("  名稱重複：" + "、".join(dup[:10]))
        print(f"  各頁 ID 與名稱看 summary {a.site}（依分組列出）；逐頁清單 plan {a.site} --full")
    print("要改 ID、名稱或不納入：rebuild.py set <站台> <#序號> --id … --name … --skip")
    return 0


def cmd_set(a) -> int:
    if a.id or a.name or a.desc:
        no_compare(site_of(a.site), "設定頁面 ID、名稱、說明（只有 --skip、--include 可用）")
    st = load_state(a.site)
    p = resolve(st, a.ref)
    if a.id:
        if not PAGE_RE.match(a.id):
            print(f"錯誤｜{a.id} 不符合頁面 ID 規則")
            return 1
        if a.id != p.get("id") and a.id in used_ids():
            print(f"錯誤｜{a.id} 已被使用")
            return 1
        p["id"] = a.id
        p["region"] = expected_region(a.id)
    if a.name:
        p["name"] = safe_name(a.name)
    if a.desc:
        p["desc"] = a.desc
    if a.skip:
        p["skip"] = True
    if a.include:
        p.pop("skip", None)
        p["include"] = True
        if p["status"] in ("略過", "同型"):
            p["status"] = "待讀"
    save_state(a.site, st)
    print(f"已更新｜{p.get('id', '')} {p.get('name', '')} {p['url']}" + ("（略過）" if p.get("skip") else ""))
    return 0


# ---------- 起稿片段 ----------

def page_desc_text(p: dict, cap: dict | None) -> str:
    if p.get("desc"):
        return p["desc"]
    if cap:
        h = [s for t, s in cap["sem"]["h"] if s]
        if h:
            return f"{h[0]}（現況頁面）"
    return f"{p.get('name', '')}（現況頁面）"


def cmd_draft(a) -> int:
    site = site_of(a.site)
    no_compare(site, "產生起稿片段")
    st = load_state(a.site)
    blocks, _ = shared_blocks(st, a.site)
    header = next((b for b in blocks if b["kind"] in ("header", "side")), None)
    regions: dict[str, dict] = {}
    for p in st["pages"]:
        if not p.get("id") or p.get("skip"):
            continue
        r = site_region(site, p["url"])
        reg = regions.setdefault(r["name"], {"name": r["name"], "column": r.get("column"), "prefix": r.get("prefix"),
                                             "desc": site.get("name", ""), "nodes": {}})
        seg = [s for s in urlparse(p["url"]).path.split("/") if s]
        node = seg[0] if seg else "首頁"
        cap = load_cap(a.site, p)
        reg["nodes"].setdefault(node, []).append({"id": p["id"], "name": p["name"], "desc": page_desc_text(p, cap),
                                                  "source": f"{p['url'].split('#')[0]}（{TODAY} 擷取）"})
    edges = link_graph(a.site, st)
    ids = {p["url"]: p["id"] for p in st["pages"] if p.get("id")}
    links_out = [[ids[s], t, ids[d]] for s, t, d, *_ in edges if s in ids and d in ids]
    nexts = {s for s, t, *_ in edges if STEP_WORD.search(t or "")}
    btn_common = site_buttons(load_cap(a.site, p) or {} for p in st["pages"] if p["status"] == "已讀" and not p.get("skip"))
    out = {"_說明": "網站重建的起稿片段：把 regions 併入完整的起稿描述（draft_apply.py --example 看格式），"
                   "節點依網站選單重新整理、補 title／desc；refs 寫站台。draft_apply 產生的示意圖會在 rebuild.py build 時換成描摹版。"
                   "links 是頁面之間的連結 [來源 ID, 連結文字, 目的 ID]（選單除外），flow_hint 是沿著「申請、下一步…」串起來的流程線索，"
                   "寫 flows 與頁面 buttons（[文字, \"前往 ID\"]）時參考；suggest_capture 是網址到不了、建議補擷取的畫面。",
           "refs": [{"file": site["url"], "about": f"現有網站（{site.get('name', '')}），{TODAY} 擷取 {sum(1 for p in st['pages'] if p.get('id'))} 頁",
                     "used_for": "頁面清單、畫面、欄位、名詞"}],
           "menu_hint": header["links"] if header else [],
           "menu_tree": [{"title": n, "url": u, "items": [k[0] for k in sub]} for n, u, sub in (header.get("tree") or [])] if header else [],
           "links": links_out,
           "flow_hint": [[(ids.get(u, u), t) for u, t in c] for c in flow_chains(edges)],
           "suggest_capture": {p["id"]: x for p in st["pages"] if p.get("id") and p["status"] == "已讀" and not p.get("skip")
                               for x in [suggest_captures(load_cap(a.site, p) or {}, p["url"] in nexts, btn_common)] if x},
           "regions": [dict(r, nodes=[{"title": k, "desc": "", "pages": v} for k, v in r["nodes"].items()]) for r in regions.values()]}
    path = WORK / a.site / "_起稿片段.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"已產生 {path.relative_to(ROOT)}（{sum(len(n['pages']) for r in out['regions'] for n in r['nodes'])} 頁；選單：{'、'.join(out['menu_hint'][:10])}）")
    return 0


# ---------- 產生 ----------

def data_uris(key: str, cap: dict) -> dict[str, str]:
    import base64
    mime = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "svg": "image/svg+xml"}
    out = {}
    for url, name in (cap.get("img") or {}).items():
        f = cap_dir(key) / "img" / name
        if f.exists():
            out[url] = f"data:{mime[name.rsplit('.', 1)[1]]};base64," + base64.b64encode(f.read_bytes()).decode()
    return out


def fragment_file(menu_key: str, mobile: bool = False) -> Path:
    return SHARED / f"{menu_key}{'.mobile' if mobile else ''}.svg"


def write_fragment(menu_key: str, inner: str, box: list, mobile: bool) -> None:
    SHARED.mkdir(parents=True, exist_ok=True)
    w = MW if mobile else VW
    fragment_file(menu_key, mobile).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{box[3]}" viewBox="0 0 {w} {box[3]}">\n'
        f"<!-- 共用區塊外觀（網站重建擷取）：nav.py 依本檔更新各頁的 <g data-nav=\"{menu_key}\">；改選單時改本檔與網站地圖共用選單表 -->\n"
        f"{inner}\n</svg>\n", encoding="utf-8")


def read_fragment(menu_key: str, mobile: bool = False) -> str | None:
    from nav import captured_inner
    return captured_inner(menu_key, mobile)


def protected(pid: str, path: Path, recorded: str | None) -> str:
    """要覆蓋的 SVG 是否安全：本工具上次產生的、或 mockup 初稿未手改 → ''；否則回傳原因。"""
    if not path.exists():
        return ""
    sha = file_sha(path)
    if recorded and sha == recorded:
        return ""
    d = DESC / f"{pid}.json"
    if d.exists():
        try:
            if json.loads(d.read_text(encoding="utf-8")).get("_sha") == sha:
                return ""
        except json.JSONDecodeError:
            pass
    return "SVG 已手動修改，不覆蓋"


def desc_json(p: dict, cap: dict, svg: Path, links: list[tuple[str, str]] | None = None) -> dict:
    """links：本頁內容裡連到其他已編號頁面的連結 [(連結文字, 目的 ID)]，寫成 {label, to}，燈箱依此在畫面加「點按鈕換頁」熱區。"""
    from trace_svg import mask
    sem = cap["sem"]
    rows = []
    to = {t: d for t, d in (links or []) if t}

    def fd(f: dict) -> dict:
        return {"label": (f["label"] or f.get("group") or f["placeholder"] or f["name"] or "欄位") + ("*" if f["required"] else ""),
                "type": {"password": "text", "email": "text", "tel": "text", "number": "text", "search": "text",
                         "file": "upload"}.get(f["type"], f["type"] if f["type"] in ("text", "select", "date", "textarea", "radio", "checkbox") else "text"),
                **({"options": f["options"]} if f.get("options") else {}),
                **({"rule": rule_text(f.get("rules"))} if f.get("rules") else {})}
    tables = [t for t in sem["tables"] if t.get("columns")]
    filt = {x for t in tables for x in t.get("filters", [])}
    form = [fd(f) for f in sem["fields"] if (f["label"] or f.get("group") or f["name"]) not in filt]
    if form:
        rows.append([{"type": "form", "title": "表單", "fields": form}])
    for t in tables:
        fl = [fd(f) for f in sem["fields"] if (f["label"] or f.get("group") or f["name"]) in t.get("filters", [])]
        if fl:
            rows.append([{"type": "filters", "title": "查詢條件", "fields": fl}])
        b = {"type": "table", "title": t["caption"] or "列表", "columns": t["columns"]}
        if t.get("sample"):
            b["rows"] = [[mask(c, "td")[0] for c in r[:len(t["columns"])]] for r in t["sample"]]
        if t.get("actions"):
            b["row_actions"] = t["actions"]
        if t.get("pager"):
            b["pager"] = t["pager"]
        rows.append([b])
    if sem["buttons"]:
        rows.append([{"type": "actions", "buttons": [{"label": b, "to": to[b]} if b in to else b for b in sem["buttons"][:12]]}])
    meta = {"site": p.get("site"), "headings": sem["h"][:20]}
    rest = [{"label": t, "to": d} for t, d in (links or []) if t and t not in sem["buttons"][:12]]
    if rest:
        meta["links"] = rest[:40]   # 內容裡的其他連結（選單除外）
    if sem.get("hidden"):
        meta["hidden"] = sem["hidden"]   # 要點開才看得到的彈窗、分頁籤、摺疊內容、下拉選單、提示訊息
    return {"id": p["id"], "name": p["name"], "desc": p.get("desc") or "", "source": p["url"].split("#")[0],
            "rebuild": meta, "rows": rows, "_sha": file_sha(svg)}


def insert_stub(doc: str, pid: str, block: list[str]) -> str:
    from _common import spec_sections as secs
    lines = doc.split("\n")
    pages = [s for s in secs(doc) if PAGE_RE.match(s.key)]
    after = [s for s in pages if s.key > pid]
    if after:
        at = after[0].start - 1
    elif pages:
        at = pages[-1].end
    else:
        at = next((i for key in ("## 跨頁流程", "## 流程頁面順序", "## 更新紀錄") for i, ln in enumerate(lines) if ln.strip() == key), len(lines))
    return "\n".join(lines[:at] + block + lines[at:])


def set_mobile_line(doc: str, pid: str, value: str) -> str:
    sec = next((s for s in spec_sections(doc) if s.key == pid), None)
    if not sec:
        return doc
    lines = doc.split("\n")
    for i in range(sec.start - 1, sec.end):
        if lines[i].startswith(MOBILE_KEY):
            lines[i] = MOBILE_KEY + value
            break
    return "\n".join(lines)


def section_of(text: str, heading: str) -> tuple[int, int] | None:
    m = re.search(rf"^{re.escape(heading)}\s*$", text, re.M)
    if not m:
        return None
    nxt = re.search(r"^## ", text[m.end():], re.M)
    return m.end(), (m.end() + nxt.start() if nxt else len(text))


def add_sitemap_buttons(site: dict, pages: list[dict]) -> list[str]:
    """網站地圖沒有按鈕的頁面：加到該區域的「<站台>（網站重建，待整理）」節點，並更新全站區域表的頁數。"""
    have = {pid for items in sitemap_buttons().values() for pid, _, _ in items}
    todo = [p for p in pages if p["id"] not in have]
    if not todo:
        return []
    text = read(SITEMAP)
    spec_name = SPEC.name
    for region in dict.fromkeys(expected_region(p["id"]) for p in todo):
        items = [p for p in todo if expected_region(p["id"]) == region]
        node = f"#### {site.get('name') or site['key']}（{'上線對照新增' if is_compare(site) else '網站重建'}，待整理）"
        lines = []
        for p in items:
            lines += [f"- [{p['id']}]({spec_name}#{p['id'].lower()}) {p['name']}", f"  - 說明：{p['_desc']}"]
        span = section_of(text, "## 網站地圖節點")
        if not span:
            raise SystemExit("錯誤｜網站地圖.md 沒有「## 網站地圖節點」章節")
        body = text[span[0]:span[1]]
        rm = re.search(rf"^### {re.escape(region)}\s*$", body, re.M)
        if not rm:
            body = body.rstrip("\n") + f"\n\n### {region}\n\n_{site.get('name', '')}_\n\n"
            rm = re.search(rf"^### {re.escape(region)}\s*$", body, re.M)
        rend = re.search(r"^### ", body[rm.end():], re.M)
        rend = rm.end() + rend.start() if rend else len(body)
        region_body = body[rm.end():rend]
        nm = region_body.find(node)
        if nm >= 0:
            nend = re.search(r"^#{3,4} ", region_body[nm + len(node):], re.M)
            at = nm + len(node) + (nend.start() if nend else len(region_body) - nm - len(node))
            new_region = region_body[:at].rstrip("\n") + "\n" + "\n".join(lines) + "\n\n" + region_body[at:].lstrip("\n")
        else:
            new_region = region_body.rstrip("\n") + "\n\n" + node + "\n\n" + \
                f"依現有網站 {site['url']} 擷取（{TODAY}），節點待依網站選單整理。\n\n頁面／按鈕：\n" + "\n".join(lines) + "\n\n"
        body = body[:rm.end()] + new_region + body[rend:]
        text = text[:span[0]] + body + text[span[1]:]
    write_counts = sitemap_buttons(text)
    for region, items in write_counts.items():
        text = re.sub(rf"^(\| {re.escape(region)} \|[^|\n]*\| )(\d+)( \|)$", lambda m: f"{m.group(1)}{len(items)}{m.group(3)}", text, flags=re.M)
    SITEMAP.write_text(text, encoding="utf-8")
    return [p["id"] for p in todo]


def write_menus() -> list[str]:
    """共用選單表（全部站台）：依各頁 SVG 實際含有的 <g data-nav> 重寫 captured 選單；
    其他選單移除改用描摹版的頁面（重建頁面的選單由擷取外觀負責）。"""
    from _common import expand_ids, mobile_files
    menus, _ = all_shared()
    files, mfiles = screen_files(), mobile_files()
    has = lambda path, key: path is not None and f'data-nav="{key}"' in read(path)
    traced, site_name = set(), {}
    for s in sites():
        site_name[s["key"]] = s
        traced |= {p["id"] for p in load_state(s["key"])["pages"] if p.get("svg_sha") and not p.get("skip")}
    text = read(SITEMAP)
    span = section_of(text, "## 共用選單")
    if not span:
        raise SystemExit("錯誤｜網站地圖.md 沒有「## 共用選單」章節")
    body = re.sub(r"^無（沒有後台區域）。\s*$", "", text[span[0]:span[1]], flags=re.M)
    notes, kept = [], []
    for ch in re.split(r"(?=^### )", body, flags=re.M):
        m = re.match(r"### .+?（nav: ([\w-]+)）", ch)
        if not m:
            kept.append(ch)
            continue
        if m.group(1) in menus or "- 樣式：captured" in ch:
            continue   # captured 選單全部重寫
        pm = re.search(r"^- 套用頁面：(.*)$", ch, re.M)
        if pm:
            pages = expand_ids(pm.group(1))
            left = [x for x in pages if x not in traced]
            if left != pages:
                if not left:
                    notes.append(f"移除選單 {m.group(1)}（頁面都改用擷取外觀）")
                    continue
                ch = ch.replace(pm.group(0), "- 套用頁面：" + " ".join(left))
                ch = re.sub(r"^(\|\s*\d+\s*\|[^|]*\|)([^|\n]*)(\|)",
                            lambda r: r.group(1) + " " + " ".join(x for x in r.group(2).split() if x not in traced) + " " + r.group(3),
                            ch, flags=re.M)
                notes.append(f"選單 {m.group(1)} 移除 {len(pages) - len(left)} 頁")
        kept.append(ch)
    kind_name = {"header": "頁首", "side": "側欄", "footer": "頁尾"}
    new = []
    for key, b in menus.items():
        ids = sorted(pid for pid, path in files.items() if has(path, key))
        if not ids:
            continue
        site = site_name[b["site"]]
        lines = [f"### {site.get('name') or site['key']}{kind_name[b['kind']]}（nav: {key}）", "", "- 樣式：captured"]
        if any(has(mfiles.get(i), key) for i in ids):
            lines.append("- 手機版樣式：captured-mobile")
        lines += [f"- 外觀：`screens/_shared/{key}.svg`（網站重建擷取；改選單時改外觀檔與下表，再執行 nav.py）",
                  f"- 套用頁面：{' '.join(ids)}", f"- 來源：{site['url']}（網站重建擷取）", "",
                  "| 順序 | 選單項目 | 反白頁面 |", "|---:|---|---|"]
        lines += [f"| {i} | {t} |  |" for i, t in enumerate(b["links"], 1)]
        if b["hidden"]:
            lines += ["", "- 下拉選單項目（畫面上收合，未畫出）：" + "、".join(b["hidden"])]
        new.append("\n".join(lines) + "\n\n")
    body = re.sub(r"\n{3,}", "\n\n", "".join(kept).rstrip("\n") + "\n\n" + "".join(new))
    SITEMAP.write_text(text[:span[0]] + "\n\n" + body.lstrip("\n") + text[span[1]:], encoding="utf-8")
    return notes


def cmd_build(a) -> int:
    from page_stub import stub
    from trace_svg import Painter, fragment, render_page
    site = site_of(a.site)
    only = getattr(a, "only", None)   # 上線對照套用時：只畫指定的頁面（新頁面、整頁換成系統畫面）
    if not only:
        no_compare(site, "產生示意圖與規格")
    st = load_state(a.site)
    pages = [p for p in st["pages"] if p["status"] == "已讀" and p.get("id") and not p.get("skip") and (not only or p["url"] in only)]
    if not pages:
        print("沒有已編號的頁面（先執行 plan）")
        return 1
    mobile = a.mobile
    if mobile:
        pages = [p for p in pages if p.get("mobile") in (True, MOBILE_YES)
                 and (cap_dir(a.site) / p["file"].replace(".json", ".m.json")).exists()]
        if not pages:
            print("沒有手機版擷取資料（現有網站沒有手機版面，或還沒判斷：rebuild.py crawl <站台> --mobile）")
            return 0 if getattr(a, "nested", False) else 1
    menus, per_site = all_shared(mobile)
    blocks = [b for b in menus.values() if b["site"] == a.site]
    per_page = per_site.get(a.site, {})
    vw = MW if mobile else VW
    # 共用區塊片段：由代表頁畫一次，各頁引用同一份
    for b in blocks:
        rep = next(p for p in st["pages"] if p["url"] == b["rep"])
        cap = load_cap(a.site, rep, mobile)
        painter = Painter(vw, data_uris(a.site, cap), masking=False)
        if not a.dry_run:
            write_fragment(b["key"], fragment(cap, b["box"], painter), b["box"], mobile)
    doc = read(SPEC)
    existing = {s.key for s in spec_sections(doc)}
    files = screen_files()
    ids = {p["url"]: p["id"] for p in pages}
    page_links: dict[str, list[tuple[str, str]]] = {}   # 本頁內容裡連到其他已編號頁面的連結（頁面描述的 to）
    for src, text, dst, *_ in link_graph(a.site, st):
        if dst in ids:
            page_links.setdefault(src, []).append((text, ids[dst]))
    written, skipped, stubs, masked = [], [], [], 0
    for p in pages:
        cap = load_cap(a.site, p, mobile)
        p["site"] = a.site
        folder = MOBILE_DIR if mobile else SCREENS
        path = folder / f"{p['id']}_{p['name']}.svg"
        if mobile:
            old = next(iter(MOBILE_DIR.glob(f"{p['id']}_*.svg")), None) if MOBILE_DIR.exists() else None
            why = "手機版 SVG 已手動修改，不覆蓋" if old and p.get("mobile_sha") and file_sha(old) != p["mobile_sha"] else ""
        else:
            old = files.get(p["id"])
            why = protected(p["id"], old, p.get("svg_sha")) if old and p["id"] not in getattr(a, "force", set()) else ""
        if why:
            skipped.append(f"{p['id']}（{why}）")
            continue
        painter = Painter(vw, data_uris(a.site, cap))
        shared = []
        for mk, box in per_page.get(p["url"], []):
            inner = read_fragment(mk, mobile) if not a.dry_run else ""
            if inner is not None:
                shared.append((mk, box, inner))
        svg = render_page(cap, f"{p['id']}｜{p['name']}", f"網站重建：{p['url'].split('#')[0]}（{(p.get('captured') or TODAY)[:10]} 擷取）",
                          painter, shared, vw)
        masked += painter.masked
        if a.dry_run:
            written.append(p["id"])
            continue
        folder.mkdir(parents=True, exist_ok=True)
        if old and old != path:
            old.unlink()
        path.write_text(svg, encoding="utf-8")
        written.append(p["id"])
        p["_desc"] = page_desc_text(p, cap)
        if mobile:
            p["mobile_sha"] = file_sha(path)
            doc = set_mobile_line(doc, p["id"], f"`screens/mobile/{path.name}`")
            continue
        p["svg_sha"] = file_sha(path)
        mob = next(iter(MOBILE_DIR.glob(f"{p['id']}_*.svg")), None) if MOBILE_DIR.exists() else None
        if only:
            mob = None   # 上線對照：既有的手機版不動（需要時另外處理）
        if mob and not p.get("mobile_sha"):
            mob.unlink()   # draft_apply／mockup 的手機版初稿與描摹版桌機版不一致，等手機版擷取後再補
        DESC.mkdir(parents=True, exist_ok=True)
        (DESC / f"{p['id']}.json").write_text(json.dumps(desc_json(p, cap, path, page_links.get(p["url"])), ensure_ascii=False, indent=1), encoding="utf-8")
        if p["id"] not in existing:
            region = expected_region(p["id"])
            block = stub(p["id"], p["name"], p["_desc"], region, "" if only else MOBILE_TODO.format(key=a.site))
            k = block.index(f"  - 【頁面目的】{p['_desc']}")
            block.insert(k + 1, f"  - 【依據資料】現有網站 {p['url'].split('#')[0]}（{(p.get('captured') or TODAY)[:10]} 擷取）")
            if cap["sem"].get("hidden"):
                block.insert(k + 2, f"  - 【點開才看得到】{hidden_text(cap['sem']['hidden'], per=5)}（網站重建擷取；要畫成畫面時請使用者操作到該畫面後 snap）")
            doc = insert_stub(doc, p["id"], block)
            existing.add(p["id"])
            stubs.append(p["id"])
        elif mob and not p.get("mobile_sha"):
            doc = set_mobile_line(doc, p["id"], MOBILE_TODO.format(key=a.site))
        if p.get("mobile") == MOBILE_NO and not only:   # 現有網站沒有手機版面：不做手機版，規格寫明原因
            mob = next(iter(MOBILE_DIR.glob(f"{p['id']}_*.svg")), None) if MOBILE_DIR.exists() else None
            if mob and p.get("mobile_sha") and file_sha(mob) != p["mobile_sha"]:
                skipped.append(f"{p['id']} 手機版（網站已沒有手機版面，但手機版 SVG 手動修改過，請確認是否刪除）")
            else:
                if mob:
                    mob.unlink()
                p.pop("mobile_sha", None)
                doc = set_mobile_line(doc, p["id"], MOBILE_NO_LINE.format(why=p.get("mobile_why", ""), date=(p.get("captured") or TODAY)[:10]))
    if a.dry_run:
        print(f"（試算）會產生 {len(written)} 張 SVG：{' '.join(written)}；略過：{'、'.join(skipped) or '無'}；"
              f"共用區塊：{'、'.join(b['key'] for b in blocks) or '無'}")
        return 0
    SPEC.write_text(doc, encoding="utf-8")
    added = [] if mobile else add_sitemap_buttons(site, [p for p in pages if p["id"] in written])
    for p in st["pages"]:
        p.pop("_desc", None)
    save_state(a.site, st)
    notes = write_menus()
    print(f"已產生 {len(written)} 張{'手機版 ' if mobile else ''}SVG：{' '.join(written)}")
    if skipped:
        print("略過：" + "、".join(skipped) + "（依 修改專案.md 對照 show 的內容局部修改）")
    if stubs:
        print(f"新增規格段落 {len(stubs)} 頁：{' '.join(stubs)}")
    if added:
        print(f"網站地圖新增按鈕 {len(added)} 個（放在「{site.get('name') or site['key']}（{'上線對照新增' if is_compare(site) else '網站重建'}，待整理）」節點，請依網站選單整理）")
    used = sorted({k for p in pages for k, _ in per_page.get(p["url"], [])})
    shared_text = "、".join(used) or "無"
    print(f"共用區塊：{shared_text}" + ("；" + "；".join(notes) if notes else ""))
    if masked:
        print(f"示意資料：{masked} 處疑似個資已換成示意值")
    if not mobile:
        no = [p["id"] for p in pages if p.get("mobile") == MOBILE_NO]
        if no:
            print(f"手機版：{len(no)} 頁現有網站沒有手機版面，規格寫「無相關設計」：{' '.join(no)}")
        if not a.no_mobile and any(p.get("mobile") in (True, MOBILE_YES) for p in pages):
            print("— 手機版 —")
            cmd_build(argparse.Namespace(site=a.site, mobile=True, dry_run=False, no_mobile=False, nested=True))
        elif not a.no_mobile and any(not p.get("mobile") for p in pages):
            print(f"手機版：有 {sum(not p.get('mobile') for p in pages)} 頁還沒判斷 → rebuild.py crawl {a.site} --mobile，再 build")
    if getattr(a, "nested", False):
        return 0
    r = subprocess.run([sys.executable, str(Path(__file__).parent / "sync.py")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    tail = [ln for ln in (r.stdout + r.stderr).strip().splitlines() if ln.strip()][-6:]
    print("sync.py：\n  " + "\n  ".join(tail))
    return 0


# ---------- 站台設定與環境 ----------

def cmd_add(a) -> int:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    rb = cfg.setdefault("rebuild", {"sites": []})
    rb.setdefault("sites", [])
    if not re.fullmatch(r"[a-z][a-z0-9_]*", a.site):
        print("錯誤｜站台代號只能用小寫英文、數字與底線（例如 front、mgr）")
        return 1
    region = a.region
    if region.strip().startswith("{"):
        region = json.loads(region)
    names = {r["name"] for r in cfg["regions"]} | {r.get("column") for r in cfg["regions"]}
    for reg in (region.values() if isinstance(region, dict) else [region]):
        if reg not in names:
            print(f"錯誤｜區域「{reg}」不在 project.json › regions（可用：{'、'.join(r['name'] for r in cfg['regions'])}）；新區域先依 修改專案.md 新增")
            return 1
    prod = not looks_like_test(a.url)
    if prod and not a.production_ok:
        print(f"提醒｜{urlparse(a.url).hostname} 看不出是測試環境（網址沒有 test、staging、dev、uat 這類字樣），可能是正式站。建議改用測試站：{PROD_RISK}。")
        print("請先問使用者：有測試站就改用測試站網址；使用者確認仍要讀這個網址（或它其實是測試站），加 --production-ok 再執行一次 add。")
        return 2
    entry = {"key": a.site, "name": a.name or a.site, "url": norm(a.url), "region": region, "login": a.login,
             "wave": a.wave or (max([s.get("wave", 1) for s in rb["sites"]] or [0]) + 1), "limit": a.limit or 100, "exclude": a.exclude or []}
    if prod:
        entry["production"] = True
    if a.compare:
        entry["purpose"] = "compare"
    rb["sites"] = [s for s in rb["sites"] if s.get("key") != a.site] + [entry]
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (WORK / a.site).mkdir(parents=True, exist_ok=True)
    print(f"已加入站台 {a.site}（第 {entry['wave']} 波）：{entry['url']} → {region}" + ("，需登入" if a.login else "")
          + ("；上線對照用：只讀來和既有規格比，不編號、不產生示意圖與規格" if a.compare else "")
          + ("；看不出是測試站（使用者已確認），讀取會放慢" if prod else ""))
    print(f"下一步：python3 scripts/rebuild.py " + (f"login {a.site}（請使用者登入後再 crawl）" if a.login else f"crawl {a.site}"))
    return 0


def cmd_doctor(_a=None) -> int:
    exe = _cdp.find_browser()
    print(f"Python {sys.version.split()[0]}：OK")
    if exe:
        print(f"瀏覽器：OK（{exe}）")
    else:
        print("瀏覽器：找不到 Chrome 或 Edge → Windows 用內建的 Edge；Mac 安裝 Chrome（拖進「應用程式」即可，不需管理員權限），"
              "或設定環境變數 SPEC_BROWSER 指向瀏覽器執行檔")
    print(f"瀏覽器設定檔（含登入狀態，不進專案）：{profile()}")
    print("視窗：" + ("開著（login 開的）" if _cdp.running_port(profile()) else "沒有開著"))
    return 0 if exe else 1


def main() -> int:
    if "--doctor" in sys.argv:
        return cmd_doctor()
    ap = argparse.ArgumentParser(description="網站重建", usage=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    x = sub.add_parser("add"); x.add_argument("site"); x.add_argument("url"); x.add_argument("--region", required=True)
    x.add_argument("--name"); x.add_argument("--login", action="store_true"); x.add_argument("--limit", type=int)
    x.add_argument("--wave", type=int); x.add_argument("--exclude", nargs="*")
    x.add_argument("--compare", action="store_true", help="上線對照用：只讀來和既有規格比，不編號、不產生示意圖與規格")
    x.add_argument("--production-ok", action="store_true", help="網址看不出是測試站時：使用者已知風險，仍要讀")
    x = sub.add_parser("crawl"); x.add_argument("site"); x.add_argument("--limit", type=int)
    x.add_argument("--update", action="store_true"); x.add_argument("--mobile", action="store_true")
    x.add_argument("--no-mobile", action="store_true")
    x.add_argument("--max-minutes", type=float, default=8, help="本次最多讀幾分鐘（預設 8；0＝不限，背景執行時用）")
    x.add_argument("--max-pages", type=int, help="本次最多讀幾頁")
    x.add_argument("--verbose", action="store_true", help="每讀一頁印一行（預設每 10 頁一行）")
    x = sub.add_parser("login"); x.add_argument("site"); x.add_argument("--url")
    x = sub.add_parser("snap"); x.add_argument("site"); x.add_argument("--name", required=True)
    x = sub.add_parser("status"); x.add_argument("site", nargs="?"); x.add_argument("--full", action="store_true")
    x = sub.add_parser("show"); x.add_argument("site"); x.add_argument("ref"); x.add_argument("--brief", action="store_true")
    x = sub.add_parser("summary"); x.add_argument("site"); x.add_argument("--links", action="store_true", help="逐條列出頁面之間的連結")
    x = sub.add_parser("plan"); x.add_argument("site"); x.add_argument("--full", action="store_true")
    x = sub.add_parser("set"); x.add_argument("site"); x.add_argument("ref"); x.add_argument("--id"); x.add_argument("--name")
    x.add_argument("--desc"); x.add_argument("--skip", action="store_true"); x.add_argument("--include", action="store_true")
    x = sub.add_parser("draft"); x.add_argument("site")
    x = sub.add_parser("build"); x.add_argument("site"); x.add_argument("--mobile", action="store_true"); x.add_argument("--dry-run", action="store_true")
    x.add_argument("--no-mobile", action="store_true")
    a = ap.parse_args()
    if not a.cmd:
        print(__doc__)
        return 2
    if a.cmd == "status":
        print_status(a.site, full=a.full)
        return 0
    return {"add": cmd_add, "crawl": cmd_crawl, "login": cmd_login, "snap": cmd_snap, "show": cmd_show, "plan": cmd_plan,
            "set": cmd_set, "draft": cmd_draft, "build": cmd_build, "summary": cmd_summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
