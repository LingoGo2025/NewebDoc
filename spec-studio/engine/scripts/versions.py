#!/usr/bin/env python3
"""版本差異：每次修改完成後自動存一版，記下「這一版和上一版差在哪裡」，並產生可以交給 RD 的修改設計文件。

平常不用自己執行：sync.py 的最後、fill_apply.py --finish-round 都會自動存版。
用法：
  python3 scripts/versions.py                      # 有還沒記錄的修改就存版（sync.py 會呼叫）
  python3 scripts/versions.py list [數量]          # 列出最近的版本（預設 20）
  python3 scripts/versions.py show <版本>          # 印出這一版的逐項差異（Markdown）
  python3 scripts/versions.py save "<標題>"        # 立刻存版並結束這一版，之後的修改算下一版
  python3 scripts/versions.py note <版本> <對象> "<給 RD 的說明>"   # 對象：頁面 ID、流程:<key>、全部；空字串＝刪除
  python3 scripts/versions.py doc <版本…> [--title "<標題>"]        # 把一或多版合成一份修改設計文件
  python3 scripts/versions.py doc --since <版本> [--title "<標題>"] # 從某一版（含）到最新
  python3 scripts/versions.py --check              # 只檢查有沒有還沒記錄的修改或過期的資料
<版本> 寫編號（可只寫前段，要能分辨）或「最新」。

存在哪裡：
  export/版本/<版本>/version.json、修改設計.md、修改設計.html      每一版一個資料夾，會隨協作同步
  export/版本/圖/                                                  各版改到的示意圖（修改前與修改後，相同的圖只存一份）
  export/修改設計/<文件>/                                          doc 產生的文件（HTML 單一檔案可直接寄給 RD）
  assets/versions.js                                               供「文件工具 › 版本差異」燈箱使用
  .versions/                                                       這台電腦上次存版時的內容（比對基準，不同步、不手改）

怎麼算一版：一個 AI 處理輪次＝一版；沒有開輪次的修改，以「## 更新紀錄」的新一行作為標題，同一件事的後續修正（60 分鐘內、
沒有新的更新紀錄）併在同一版。輪次進行中不存版。其他成員同步過來的版本先套到基準上，不會重複記錄。
只看內容來源（規格、網站地圖、流程、示意圖）；打包檔與統計不算修改。規範見 規範/版本差異.md。
"""
from __future__ import annotations

import datetime
import hashlib
import html
import json
import re
import secrets
import shutil
import sys
from pathlib import Path

import export_sa
import versions_doc
from versions_doc import SEP, split_key
from _common import CONFIG, PAGE_RE, ROOT, SITEMAP, SPEC, mobile_files, read, screen_files, sitemap_menus, state_files
from fill_history import History

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

VERSIONS = ROOT / "export" / "版本"
IMAGES = VERSIONS / "圖"
DOCS = ROOT / "export" / "修改設計"
OUTPUT = ROOT / "assets" / "versions.js"
HEADER = "// 由 scripts/versions.py 產生，請勿手動編輯。\n"
LOCAL = ROOT / ".versions"
STATE = LOCAL / "state.json"
CACHE = LOCAL / "svg"
FORMAT = 1               # 比對內容的格式；工具組改變格式時加 1，各專案重新建立基準，不會把格式差異當成修改
SAME_TASK = datetime.timedelta(minutes=60)
MAX_IMAGES = 40          # 一版改到更多張圖時（例如重新擷取整個網站）只記錄哪些圖有改，不留前後畫面
NAV = re.compile(r'<g data-nav="[^"]*">.*?</g>', re.S)
TEXT = re.compile(r"<text\b[^>]*>(.*?)</text>", re.S)
TITLE_NOTE = re.compile(r"（[^）]*）$")


# ---------- 目前內容 ----------

def _text(value) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


