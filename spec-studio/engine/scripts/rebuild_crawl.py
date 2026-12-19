"""網站重建：用瀏覽器讀取頁面（crawl、login、snap、手機版）（由 rebuild.py 拆出；指令仍用 rebuild.py）"""
from __future__ import annotations

import argparse
import base64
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

from rebuild_core import *  # noqa: F401,F403
from rebuild_summary import *  # noqa: F401,F403


# ---------- 擷取 ----------

# 字型最多等 3 秒：document.fonts.ready 要等整頁（含一直載不完的圖片）載完才結束
SETTLE = ("new Promise(async r=>{try{await Promise.race([document.fonts.ready,new Promise(s=>setTimeout(s,3000))])}catch(e){}"
          "const h=()=>Math.max(document.documentElement.scrollHeight,document.body?document.body.scrollHeight:0);"
          "for(let y=0;y<h()&&y<15000;y+=700){scrollTo(0,y);await new Promise(s=>setTimeout(s,90))}"
          "scrollTo(0,0);setTimeout(r,150)})")
LOAD_WAIT, SETTLE_WAIT, AFTER_SCROLL_WAIT = 30, 15, 6   # 秒：載入完成事件、畫面穩定、捲動後再穩定
MAX_RESTARTS = 3          # 一次 crawl 最多重開瀏覽器幾次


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


# ---------- 圖片：用瀏覽器截圖裁下實際顯示的樣子 ----------
# 圖片、背景圖、漸層、字型圖示、影片、地圖等向量畫不出來的元素，照顯示尺寸從瀏覽器畫面裁下來嵌進 SVG；
# 框、文字、欄位、按鈕仍是向量。裁背景時先把文字設為透明，避免和 SVG 畫的文字重疊。
CROP_BUDGET = 1_200_000     # 每頁裁切圖合計上限（bytes）；超過的維持灰框
CROP_MAX = 150              # 每頁最多裁幾處
SMALL_MAX = 160             # 「small」模式（需登入的站台預設）只裁這個尺寸以內的小圖（圖示、Logo）
IMAGE_MODES = ("all", "small", "none")
IMAGE_NOTE = {"all": "圖片照實際畫面嵌入", "small": "只嵌入小圖示與 Logo，其他圖片畫灰框", "none": "圖片都畫灰框"}
HIDE_TEXT = ("(()=>{const s=document.createElement('style');s.id='__ssk_crop';s.textContent="
             "'*,*::before,*::after{color:transparent!important;-webkit-text-fill-color:transparent!important;"
             "text-shadow:none!important;caret-color:transparent!important;text-decoration-color:transparent!important;"
             "outline-color:transparent!important;transition:none!important;animation-play-state:paused!important}"
             " input::placeholder,textarea::placeholder{color:transparent!important}';"
             "document.head.appendChild(s);return 1})()")
SHOW_TEXT = "(()=>{const s=document.getElementById('__ssk_crop');if(s)s.remove();return 1})()"


def image_mode(site: dict) -> str:
    """all：全部照實際畫面；small：只嵌入小圖（需登入的站台預設，避免頭像、證件影本等個資）；none：都畫灰框。"""
    m = site.get("images")
    return m if m in IMAGE_MODES else ("small" if site.get("login") else "all")


def crop_targets(cap: dict, mode: str, width: int) -> list[tuple[int, list[int], bool]]:
    """[(元素序號, 裁切範圍, 要先隱藏文字)]，小的先裁。"""
    if mode == "none":
        return []
    H = cap.get("size", [0, 12000])[1] or 12000
    out = []
    for i, e in enumerate(cap["els"]):
        k = e[0]
        if not (k in ("i", "o") or (k == "b" and e[8] in ("img", "grad"))):
            continue
        x, y, w, h = e[1:5]
        if mode == "small" and (w > SMALL_MAX or h > SMALL_MAX):
            continue
        cx, cy = max(0, x), max(0, y)
        cw, ch = min(x + w, width) - cx, min(y + h, H, 12000) - cy
        if cw < 4 or ch < 4:
            continue
        out.append((i, [cx, cy, cw, ch], k != "o"))
    return sorted(out, key=lambda t: t[1][2] * t[1][3])[:CROP_MAX]


