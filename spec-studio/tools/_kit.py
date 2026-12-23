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
APP_DIR = ENGINE / "app"   # 「開啟設計文件」執行檔（tools/build_app.py 產生），建立與升級專案時放到專案外層
APP_NAME = "開啟設計文件"
APP_FILES = (f"{APP_NAME}_Mac.app", f"{APP_NAME}_Win.exe")
PROJECT_SKILLS = ("spec-new", "spec-change", "sd-gen")
OLD_APP_NAMES = ("開啟示意圖", APP_NAME)   # 舊版名稱，升級時從外層移除
WORKDIR = "設計文件_AI工作區"   # 專案結構：外層只有「開啟設計文件」，其餘都在這個子資料夾（AI 打開這一層工作）


def workspace_name(name: str) -> str:
    clean = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip(" .")[:72].rstrip(" .")
    return f"{clean or '專案'}_{WORKDIR}"


def is_workspace_name(name: str) -> bool:
    return name == WORKDIR or name.endswith("_" + WORKDIR)


def locate(path: Path) -> tuple[Path, Path, str]:
    """給外層或工作區都可以：回傳 (外層, 工作區, 結構)。結構："new"（新結構）、"old"（舊結構：外層就是專案）、""（不是專案）。"""
    p = Path(path).expanduser().resolve()
    if p.is_dir():
        candidates = [child for child in p.iterdir() if is_workspace_name(child.name) and (child / "project.json").is_file()]
        if len(candidates) == 1:
            return p, candidates[0], "new"
        if len(candidates) > 1:
            return p, p, ""
    if is_workspace_name(p.name) and (p / "project.json").exists():
        return p.parent, p, "new"
    if (p / "project.json").exists():
        return p, p, "old"
    return p, p, ""


def kit_path(target: Path) -> str:
    """project.json › kit.path：工具組就在專案旁邊（同一個上層資料夾）時用相對路徑；放在家目錄（例如 ~/NewebDoc/spec-studio）
    時用 ~ 開頭，專案搬家或換到同事電腦也找得到；其他情況用絕對路徑。一律用 / 分隔。target 是工作區。"""
    import os
    try:
        rel = os.path.relpath(KIT, target)
    except ValueError:   # Windows 不同磁碟
        rel = ""
    candidates = []
    if rel and Path(rel).as_posix() in (f"../{KIT.name}", f"../../{KIT.name}"):   # 工具組就在專案旁邊
        candidates.append(Path(rel).as_posix())
    try:
        candidates.append("~/" + KIT.relative_to(Path.home()).as_posix())
    except ValueError:
        pass
    candidates.append(KIT.as_posix())
    for c in candidates:   # 只用確定指得回工具組的寫法（避免 AI 工具沙盒裡路徑不一致時寫出錯誤路徑）
        try:
            if (target / Path(c).expanduser()).resolve() == KIT:
                return c
        except OSError:
            continue
    return KIT.as_posix()


def install_skills(project: Path, backup: Path | None = None) -> None:
    """安裝共用的 Claude Code 專案 Skill，保留其他專案自訂檔案。"""
    import shutil
    for skill in PROJECT_SKILLS:
        relative = Path(".claude", "skills", skill, "SKILL.md")
        dest = project / relative
        if backup is not None and dest.is_file():
            (backup / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, backup / relative)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(KIT / "skills" / skill / "SKILL.md", dest)


def install_app(outer: Path) -> list[str]:
    """把 engine/app/ 的執行檔（Mac 的 .app、Windows 的 .exe）放到專案外層，移除舊名稱的執行檔；回傳放入的名稱。"""
    import shutil
    import stat
    for old in OLD_APP_NAMES:
        shutil.rmtree(outer / f"{old}.app", ignore_errors=True)
        (outer / f"{old}.exe").unlink(missing_ok=True)
    names = []
    for src in sorted(APP_DIR.iterdir()) if APP_DIR.exists() else []:
        if src.name.startswith("."):
            continue
        dest = outer / src.name
        if src.is_dir():
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(src, dest)
            for exe in (p for p in dest.rglob("*") if p.is_file() and p.parent.name == "MacOS"):   # 從 GitHub 逐檔下載會失去執行權限
                exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        else:
            dest.unlink(missing_ok=True)   # Windows 上可能是隱藏檔，先刪再複製
            shutil.copy2(src, dest)
        names.append(src.name)
    return names