class Snapshot:
    """把規格攤平成 {「範圍 › 部分 › 項目」: 內容}。表格一列是一個項目（內容為「欄位名稱 → 值」），其他一條文字是一個項目。"""

    def __init__(self):
        self.data = export_sa.build()
        self.flat: dict[str, object] = {}
        self.images: dict[str, Path] = {}
        for page in self.data["pages"]:
            self._page(page)
        self._tables("全站共用規則", self.data["common_rules"])
        system = self.data["system"]
        self.put("系統層規格", "基本", "SA 狀態", system["status"])
        self._tables("系統層規格", {k: v for k, v in system.items() if isinstance(v, dict)})
        for row in self.data["decisions"]:
            self.put("決策清單", "決策", row["id"], {k: v for k, v in {
                "決策事項": row["item"], "選項": row["options"], "影響": row["impact"], "狀態": row["status"], "決定": row["decided"]}.items() if v})
        for api in self.data["apis"]:
            self.put(api["id"], "API", "", api["name"])
            self._notes(api["id"], api["dev_notes"])
            self._tables(api["id"], api["spec"])
        for flow in self.data["flows"]:
            scope = "流程:" + flow["key"]
            self.put(scope, "流程", "", flow["title"])
            self.put(scope, "流程", "頁面順序", " → ".join("／".join(x) if isinstance(x, list) else str(x) for x in flow["order"]))
            for step in flow["steps"]:
                branch = f"（{step['branch']}）" if step.get("branch") else ""
                self.put(scope, "步驟", "", f"{step['from']} → {step['to']}：{step['text']}{branch}")
            self.image(scope, "流程圖", ROOT / "flows" / f"{flow['key']}.svg")
        for module in self.data["modules"]:
            self.put("系統架構", "業務模組", module["name"], {"頁面": "、".join(module["pages"])})
        for part, key in (("使用者", "roles"), ("外部系統", "external_systems"), ("共用服務", "shared_services")):
            self._rows("系統架構", part, self.data[key])
        for path in sorted((ROOT / "architecture").glob("*.svg")):
            self.image("系統架構", path.stem, path)
        for menu in sitemap_menus():
            self.put("共用選單", menu.title, "", " / ".join(menu.items + [f"［{b}］" for b in menu.buttons]))
        for law in self.data["regulations"].get("regulations", []):
            if isinstance(law, dict):
                self.put("相關法規", "法規", law["name"], {"初判": law.get("verdict", ""), "設計要求": "；".join(
                    f"{q.get('articles', '')} {q['summary']}（{'、'.join(q.get('pages', []))}）".strip() for q in law.get("requirements", []))})
        for term in self.data["glossary"]:
            self.put("名詞對照", "名詞", term["term"], {"意思": _text(term["meaning"]), "避免使用": _text(term["avoid"])})

    def put(self, scope: str, part: str, item: str, value) -> None:
        if value in (None, "", {}):
            return
        value = {k: _text(v) for k, v in value.items()} if isinstance(value, dict) else _text(value)
        base = SEP.join((scope, part, item or (value[:80] if part in ("步驟", "開發說明", "畫面文字") else "")))
        key, n = base, 1
        while key in self.flat:
            n += 1
            key = f"{base}#{n}"
        self.flat[key] = value

    def _rows(self, scope: str, part: str, rows: list[dict]) -> None:
        firsts = [next(iter(r.values()), "") for r in rows]
        for row, first in zip(rows, firsts):
            second = list(row.values())[1] if len(row) > 1 else ""
            self.put(scope, part, f"{first}．{second}" if firsts.count(first) > 1 else first, row)

    def _tables(self, scope: str, tables: dict) -> None:
        for title, table in tables.items():
            part = TITLE_NOTE.sub("", title)
            self._rows(scope, part, table.get("rows", []))
            for text in table.get("items", []):
                text = _text(text)
                self.put(scope, part, text[:80], text)

    def _notes(self, scope: str, notes: list) -> None:
        for note in notes:
            note = _text(note)
            label = re.match(r"【([^】]+)】", note)
            self.put(scope, "開發說明", f"【{label.group(1)}】" if label else "", note)

    def image(self, scope: str, item: str, path: Path) -> str:
        """登記一張圖。共用選單由 nav.py 統一更新，不算單頁的修改。"""
        if not path.exists():
            return ""
        source = NAV.sub("", path.read_text(encoding="utf-8"))
        key = SEP.join((scope, "畫面", item))
        self.flat[key] = hashlib.sha256(source.encode()).hexdigest()[:20]
        self.images[key] = path
        return source

    def _page(self, page: dict) -> None:
        pid = page["id"]
        self.put(pid, "頁面", "", page["name"])
        self.put(pid, "基本", "目前說明", page["description"])
        self.put(pid, "基本", "網站地圖位置", "／".join(x for x in (page["region"], page["node"]) if x))
        self.put(pid, "基本", "SA 狀態", page["sa_status"])
        self._notes(pid, page["dev_notes"])
        self._tables(pid, page["sa"])
        if pid in _files("screen"):
            source = self.image(pid, "電腦版", _files("screen")[pid])
            for text in TEXT.findall(source):
                self.put(pid, "畫面文字", "", html.unescape(re.sub(r"<[^>]+>", "", text)).strip())
        if pid in _files("mobile"):
            self.image(pid, "手機版", _files("mobile")[pid])
        for path in _files("state").get(pid, []):
            self.image(pid, "頁籤 " + path.stem.split("__", 1)[-1], path)

    def context(self, scopes: list[str]) -> dict:
        """修改到的頁面在這一版的背景：給 RD 的文件要看得出影響哪些流程、模組與其他頁面。"""
        pages = {p["id"]: p for p in self.data["pages"]}
        bodies = {pid: json.dumps([p["sa"], p["dev_notes"]], ensure_ascii=False) for pid, p in pages.items()}
        titles = {f["key"]: f["title"] for f in self.data["flows"]}
        sd = {p.name: read(p) for p in sorted((ROOT / "SD").glob("*.md"))} if (ROOT / "SD").exists() else {}
        out = {}
        for scope in scopes:
            word = re.compile(rf"(?<![A-Za-z0-9]){re.escape(scope.removeprefix('流程:') if scope.startswith('流程:') else scope)}(?![0-9])")
            info = {"sd": [name for name, text in sd.items() if word.search(text)] if re.match(r"[A-Z]+\d+$|流程:", scope) else []}
            if scope in pages:
                page = pages[scope]
                tables = {TITLE_NOTE.sub("", title): table["rows"] for title, table in page["sa"].items()}
                info.update(name=page["name"], place="／".join(x for x in (page["region"], page["node"]) if x),
                            sa=page["sa_status"], flows=[titles.get(k, k) for k in page["flows"]], modules=page["modules"],
                            refs=[pid for pid, body in bodies.items() if pid != scope and word.search(body)],
                            accept=tables.get("明細｜驗收條件", []), pending=tables.get("摘要｜本頁待確認", []))
            elif scope.startswith("流程:"):
                flow = next((f for f in self.data["flows"] if f["key"] == scope[3:]), None)
                if flow:
                    info.update(name=flow["title"], refs=flow["pages"])
            else:
                api = next((a for a in self.data["apis"] if a["id"] == scope), None)
                if api:
                    info.update(name=api["name"], refs=api["pages"])
            if scope in pages:
                info["decisions"] = [{"id": d["id"], "item": d["item"]} for d in self.data["decisions"]
                                     if "待確認" in d["status"] and word.search(json.dumps(d, ensure_ascii=False))]
            out[scope] = info
        return out