def grab_crops(tab: _cdp.Tab, cap: dict, key: str, mobile: bool = False) -> dict[str, list]:
    """{元素序號: [檔名, x, y, w, h]}；圖檔存到 _擷取/img/（同一範圍只裁一次）。"""
    targets = crop_targets(cap, image_mode(site_of(key)), MW if mobile else VW)
    if not targets:
        return {}
    folder = cap_dir(key) / "img"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        scale = 1 / float(tab.evaluate("devicePixelRatio") or 1)
    except Exception:  # noqa: BLE001
        scale = 1
    out, done, total = {}, {}, 0
    # 截整頁時瀏覽器會把畫面拉成整頁高、捲軸消失，置中的版面會橫移約 7px：裁切期間先隱藏捲軸，再量元素現在的位置
    try:
        tab.send("Emulation.setScrollbarsHidden", {"hidden": True})
    except _cdp.BrowserCrashed:
        raise
    except Exception:  # noqa: BLE001
        pass
    try:
        return _crop_all(tab, cap, targets, folder, scale, out, done, total)
    finally:
        try:
            tab.send("Emulation.setScrollbarsHidden", {"hidden": False})
        except _cdp.BrowserCrashed:
            raise
        except Exception:  # noqa: BLE001
            pass


def _crop_all(tab: _cdp.Tab, cap: dict, targets: list, folder: Path, scale: float, out: dict, done: dict, total: int) -> dict:
    try:   # 擷取後版面有位移時，照元素現在的位置裁（大小照擷取時）
        now = tab.evaluate("(()=>{const o={};for(const[i,el]of Object.entries(window.__sskCrop||{})){if(!el.isConnected)continue;"
                           "const r=el.getBoundingClientRect();o[i]=[Math.round(r.left+scrollX),Math.round(r.top+scrollY)]}return o})()") or {}
    except _cdp.BrowserCrashed:
        raise
    except Exception:  # noqa: BLE001
        now = {}
    for t in targets:
        e, cur = cap["els"][t[0]], now.get(str(t[0]))
        if cur and (cur[0] != e[1] or cur[1] != e[2]):
            t[1][0] += cur[0] - e[1]
            t[1][1] += cur[1] - e[2]
    for hide in (True, False):   # 先裁要隱藏文字的（圖片、背景），再裁字型圖示（本身就是文字）
        todo = [t for t in targets if t[2] == hide]
        if not todo:
            continue
        if hide:
            tab.evaluate(HIDE_TEXT)
        try:
            for i, box, _ in todo:
                k = tuple(box)
                if k not in done:
                    if total > CROP_BUDGET:
                        continue
                    x, y, w, h = box
                    small = w * h <= 48 * 48
                    try:
                        r = tab.send("Page.captureScreenshot", {
                            "format": "png" if small else "jpeg", **({} if small else {"quality": 80}), "captureBeyondViewport": True,
                            "clip": {"x": x, "y": y, "width": w, "height": h, "scale": scale}}, timeout=30)
                    except _cdp.BrowserCrashed:
                        raise
                    except Exception:  # noqa: BLE001
                        continue
                    data = base64.b64decode(r.get("data") or "")
                    if not data:
                        continue
                    name = hashlib.sha1(data).hexdigest()[:12] + (".png" if small else ".jpg")
                    (folder / name).write_bytes(data)
                    total += len(data)
                    done[k] = name
                e = cap["els"][i]
                out[str(i)] = [done[k], box[0] - (now.get(str(i), e[1:3])[0] - e[1]), box[1] - (now.get(str(i), e[1:3])[1] - e[2]), box[2], box[3]]
        finally:
            if hide:
                tab.evaluate(SHOW_TEXT)
    return out


