"""scripts/ 共用的路徑與解析函式（規格、網站地圖、SVG、index.html）。

專案專屬設定（檔名、頁面 ID 規則、網站地圖區域、架構圖、用語檢查）讀自專案根目錄的 project.json；
文件格式慣例（章節標題、標記文字）屬於工具本身，寫在這裡。
"""
from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

# Windows 的主控台與管線預設不是 UTF-8，中文訊息會出錯；一律以 UTF-8 輸出
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "project.json"
if not CONFIG_PATH.exists():
    raise SystemExit(f"找不到專案設定 {CONFIG_PATH}（scripts/ 需要 project.json）")
CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

SPEC = ROOT / CONFIG["files"]["spec"]
SITEMAP = ROOT / CONFIG["files"]["sitemap"]
INDEX = ROOT / CONFIG["files"]["index"]
SCREENS = ROOT / "screens"
FLOWS = ROOT / "flows"
ARCH = ROOT / "architecture"   # 系統架構圖（不是流程，不受 flows 檢查）
ARCH_FIGURES: dict[str, str] = CONFIG["architecture"]["figures"]
FUNCTIONAL_FIGURE: str = CONFIG["architecture"].get("functional_figure", "")
TEXT_MARKER = "**畫面文字（依 SVG 順序）**"

# ---------- 主題與示意圖預設（project.json › theme、mockup、brand） ----------
THEME_DEFAULT = {
    "font": '"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif',
    "primary": "#087e78", "primary_dark": "#24675c", "primary_soft": "#e6f2eb",
    "sidebar": "#153f3b", "page_bg": "#f5f6f2", "surface": "#fffefa",
    "ink": "#203f3c", "heading": "#2b4a44", "text": "#526b63", "muted": "#75877f", "border": "#e1e8e2",
    "nav_text": "#284944", "nav_active": "#356e63",
}
_THEME_CFG = CONFIG.get("theme", {})
THEME: dict[str, str] = {**THEME_DEFAULT, **{k: v for k, v in _THEME_CFG.items() if k in THEME_DEFAULT}}
MOCKUP: dict[str, dict] = {k: v for k, v in CONFIG.get("mockup", {}).items() if not k.startswith("_")}
BRAND: dict = CONFIG.get("brand", {})


def region_theme(column: str) -> dict[str, str]:
    """某區（regions › column）的配色：全站主題再套上 theme › regions › <column> 覆寫。"""
    return {**THEME, **_THEME_CFG.get("regions", {}).get(column, {})}


# ---------- 頁面 ID（project.json › ids） ----------
_IDS = CONFIG["ids"]
_DIGITS = int(_IDS.get("digits", 2))
PAGE_PREFIXES: list[str] = _IDS["page_prefixes"]
API_PREFIX: str = _IDS.get("api_prefix", "API")
# 不含錨點的片段，可嵌入其他正規式；較長的字首排前面，避免 A 先吃掉 API 的 A
PAGE_ID = "(?:" + "|".join(map(re.escape, sorted(PAGE_PREFIXES, key=len, reverse=True))) + rf")\d{{{_DIGITS}}}"
API_ID = re.escape(API_PREFIX) + rf"\d{{{_DIGITS}}}"
ANY_ID = f"(?:{API_ID}|{PAGE_ID})"
ID_RE = re.compile(rf"^{ANY_ID}$")
PAGE_RE = re.compile(rf"^{PAGE_ID}$")
API_RE = re.compile(rf"^{API_ID}$")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def expand_ids(spec: str) -> list[str]:
    """'A04–A09、A11' → ['A04', ..., 'A09', 'A11']。"""
    ids: list[str] = []
    for prefix, start, end in re.findall(r"([A-Z]+)(\d+)(?:\s*[–\-~]\s*(?:[A-Z]+)?(\d+))?", spec):
        width = len(start)
        last = int(end) if end else int(start)
        ids += [f"{prefix}{n:0{width}d}" for n in range(int(start), last + 1)]
    return ids


# ---------- 網站地圖區域（project.json › regions） ----------

REGIONS: list[str] = [r["name"] for r in CONFIG["regions"]]
INDEX_COLUMN: dict[str, str] = {r["name"]: r["column"] for r in CONFIG["regions"]}
ADMIN_REGIONS: set[str] = {r["name"] for r in CONFIG["regions"] if r.get("column") == "admin"}   # 系統管理頁（MGR）：唯一不需要手機版的區域
_REGION_PAGES = {r["name"]: set(expand_ids(r.get("pages", ""))) for r in CONFIG["regions"]}
_REGION_PREFIX = sorted(((r["prefix"], r["name"]) for r in CONFIG["regions"] if r.get("prefix")),
                        key=lambda x: len(x[0]), reverse=True)


