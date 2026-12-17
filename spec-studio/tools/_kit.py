"""tools/ 共用：plugin 路徑、版本、執行專案工具，以及 index.html 內容區與產生區的抽取、合併（init_project／upgrade_project 用）。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
ENGINE = KIT / "engine"
TEMPLATE = KIT / "template"
RULES = KIT / "規範"   # 共用設計規範（不綁定 AI；工具組是唯一來源，建立與升級專案時複製過去）
ENV = KIT.parent / "env"   # 安裝腳本放 Python、PlantUML 的位置（~/NewebDoc/env）
REGENERATE = ["ai_entry.py", "index_build.py", "flow_sync.py", "dev_notes.py", "svg_bundle.py", "inventory.py", "conflicts.py"]


def find_tool(name: str) -> str:
    """找執行檔完整路徑：先找 PATH，再找安裝腳本的 env/bin（剛安裝、AI 工具還沒重開時 PATH 還沒更新）。"""
    import shutil
    hit = shutil.which(name)
    if hit:
        return hit
    for cand in (ENV / "bin" / f"{name}.cmd", ENV / "bin" / name):
        if cand.exists():
            return str(cand)
    return ""


def version() -> str:
    """工具組版本：VERSION（看得見的檔案）；沒有時讀 .claude-plugin/plugin.json。
    手動上傳到 GitHub 時以「.」開頭的資料夾常被略過，所以工具只依賴 VERSION。"""
    v = KIT / "VERSION"
    if v.exists():
        return v.read_text(encoding="utf-8").strip()
    return json.loads((KIT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]


# Windows 的主控台與管線預設不是 UTF-8；子程序與本程序一律用 UTF-8
PY_ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "SPEC_KIT_OFFLINE": "1"}   # 工具組內部執行專案工具時不做每日版本檢查
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def run_py(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    """以目前的 Python 執行，輸出以 UTF-8 解讀（Windows 也一樣）。"""
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=PY_ENV)


def run_tools(project: Path, tools: list[str]) -> bool:
    ok = True
    for tool in tools:
        r = run_py([f"scripts/{tool}"], cwd=project)
        out = (r.stdout + r.stderr).strip().splitlines()
        print(f"  {tool}：{out[-1] if out else '（無輸出）'}")
        ok &= r.returncode == 0
    return ok


def set_engine_version(project: Path, ver: str) -> None:
    p = project / "project.json"
    s = p.read_text(encoding="utf-8")
    if re.search(r'"engine_version":\s*"[^"]*"', s):
        s = re.sub(r'"engine_version":\s*"[^"]*"', f'"engine_version": "{ver}"', s, count=1)
    else:
        s = re.sub(r'(\n(\s*)"name":\s*"[^"]*",)', rf'\1\n\2"engine_version": "{ver}",', s, count=1)
    json.loads(s)
    p.write_text(s, encoding="utf-8")


# ---------- index.html 的內容區與產生區（引擎範本 engine/index.template.html 直接在工具組修改） ----------
# index.html 分三種區域：
# - 內容區（專案自己維護）：<!-- [slot:名稱] -->…<!-- [/slot:名稱] -->；樣式用 /* [slot:名稱] */…/* [/slot:名稱] */
# - 產生區（工具產生）：網站地圖、#project-config、#project-theme（index_build.py）、#sequence-flow-data（flow_sync.py）
# - 其餘都是引擎（樣式、燈箱、流程位置、完整度），升級時整份換成新版範本

SLOTS = ["title", "project-css", "hero", "architecture", "cards", "external-intro", "migration", "regulations", "footer"]

_HTML = r"(<!-- \[slot:{n}\] -->)(.*?)(<!-- \[/slot:{n}\] -->)"
_CSS = r"(/\* \[slot:{n}\] \*/)(.*?)(/\* \[/slot:{n}\] \*/)"
FOLD_NUM_RE = re.compile(r'(<span class="fold-num" aria-hidden="true">)\d+(</span>)')
GENERATED = {
    "sitemap": re.compile(r"(<!-- \[sitemap:begin\][^\n]*-->\n)(.*?)(<!-- \[sitemap:end\] -->)", re.S),
    "project-config": re.compile(r'(<script type="application/json" id="project-config">)(.*?)(</script>)', re.S),
    "project-theme": re.compile(r'(<style id="project-theme">)(.*?)(</style>)', re.S),
    "sequence-flow-data": re.compile(r'(<script type="application/json" id="sequence-flow-data">)(.*?)(</script>)', re.S),
}


def slot_re(name: str) -> re.Pattern:
    pat = _CSS if name == "project-css" else _HTML
    return re.compile(pat.format(n=re.escape(name)), re.S)


def extract(text: str) -> dict[str, str]:
    """內容區與產生區的內容（不含標記）。缺少的區域不列入。"""
    out: dict[str, str] = {}
    for name in SLOTS:
        m = slot_re(name).search(text)
        if m:
            out[name] = m.group(2)
    for name, rx in GENERATED.items():
        m = rx.search(text)
        if m:
            out[name] = m.group(2)
    return out


def fill(template: str, values: dict[str, str]) -> str:
    """把 values 填進 template 的同名區域；values 沒有的區域維持 template 原內容。"""
    for name in SLOTS:
        if name in values:
            template = slot_re(name).sub(lambda m: m.group(1) + values[name] + m.group(3), template, count=1)
    for name, rx in GENERATED.items():
        if name in values:
            template = rx.sub(lambda m: m.group(1) + values[name] + m.group(3), template, count=1)
    return template


def merge_index(template: str, project: str) -> tuple[str, list[str]]:
    """升級：新版範本（引擎）＋專案 index.html 的內容區與產生區。回傳 (結果, 提醒)。"""
    values = extract(project)
    notes = [f"專案 index.html 沒有內容區「{n}」，沿用範本預設內容" for n in SLOTS if n not in values]
    notes += [f"專案 index.html 沒有產生區「{n}」，請執行對應工具重產" for n in GENERATED if n not in values]
    return renumber(fill(template, values)), notes


def renumber(text: str) -> str:
    """首頁折疊區塊導引數字依序重編（與 index_build.py 相同）。"""
    counter = iter(range(1, 1000))
    return FOLD_NUM_RE.sub(lambda m: f"{m.group(1)}{next(counter)}{m.group(2)}", text)