def capture(tab: _cdp.Tab, key: str, url: str | None, file: str, mobile: bool = False, lenient: bool = False,
            ready: list[str] | None = None, tabs: bool = False) -> dict:
    """擷取一頁。ready：已經 open_page 過（傳入它的注意事項），不再等待。
    tabs：先找內容區的頁籤組（記在 cap["tabs"]，之後 capture_tabs 逐一擷取；這些頁籤的內容不再列進「點開才看得到」）。"""
    warn = ready if ready is not None else open_page(tab, url, lenient)
    groups = find_tabs(tab) if tabs else []
    cap = tab.evaluate(EXTRACT, timeout=60)
    if not isinstance(cap, dict):
        raise RuntimeError("擷取程式沒有回傳資料")
    if groups:
        cap["tabs"] = groups
    if tab.dialogs:
        cap["sem"]["dialogs"] = tab.dialogs[:5]   # 跳出過的確認框（已自動按取消）
    if warn:
        cap["warn"] = warn
    cap["crops"] = grab_crops(tab, cap, key, mobile) if (cap.get("status") or 200) < 400 else {}
    cap["captured"] = datetime.datetime.now().isoformat(timespec="seconds")
    folder = cap_dir(key)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (file.replace(".json", ".m.json") if mobile else file)).write_text(json.dumps(cap, ensure_ascii=False), encoding="utf-8")
    return cap


# ---------- 頁籤 ----------
# 同一頁裡的頁籤：每個非預設的頁籤擷取一張畫面。先用 DOM 切換（不點擊）；內容是空的（網站點了才載入）才點「安全的頁籤」，
# 點擊期間用 tab.guard() 擋下所有送出資料與換頁的請求。頁籤裡有欄位＋送出鈕的，預設當獨立頁面（另建一筆、之後編 ID）；
# 其他是同一頁的「頁籤狀態圖」（記在原頁的 tabs，build 畫到 screens/states/）。

TABS_JS = (Path(__file__).resolve().parent / "rebuild_tabs.js").read_text(encoding="utf-8")
TAB_MAX = 12   # 每頁最多擷取幾個頁籤畫面
TAB_AS = ("頁面", "狀態", "略過")


def find_tabs(tab: _cdp.Tab) -> list[dict]:
    try:
        tab.evaluate(TABS_JS)
        return tab.evaluate("window.__sskTabs.find()") or []
    except _cdp.BrowserCrashed:
        raise
    except Exception:  # noqa: BLE001  找頁籤失敗不影響擷取本頁
        return []


def tab_url(url: str, label: str) -> str:
    return f"{url}#tab:{label}"


def click_tab(tab: _cdp.Tab, g: int, i: int) -> None:
    """真的用滑鼠點頁籤（mousedown、mouseup、click 都觸發）；頁籤被蓋住或量不到位置時改用 element.click()。"""
    pt = tab.evaluate(f"window.__sskTabs.point({g},{i})")
    if pt:
        tab.mouse_click(pt[0], pt[1])
    else:
        tab.evaluate(f"window.__sskTabs.click({g},{i})")


def switch_tab(tab: _cdp.Tab, g: int, i: int) -> tuple[bool, str]:
    """切到第 g 組第 i 個頁籤。回傳（成功, 方式或失敗原因）；方式「nav:<網址>」表示點了換到另一個網址。
    頁籤不是功能、不會改資料：內容已在頁面裡就直接切換樣式；否則一律點下去，載入內容的請求（含 POST）都放行，
    只擋送出表單換頁。"""
    r = tab.evaluate(f"window.__sskTabs.show({g},{i})") or {}
    if r.get("ok"):
        tab.pump(0.4)
        return True, "dom"
    before = tab.evaluate("location.href.split('#')[0]")
    tab.guard(True, tab=True)
    try:
        click_tab(tab, g, i)
        tab.settle(max_wait=12, quiet=0.8)
    finally:
        tab.guard(False)
    after = tab.evaluate("location.href.split('#')[0]")
    if after != before:
        return True, f"nav:{after}"
    if tab.blocked:
        return False, "點了之後要送出表單並換頁（已擋下）"
    r = tab.evaluate(f"window.__sskTabs.state({g},{i})") or {}
    # 沒有對應內容區的頁籤（網站用程式換內容）：點了就算，之後比對畫面有沒有變
    return (True, "click") if r.get("ok") or not r.get("panel") else (False, "點了之後內容仍是空的")