_FILES: dict[str, dict] = {}


def _files(kind: str) -> dict:
    if kind not in _FILES:
        _FILES[kind] = {"screen": screen_files, "mobile": mobile_files, "state": state_files}[kind]()
    return _FILES[kind]


def log_lines() -> list[str]:
    out = []
    for path in (SPEC, SITEMAP):
        text = read(path) if path.exists() else ""
        if "## 更新紀錄" in text:
            out += re.findall(r"^- (\d{4}-\d{2}-\d{2}[：:].*)$", text[text.index("## 更新紀錄"):], re.M)
    return out


# ---------- 差異 ----------

def compare(old: dict, new: dict) -> dict[str, dict]:
    keys = dict.fromkeys([*new, *old])
    return {k: {"before": old.get(k), "after": new.get(k)} for k in keys if old.get(k) != new.get(k)}


def combine(*parts: dict[str, dict]) -> dict[str, dict]:
    """依序合併多次修改：改前取第一次、改後取最後一次；改回原樣的不列。"""
    out: dict[str, dict] = {}
    for changes in parts:
        for key, change in changes.items():
            out[key] = {"before": out[key]["before"] if key in out else change["before"], "after": change["after"]}
    return {k: c for k, c in out.items() if c["before"] != c["after"]}


def scopes_of(changes: dict) -> list[str]:
    return list(dict.fromkeys(split_key(key)[0] for key in changes))


