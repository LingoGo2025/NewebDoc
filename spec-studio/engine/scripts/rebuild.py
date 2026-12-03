#!/usr/bin/env python3
"""網站重建：讀現有網站（測試站），反向產生頁面規格與接近現況版面的 SVG 示意圖。規範見 規範/網站重建.md。

不需要安裝套件：只用 Python 標準函式庫，加上電腦上已有的 Chrome 或 Edge。只讀不寫：只前往連結，
不送出表單、不點按鈕；登入一律由使用者自己在瀏覽器視窗操作。

用法（<站台> 是 project.json › rebuild › sites 的 key）：
  python3 scripts/rebuild.py --doctor                           # 檢查找不找得到 Chrome／Edge
  python3 scripts/rebuild.py add <站台> <網址> --region <區域> [--name 名稱] [--login] [--limit 100] [--exclude /logout ...]
  python3 scripts/rebuild.py crawl <站台> [--limit N] [--no-mobile]  # 探索並擷取（無視窗；已用 login 開視窗時沿用它）；
                                                                  # 每頁也以手機寬度（390、手機 User-Agent）讀一次，判斷有沒有手機版面
  python3 scripts/rebuild.py crawl <站台> --update               # 網站改版後重新擷取，列出新增、變動、消失的頁面
  python3 scripts/rebuild.py crawl <站台> --mobile               # 只重新判斷與擷取手機版（已讀頁面全部重做）
  python3 scripts/rebuild.py login <站台>                        # 開有視窗的瀏覽器，請使用者自己登入或操作到要擷取的畫面
  python3 scripts/rebuild.py snap <站台> --name <頁面名稱>       # 擷取有視窗瀏覽器目前的畫面（不點擊、不送出）
  python3 scripts/rebuild.py status [<站台>]                     # 摘要（AI 只讀這個，不讀擷取原始資料）
  python3 scripts/rebuild.py show <站台> <#序號|頁面ID|網址>     # 單頁精簡內容
  python3 scripts/rebuild.py plan <站台>                         # 為已讀頁面編頁面 ID 與名稱（之後可用 set 修改）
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
from urllib.parse import parse_qsl, urlparse, urlunparse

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
FILE_EXT = re.compile(r"\.(pdf|zip|rar|7z|docx?|xlsx?|pptx?|csv|jpe?g|png|gif|svg|webp|mp4|mp3|exe|dmg|apk|ipa)$", re.I)
STATUSES = ["已讀", "同型", "待讀", "待登入", "待手動", "轉址", "略過", "錯誤"]
MOBILE_TODO = "待補（網站重建：桌機版確認後執行 rebuild.py crawl {key} --mobile 與 build {key} --mobile）"


# ---------- 設定與清單 ----------

def sites() -> list[dict]:
    return CONFIG.get("rebuild", {}).get("sites", [])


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

def norm(url: str) -> str:
    u = urlparse(url)
    return urlunparse((u.scheme, u.netloc.lower(), u.path or "/", "", u.query, ""))


def in_scope(site: dict, url: str) -> bool:
    s, u = urlparse(site["url"]), urlparse(url)
    if u.scheme not in ("http", "https") or u.netloc.lower() != s.netloc.lower():
        return False
    base = s.path.rsplit("/", 1)[0] + "/" if s.path else "/"
    return (u.path or "/").startswith(base)


def owner(url: str) -> str | None:
    """網址屬於哪個站台：多個站台都涵蓋時，取起始路徑最長（最明確）的那個。"""
    hits = [s for s in sites() if in_scope(s, url)]
    if not hits:
        return None
    return max(hits, key=lambda s: len(urlparse(s["url"]).path.rsplit("/", 1)[0]))["key"]


def excluded(site: dict, url: str, text: str = "") -> str:
    path = urlparse(url).path + ("?" + urlparse(url).query if urlparse(url).query else "")
    for ex in site.get("exclude", []):
        if ex and ex in path:
            return f"符合排除規則 {ex}"
    if DANGER.search(path) or DANGER.search(text or ""):
        return "可能會改變資料或登出（只讀不寫）"
    if FILE_EXT.search(urlparse(url).path):
        return "檔案下載"
    return ""


def group_key(url: str) -> str:
    u = urlparse(url)
    segs = []
    for s in (u.path or "/").split("/"):
        if re.fullmatch(r"\d+", s) or re.fullmatch(r"[0-9a-fA-F-]{16,}", s) or (len(s) >= 8 and re.search(r"\d{4,}", s)):
            segs.append("*")
        else:
            segs.append(s)
    q = sorted((k, "*" if re.fullmatch(r"[\d,.-]+", v or "x") else v) for k, v in parse_qsl(u.query, keep_blank_values=True))
    return "/".join(segs) + ("?" + "&".join(f"{k}={v}" if v else k for k, v in q) if q else "")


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

SETTLE = ("new Promise(async r=>{try{await document.fonts.ready}catch(e){}"
          "const h=()=>Math.max(document.documentElement.scrollHeight,document.body?document.body.scrollHeight:0);"
          "for(let y=0;y<h()&&y<15000;y+=700){scrollTo(0,y);await new Promise(s=>setTimeout(s,90))}"
          "scrollTo(0,0);setTimeout(r,500)})")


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


def capture(tab: _cdp.Tab, key: str, url: str | None, file: str, mobile: bool = False) -> dict:
    if url:
        tab.navigate(url)
    time.sleep(0.4)
    tab.evaluate(SETTLE, timeout=60)
    cap = tab.evaluate(EXTRACT, timeout=60)
    if not isinstance(cap, dict):
        raise RuntimeError("擷取程式沒有回傳資料")
    cap["img"] = grab_images(tab, cap, key)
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


def capture_mobile(tab: _cdp.Tab, key: str, p: dict) -> str:
    """以手機寬度讀一頁：有手機版面就存 .m.json；沒有就只記錄原因。回傳 有／無。"""
    tab.navigate(p["url"])
    time.sleep(0.4)
    tab.evaluate(SETTLE, timeout=60)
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
        capture(tab, key, None, p["file"], mobile=True)
    elif mfile.exists():
        mfile.unlink()
    return verdict


def mobile_pass(sess: _cdp.Session, key: str, st: dict, pages: list[dict]) -> None:
    """另開手機分頁逐頁判斷與擷取（手動擷取的畫面略過，要時由使用者再操作一次）。"""
    todo = [p for p in pages if not p.get("manual")]
    if not todo:
        return
    tab = sess.extra_tab()
    tab.setup(MW, 844, mobile=True)
    yes = no = 0
    for p in todo:
        try:
            if capture_mobile(tab, key, p) == MOBILE_YES:
                yes += 1
            else:
                no += 1
        except Exception as e:  # noqa: BLE001
            p["mobile"], p["mobile_why"] = "", f"手機版讀取失敗：{str(e)[:120]}"
        save_state(key, st)
    print(f"手機版判斷：有手機版面 {yes} 頁、沒有 {no} 頁" + (f"、讀取失敗 {len(todo) - yes - no} 頁" if yes + no < len(todo) else ""))


def content_hash(cap: dict) -> str:
    texts = [e[5] for e in cap["els"] if e[0] == "t"]
    return hashlib.sha1(json.dumps([texts, len(cap["els"])], ensure_ascii=False).encode()).hexdigest()[:12]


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
    if a.update:
        for p in st["pages"]:
            if p["status"] in ("已讀", "錯誤") and not p.get("manual"):
                p["prev_hash"], p["status"] = p.get("hash"), "待讀"
    limit = a.limit or site.get("limit", 100)
    started = datetime.datetime.now().isoformat(timespec="seconds")
    sess = _cdp.Session(profile())
    tab = sess.tab
    tab.setup(VW, 1000)
    if sess.attached:
        st["pages"] = [dict(p, status="待讀") if p["status"] == "待登入" else p for p in st["pages"]]
        print("沿用已開著的瀏覽器視窗（已登入的狀態）")
    groups: dict[str, str] = {}
    for p in st["pages"]:
        if p["status"] == "已讀" and not p.get("manual"):
            groups.setdefault(group_key(p["url"]), p["url"])
    read_n = sum(p["status"] == "已讀" for p in st["pages"])
    new_n, changed, login_hits = 0, [], 0
    try:
        while True:
            queue = [p for p in st["pages"] if p["status"] == "待讀"]
            if not queue:
                break
            p = queue[0]
            url = p["url"]
            why = excluded(site, url, p.get("link_text", "")) if not p.get("include") else ""
            if why:
                p.update(status="略過", note=why)
                continue
            gk = group_key(url)
            if gk in groups and groups[gk] != url and not p.get("include"):
                p.update(status="同型", same_as=groups[gk], group=gk)
                continue
            if read_n >= limit:
                print(f"已達頁數上限 {limit}，停止（調高 --limit 或用 exclude 排除後再執行）")
                break
            try:
                file = p.get("file") or next_file(st)
                cap = capture(tab, a.site, url, file)
            except Exception as e:  # noqa: BLE001
                p.update(status="錯誤", note=str(e)[:200])
                save_state(a.site, st)
                continue
            final = norm(cap["url"])
            if final != url:
                if cap["sem"].get("password"):
                    p.update(status="待登入", note=f"被轉到登入頁 {final}")
                    login_hits += 1
                else:
                    p.update(status="轉址", same_as=final)
                if final not in idx and in_scope(site, final):
                    p2 = {"url": final, "status": "待讀", "link_text": "（轉址目的）", "from": url}
                    st["pages"].append(p2)
                    idx[final] = p2
                save_state(a.site, st)
                continue
            h = content_hash(cap)
            if p.get("prev_hash") and p["prev_hash"] != h:
                changed.append(p)
            if not p.get("prev_hash") and not p.get("id"):
                new_n += 1
            p.update(status="已讀", file=file, title=cap["sem"]["title"], hash=h, group=gk, captured=cap["captured"],
                     login_page=bool(cap["sem"].get("password")))
            p.pop("note", None)
            groups.setdefault(gk, url)
            read_n += 1
            for href, text in cap["links"]:
                u = norm(href)
                if u in idx:
                    continue
                who = owner(u)
                if who == site["key"]:
                    p2 = {"url": u, "status": "待讀", "link_text": text, "from": url}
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
            print(f"✓ #{st['pages'].index(p) + 1} {cap['sem']['title'][:30]}  {len(cap['els'])} 元素")
            save_state(a.site, st)
            time.sleep(0.3)
        if not a.no_mobile and site.get("mobile", True):
            fresh = {id(p) for p in st["pages"] if p.get("captured", "") >= started}
            mobile_pass(sess, a.site, st, [p for p in st["pages"] if p["status"] == "已讀" and not p.get("skip")
                                           and (id(p) in fresh or p.get("mobile") not in (MOBILE_YES, MOBILE_NO))])
    finally:
        sess.close()
        save_state(a.site, st)
    if a.update:
        gone = [p for p in st["pages"] if p.get("prev_hash") and p["status"] in ("錯誤", "轉址", "待登入")]
        print(f"重新擷取完成｜變動 {len(changed)} 頁：{' '.join(p.get('id') or p['url'] for p in changed) or '無'}；"
              f"讀不到 {len(gone)} 頁：{' '.join(p.get('id') or p['url'] for p in gone) or '無'}")
        for p in changed:
            p["changed"] = True
        save_state(a.site, st)
    print_status(a.site)
    if login_hits:
        print(f"\n有 {login_hits} 頁需要登入 → 執行 python3 scripts/rebuild.py login {a.site}，請使用者在開啟的視窗登入後回覆，再執行 crawl")
    elif not a.update and not any(p.get("id") for p in st["pages"]):
        print("\n【讀完先停】先回報上面的摘要，並提示使用者：接下來要編頁面 ID、名稱並整理確認題，這一步定了之後很難改；"
              "目前用的是較快、較省的模型時，建議先換成較強的模型（或調高思考程度）再回覆「繼續」。問完就停（網站重建.md 第 4 節第 3 步）。")
    return 0


def crawl_mobile(site: dict, st: dict) -> int:
    pages = [p for p in st["pages"] if p["status"] == "已讀" and not p.get("skip")]
    if not pages:
        print("沒有已讀的頁面（先執行 crawl）")
        return 1
    sess = _cdp.Session(profile())
    try:
        mobile_pass(sess, site["key"], st, pages)
    finally:
        sess.close()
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
                           "hidden": list(dict.fromkeys(hidden))[:40]})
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
    states = {s["key"]: load_state(s["key"]) for s in sites()}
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


def print_status(key: str | None = None) -> None:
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
        for i, p in enumerate(pages, 1):
            if p["status"] != "已讀":
                continue
            path = urlparse(p["url"]).path + ("?" + urlparse(p["url"]).query if urlparse(p["url"]).query else "")
            tag = (f"{p['id']} {p.get('name', '')}" if p.get("id") else "（未編號）") + ("｜略過" if p.get("skip") else "")
            extra = (f"｜同型 {same[p['url']]} 頁" if p["url"] in same else "") + ("｜手動" if p.get("manual") else "") \
                + ("｜登入頁" if p.get("login_page") else "") + ("｜有變動" if p.get("changed") else "") + mobile_tag(p)
            print(f"  #{i} {tag}｜{(p.get('title') or '')[:28]}｜{path[:60]}{extra}")
        for s in ("待登入", "待手動", "錯誤", "待讀"):
            rows = [f"#{i}" + f" {p['url']}" + (f"（{p['note']}）" if p.get("note") else "") for i, p in enumerate(pages, 1) if p["status"] == s]
            if rows:
                print(f"  {s}：" + "；".join(rows[:8]) + (" …" if len(rows) > 8 else ""))
        skipped = [p for p in pages if p["status"] == "略過"]
        if skipped:
            print("  略過：" + "；".join(f"{urlparse(p['url']).path}（{p.get('note', '')}）" for p in skipped[:6]) + (" …" if len(skipped) > 6 else ""))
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


def cmd_show(a) -> int:
    st = load_state(a.site)
    p = resolve(st, a.ref)
    cap = load_cap(a.site, p)
    if not cap:
        print(f"{a.ref} 還沒有擷取資料（狀態：{p['status']}）")
        return 1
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
        print("欄位：" + "；".join(f"{f['label'] or f['placeholder'] or f['name']}（{f['type']}{'，必填' if f['required'] else ''}"
                                 + (f"，選項 {'/'.join(f['options'][:6])}" if f.get('options') else "") + "）" for f in cap["sem"]["fields"][:25]))
    if cap["sem"]["buttons"]:
        print("按鈕：" + "、".join(cap["sem"]["buttons"][:20]))
    for t in cap["sem"]["tables"][:4]:
        print(f"表格：{t['caption']} 欄位 {'、'.join(t['columns'])}（{t['rows']} 列）")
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
    st = load_state(a.site)
    used = used_ids()
    core = title_core([p.get("title", "") for p in st["pages"] if p["status"] == "已讀"])
    names = {p.get("name") for p in st["pages"] if p.get("id")}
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
        name = p.get("name") or safe_name(core(p.get("title", ""))) or safe_name(p.get("link_text", "")) or "未命名頁面"
        if name in names or name == safe_name(site.get("name", "")):
            cap = load_cap(a.site, p) or {}
            h1 = next((s for t, s in cap.get("sem", {}).get("h", []) if t in ("h1", "h2")), "")
            alt = safe_name(h1) or safe_name(p.get("link_text", ""))
            name = alt if alt and alt not in names else f"{name}{num}"
        names.add(name)
        p.update(id=pid, name=name, region=r["name"])
        n_new += 1
    save_state(a.site, st)
    print(f"新編號 {n_new} 頁（ID 依區域字首；名稱取自網頁標題，去掉全站共同的前後綴）")
    for i, p in enumerate(st["pages"], 1):
        if p.get("id"):
            print(f"  #{i} {p['id']}｜{p['name']}｜{p['region']}｜{urlparse(p['url']).path[:50]}" + ("｜略過" if p.get("skip") else ""))
    print("要改 ID、名稱或不納入：rebuild.py set <站台> <#序號> --id … --name … --skip")
    return 0


def cmd_set(a) -> int:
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
    out = {"_說明": "網站重建的起稿片段：把 regions 併入完整的起稿描述（draft_apply.py --example 看格式），"
                   "節點依網站選單重新整理、補 title／desc；refs 寫站台。draft_apply 產生的示意圖會在 rebuild.py build 時換成描摹版。",
           "refs": [{"file": site["url"], "about": f"現有網站（{site.get('name', '')}），{TODAY} 擷取 {sum(1 for p in st['pages'] if p.get('id'))} 頁",
                     "used_for": "頁面清單、畫面、欄位、名詞"}],
           "menu_hint": header["links"] if header else [],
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


def desc_json(p: dict, cap: dict, svg: Path) -> dict:
    sem = cap["sem"]
    rows = []
    fields = [{"label": (f["label"] or f["placeholder"] or f["name"] or "欄位") + ("*" if f["required"] else ""),
               "type": {"password": "text", "email": "text", "tel": "text", "number": "text", "search": "text",
                        "file": "upload"}.get(f["type"], f["type"] if f["type"] in ("text", "select", "date", "textarea", "radio", "checkbox") else "text"),
               **({"options": f["options"]} if f.get("options") else {})} for f in sem["fields"]]
    if fields:
        rows.append([{"type": "form", "title": "表單", "fields": fields}])
    for t in sem["tables"]:
        if t["columns"]:
            rows.append([{"type": "table", "title": t["caption"] or "列表", "columns": t["columns"]}])
    if sem["buttons"]:
        rows.append([{"type": "actions", "buttons": sem["buttons"][:12]}])
    return {"id": p["id"], "name": p["name"], "desc": p.get("desc") or "", "source": p["url"].split("#")[0],
            "rebuild": {"site": p.get("site"), "headings": sem["h"][:20]}, "rows": rows, "_sha": file_sha(svg)}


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
        node = f"#### {site.get('name') or site['key']}（網站重建，待整理）"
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
    st = load_state(a.site)
    pages = [p for p in st["pages"] if p["status"] == "已讀" and p.get("id") and not p.get("skip")]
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
            why = protected(p["id"], old, p.get("svg_sha")) if old else ""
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
        if mob and not p.get("mobile_sha"):
            mob.unlink()   # draft_apply／mockup 的手機版初稿與描摹版桌機版不一致，等手機版擷取後再補
        DESC.mkdir(parents=True, exist_ok=True)
        (DESC / f"{p['id']}.json").write_text(json.dumps(desc_json(p, cap, path), ensure_ascii=False, indent=1), encoding="utf-8")
        if p["id"] not in existing:
            region = expected_region(p["id"])
            block = stub(p["id"], p["name"], p["_desc"], region, MOBILE_TODO.format(key=a.site))
            k = block.index(f"  - 【頁面目的】{p['_desc']}")
            block.insert(k + 1, f"  - 【依據資料】現有網站 {p['url'].split('#')[0]}（{(p.get('captured') or TODAY)[:10]} 擷取）")
            doc = insert_stub(doc, p["id"], block)
            existing.add(p["id"])
            stubs.append(p["id"])
        elif mob and not p.get("mobile_sha"):
            doc = set_mobile_line(doc, p["id"], MOBILE_TODO.format(key=a.site))
        if p.get("mobile") == MOBILE_NO:   # 現有網站沒有手機版面：不做手機版，規格寫明原因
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
        print(f"網站地圖新增按鈕 {len(added)} 個（放在「{site.get('name') or site['key']}（網站重建，待整理）」節點，請依網站選單整理）")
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
    entry = {"key": a.site, "name": a.name or a.site, "url": norm(a.url), "region": region, "login": a.login,
             "wave": a.wave or (max([s.get("wave", 1) for s in rb["sites"]] or [0]) + 1), "limit": a.limit or 100, "exclude": a.exclude or []}
    rb["sites"] = [s for s in rb["sites"] if s.get("key") != a.site] + [entry]
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (WORK / a.site).mkdir(parents=True, exist_ok=True)
    print(f"已加入站台 {a.site}（第 {entry['wave']} 波）：{entry['url']} → {region}" + ("，需登入" if a.login else ""))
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
    x = sub.add_parser("crawl"); x.add_argument("site"); x.add_argument("--limit", type=int)
    x.add_argument("--update", action="store_true"); x.add_argument("--mobile", action="store_true")
    x.add_argument("--no-mobile", action="store_true")
    x = sub.add_parser("login"); x.add_argument("site"); x.add_argument("--url")
    x = sub.add_parser("snap"); x.add_argument("site"); x.add_argument("--name", required=True)
    x = sub.add_parser("status"); x.add_argument("site", nargs="?")
    x = sub.add_parser("show"); x.add_argument("site"); x.add_argument("ref")
    x = sub.add_parser("plan"); x.add_argument("site")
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
        print_status(a.site)
        return 0
    return {"add": cmd_add, "crawl": cmd_crawl, "login": cmd_login, "snap": cmd_snap, "show": cmd_show, "plan": cmd_plan,
            "set": cmd_set, "draft": cmd_draft, "build": cmd_build}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