def restore_tab(tab: _cdp.Tab, g: dict, clicked: bool) -> None:
    """一組頁籤擷取完切回預設頁籤，下一組的畫面才不會帶到這組的非預設狀態。"""
    r = tab.evaluate(f"window.__sskTabs.show({g['g']},{g['active']})") or {}
    if r.get("ok") or not clicked:
        return
    tab.guard(True, tab=True)
    try:
        click_tab(tab, g["g"], g["active"])
        tab.settle(max_wait=8, quiet=0.5)
    finally:
        tab.guard(False)


def same_screen(a: dict, b: dict) -> bool:
    """切頁籤後畫面是不是其實沒變：文字除了數字（倒數計時、時間這類會跳動的）以外完全一樣。
    查詢表單類的頁籤常只差幾個欄名（「授權日期」與「交易日期」），那是不同畫面，不能用「差幾項」判斷。"""
    if len(a.get("els", [])) <= 20:
        return False
    digit, color = re.compile(r"\d+"), re.compile(r"^#[0-9a-fA-F]{3,8}$")

    def sig(c: dict) -> set:   # 文字、欄位的值與下拉選項（查詢頁籤常只差「期間種類」的選項）
        out = {"t:" + digit.sub("#", str(e[5])) for e in c.get("els", []) if e[0] == "t"}
        out |= {"f:" + "|".join(digit.sub("#", v) for v in e[5:] if isinstance(v, str) and not color.match(v))
                for e in c.get("els", []) if e[0] == "f"}
        out |= {"o:" + str(f.get("label")) + "=" + "/".join(map(str, f.get("options") or []))
                for f in (c.get("sem") or {}).get("fields", [])}
        return out
    return sig(a) == sig(b)


