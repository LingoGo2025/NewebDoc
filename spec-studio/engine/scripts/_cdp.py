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
        raise RuntimeError("瀏覽器啟動後連不上除錯埠（同一個設定檔是否已被另一個瀏覽器視窗使用？）")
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
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    def _read(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("WebSocket 連線中斷")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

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
        parts = []
        while True:
            b1, b2 = self._read(2)
            fin, op = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            payload = self._read(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if op == 0x8:
                raise ConnectionError("瀏覽器關閉了連線")
            if op == 0x9:   # ping → pong
                continue
            if op in (0x0, 0x1, 0x2):
                parts.append(payload)
                if fin:
                    return b"".join(parts).decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# ---------- 分頁操作 ----------

class Tab:
    def __init__(self, ws_url: str):
        self.ws = WebSocket(ws_url)
        self.next_id = 0
        self.events: list[dict] = []

    def send(self, method: str, params: dict | None = None, timeout: float = 60.0) -> dict:
        self.next_id += 1
        mid = self.next_id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}：{msg['error'].get('message')}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)
        raise TimeoutError(method)

    def wait_event(self, method: str, timeout: float = 30.0) -> dict | None:
        for i, e in enumerate(self.events):
            if e["method"] == method:
                return self.events.pop(i)
        self.ws.sock.settimeout(1.0)
        end = time.time() + timeout
        try:
            while time.time() < end:
                try:
                    msg = json.loads(self.ws.recv())
                except socket.timeout:
                    continue
                if msg.get("method") == method:
                    return msg
                if "method" in msg:
                    self.events.append(msg)
        finally:
            self.ws.sock.settimeout(60.0)
        return None

    def setup(self, width: int = 1440, height: int = 1000, mobile: bool = False) -> None:
        self.send("Page.enable")
        self.viewport(width, height, mobile)

    def viewport(self, width: int, height: int, mobile: bool = False) -> None:
        self.send("Emulation.setDeviceMetricsOverride",
                  {"width": width, "height": height, "deviceScaleFactor": 2 if mobile else 1, "mobile": mobile})
        if mobile:   # 手機版：同時換成手機瀏覽器的 User-Agent 與觸控，讓依裝置分流的網站也回傳手機版
            self.send("Emulation.setUserAgentOverride", {"userAgent": MOBILE_UA})
            self.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})

    def navigate(self, url: str, timeout: float = 30.0) -> dict:
        self.events = [e for e in self.events if e["method"] != "Page.loadEventFired"]
        r = self.send("Page.navigate", {"url": url})
        if r.get("errorText"):
            raise RuntimeError(r["errorText"])
        self.wait_event("Page.loadEventFired", timeout)
        return r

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