def expected_region(pid: str) -> str:
    """頁面應在的網站地圖區域：先看各區明列的 pages，再看 prefix；都不符回傳「?」。"""
    for region, ids in _REGION_PAGES.items():
        if pid in ids:
            return region
    for prefix, region in _REGION_PREFIX:
        if re.fullmatch(rf"{re.escape(prefix)}\d+", pid):
            return region
    return "?"


# ---------- SVG ----------

MOBILE_DIR = SCREENS / "mobile"          # 手機版示意圖：screens/mobile/<ID>_<名稱>.svg（桌機版仍是主要畫面）
MOBILE_KEY = "- 手機版示意圖："           # 規格各頁：寫 SVG 路徑，或「無相關設計（原因）」
MOBILE_NONE = "無相關設計"
STATES_DIR = SCREENS / "states"          # 頁籤狀態圖：同一頁切到其他頁籤的畫面，screens/states/<ID>_<名稱>__<頁籤>.svg
STATES_KEY = "- 頁籤狀態圖："             # 規格各頁（有頁籤狀態圖時）：預設「頁籤」；「頁籤」`screens/states/….svg`；…
STATE_ITEM = re.compile(r"「([^」]+)」\s*`(screens/states/[^`]+\.svg)`")


NOTE_ATTR = re.compile(r'data-note="([^"]+)"')   # 說明對照：SVG 區塊上的記號，值是開發說明的【標籤】


def note_label(text: str) -> str:
    """開發說明一條的標籤：「【專戶資訊】…」→「專戶資訊」。"""
    m = re.match(r"\s*【([^】]+)】", text or "")
    return m.group(1).strip() if m else ""


def note_markers(path: Path) -> list[str]:
    """SVG 裡的說明對照記號（依出現順序）。"""
    return NOTE_ATTR.findall(path.read_text(encoding="utf-8")) if path.exists() else []


def mobile_files() -> dict[str, Path]:
    """手機版示意圖（每頁最多一張）；沒有資料夾時為空。"""
    return {p.name.split("_", 1)[0]: p for p in sorted(MOBILE_DIR.glob("*.svg"))} if MOBILE_DIR.exists() else {}


def state_files() -> dict[str, list[Path]]:
    """頁籤狀態圖：頁面 ID → 檔案（依檔名排序）。"""
    out: dict[str, list[Path]] = {}
    if STATES_DIR.exists():
        for f in sorted(STATES_DIR.glob("*.svg")):
            out.setdefault(f.name.split("_", 1)[0], []).append(f)
    return out


DESC_DIR = SCREENS / "desc"   # 頁面描述 JSON（mockup.py 產生 SVG 時保存；SA 起稿與 SD 會用到）
DRAFT_FILE = DESC_DIR / "_起稿描述.json"   # 全自動起稿的整份描述（draft_apply.py 保存）


def file_sha(path: Path) -> str:
    import hashlib
    return hashlib.sha1(path.read_bytes()).hexdigest()[:12] if path.exists() else ""


def page_desc(pid: str) -> tuple[dict | None, str]:
    """頁面描述 JSON 與狀態：最新（SVG 與產生時相同）、示意圖已手改（描述可能過時，以 SVG 與規格為準）、沒有描述。"""
    path = DESC_DIR / f"{pid}.json"
    if not path.exists():
        return None, "沒有描述"
    desc = json.loads(path.read_text(encoding="utf-8"))
    svg = SCREENS / f"{desc.get('id', pid)}_{desc.get('name', '')}.svg"
    return desc, ("最新" if desc.get("_sha") and desc.get("_sha") == file_sha(svg) else "示意圖已手改")


def draft_pages() -> dict[str, dict]:
    """全自動起稿描述（screens/desc/_起稿描述.json）裡的每頁原始描述：{頁面 ID: 頁面}。
    其中 rules（業務規則）、writes（資料寫入）、acceptance（驗收）、buttons 的第二欄（導向）不畫在示意圖上，
    由 sa_draft.py、system_context.py、dev_notes.py（點按鈕換頁）讀取。沒有起稿描述時回傳空字典。"""
    if not DRAFT_FILE.exists():
        return {}
    try:
        d = json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    out = {}
    for r in d.get("regions", []):
        for n in r.get("nodes", []):
            for p in n.get("pages", []):
                if isinstance(p, dict) and p.get("id"):
                    out[p["id"]] = p
    return out


def screen_files() -> dict[str, Path]:
    found: dict[str, list[Path]] = {}
    for path in sorted(SCREENS.glob("*.svg")):
        found.setdefault(path.name.split("_", 1)[0], []).append(path)
    return {k: v[0] for k, v in found.items()}  # 重複檔名由 duplicate_screen_ids() 回報


def duplicate_screen_ids() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in sorted(SCREENS.glob("*.svg")):
        found.setdefault(path.name.split("_", 1)[0], []).append(path.name)
    return {k: v for k, v in found.items() if len(v) > 1}