def capture_tabs(tab: _cdp.Tab, key: str, st: dict, p: dict, cap: dict, idx: dict, redo_mobile: bool = True) -> str:
    """擷取 p 的各頁籤畫面（p 剛擷取完、瀏覽器還停在這一頁）。回傳一行摘要（沒有頁籤時空字串）。"""
    groups = cap.get("tabs") or []
    old = {t["label"]: t for t in p.get("tabs", [])}
    want = p.get("tab_as") or {}   # 使用者指定（set --tab）：頁籤名稱 → 頁面／狀態／略過
    names = p.get("tab_names") or {}   # 使用者改過的名稱（set --tab-name）：網站上的名稱 → 新名稱
    folder = cap_dir(key)
    stem = p["file"].replace(".json", "")
    for f in folder.glob(f"{stem}.t*.json"):
        f.unlink()
    out, made, n = [], [], 0
    for g in groups:
        clicked = False
        for t in g["tabs"]:
            if t["i"] == g["active"]:
                continue
            site_label = t["label"]
            label = names.get(site_label, site_label)
            as_ = want.get(label)
            if as_ == "略過":
                continue
            if n >= TAB_MAX:
                out.append({"label": label, "group": g["g"], "fail": f"一頁最多擷取 {TAB_MAX} 個頁籤"})
                continue
            try:
                ok, how = switch_tab(tab, g["g"], t["i"])
            except _cdp.BrowserCrashed:
                raise
            except Exception as e:  # noqa: BLE001
                ok, how = False, f"切換失敗（{why_failed(e)[:60]}）"
            if not ok:
                out.append({"label": label, "group": g["g"], "fail": how})
                continue
            n += 1
            if how.startswith("nav:"):   # 點了換到另一個網址：那是另一頁，排進待讀（照常讀取、編號），頁籤熱區連過去；再回原頁繼續
                u = norm(how[4:])
                if u not in idx and owner(u, False) == key:
                    q = {"url": u, "status": "待讀", "link_text": label, "from": p["url"]}
                    st["pages"].append(q)
                    idx[u] = q
                out.append({"label": label, "group": g["g"], "how": "nav", "page": u, **({"key": site_label} if label != site_label else {})})
                open_page(tab, p["url"])
                groups_now = find_tabs(tab)
                if len(groups_now) != len(groups):
                    break   # 回原頁後頁籤組不一樣（網站內容會變）：這組其他頁籤不再點
                clicked = False
                continue
            clicked = clicked or how == "click"
            nf, submit = (tab.evaluate(f"window.__sskTabs.state({g['g']},{t['i']})") or {}).get("form") or [0, False]
            as_ = as_ or ("頁面" if nf and submit else "狀態")
            if as_ == "頁面":
                u = tab_url(p["url"], label)
                q = idx.get(u)
                file = q["file"] if q and q.get("file") else next_file(st)
            else:
                q, file = None, f"{stem}.t{n}.json"
            tc = capture(tab, key, None, file, ready=[])
            if how == "click" and same_screen(cap, tc):
                tab.settle(max_wait=8, quiet=1.0)   # 內容可能還在載入：多等一下再擷取一次
                tc = capture(tab, key, None, file, ready=[])
            h = content_hash(tc)
            if h == p.get("hash") or same_screen(cap, tc):
                (folder / file).unlink(missing_ok=True)
                out.append({"label": label, "group": g["g"], "fail": "點了之後畫面沒變（內容可能要另外操作才出現）"})
                continue
            item = {"label": label, "group": g["g"], "how": how, "fields": nf, **({"key": site_label} if label != site_label else {})}
            if as_ == "頁面":
                if not q:
                    q = {"url": u, "link_text": label, "from": p["url"], "name": safe_name(label)}
                    st["pages"].append(q)
                    idx[u] = q
                q.update(status="已讀", file=file, title=tc["sem"]["title"], hash=h, group=f"tab:{p['url']}", captured=tc["captured"],
                         xv=XV, tab_of=p["url"], tab=label, tab_key=site_label)
                for k in ("note",) + (("mobile", "mobile_why") if redo_mobile else ()):
                    q.pop(k, None)   # 手機版隨原頁重新判斷
                item["page"] = u
                made.append(q)
            else:
                item.update(file=file, hash=h, **{k: old[label][k] for k in ("svg_sha", "svg_bsha") if old.get(label, {}).get(k)})
                if old.get(label, {}).get("hash") not in (None, h):
                    item["changed"] = True
            out.append(item)
        try:
            restore_tab(tab, g, clicked)
        except _cdp.BrowserCrashed:
            raise
        except Exception:  # noqa: BLE001
            pass
    have_labels = {x["label"] for x in out if not x.get("fail")}
    for lab, o in old.items():   # 使用者 snap --tab-of 補的頁籤：這次自動擷取還是失敗（或沒找到）時保留補的那份
        if o.get("how") == "snap" and lab not in have_labels:
            out = [x for x in out if x["label"] != lab] + [o]
    # 原頁上已經沒有的頁籤（獨立頁面那筆）：標成讀不到
    have = {x.get("page") for x in out}
    for q in st["pages"]:
        if q.get("tab_of") == p["url"] and q["url"] not in have and q["status"] in ("已讀", "待讀"):
            q.update(status="錯誤", note="網站上已找不到這個頁籤（或切換失敗）")
    if out:
        p["tabs"] = out
        p["tabs_default"] = [names.get(g["tabs"][g["active"]]["label"], g["tabs"][g["active"]]["label"]) for g in groups]
        p["tab_boxes"] = {names.get(t["label"], t["label"]): t["box"] for g in groups for t in g["tabs"] if t.get("box")}
    else:
        p.pop("tabs", None)
        p.pop("tabs_default", None)
        p.pop("tab_boxes", None)
    if not out:
        return ""
    ok = [x for x in out if not x.get("fail")]
    return (f"頁籤 {len(ok)} 個：" + "、".join(x["label"] + ("（獨立頁面）" if x.get("page") else "") for x in ok)
            + ("；擷取不到 " + "、".join(f"{x['label']}（{x['fail']}）" for x in out if x.get("fail")) if len(ok) < len(out) else ""))


