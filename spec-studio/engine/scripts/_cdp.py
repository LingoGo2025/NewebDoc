"""純 Python 的瀏覽器控制（Chrome DevTools Protocol），給 rebuild.py 使用。

不需要安裝任何套件：只用 Python 標準函式庫，加上電腦上已有的 Chrome 或 Edge
（Windows 10/11 內建 Edge；Mac 用 Chrome 或 Edge）。
瀏覽器設定檔（含登入狀態）放在專案外：~/.screen-spec-kit/browser/<專案>/，不進專案。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import shutil
import socket
import struct
import subprocess
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

PORT_FILE = "devtools.json"


# ---------- 找瀏覽器 ----------

def browser_candidates() -> list[Path]:
    system = platform.system()
    out: list[Path] = []
    if system == "Darwin":
        for base in (Path("/Applications"), Path.home() / "Applications"):
            out += [base / "Google Chrome.app/Contents/MacOS/Google Chrome",
                    base / "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                    base / "Chromium.app/Contents/MacOS/Chromium"]
    elif system == "Windows":
        roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for root in filter(None, roots):
            out += [Path(root) / "Google/Chrome/Application/chrome.exe",
                    Path(root) / "Microsoft/Edge/Application/msedge.exe"]
    else:
        for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
            found = shutil.which(name)
            if found:
                out.append(Path(found))
    return out


def find_browser() -> Path | None:
    env = os.environ.get("SPEC_BROWSER")
    if env and Path(env).exists():
        return Path(env)
    return next((p for p in browser_candidates() if p.exists()), None)


def profile_dir(project_name: str) -> Path:
    slug = hashlib.sha1(project_name.encode("utf-8")).hexdigest()[:10]
    return Path.home() / ".screen-spec-kit" / "browser" / slug


# ---------- 啟動與連線 ----------

def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _http_json(port: int, path: str, method: str = "GET", timeout: float = 2.0):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def running_port(profile: Path) -> int | None:
    """有視窗的瀏覽器（login 開的）還開著時回傳它的除錯埠。"""
    f = profile / PORT_FILE
    if not f.exists():
        return None
    try:
        port = json.loads(f.read_text(encoding="utf-8"))["port"]
        _http_json(port, "/json/version", timeout=1.0)
        return port
    except Exception:  # noqa: BLE001
        return None


def launch(profile: Path, headed: bool, width: int = 1440, height: int = 1000) -> tuple[int, subprocess.Popen]:
    exe = find_browser()
    if not exe:
        raise RuntimeError("找不到 Chrome 或 Edge（執行 python3 scripts/rebuild.py --doctor）")
    profile.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    args = [str(exe), f"--remote-debugging-port={port}", f"--user-data-dir={profile}", "--no-first-run",
            "--no-default-browser-check", "--disable-features=Translate", f"--window-size={width},{height}"]
    if not headed:
        args.append("--headless=new")
    args.append("about:blank")
    kw: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "stdin": subprocess.DEVNULL}
    if platform.system() == "Windows":
        kw["creationflags"] = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    proc = subprocess.Popen(args, **kw)
    for _ in range(100):
        try:
            _http_json(port, "/json/version", timeout=0.5)
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.15)
    else:
        proc.kill()
        raise RuntimeError("瀏覽器啟動後連不上除錯埠（同一個設定檔是否已被另一個瀏覽器視窗使用？AI 工具的沙盒常擋住開瀏覽器與連網："
                           "請用允許連網／提升權限的方式重新執行同一個指令，不要改用 AI 自己的瀏覽器手動比對）")
    if headed:
        (profile / PORT_FILE).write_text(json.dumps({"port": port, "pid": proc.pid}), encoding="utf-8")
    return port, proc


def page_targets(port: int) -> list[dict]:
    return [t for t in _http_json(port, "/json/list") if t.get("type") == "page"]


def new_tab(port: int) -> dict:
    try:
        return _http_json(port, "/json/new?about:blank", method="PUT")
    except Exception:  # noqa: BLE001  舊版瀏覽器只接受 GET
        return _http_json(port, "/json/new?about:blank")


def close_tab(port: int, target_id: str) -> None:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/close/{target_id}", timeout=2).read()
    except Exception:  # noqa: BLE001
        pass


# ---------- 最小的 WebSocket 用戶端 ----------

MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1")


class WebSocket:
    def __init__(self, url: str, timeout: float = 60.0):
        u = urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port or 80), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (f"?{u.query}" if u.query else "")
        req = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(1024)
            if not chunk:
                raise ConnectionError("WebSocket 交握失敗")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("WebSocket 交握失敗：" + head.split(b"\r\n", 1)[0].decode(errors="replace"))
        self.buf = bytearray(head.split(b"\r\n\r\n", 1)[1])
        self.parts: list[bytes] = []

    def _frame(self) -> tuple[int, bytes] | None:
        """從緩衝區取出一個完整的框；資料還不夠時回傳 None 且不動緩衝區（讀取逾時也不會讀壞後面的訊息）。"""
        b = self.buf
        if len(b) < 2:
            return None
        n, i = b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, i = struct.unpack(">H", bytes(b[2:4]))[0], 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, i = struct.unpack(">Q", bytes(b[2:10]))[0], 10
        mask = None
        if b[1] & 0x80:
            if len(b) < i + 4:
                return None
            mask, i = bytes(b[i:i + 4]), i + 4
        if len(b) < i + n:
            return None
        b1, payload = b[0], bytes(b[i:i + n])
        del b[:i + n]
        if mask:
            payload = bytes(x ^ mask[j % 4] for j, x in enumerate(payload))
        return b1, payload

    def send(self, text: str) -> None:
        data = text.encode("utf-8")
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126); head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127); head += struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        self.sock.sendall(bytes(head) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def recv(self) -> str:
        while True:
            f = self._frame()
            if f is None:
                chunk = self.sock.recv(1 << 20)   # 逾時會丟出 socket.timeout，緩衝區保持完整
                if not chunk:
                    raise ConnectionError("WebSocket 連線中斷")
                self.buf += chunk
                continue
            b1, payload = f
            op = b1 & 0x0F
            if op == 0x8:
                raise ConnectionError("瀏覽器關閉了連線")
            if op in (0x9, 0xA):   # ping／pong
                continue
            if op in (0x0, 0x1, 0x2):
                self.parts.append(payload)
                if b1 & 0x80:
                    data, self.parts = b"".join(self.parts), []
                    return data.decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# ---------- 分頁操作 ----------

class DownloadSkipped(Exception):
    """網址開啟後是檔案下載（不是網頁）：不下載，記為略過。"""


class BrowserCrashed(Exception):
    """瀏覽器或分頁當掉、連線中斷或沒有回應：rebuild.py 會重開瀏覽器接著讀。"""


class LoadTimeout(TimeoutError):
    """網頁在時限內沒有載入完成。"""


class SiteNoResponse(LoadTimeout):
    """網站在時限內完全沒有回應（瀏覽器本身正常）：不是瀏覽器當掉，不用重開瀏覽器。"""


# 等畫面穩定：記錄最後一次內容變動的時間（只看節點與文字，不看樣式變化，輪播動畫不影響），
# 並找畫面上看得到的「載入中」字樣或轉圈圖示。只讀，不改頁面內容。
STABLE_PROBE = r"""(() => {
  const w = window;
  if (!w.__sskObs && document.documentElement) {
    w.__sskLast = performance.now();
    w.__sskObs = new MutationObserver(() => { w.__sskLast = performance.now(); });
    w.__sskObs.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  }
  const seen = (el) => { const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    return r.width > 4 && r.height > 4 && cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0.1; };
  let busy = '';
  for (const el of document.querySelectorAll('[aria-busy="true"],[role="progressbar"],[class*="spin"],[class*="load"]')) {
    const cls = typeof el.className === 'string' ? el.className : '';
    if ((el.getAttribute('aria-busy') === 'true' || el.getAttribute('role') === 'progressbar'
         || /(^|\s)(spinner|spin|loading|loader|is-loading|preloader)(\s|$)/i.test(cls)) && seen(el)) { busy = '轉圈或載入中圖示'; break; }
  }
  if (!busy && document.body) {   // 獨立顯示的短字樣才算（連結、選項裡的「載入中」不算）
    const re = /^(資料)?(載入中|讀取中|處理中|請稍候)|^loading(\.\.\.|…)?$/i;
    const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n, k = 0;
    while ((n = tw.nextNode()) && k++ < 20000) {
      const t = (n.nodeValue || '').trim();
      if (!t || t.length > 15 || !re.test(t)) continue;
      const el = n.parentElement;
      if (el && !el.closest('a,option,script,style,noscript,template') && seen(el)) { busy = '「' + t + '」'; break; }
    }
  }
  return { quiet: performance.now() - (w.__sskLast || 0), busy, ready: document.readyState };
})()"""
IGNORE_NET = {"WebSocket", "EventSource", "Ping", "Manifest", "CSPViolationReport"}


class Tab:
    def __init__(self, ws_url: str):
        self.ws = WebSocket(ws_url)
        self.next_id = 0
        self.events: list[dict] = []
        self.auto_dialog = False        # setup() 後自動關閉頁面跳出的確認框（snap 時不動使用者的畫面）
        self.dialogs: list[str] = []    # 這次前往網址後跳出過的確認框文字
        self.inflight: dict[str, float] = {}   # 還沒完成的網路請求（setup() 後才追蹤）
        self.blocked: list[str] = []    # guard() 期間擋下的請求（送出資料、換頁）
        self.guard_tab = False          # guard(True, tab=True)：點頁籤時，載入內容的請求（含 POST）都放行，只擋送出表單換頁

    def _recv(self, idle_ok: bool = False) -> dict | None:
        """讀一則訊息。idle_ok 時讀取逾時回傳 None；連線斷了或瀏覽器沒有回應一律丟出 BrowserCrashed。"""
        try:
            return json.loads(self.ws.recv())
        except socket.timeout:
            if idle_ok:
                return None
            raise BrowserCrashed("瀏覽器 60 秒沒有回應") from None
        except (ConnectionError, OSError) as e:
            raise BrowserCrashed(f"與瀏覽器的連線中斷（{e}）") from None

    def _event(self, msg: dict) -> None:
        """收到事件：確認框一律按「取消」（只讀不寫；離開頁面的提醒按「離開」，不會送出資料）；網路請求記在 inflight；
        分頁當掉丟出 BrowserCrashed；其他事件留著給 wait_event。"""
        m = msg.get("method", "")
        if m.startswith("Network."):
            prm = msg.get("params", {})
            if m == "Network.requestWillBeSent" and prm.get("type") not in IGNORE_NET \
                    and not prm.get("request", {}).get("url", "").startswith("data:"):
                self.inflight[prm.get("requestId", "")] = time.time()
            elif m in ("Network.loadingFinished", "Network.loadingFailed"):
                self.inflight.pop(prm.get("requestId", ""), None)
            return
        if m == "Fetch.requestPaused":   # guard() 期間：只放行讀取（GET），送出資料與換頁一律擋下
            prm = msg.get("params", {})
            req = prm.get("request", {})
            safe_method = req.get("method", "GET").upper() in ("GET", "HEAD", "OPTIONS")
            if self.guard_tab:   # 頁籤：不是功能、不會改資料，載入內容的請求一律放行；只擋「送出表單換頁」（非 GET 的主文件）
                bad = prm.get("resourceType") == "Document" and not safe_method
            else:
                bad = not safe_method or prm.get("resourceType") == "Document"
            if bad:
                self.blocked.append(f"{req.get('method', '')} {req.get('url', '')[:120]}")
            self.next_id += 1   # 不等回應：回應會在之後的 recv 被略過
            self._send(json.dumps({"id": self.next_id, "method": "Fetch.failRequest" if bad else "Fetch.continueRequest",
                                   "params": {"requestId": prm.get("requestId", ""), **({"errorReason": "BlockedByClient"} if bad else {})}}))
            return
        if m in ("Inspector.targetCrashed", "Inspector.detached"):
            raise BrowserCrashed("分頁當掉" if m == "Inspector.targetCrashed" else "分頁被關閉")
        if self.auto_dialog and m == "Page.javascriptDialogOpening":
            prm = msg.get("params", {})
            self.dialogs.append(f"{prm.get('type', '')}：{prm.get('message', '')}"[:200])
            self.next_id += 1   # 不等回應：回應會在之後的 recv 被略過
            self._send(json.dumps({"id": self.next_id, "method": "Page.handleJavaScriptDialog",
                                   "params": {"accept": prm.get("type") == "beforeunload"}}))
            return
        self.events.append(msg)

    def _send(self, text: str) -> None:
        try:
            self.ws.send(text)
        except OSError as e:
            raise BrowserCrashed(f"與瀏覽器的連線中斷（{e}）") from None

    def send(self, method: str, params: dict | None = None, timeout: float = 60.0) -> dict:
        self.next_id += 1
        mid = self.next_id
        self._send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = self._recv()
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}：{msg['error'].get('message')}")
                return msg.get("result", {})
            if "method" in msg:
                self._event(msg)
        raise TimeoutError(method)

    def wait_event(self, method: str, timeout: float = 30.0) -> dict | None:
        for i, e in enumerate(self.events):
            if e["method"] == method:
                return self.events.pop(i)
        self.ws.sock.settimeout(1.0)
        end = time.time() + timeout
        try:
            while time.time() < end:
                msg = self._recv(idle_ok=True)
                if msg is None:
                    continue
                if msg.get("method") == method:
                    return msg
                if "method" in msg:
                    self._event(msg)
        finally:
            self.ws.sock.settimeout(60.0)
        return None

    def guard(self, on: bool, tab: bool = False) -> None:
        """開：攔下這個分頁之後的所有請求，只放行讀取（GET／HEAD），送出資料（POST 等）與換頁（主文件、iframe 載入）一律擋下。
        tab：點頁籤用，載入內容的請求（含 POST）與 GET 換頁都放行，只擋送出表單換頁（非 GET 的主文件）。"""
        self.guard_tab = on and tab
        if on:
            self.blocked = []
            self.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})
        else:
            self.send("Fetch.disable")

    def pump(self, seconds: float) -> None:
        """處理這段時間收到的事件（網路請求、確認框、當掉）。"""
        end = time.time() + seconds
        self.ws.sock.settimeout(0.1)
        try:
            while time.time() < end:
                msg = self._recv(idle_ok=True)
                if msg and "method" in msg:
                    self._event(msg)
        finally:
            self.ws.sock.settimeout(60.0)

    def settle(self, max_wait: float = 15.0, quiet: float = 0.6, stale: float = 10.0) -> str:
        """等畫面穩定：網路請求都完成、內容沒有再變動、看不到「載入中」，各持續 quiet 秒。
        穩定回傳空字串；等到 max_wait 還不穩定時回傳原因（呼叫端照樣擷取並註記）。
        超過 stale 秒還沒完成的請求（長連線、追蹤碼）不算。"""
        end, net_since, last = time.time() + max_wait, None, {}
        while True:
            self.pump(0.2)
            now = time.time()
            busy_net = [t for t in self.inflight.values() if now - t < stale]
            net_since = None if busy_net else (net_since or now)
            try:
                last = self.evaluate(STABLE_PROBE, timeout=20) or {}
            except BrowserCrashed:
                raise
            except Exception:  # noqa: BLE001  換頁中（例如被程式轉址），下一輪再看
                last = {"quiet": 0, "busy": "", "ready": "loading"}
            if net_since and now - net_since >= quiet and (last.get("quiet") or 0) >= quiet * 1000 \
                    and not last.get("busy") and last.get("ready") != "loading":
                return ""
            if now >= end:
                why = []
                if busy_net:
                    why.append(f"還有 {len(busy_net)} 個網路請求沒完成")
                if (last.get("quiet") or 0) < quiet * 1000:
                    why.append("畫面內容一直在變動")
                if last.get("busy"):
                    why.append(f"仍顯示{last['busy']}")
                if last.get("ready") == "loading":
                    why.append("網頁還在載入")
                return f"等了 {max_wait:g} 秒畫面仍未穩定（{'、'.join(why) or '原因不明'}），內容可能不完整"

    def setup(self, width: int = 1440, height: int = 1000, mobile: bool = False) -> None:
        self.send("Page.enable")
        self.auto_dialog = True
        for method, params in (("Page.setDownloadBehavior", {"behavior": "deny"}),   # 不下載任何檔案
                               ("Network.enable", {}), ("Inspector.enable", {})):    # 追蹤網路請求、偵測分頁當掉
            try:
                self.send(method, params)
            except BrowserCrashed:
                raise
            except Exception:  # noqa: BLE001
                pass
        self.viewport(width, height, mobile)

    def viewport(self, width: int, height: int, mobile: bool = False) -> None:
        self.send("Emulation.setDeviceMetricsOverride",
                  {"width": width, "height": height, "deviceScaleFactor": 2 if mobile else 1, "mobile": mobile})
        if mobile:   # 手機版：同時換成手機瀏覽器的 User-Agent 與觸控，讓依裝置分流的網站也回傳手機版
            self.send("Emulation.setUserAgentOverride", {"userAgent": MOBILE_UA})
            self.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})

    def navigate(self, url: str, timeout: float = 30.0) -> dict:
        """前往網址並等載入完成事件；時限內沒等到時結果帶 loadTimeout（由呼叫端決定重試或照樣擷取）。"""
        self.events, self.dialogs, self.inflight = [], [], {}
        self.next_id += 1
        mid = self.next_id
        self._send(json.dumps({"id": mid, "method": "Page.navigate", "params": {"url": url}}))
        # 網站不回應時 Page.navigate 會一直等：短間隔讀取，超過時限再確認是瀏覽器沒反應還是網站沒回應
        r, end, sock = None, time.time() + timeout + 15, self.ws.sock
        sock.settimeout(2)
        try:
            while r is None:
                msg = self._recv(idle_ok=True)
                if msg is None:
                    if time.time() > end:
                        break
                    continue
                if msg.get("id") == mid:
                    if "error" in msg:
                        raise RuntimeError(f"Page.navigate：{msg['error'].get('message')}")
                    r = msg.get("result", {})
                elif "method" in msg:
                    self._event(msg)
        finally:
            sock.settimeout(60)
        if r is None:   # 等導覽時頁面相關指令都會卡住；Browser.getVersion 由瀏覽器本身回答，用它確認瀏覽器還活著
            sock.settimeout(10)
            try:
                self.send("Browser.getVersion", timeout=10)
                self.send("Page.stopLoading", timeout=10)   # 取消這次前往，下一頁照常開
            except (BrowserCrashed, TimeoutError):
                raise BrowserCrashed("瀏覽器沒有回應") from None
            finally:
                sock.settimeout(60)
            raise SiteNoResponse(f"網站 {int(timeout + 15)} 秒沒有回應")
        if r.get("isDownload"):
            raise DownloadSkipped("檔案下載（開啟時偵測，未下載）")
        if r.get("errorText"):
            if "ERR_ABORTED" in r["errorText"]:   # 舊版瀏覽器不回 isDownload：檔案下載被拒絕時是這個錯誤
                raise DownloadSkipped(f"開啟時被中止，可能是檔案下載（{r['errorText']}）")
            raise RuntimeError(r["errorText"])
        if not r.get("loaderId"):   # 同一頁內換畫面（#/ 路由）：不會再觸發載入完成事件
            time.sleep(0.8)
            return r
        if self.wait_event("Page.loadEventFired", timeout) is None:
            r["loadTimeout"] = timeout
        return r

    def mouse_click(self, x: float, y: float) -> None:
        """在畫面座標 (x, y) 按一下滑鼠（真的滑鼠事件：mousedown、mouseup、click 都會觸發，比 element.click() 接近使用者操作）。"""
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left" if kind != "mouseMoved" else "none",
                                                   "clickCount": 0 if kind == "mouseMoved" else 1})

    def evaluate(self, expression: str, timeout: float = 60.0):
        r = self.send("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True}, timeout)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError((d.get("exception") or {}).get("description") or d.get("text") or "頁面程式錯誤")
        return r.get("result", {}).get("value")

    def resource(self, url: str) -> bytes | None:
        """讀已載入的資源（圖片），不重新下載、不受跨網域限制。"""
        try:
            frame = self.send("Page.getFrameTree")["frameTree"]["frame"]["id"]
            r = self.send("Page.getResourceContent", {"frameId": frame, "url": url}, timeout=20)
        except Exception:  # noqa: BLE001
            return None
        return base64.b64decode(r["content"]) if r.get("base64Encoded") else r.get("content", "").encode("utf-8")

    def screenshot(self, path: Path, full_height: int | None = None, width: int = 1440) -> None:
        if full_height:
            self.viewport(width, min(full_height, 12000))
        shot = self.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True}, timeout=60)
        path.write_bytes(base64.b64decode(shot["data"]))
        if full_height:
            self.viewport(width, 1000)

    def close(self) -> None:
        self.ws.close()


class Session:
    """一次擷取工作：沿用已開著的有視窗瀏覽器（已登入），否則啟動無視窗瀏覽器。"""

    def __init__(self, profile: Path, headed: bool = False):
        self.profile = profile
        self.proc = None
        port = running_port(profile)
        self.attached = port is not None
        if port is None:
            port, self.proc = launch(profile, headed)
        self.port = port
        if self.attached:
            self.target = new_tab(port)
        else:
            self.target = page_targets(port)[0]
        self.tab = Tab(self.target["webSocketDebuggerUrl"])

    def extra_tab(self) -> Tab:
        """另開一個分頁（手機版擷取用，與桌機分頁的模擬設定互不影響）；close() 時一併關閉。"""
        target = new_tab(self.port)
        self.extras = getattr(self, "extras", []) + [target["id"]]
        tab = Tab(target["webSocketDebuggerUrl"])
        self.extra_tabs = getattr(self, "extra_tabs", []) + [tab]
        return tab

    def current_tab(self) -> Tab:
        """有視窗瀏覽器中使用者正在看的分頁（snap 用）：最近使用的一般網頁分頁。"""
        pages = [t for t in page_targets(self.port) if t["url"].startswith("http") and t["id"] != self.target["id"]]
        if not pages:
            raise RuntimeError("瀏覽器裡沒有開著的網頁")
        return Tab(pages[0]["webSocketDebuggerUrl"])

    def close(self) -> None:
        for tab in getattr(self, "extra_tabs", []):
            try:
                tab.close()
            except Exception:  # noqa: BLE001
                pass
        for tid in getattr(self, "extras", []):
            try:
                close_tab(self.port, tid)
            except Exception:  # noqa: BLE001
                pass
        self.tab.close()
        if self.attached:
            close_tab(self.port, self.target["id"])
        elif self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