def screen_name(path: Path) -> str:
    return path.stem.split("_", 1)[1] if "_" in path.stem else path.stem


def svg_texts(path: Path) -> list[str]:
    values = []
    for node in ET.parse(path).iter():
        if node.tag.rsplit("}", 1)[-1] == "text":
            value = "".join(node.itertext()).strip()
            if value:
                values.append(value)
    return values


# ---------- 規格 Markdown ----------

SA_MARK_RE = re.compile(r"\*\*SA 規格(?:（([^）]*)）)?\*\*")


@dataclass
class Section:
    anchor: str          # a05、flow-xxx、api-api01
    heading: str         # A05｜<頁面名稱>
    start: int           # 1-based 行號（anchor 行）
    end: int
    body: str            # 不含畫面文字清單
    text_list: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        """頁面 ID（A05、API01）或流程 key（flow-xxx）。"""
        m = re.match(rf"({ANY_ID})｜", self.heading)
        return m.group(1) if m else self.anchor


def spec_sections(text: str | None = None) -> list[Section]:
    text = read(SPEC) if text is None else text
    lines = text.split("\n")
    sections: list[Section] = []
    cur = None
    for i, line in enumerate(lines + ["## <end>"]):
        m = re.match(r'<a id="([^"]+)"></a>', line)
        if m or line.startswith("## "):
            if cur:
                cur_lines = lines[cur[1]:i]
                body_lines, items, in_list = [], [], False
                for ln in cur_lines:
                    if ln.strip() == TEXT_MARKER:
                        in_list = True
                        continue
                    if in_list:
                        if ln.startswith("- "):
                            items.append(ln[2:])
                        continue
                    body_lines.append(ln)
                heading = next((ln[4:] for ln in cur_lines if ln.startswith("### ")), cur[0])
                sections.append(Section(cur[0], heading, cur[1] + 1, i,
                                        "\n".join(body_lines).strip(), items))
            cur = (m.group(1), i) if m else None
    return sections


# ---------- 網站地圖 Markdown ----------

def sitemap_buttons(text: str | None = None) -> dict[str, list[tuple[str, str, int]]]:
    """區域 → [(ID, 節點標題, 行號)]，只讀「網站地圖節點」章節。"""
    text = read(SITEMAP) if text is None else text
    out: dict[str, list[tuple[str, str, int]]] = {r: [] for r in REGIONS}
    region = node = None
    in_nodes = False
    for n, line in enumerate(text.split("\n"), 1):
        if line.startswith("## "):
            in_nodes = line.strip() == "## 網站地圖節點"
            continue
        if not in_nodes:
            continue
        if line.startswith("### "):
            region = line[4:].strip()
        elif line.startswith("#### "):
            node = line[5:].strip()
        elif region in out:
            m = re.match(rf"- \[({PAGE_ID})\]", line) or re.search(rf"按鈕（({API_ID})）", line)
            if m:
                out[region].append((m.group(1), node or "", n))
    return out


def sitemap_nodes(text: str | None = None) -> dict[str, list[str]]:
    text = read(SITEMAP) if text is None else text
    out: dict[str, list[str]] = {r: [] for r in REGIONS}
    region, in_nodes = None, False
    for line in text.split("\n"):
        if line.startswith("## "):
            in_nodes = line.strip() == "## 網站地圖節點"
        elif in_nodes and line.startswith("### "):
            region = line[4:].strip()
        elif in_nodes and line.startswith("#### ") and region in out:
            out[region].append(line[5:].strip())
    return out


@dataclass
class MapButton:
    id: str
    text: str            # 網站地圖上的名稱（頁面為規格標題簡稱；API 為反引號內名稱）
    line: int
    desc: str = ""       # 子項「- 說明：」→ 燈箱說明
    similar: list[str] = field(default_factory=list)   # 子項「- 類似：」
    manage: list[str] = field(default_factory=list)    # 子項「- 管理：」
    flow: str = ""       # API 按鈕的流程圖 SVG（節點內「- 流程圖：`…`」）


@dataclass
class MapNode:
    title: str
    desc: str            # 節點第一段完整說明
    map_desc: str        # 「- 地圖說明：」簡短版（index.html 卡片用）；沒有時用 desc
    buttons: list[MapButton] = field(default_factory=list)


@dataclass
class MapRegion:
    name: str
    subtitle: str        # 區域標題下的 _斜體_ 說明
    map_desc: str        # 「- 地圖說明：」簡短版；沒有時用 subtitle
    nodes: list[MapNode] = field(default_factory=list)