def goto_tab(tab: _cdp.Tab, label: str) -> bool:
    """瀏覽器停在原頁時切到名稱為 label 的頁籤（手機版擷取獨立的頁籤頁面用）。"""
    for g in find_tabs(tab):
        for t in g["tabs"]:
            if t["label"] == label:
                return t["i"] == g["active"] or switch_tab(tab, g["g"], t["i"])[0]
    return False


# 手機版判斷：以 390 寬、手機 User-Agent 開啟後量版面。沒有 width=device-width 的 viewport 設定，
# 或文件寬度超過畫面 1.25 倍（桌機版面被縮小或要左右捲動），就視為「沒有手機版面」，不產生手機版示意圖。
PROBE = ("(()=>{const m=document.querySelector('meta[name=viewport]');"
         "return {vp:m?m.getAttribute('content')||'':'',iw:window.innerWidth,"
         "sw:Math.max(document.documentElement.scrollWidth,document.body?document.body.scrollWidth:0),url:location.href}})()")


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
    warn = open_page(tab, p.get("tab_of") or p["url"], lenient)
    if p.get("tab_of") and not goto_tab(tab, p.get("tab_key") or p["tab"]):
        raise RuntimeError("手機版找不到這個頁籤")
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
    if getattr(a, "images", None):
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        for x in cfg["rebuild"]["sites"]:
            if x.get("key") == a.site:
                x["images"] = a.images
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        CONFIG["rebuild"]["sites"] = cfg["rebuild"]["sites"]
        print(f"圖片嵌入範圍｜{a.site}：{a.images}（{IMAGE_NOTE[a.images]}）")
    site = site_of(a.site)
    if not getattr(a, "images", None) and image_mode(site) != "all":
        print(f"圖片｜{IMAGE_NOTE[image_mode(site)]}（需登入的站台預設，避免頭像、證件影本等個資；"
              f"使用者確認要全部嵌入時加 --images all）")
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
            queue = sorted((q for q in enumerate(st["pages"]) if q[1]["status"] == "待讀" and not q[1].get("tab_of")),
                           key=lambda q: read_order(q[1], q[0]))   # 獨立的頁籤頁面隨原頁一起擷取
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
                        cap = capture(rd.tab, a.site, url, file, lenient=attempt == 2, tabs=True)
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
            try:
                tabs_note = capture_tabs(rd.tab, a.site, st, p, cap, idx, do_mobile)
            except _cdp.BrowserCrashed:
                raise
            except Exception as e:  # noqa: BLE001  頁籤擷取失敗不影響本頁
                tabs_note = f"頁籤擷取失敗（{why_failed(e)[:80]}）"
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
                      + ("（內容可能不完整）" if cap.get("warn") else "") + (f"｜{tabs_note}" if tabs_note else ""))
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
        tab_changed = [p for p in st["pages"] if p["status"] == "已讀" and p not in changed and any(t.get("changed") for t in p.get("tabs", []))]
        if tab_changed:
            print("頁籤畫面變動｜" + "；".join(f"{p.get('id') or p['url']}：" + "、".join(t["label"] for t in p["tabs"] if t.get("changed"))
                                           for p in tab_changed))
        for p in changed + tab_changed:
            p["changed"] = True
        st.pop("updating", None)
        save_state(a.site, st)
    print_status(a.site)
    if not stop and any(p.get("id") for p in st["pages"]) and not is_compare(site):
        from rebuild_build import unnumbered_note
        note = unnumbered_note(st)
        if note:
            print("\n！" + note)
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