def migrate_layout(outer: Path, dry: bool = False) -> Path:
    """舊結構（外層就是專案）搬成新結構：先完整備份到 .engine_backup/結構調整前-<時間>/，再把所有內容搬進 設計文件_AI工作區/；
    更新 project.json › kit.path，網站重建的瀏覽器登入狀態跟著搬。中途失敗時全部搬回原位。回傳工作區。"""
    import datetime
    import json
    import shutil
    work = outer / workspace_name(json.loads((outer / "project.json").read_text(encoding="utf-8")).get("name") or outer.name)
    if work.exists():
        raise SystemExit(f"錯誤｜工作區路徑已存在：{work}")
    skip = {work.name, ".DS_Store", "desktop.ini", "Thumbs.db", *(f"{n}.app" for n in OLD_APP_NAMES), *(f"{n}.exe" for n in OLD_APP_NAMES),
            *APP_FILES}
    if dry:
        n = sum(1 for p in outer.iterdir() if p.name not in skip)
        print(f"  結構：會把 {n} 個檔案與資料夾搬進 {work.name}/（外層只留「{APP_NAME}」）")
        return work
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = outer / ".engine_backup" / f"結構調整前-{stamp}"
    backup.mkdir(parents=True)
    items = sorted(p for p in outer.iterdir() if p.name not in skip)   # 含剛建立的 .engine_backup，一起搬進工作區
    for p in items:
        if p.name == ".engine_backup":
            continue
        (shutil.copytree(p, backup / p.name, symlinks=True) if p.is_dir() and not p.is_symlink() else shutil.copy2(p, backup / p.name, follow_symlinks=False))
    work.mkdir()
    moved = []
    try:
        for p in items:
            p.rename(work / p.name)
            moved.append(p)
    except OSError as e:
        for p in reversed(moved):
            (work / p.name).rename(p)
        work.rmdir()
        raise SystemExit(f"錯誤｜搬移 {p.name} 失敗（{e}），已全部搬回原位；請關掉正在使用專案檔案的程式後再試")
    cfg = work / "project.json"
    data = json.loads(cfg.read_text(encoding="utf-8"))
    old_kit = (data.get("kit") or {}).get("path", "")
    if old_kit and not Path(old_kit).expanduser().is_absolute():
        new_kit = kit_path(work)
        text = cfg.read_text(encoding="utf-8").replace(json.dumps(old_kit, ensure_ascii=False), json.dumps(new_kit, ensure_ascii=False), 1)
        cfg.write_text(text, encoding="utf-8")
    move_browser_profile(outer, work)
    print(f"  已完整備份到 {work / '.engine_backup' / backup.name}")
    print(f"  已把專案內容搬進 {work.name}/（{len(moved)} 項）")
    return work


def move_browser_profile(source: Path, target: Path) -> None:
    sys.path.insert(0, str(ENGINE / "scripts"))
    try:
        import _cdp   # 網站重建的瀏覽器設定檔以專案路徑命名，跟著搬才不用重新登入
        a, b = _cdp.profile_dir(str(source.resolve())), _cdp.profile_dir(str(target.resolve()))
        if a.exists() and not b.exists():
            a.rename(b)
    except Exception:  # noqa: BLE001 沒有登入狀態就不用搬
        pass
    finally:
        sys.path.pop(0)


REGENERATE = ["ai_entry.py", "index_build.py", "flow_sync.py", "dev_notes.py", "svg_bundle.py", "inventory.py", "conflicts.py", "versions.py"]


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