def sitemap_tree(text: str | None = None) -> list[MapRegion]:
    """完整解析「網站地圖節點」章節：區域 → 節點 → 按鈕（含說明、類似、管理、API 流程圖）。"""
    text = read(SITEMAP) if text is None else text
    regions: list[MapRegion] = []
    region: MapRegion | None = None
    node: MapNode | None = None
    button: MapButton | None = None
    in_nodes = False
    split_ids = lambda v: [x for x in re.split(r"[、，,\s]+", v.strip()) if x]
    for n, line in enumerate(text.split("\n"), 1):
        if line.startswith("## "):
            in_nodes = line.strip() == "## 網站地圖節點"
            continue
        if not in_nodes:
            continue
        if line.startswith("### "):
            region = MapRegion(line[4:].strip(), "", "")
            regions.append(region)
            node = button = None
        elif region is None:
            continue
        elif line.startswith("#### "):
            node = MapNode(line[5:].strip(), "", "")
            region.nodes.append(node)
            button = None
        elif line.startswith("- 地圖說明："):
            value = line.split("：", 1)[1].strip()
            if node is None:
                region.map_desc = value
            else:
                node.map_desc = value
        elif node is None:
            m = re.fullmatch(r"_(.+)_", line.strip())
            if m and not region.subtitle:
                region.subtitle = m.group(1)
        elif m := (re.match(rf"- \[({PAGE_ID})\]\([^)]*\)\s*(.*)", line)
                   or re.match(rf"- 按鈕（({API_ID})）：`([^`]+)`", line)):
            button = MapButton(m.group(1), m.group(2).strip(), n)
            node.buttons.append(button)
        elif line.startswith("  - ") and button is not None:
            key, _, value = line[4:].partition("：")
            if key == "說明":
                button.desc = value.strip()
            elif key == "類似":
                button.similar = split_ids(value)
            elif key == "管理":
                button.manage = split_ids(value)
        elif m := re.match(r"- 流程圖：`([^`]+)`", line):
            if button is not None:
                button.flow = m.group(1)
        elif line.strip() and not node.desc and not line.startswith(("-", "頁面／按鈕")):
            node.desc = line.strip()
    for r in regions:
        r.map_desc = r.map_desc or r.subtitle
        for nd in r.nodes:
            nd.map_desc = nd.map_desc or nd.desc
    return regions


@dataclass
class Menu:
    key: str
    title: str
    style: str
    pages: list[str]
    items: list[str]
    active: dict[str, str]   # 頁面 ID → 選單項目
    line: int
    buttons: list[str] = field(default_factory=list)   # 「- 右側按鈕：」（sitebar 樣式畫在選單區塊內）
    mobile_style: str = ""   # 「- 手機版樣式：」有填時，nav.py 也更新 screens/mobile/ 的同 ID 頁面


def sitemap_menus(text: str | None = None) -> list[Menu]:
    text = read(SITEMAP) if text is None else text
    lines = text.split("\n")
    menus: list[Menu] = []
    for n, line in enumerate(lines):
        m = re.match(r"### (.+?)（nav: ([\w-]+)）", line)
        if not m:
            continue
        style, pages, items, active, buttons, mstyle = "", [], [], {}, [], ""
        for ln in lines[n + 1:]:
            if ln.startswith("#"):
                break
            if ln.startswith("- 樣式："):
                style = ln.split("：", 1)[1].strip()
            elif ln.startswith("- 手機版樣式："):
                mstyle = ln.split("：", 1)[1].strip()
            elif ln.startswith("- 右側按鈕："):
                buttons = [b.strip() for b in re.split(r"[、,，]", ln.split("：", 1)[1]) if b.strip()]
            elif ln.startswith("- 套用頁面："):
                pages = expand_ids(ln.split("：", 1)[1])
            else:
                row = re.match(r"\|\s*\d+\s*\|\s*([^|]+?)\s*\|\s*([^|]*?)\s*\|", ln)
                if row:
                    items.append(row.group(1))
                    for pid in row.group(2).split():
                        active[pid] = row.group(1)
        menus.append(Menu(m.group(2), m.group(1), style, pages, items, active, n + 1, buttons, mstyle))
    return menus


# ---------- 名詞對照（規格「## 名詞對照」章） ----------

GLOSSARY_HEADING = "## 名詞對照"


@dataclass
class GlossaryTerm:
    term: str            # 統一用詞
    meaning: str         # 意思
    aliases: list[str]   # 也會被說成
    avoid: list[str]     # 不要用
    note: str            # 備註
    line: int            # 規格行號（1 起算）


def glossary_exempt(g: "GlossaryTerm") -> set[str]:
    """備註寫「別名不檢查」的別名：子句內用「」標出的別名只豁免那幾個，沒有標出就豁免該詞全部別名。
    豁免只影響規格、網站地圖與畫面的用詞檢查；流程參與者仍要用統一用詞。"""
    if "別名不檢查" not in g.note:
        return set()
    clause = g.note[g.note.index("別名不檢查"):]
    named = {w for w in re.findall(r"「([^」]+)」", clause) if w in g.aliases}
    return named or set(g.aliases)