def snap_tab(a, st: dict) -> int:
    """snap --tab-of：使用者自己點到某一頁的頁籤（工具點不出內容時），擷取下來接到那個頁籤上。
    當獨立頁面或狀態圖：照 set --tab 的設定；沒設定時照預設規則（有欄位＋送出鈕當獨立頁面，其他當狀態圖），可用 --as 指定。"""
    par = resolve(st, a.tab_of)
    if par["status"] != "已讀" or not par.get("file"):
        print(f"錯誤｜{a.tab_of} 還沒擷取（狀態：{par['status']}）")
        return 1
    if getattr(a, "todo", None):
        find_todo(st, a.todo)
    if not _cdp.running_port(profile()):
        print(f"錯誤｜沒有開著的瀏覽器視窗：先執行 rebuild.py login {a.site} --url {par['url'].split('#')[0]}，請使用者點到「{a.name}」頁籤")
        return 1
    tabs = par.setdefault("tabs", [])
    item = next((t for t in tabs if t["label"] == a.name), None)
    stem = par["file"].replace(".json", "")
    folder = cap_dir(a.site)
    tmp = f"{stem}.k0.json"
    sess = _cdp.Session(profile())
    try:
        tab = sess.current_tab()
        tab.send("Page.enable")
        cap = capture(tab, a.site, None, tmp)
        tab.close()
    finally:
        sess.close()
    main = load_cap(a.site, par) or {}
    if same_screen(main, cap):
        (folder / tmp).unlink(missing_ok=True)
        print(f"錯誤｜擷取到的畫面和 {par.get('id') or a.tab_of} 預設頁籤幾乎一樣：請使用者確認瀏覽器已經切到「{a.name}」頁籤、內容都出現了再擷取")
        return 1
    sem = cap["sem"]
    form = [f for f in sem.get("fields", []) if f.get("type") != "hidden"]
    as_ = getattr(a, "as_", None) or (par.get("tab_as") or {}).get(a.name) or \
        ("頁面" if form and any(SUBMIT_WORD.search(b or "") for b in sem.get("buttons", [])) else "狀態")
    par.setdefault("tab_as", {})[a.name] = as_
    new = {"label": a.name, "group": (item or {}).get("group", 0), "how": "snap", "snapped": cap["captured"]}
    if as_ == "頁面":
        u = tab_url(par["url"], a.name)
        idx = page_index(st)
        q = idx.get(u)
        if not q:
            q = {"url": u, "link_text": a.name, "from": par["url"], "name": safe_name(a.name)}
            st["pages"].append(q)
        file = q.get("file") or next_file(st)
        (folder / tmp).replace(folder / file)
        q.update(status="已讀", file=file, title=sem["title"], hash=content_hash(cap), group=f"tab:{par['url']}", captured=cap["captured"],
                 xv=XV, tab_of=par["url"], tab=a.name, manual=True)
        q.pop("note", None)
        new["page"] = u
        where = f"{q.get('id') or '還沒編號（之後 plan）'} 的獨立頁面"
    else:
        used = {t.get("file") for t in tabs}
        file = next(f"{stem}.k{k}.json" for k in range(1, 999) if f"{stem}.k{k}.json" not in used)
        (folder / tmp).replace(folder / file)
        new.update(file=file, hash=content_hash(cap), **{k: (item or {})[k] for k in ("svg_sha", "svg_bsha") if (item or {}).get(k)})
        where = "頁籤狀態圖"
    par["tabs"] = [t for t in tabs if t["label"] != a.name] + [new]
    t = mark_todo(st, getattr(a, "todo", None), "已補", f"snap 頁籤「{a.name}」")
    save_state(a.site, st)
    print(f"已擷取 {par.get('id') or a.tab_of} 的頁籤「{a.name}」→ {where}（{len(cap['els'])} 元素）；之後 build 產生示意圖與頁籤熱區"
          + (f"；待補清單 T{t['n']} 標為已補" if t else ""))
    return 0