def image_hashes(changes: dict) -> set[str]:
    return {h for key, c in changes.items() if split_key(key)[1] == "畫面" for h in (c["before"], c["after"]) if h}


# ---------- 版本檔 ----------

def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def digest(version: dict) -> str:
    return hashlib.sha256(json.dumps([version["changes"], version["log"]], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def all_versions() -> list[dict]:
    """由舊到新。讀不到的版本略過並提醒，不影響其他版本。"""
    out = []
    for path in sorted(VERSIONS.glob("V*/version.json")):
        try:
            version = load_json(path)
            datetime.datetime.fromisoformat(version["created"])
            if version["id"] == path.parent.name and isinstance(version["changes"], dict):
                out.append(version)
                continue
        except (OSError, ValueError, KeyError, TypeError):
            pass
        print(f"提醒｜無法讀取 {path.relative_to(ROOT)}，這一版先略過")
    return sorted(out, key=lambda v: datetime.datetime.fromisoformat(v["created"]))


def make_doc(title: str, versions: list[dict], changes: dict, context: dict, embed: bool) -> versions_doc.Document:
    images = {}
    for key, change in changes.items():
        if split_key(key)[1] == "畫面":
            pair = [IMAGES / f"{h}.svg" if h else None for h in (change["before"], change["after"])]
            if any(p and p.exists() for p in pair):
                images[key] = pair
    return versions_doc.Document(title, CONFIG.get("name", ""), versions, changes, context, images, embed)


def save_version(version: dict) -> None:
    folder = VERSIONS / version["id"]
    write(folder / "version.json", json.dumps(version, ensure_ascii=False, indent=1) + "\n")
    doc = make_doc(version["title"], [version], version["changes"], version["context"], embed=False)
    write(folder / "修改設計.md", doc.markdown())
    write(folder / "修改設計.html", doc.html())


def build_js() -> str:
    rows = []
    for v in reversed(all_versions()):
        count = {"新增": 0, "修改": 0, "刪除": 0}
        groups = versions_doc.group(v["changes"])
        for g in groups:
            for item in g.items:
                count[item.kind] += 1
        rows.append({"id": v["id"], "at": v["at"], "author": v.get("author", ""), "title": v["title"], "round": (v.get("round") or {}).get("id", ""),
                     "scopes": [g.scope for g in groups], "count": count, "url": f"export/版本/{v['id']}/修改設計.html"})
    docs = []
    for path in sorted(DOCS.glob("*/doc.json"), reverse=True):
        try:
            d = load_json(path)
            docs.append({"id": d["id"], "at": d["at"], "title": d["title"], "versions": d["versions"], "url": f"export/修改設計/{path.parent.name}/修改設計.html"})
        except (OSError, ValueError, KeyError):
            print(f"提醒｜無法讀取 {path.relative_to(ROOT)}")
    body = json.dumps({"versions": rows, "docs": docs}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return HEADER + "window.DOC_VERSIONS=" + body + ";\n"


def refresh_js() -> None:
    text = build_js()
    if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != text:
        write(OUTPUT, text)


# ---------- 存版 ----------

def now() -> datetime.datetime:
    return datetime.datetime.now().astimezone()


def new_id(prefix: str) -> str:
    """時間加兩碼隨機字：兩位成員同一秒存版也不會撞號。"""
    return f"{prefix}{now():%Y%m%d-%H%M%S}-" + "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(2))


def author() -> str:
    try:
        return load_json(ROOT / ".ssk-collab" / "state.json").get("author", "")
    except (OSError, ValueError):
        return ""


def load_state() -> dict | None:
    try:
        state = load_json(STATE)
        return state if state["format"] == FORMAT and isinstance(state["flat"], dict) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cache_images(snap: Snapshot) -> None:
    """留一份目前的示意圖，下次修改時才有「修改前」的畫面。"""
    CACHE.mkdir(parents=True, exist_ok=True)
    wanted = {snap.flat[key]: path for key, path in snap.images.items()}
    have = {p.stem for p in CACHE.glob("*.svg")}
    for h in wanted.keys() - have:
        shutil.copyfile(wanted[h], CACHE / f"{h}.svg")
    for h in have - wanted.keys():
        (CACHE / f"{h}.svg").unlink()


def keep_images(version: dict, snap: Snapshot, old: set[str]) -> None:
    """把這一版改到的圖（前、後）放進共用的圖資料夾；同一版後來又改掉、沒有其他版本使用的圖移除。"""
    hashes = image_hashes(version["changes"])
    version["imagesOmitted"] = sum(split_key(k)[1] == "畫面" for k in version["changes"]) > MAX_IMAGES
    current = {snap.flat[key]: path for key, path in snap.images.items()}
    for h in hashes if not version["imagesOmitted"] else ():
        source = next((p for p in (CACHE / f"{h}.svg", current.get(h)) if p and p.exists()), None)
        if source and not (IMAGES / f"{h}.svg").exists():
            IMAGES.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, IMAGES / f"{h}.svg")
    used = set().union(*(image_hashes(v["changes"]) for v in all_versions() if v["id"] != version["id"]), hashes)
    for h in old - used:
        (IMAGES / f"{h}.svg").unlink(missing_ok=True)


def merge_others(state: dict, snap: Snapshot) -> list[dict]:
    """把其他成員（或另一台電腦）存的版本套到本機基準，之後只會比出這台電腦自己的修改。回傳新到或內容有變的版本。
    本機基準和目前內容相同的項目不動：那是自己已經記錄過的結果。"""
    arrived = [v for v in all_versions() if state["known"].get(v["id"]) != digest(v)]
    for version in arrived:
        for key, change in version["changes"].items():
            if snap.flat.get(key) != state["flat"].get(key):
                if change["after"] is None:
                    state["flat"].pop(key, None)
                else:
                    state["flat"][key] = change["after"]
        state["log"] = list(dict.fromkeys([*state["log"], *version["log"]]))
    return arrived


def default_title(log: list[str], round_row: dict | None, changes: dict) -> str:
    if log:
        text = re.split(r"[。；;]", re.sub(r"^\d{4}-\d{2}-\d{2}[：:]\s*", "", log[0]))[0]
        return (text if len(text) <= 60 else text[:59] + "…") + (f" 等 {len(log)} 項" if len(log) > 1 else "")
    if round_row:
        return round_row["title"]
    scopes = [s.removeprefix("流程:") for s in scopes_of(changes)]
    return "修改 " + "、".join(scopes[:4]) + (f" 等 {len(scopes)} 處" if len(scopes) > 4 else "")


def round_info(row: dict) -> dict:
    keep = ("id", "target", "original", "state", "note", "detail")
    return {"id": row["id"], "title": row["title"], "summary": row.get("summary", ""),
            "entries": [{k: e[k] for k in keep if e.get(k)} for e in row["entries"] if e.get("kind") != "併入失敗"]}


def save_state(state: dict, snap: Snapshot | None = None) -> None:
    if snap:
        cache_images(snap)
    write(STATE, json.dumps(state, ensure_ascii=False))


def has_pages(flat: dict) -> bool:
    return any(PAGE_RE.match(split_key(k)[0]) for k in flat)


def set_baseline(snap: Snapshot) -> None:
    save_state({"format": FORMAT, "flat": snap.flat, "log": log_lines(), "known": {v["id"]: digest(v) for v in all_versions()},
                "open": "", "touched": ""}, snap)


def ensure_baseline() -> None:
    """這台電腦還沒有比較基準（例如剛加入協作專案）時先建立，第一次修改才比得出差異。讀規格的工具會呼叫，失敗不影響它們。"""
    try:
        if load_state() is None:
            set_baseline(Snapshot())
    except (Exception, SystemExit):   # noqa: BLE001
        pass


def record(title: str = "", *, round_row: dict | None = None, close: bool = False) -> str:
    """有還沒記錄的修改就存版；回傳一行結果，沒有事做時回傳空字串。close＝之後的修改算下一版。"""
    if round_row is None and not title and History().active():
        refresh_js()
        return ""
    snap, state, lines = Snapshot(), load_state(), log_lines()
    if state is None or not has_pages(state["flat"]):   # 還沒有頁面的空白專案不算修改
        set_baseline(snap)
        refresh_js()
        return "已建立比較基準，之後每次修改會自動存版" if state is None else ""
    for version in merge_others(state, snap):
        if version["id"] in state["known"]:   # 自己存過、內容被改過（例如同步時編號接續）：文件跟著更新
            save_version(version)
        state["known"][version["id"]] = digest(version)
    changes = compare(state["flat"], snap.flat)
    log = [line for line in lines if line not in state["log"]]
    state["flat"], state["log"] = snap.flat, list(dict.fromkeys([*state["log"], *lines]))
    current = next((v for v in all_versions() if v["id"] == state["open"]), None)
    if current and (round_row or now() - datetime.datetime.fromisoformat(state["touched"]) > SAME_TASK
                    or log and (current["log"] or current.get("round"))):
        current = None
    if not changes and not (current and (log or title)):   # 沒有內容修改（只補寫更新紀錄也不算）
        if close:
            state["open"] = ""
        save_state(state, snap)
        refresh_js()
        return ""
    if current:
        version, old = current, image_hashes(current["changes"])
        version["changes"] = combine(version["changes"], changes)
        version["log"] += log
        named = bool(title or log)
    else:
        version, old, named = {"id": new_id("V"), "created": now().isoformat(timespec="milliseconds"), "title": "", "author": author(), "changes": changes, "log": log, "notes": {}}, set(), True
    version["at"] = now().isoformat(timespec="seconds")
    if round_row:
        version["round"] = round_info(round_row)
    if named or not (version["log"] or version.get("round")):
        version["title"] = title or default_title(version["log"], round_row, version["changes"])
    keep_images(version, snap, old)
    if version["changes"]:
        version["context"] = snap.context(scopes_of(version["changes"]))
        save_version(version)
        state["known"][version["id"]] = digest(version)
        state["open"], state["touched"] = "" if close else version["id"], version["at"]
    else:   # 改了又改回來
        shutil.rmtree(VERSIONS / version["id"], ignore_errors=True)
        state["known"].pop(version["id"], None)
        state["open"] = ""
    save_state(state, snap)
    refresh_js()
    if not version["changes"]:
        return f"{version['id']} 的修改已全部還原，不留版本"
    groups = versions_doc.group(version["changes"])
    return (f"{'已更新' if current else '已存版'}｜{version['id']}｜{version['title']}｜{sum(len(g.items) for g in groups)} 處差異"
            f"（{'、'.join(g.scope for g in groups[:6])}{'…' if len(groups) > 6 else ''}）｜export/版本/{version['id']}/修改設計.html")


# ---------- 指令 ----------

def find(token: str, versions: list[dict]) -> dict:
    if token == "最新" and versions:
        return versions[-1]
    hits = [v for v in versions if v["id"].lower().startswith(token.lower())] if len(token) > 8 else []
    if len(hits) != 1:
        raise ValueError(f"{'有多個' if hits else '沒有'}版本 {token}；用 python3 scripts/versions.py list 查完整編號")
    return hits[0]


def cmd_note(token: str, target: str, text: str) -> int:
    version = find(token, all_versions())
    allowed = ["全部", *scopes_of(version["changes"])]
    if target not in allowed:
        raise ValueError(f"{version['id']} 沒有修改 {target}；對象可寫：{'、'.join(allowed)}")
    text = " ".join(text.split())
    if text:
        version["notes"][target] = text
    else:
        version["notes"].pop(target, None)
    save_version(version)
    print(f"已記錄｜{version['id']}｜{target}｜給 RD 的說明")
    return 0


def cmd_doc(tokens: list[str], since: str, title: str) -> int:
    versions = all_versions()
    if since:
        first = find(since, versions)
        chosen = versions[versions.index(first):]
    else:
        ids = {find(t, versions)["id"] for t in tokens}
        chosen = [v for v in versions if v["id"] in ids]
    if not chosen:
        raise ValueError("請指定版本，例如 doc 最新，或 doc --since <版本>")
    changes = combine(*(v["changes"] for v in chosen))
    if not changes:
        raise ValueError("這幾版的修改互相抵銷，沒有差異可以寫成文件")
    context: dict = {}
    for v in chosen:
        context.update(v["context"])
    title = title or (chosen[0]["title"] if len(chosen) == 1 else f"{chosen[0]['title']} 等 {len(chosen)} 版")
    doc_id = new_id("MD")
    folder = DOCS / doc_id
    doc = make_doc(title, chosen, changes, context, embed=True)
    write(folder / "修改設計.md", doc.markdown())
    write(folder / "修改設計.html", doc.html())
    write(folder / "doc.json", json.dumps({"id": doc_id, "title": title, "at": now().isoformat(timespec="seconds"), "author": author(),
                                           "versions": [v["id"] for v in chosen]}, ensure_ascii=False, indent=1) + "\n")
    state = load_state()
    if state and state["open"] in {v["id"] for v in chosen}:   # 已寫進文件的版本不再追加修改
        state["open"] = ""
        save_state(state)
    refresh_js()
    print(f"已產生｜{title}｜{len(chosen)} 版、{sum(len(g.items) for g in versions_doc.group(changes))} 處差異")
    print(f"  給 RD：export/修改設計/{doc_id}/修改設計.html（單一檔案，可列印成 PDF）")
    print(f"  給 RD 的 AI：export/修改設計/{doc_id}/修改設計.md")
    for warning in doc.warnings():
        print("  提醒｜" + warning)
    return 0


def check() -> int:
    if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != build_js():
        print("✗ assets/versions.js 已過期，請執行 python3 scripts/versions.py")
        return 1
    count = unsaved()
    if count:
        print(f"✗ 有 {count} 處修改還沒存版，請執行 python3 scripts/sync.py")
        return 1
    return 0


def unsaved() -> int:
    state = load_state()
    if History().active():
        return 0
    if state is None or not has_pages(state["flat"]):
        return 0 if state else 1
    snap = Snapshot()
    merge_others(state, snap)
    return len(compare(state["flat"], snap.flat))


def main() -> int:
    args = sys.argv[1:]

    def option(name: str) -> str:
        if name not in args:
            return ""
        i = args.index(name)
        value = args[i + 1] if i + 1 < len(args) else ""
        del args[i:i + 2]
        return value

    try:
        if args == ["--check"]:
            return check()
        if not args:
            line = record()
            if line:
                print(line)
            return 0
        title, since = option("--title"), option("--since")
        command, rest = args[0], args[1:]
        if command == "list":
            for v in all_versions()[::-1][:int(rest[0]) if rest else 20]:
                scopes = scopes_of(v["changes"])
                print(f"{v['id']}｜{v['at'][:16].replace('T', ' ')}｜{v['title']}｜{'、'.join(scopes[:5])}{'…' if len(scopes) > 5 else ''}"
                      + (f"｜{v['author']}" if v.get("author") else ""))
            return 0
        if command == "show" and len(rest) == 1:
            print((VERSIONS / find(rest[0], all_versions())["id"] / "修改設計.md").read_text(encoding="utf-8"))
            return 0
        if command == "save" and len(rest) == 1 and rest[0].strip():
            if History().active():
                raise ValueError("AI 處理輪次還沒收尾；用 fill_apply.py --finish-round 收尾時會自動存版")
            print(record(" ".join(rest[0].split()), close=True) or "沒有新的修改，不用存版")
            return 0
        if command == "note" and len(rest) == 3:
            return cmd_note(*rest)
        if command == "doc" and (rest or since):
            return cmd_doc(rest, since, " ".join(title.split()))
        print(__doc__)
        return 2
    except (OSError, ValueError) as e:
        print(f"錯誤｜版本差異：{e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