def _split_terms(cell: str) -> list[str]:
    return [t.strip() for t in re.split(r"[、，,]", cell) if t.strip() and t.strip() not in ("—", "-")]


def glossary_spec(text: str | None = None) -> list[GlossaryTerm]:
    """規格「## 名詞對照」表 → 統一用詞清單（表頭：統一用詞｜意思｜也會被說成｜不要用｜備註）。沒有此章時回傳空清單。"""
    text = read(SPEC) if text is None else text
    terms: list[GlossaryTerm] = []
    in_chapter = False
    for n, line in enumerate(text.split("\n"), 1):
        if line.startswith("## "):
            in_chapter = line.strip() == GLOSSARY_HEADING
            continue
        if not in_chapter or not line.startswith("|") or re.fullmatch(r"\|[\s|:-]+\|", line.strip()):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells[0] or cells[0] == "統一用詞":
            continue
        cells += [""] * (5 - len(cells))
        terms.append(GlossaryTerm(cells[0], cells[1], _split_terms(cells[2]), _split_terms(cells[3]), cells[4], n))
    return terms


# ---------- 系統層規格（規格「## 系統層規格」章，寫法見 規範/spec-writing.md「系統層規格」） ----------

SYSTEM_HEADING = "## 系統層規格"
SYSTEM_ANCHOR = "system-spec"
SYSTEM_MARK_RE = re.compile(r"^\*\*系統層規格(?:（([^）]*)）)?\*\*\s*$")
# 小節標題 → 固定表頭（角色權限：前兩欄固定，其後每個角色一欄）
SYSTEM_SECTIONS: dict[str, list[str]] = {
    "業務物件": ["編號", "業務物件", "說明", "主要資料", "關聯", "建立與維護頁面", "保存期限"],
    "狀態與生命週期": ["業務物件", "狀態", "進入條件", "可執行的動作（角色）", "可轉到"],
    "角色權限": ["功能", "涵蓋頁面"],
    "通知": ["編號", "觸發時機", "通知對象", "管道", "內容重點", "相關頁面／流程"],
    "排程與批次作業": ["編號", "作業", "執行時機", "處理內容", "失敗時", "相關頁面"],
    "使用量與服務水準": ["項目", "答案", "說明"],
}
SYSTEM_ID_PREFIX = {"業務物件": "OBJ", "通知": "NT", "排程與批次作業": "JOB"}
SYSTEM_SKELETON = f"""{SYSTEM_HEADING}

<a id="{SYSTEM_ANCHOR}"></a>

**系統層規格（待補）**

> 待補：畫面與功能還會調整，初版保留空白。使用者要求補 SA 時，先依 `規範/spec-writing.md`「系統層規格」補本章（素材：`python3 scripts/system_context.py`），再逐頁補 SA。本章整理跨頁共用的業務物件、狀態、角色權限、通知、排程與使用量，是各頁 SA 與之後系統設計（SD）的共同依據。

""" + "\n\n".join(f"#### {t}" for t in SYSTEM_SECTIONS) + "\n"


@dataclass
class SystemTable:
    title: str
    head: list[str]
    rows: list[list[str]]
    items: list[str]       # 表格以外的條列（補充說明）
    line: int              # 小節標題的行號（1 起算）


@dataclass
class SystemSpec:
    exists: bool                     # 規格有沒有本章
    status: str                      # 待補／試做／完成；沒有標記時為「完成」，沒有本章時為空字串
    note: str                        # 標記下方的引言
    sections: dict[str, SystemTable]
    line: int                        # 章節標題行號

    @property
    def filled(self) -> bool:
        return self.exists and self.status in ("試做", "完成")

    def rows(self, title: str) -> list[dict[str, str]]:
        """小節的表格列，轉成 {表頭: 內容}（欄數不足補空字串）。"""
        t = self.sections.get(title)
        if not t:
            return []
        return [dict(zip(t.head, r + [""] * (len(t.head) - len(r)))) for r in t.rows]

    def objects(self) -> list[str]:
        return [r.get("業務物件", "") for r in self.rows("業務物件") if r.get("業務物件")]

    def states(self) -> dict[str, list[str]]:
        """業務物件 → 狀態清單（依表格順序）。"""
        out: dict[str, list[str]] = {}
        for r in self.rows("狀態與生命週期"):
            if r.get("業務物件") and r.get("狀態"):
                out.setdefault(r["業務物件"], []).append(r["狀態"])
        return out

    def roles(self) -> list[str]:
        t = self.sections.get("角色權限")
        return t.head[2:] if t and len(t.head) > 2 else []