def cmd_snap(a) -> int:
    """擷取有視窗瀏覽器目前的畫面。--state-of：當成某一頁操作後的狀態（查詢結果、送出後、彈窗），build 畫到 screens/states/；
    不加：當成新頁面，之後 plan 編號。--todo：同時把待補清單那一項標成已補。"""
    site = site_of(a.site)
    st = load_state(a.site)
    if getattr(a, "tab_of", None):
        return snap_tab(a, st)
    target = resolve(st, a.state_of) if getattr(a, "state_of", None) else None
    if target and (target["status"] != "已讀" or not target.get("file")):
        print(f"錯誤｜{a.state_of} 還沒擷取（狀態：{target['status']}），不能掛狀態；先 crawl，或不加 --state-of 當成新頁面")
        return 1
    if getattr(a, "todo", None):
        find_todo(st, a.todo)   # 編號寫錯就先停，不開瀏覽器
    port = _cdp.running_port(profile())
    if not port:
        print(f"錯誤｜沒有開著的瀏覽器視窗：先執行 rebuild.py login {a.site}，請使用者操作到要擷取的畫面")
        return 1
    old_state = None
    if target:
        states = target.setdefault("states", [])
        old_state = next((x for x in states if x["label"] == a.name), None)
        stem = target["file"].replace(".json", "")
        used = {x.get("file") for x in states}
        file = (old_state or {}).get("file") or next(f"{stem}.s{k}.json" for k in range(1, 999) if f"{stem}.s{k}.json" not in used)
    else:
        file = next_file(st)
    sess = _cdp.Session(profile())
    try:
        tab = sess.current_tab()
        tab.send("Page.enable")
        cap = capture(tab, a.site, None, file)
        tab.close()
    finally:
        sess.close()
    if target:
        item = old_state or {"label": a.name}
        if not old_state:
            target["states"].append(item)
        item.pop("image", None)   # 原本是使用者截圖的，改成照實際畫面描摹
        if item.get("hash") not in (None, content_hash(cap)):
            item["changed"] = True
        item.update(file=file, hash=content_hash(cap), captured=cap["captured"], manual=True)
        where = f"{target.get('id') or '#' + str(st['pages'].index(target) + 1)} 的狀態「{a.name}」"
        msg = f"已擷取目前畫面為 {where}（{len(cap['els'])} 元素）→ build 畫到 screens/states/，規格「- 頁籤狀態圖：」一併列出"
    else:
        url = norm(cap["url"]) + f"#snap:{a.name}"
        old = page_index(st).get(url)
        p = old or {"url": url}
        if not old:
            st["pages"].append(p)
        p.update(status="已讀", manual=True, file=p.get("file") or file, title=cap["sem"]["title"], hash=content_hash(cap),
                 name=a.name, captured=cap["captured"], group=f"snap:{a.name}")
        if old and old.get("file") and old["file"] != file:
            (cap_dir(a.site) / file).replace(cap_dir(a.site) / old["file"])
        where = f"#{st['pages'].index(p) + 1} {a.name}"
        msg = f"已擷取目前畫面：{where}（{len(cap['els'])} 元素）→ 之後 plan 會為它編頁面 ID"
    t = mark_todo(st, getattr(a, "todo", None), "已補", f"snap「{a.name}」" + (f"→{where.split(' ')[0]} 的狀態" if target else ""))
    save_state(a.site, st)
    print(msg + (f"；待補清單 T{t['n']} 標為已補" if t else ""))
    return 0


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