def system_spec(text: str | None = None) -> SystemSpec:
    text = read(SPEC) if text is None else text
    spec = SystemSpec(False, "", "", {}, 0)
    in_chapter, cur = False, None
    for n, line in enumerate(text.split("\n"), 1):
        if line.startswith("## "):
            in_chapter = line.strip().startswith(SYSTEM_HEADING)
            if in_chapter:
                spec.exists, spec.line, spec.status = True, n, "完成"
            cur = None
            continue
        if not in_chapter:
            continue
        m = SYSTEM_MARK_RE.match(line.strip())
        if m:
            spec.status = m.group(1) or "完成"
            continue
        if line.startswith("#### "):
            title = line[5:].strip()
            cur = spec.sections.setdefault(title, SystemTable(title, [], [], [], n))
            continue
        if line.startswith("> ") and cur is None:
            spec.note = (spec.note + " " + line[2:]).strip()
            continue
        if cur is None:
            continue
        s = line.strip()
        if s.startswith("|"):
            if re.fullmatch(r"\|[\s|:-]+\|", s):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if not cur.head:
                cur.head = cells
            else:
                cur.rows.append(cells)
        elif s.startswith("- "):
            cur.items.append(s[2:])
    return spec


# ---------- 決策清單（規格「## 尚待確認的產品／介接事項」章的 D 編號表，寫法見 規範/spec-writing.md「決策清單」） ----------

DECISION_HEADING = "## 尚待確認"   # 章節標題開頭（完整標題「## 尚待確認的產品／介接事項」，舊專案沿用）
# 設計者補充下一層保留最新回覆與編號，歷次回覆由 fill_apply.py 保存。
AI_ENTRY_ID = r"AI-\d{4,}-\d{2,}"
DESIGNER_REPLY_RE = re.compile(rf"^    - AI (已處理|不處理|待確認)（(\d{{4}}-\d{{2}}-\d{{2}})）(?: \[({AI_ENTRY_ID})\])?：(.*)$")
DESIGNER_STATES = ("已處理", "不處理", "待確認")
# 頁面以外的設計者補充（流程、首頁各區、全站、決策回答、衝突回覆）：專案根目錄的 設計者補充.md，每個對象一節
#   ### <對象>｜<名稱>      對象：全站、流程:<key>、區塊:<區塊 id>、D-001（決策回答）、衝突:C-001
#   - 設計者補充：
#     - 補充文字
#       - AI 已處理（2026-12-18）：…
DESIGNER_FILE_NAME = "設計者補充.md"
DESIGNER_FILE_KEY = "- 設計者補充"


def designer_extra(text: str | None = None) -> dict:
    """讀 設計者補充.md：回覆為 [狀態, 日期, 說明, 紀錄編號] 或 None。"""
    if text is None:
        path = ROOT / DESIGNER_FILE_NAME
        text = path.read_text(encoding="utf-8") if path.exists() else ""
    out: dict = {}
    cur = None
    on = False
    for line in text.split("\n"):
        m = re.match(r"^### (\S+?)｜(.*)$", line)
        if m:
            cur = out.setdefault(m.group(1), {"title": m.group(2).strip(), "designer": [], "designer_ai": []})
            on = False
        elif line.startswith("#"):
            cur, on = None, False
        elif cur is not None and line.startswith(DESIGNER_FILE_KEY):
            on = True
        elif on and line.startswith("  - "):
            cur["designer"].append(line[4:].strip())
            cur["designer_ai"].append(None)
        elif on and line.startswith("    ") and cur["designer"]:
            r = DESIGNER_REPLY_RE.match(line)
            if r:
                cur["designer_ai"][-1] = designer_reply(r)
        elif on and line.strip():
            on = False
    return out


def designer_reply(match: re.Match) -> list:
    state, date, record, body = match.groups()
    return [state, date, body.strip(), record]


DECISION_HEAD = ["編號", "決策事項", "類別", "選項", "影響", "狀態", "決定"]
DECISION_STATES = ("待確認", "已決定", "不適用")
DECISION_CATEGORIES = ["業務規則", "費率金額", "期限次數", "金流", "API", "法規", "商業政策", "介面", "品牌", "營運", "其他"]
SENSITIVE_CATEGORIES = {"費率金額", "期限次數", "金流", "API", "法規", "商業政策"}   # 不給 AI 建議答案（questioning.md 原則 6）
_CATEGORY_WORDS = [
    ("法規", r"法規|法務|個人資料保護|法第|條例|許可"),
    ("金流", r"金流|MPG|付款方式|撥款|授權方式|信用卡"),
    ("API", r"API|加解密|回傳|NotifyURL|ReturnURL|介接|串接|Webhook"),
    ("費率金額", r"費率|定價|價格|金額|費用|上限|下限|限額|手續費"),
    ("期限次數", r"期限|天數|幾天|次數|重試|週期|期數|保存"),
    ("商業政策", r"方案|合約|政策|撥款模式|商店與撥款"),
    ("品牌", r"品牌|標誌|Logo"),
    ("介面", r"導覽|按鈕|文案|版面|畫面|連到哪"),
]


def decision_category(text: str) -> str:
    for cat, pat in _CATEGORY_WORDS:
        if re.search(pat, text):
            return cat
    return "業務規則"


def version_baseline() -> None:
    """開始讀規格時，確認這台電腦已有版本差異的比較基準（versions.py）。"""
    if not (ROOT / ".versions" / "state.json").exists():
        import versions
        versions.ensure_baseline()


@dataclass
class Decision:
    id: str
    item: str
    category: str
    options: str
    impact: str
    status: str
    decided: str
    line: int


def decisions_spec(text: str | None = None) -> tuple[list[Decision], list[str], int]:
    """回傳 (D 編號表的列, 章內仍是條列的舊式待確認, 章節標題行號)。沒有本章時回傳 ([], [], 0)。"""
    text = read(SPEC) if text is None else text
    rows: list[Decision] = []
    bullets: list[str] = []
    start = 0
    in_chapter = False
    for n, line in enumerate(text.split("\n"), 1):
        if line.startswith("## "):
            in_chapter = line.startswith(DECISION_HEADING)
            if in_chapter:
                start = n
            continue
        if not in_chapter:
            continue
        s = line.strip()
        if s.startswith("- "):
            bullets.append(s[2:])
        m = re.match(r"^\|\s*(D-\d+)\s*\|", s)
        if m:
            cells = [c.strip() for c in s.strip("|").split("|")]
            cells += [""] * (len(DECISION_HEAD) - len(cells))
            rows.append(Decision(*cells[:7], n))
    return rows, bullets, start


def decision_row(d: "Decision | dict") -> str:
    v = d if isinstance(d, dict) else d.__dict__
    cells = [v["id"], v["item"], v["category"], v.get("options") or "—", v.get("impact") or "—", v["status"], v.get("decided") or "—"]
    return "| " + " | ".join(str(c).replace("|", "／").replace("\n", " ") for c in cells) + " |"


DECISION_INTRO = ("> 決策清單：要使用者決定的事一列一項（D 編號）。影響兩頁以上的待確認一律放這裡，頁面「本頁待確認」只寫 D 編號與一句話；"
                  "答不出來的題目也記在這裡。決定後由 `python3 scripts/decisions.py --apply` 把狀態改「已決定」並寫日期與內容。寫法見 `規範/spec-writing.md`「決策清單」。")


def split_cell(cell: str) -> list[str]:
    """表格儲存格的清單（頓號、逗號、斜線分隔），略過「—」。"""
    return [t.strip() for t in re.split(r"[、，,／/]", cell) if t.strip() and t.strip() not in ("—", "-", "－")]


COMMON_GLOSSARY_SECTIONS = {"system": "系統名詞", "tool": "文件工具用語"}


def common_glossary() -> dict[str, list[list[str]]]:
    """規範/glossary.md 的共用名詞表 → {"system": [[名詞, 意思]], "tool": [...]}（依 ## 標題含「系統名詞」「文件工具用語」判斷）。"""
    path = ROOT / "規範" / "glossary.md"
    out: dict[str, list[list[str]]] = {k: [] for k in COMMON_GLOSSARY_SECTIONS}
    if not path.exists():
        return out
    key = None
    for line in read(path).split("\n"):
        if line.startswith("## "):
            key = next((k for k, word in COMMON_GLOSSARY_SECTIONS.items() if word in line), None)
            continue
        if key is None or not line.startswith("|") or re.fullmatch(r"\|[\s|:-]+\|", line.strip()):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] in ("名詞",):
            continue
        out[key].append(cells[:2])
    return out


# ---------- 系統架構（規格「## 系統架構」章） ----------

@dataclass
class Architecture:
    modules: list[tuple[str, list[str]]]   # [(模組名稱, 涵蓋頁面 ID)]
    excluded: set[str]                     # 「暫不歸入模組：」列出的 ID
    aliases: dict[str, str]                # 別名 → 統一用詞（規格「名詞對照」章；舊專案的「系統架構 › 統一名稱」表亦讀入）
    tables: dict[str, dict] = field(default_factory=dict)   # 小節標題 → {head, rows}
    guides: dict[str, str] = field(default_factory=dict)    # 圖名 → 讀圖說明
    legends: dict[str, list] = field(default_factory=dict)  # 圖名 → [{fill, line, dashed, meaning}]（「圖例」表）


def architecture_spec(text: str | None = None) -> Architecture:
    text = read(SPEC) if text is None else text
    arch = Architecture([], set(), {})
    in_chapter, table = False, None
    for line in text.split("\n"):
        if line.startswith("## "):
            in_chapter = line.startswith("## 系統架構")
            table = None
            continue
        if not in_chapter:
            continue
        if line.startswith("#### "):
            table = line[5:].strip()
            continue
        if line.startswith("- 暫不歸入模組："):
            arch.excluded |= set(expand_ids(line.split("：", 1)[1].split("（")[0]))
        if not line.startswith("|") or re.fullmatch(r"\|[\s|:-]+\|", line.strip()):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        tbl = arch.tables.setdefault(table or "", {"head": None, "rows": []})
        if tbl["head"] is None:
            tbl["head"] = cells
        else:
            tbl["rows"].append(cells)
        if table == "讀圖說明" and cells[0] != "圖":
            arch.guides[cells[0]] = cells[1]
        if table == "圖例" and cells[0] != "圖" and len(cells) >= 4:
            line = cells[2].split()[0] if cells[2] else ""
            arch.legends.setdefault(cells[0], []).append(
                {"fill": cells[1], "line": line, "dashed": "虛線" in cells[2], "meaning": cells[3]})
        if table == "業務模組" and cells[0] != "模組":
            arch.modules.append((cells[0], expand_ids(cells[1])))
        elif table == "統一名稱" and cells[0] != "統一名稱":
            for old in re.split(r"[、，,]", cells[1]):
                old = old.strip()
                if old and old != cells[0]:
                    arch.aliases[old] = cells[0]
    for g in glossary_spec(text):
        for old in g.aliases:
            if old != g.term:
                arch.aliases.setdefault(old, g.term)
    return arch


FLOW_DATA_CATEGORY = "data"   # database 一律歸「資料」


def flow_palette(arch: "Architecture | None" = None) -> tuple[dict[str, dict], dict[str, str]]:
    """規格「系統架構 › 流程圖參與者類別」表 → ({代號: {name, fill, line}}, {參與者名稱: 代號})。"""
    arch = arch or architecture_spec()
    table = arch.tables.get("流程圖參與者類別") or {"rows": []}
    cats: dict[str, dict] = {}
    members: dict[str, str] = {}
    for row in table["rows"]:
        if len(row) < 5:
            continue
        name, code, fill, line, who = row[:5]
        cats[code] = {"name": name, "fill": fill, "line": line}
        for person in re.split(r"[、，,]", who):
            person = person.strip()
            if person and not person.startswith("（"):
                members[person] = code
    return cats, members


def arch_label(label: str) -> tuple[str, list[str]]:
    """PlantUML 方塊文字 → (去掉頁面 ID 與空白的名稱, 頁面 ID)。"""
    text = label.replace("\\n", " ")
    ids = expand_ids(text)
    name = re.sub(r"(?:[A-Z]+\d+(?:\s*[–\-~]\s*[A-Z]*\d+)?)", "", text)
    return re.sub(r"\s+", "", name), ids


def norm_name(name: str) -> str:
    return re.sub(r"\s+", "", name)


# ---------- flows ----------

def puml_meta(path: Path) -> dict:
    text = read(path)
    meta = {"key": path.stem, "source": text}
    for name in ("title", "pages", "order", "summary"):
        m = re.search(rf"^' @{name} (.*)$", text, re.M)
        meta[name] = m.group(1).strip() if m else ""
    meta["pages"] = [p.strip() for p in meta["pages"].split(",") if p.strip()]
    meta["order"] = parse_order(meta["order"])
    return meta


def parse_order(raw: str) -> list[list[str]]:
    """`C21,A14|A15` → [["C21"], ["A14", "A15"]]（逗號分先後，`|` 為並列）。"""
    return [[p.strip() for p in step.split("|") if p.strip()] for step in raw.split(",") if step.strip()]


def flow_list() -> list[dict]:
    return [puml_meta(p) for p in sorted(FLOWS.glob("*.puml"))]


# ---------- index.html ----------

def index_refs(text: str | None = None) -> list[dict]:
    """所有帶 data-screen-id 的連結（網站地圖按鈕；頁面示意圖圖庫已移除）。"""
    text = read(INDEX) if text is None else text
    refs = []
    for m in re.finditer(r"<a class=\"([^\"]+)\"([^>]*data-screen-id=\"[^\"]+\"[^>]*)>", text):
        attrs = dict(re.findall(r'data-([\w-]+)="([^"]*)"', m.group(2)))
        attrs["class"] = m.group(1)
        attrs["pos"] = m.start()
        refs.append(attrs)
    return refs


def index_flow_data(text: str | None = None) -> list[dict]:
    text = read(INDEX) if text is None else text
    m = re.search(r'<script type="application/json" id="sequence-flow-data">(.*?)</script>', text, re.S)
    return json.loads(m.group(1)) if m else []
