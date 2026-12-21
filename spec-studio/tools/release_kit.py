#!/usr/bin/env python3
"""維護者：發版前檢查與升版。工具組（本資料夾）是引擎、範本與共用規範的唯一來源，直接在這裡修改：
  engine/scripts/（專案工具）、engine/index.template.html（index.html 引擎；內容區定義在 tools/_kit.py）、
  規範/（共用設計規範）、template/（空白專案骨架）、tools/、法規庫/。
改完執行本工具，全部通過才升版；之後各專案以 upgrade_project.py 升級。

用法：
  python3 tools/release_kit.py --check                     # 只檢查，不升版
  python3 tools/release_kit.py                             # 檢查通過後修訂號 +1（例如 0.29.2 → 0.29.3）
  python3 tools/release_kit.py --minor                     # 新功能：次版號 +1（例如 0.29.2 → 0.30.0）
  python3 tools/release_kit.py --project "<專案資料夾>"   # 另做既有專案升級測試（可寫多個 --project）
  python3 tools/release_kit.py --quick                     # 略過回歸評測（只做語法與空白專案自我測試）
  python3 tools/release_kit.py --upload                    # 只重新備好手動上傳用的分批資料夾（不檢查、不升版）

會做的事：
  1. 語法檢查：engine/scripts 與 tools 的每支 Python 都能編譯
  2. AI 入口檢查：維護工作區入口容量未超標且副本一致（一般安裝位置略過）
  3. 自我測試：在暫存資料夾用範本建空白專案並跑 check.py
  4. 回歸評測：tools/eval_kit.py（evals/fixture_*.json 從建立專案跑到 SD 骨架）
  5. 既有專案升級測試（有 --project 時）：把專案複製到暫存資料夾，用目前的工具組升級後跑 check.py，原專案不動
  6. 全部通過且不是 --check 時：VERSION 與 .claude-plugin/plugin.json 升版、重產 FILES.txt，提醒寫更新紀錄
  7. 備好手動上傳 GitHub 的分批資料夾（工具組旁的「<資料夾>_上傳/第N批/」，網頁一次最多 100 個檔案）並印出步驟
"""
from __future__ import annotations

import py_compile
import re
import sys
import tempfile
from pathlib import Path

import update_kit
from _kit import KIT, run_py, version


def bump(ver: str, minor: bool) -> str:
    major, mi, patch = (int(x) for x in ver.split("."))
    return f"{major}.{mi + 1}.0" if minor else f"{major}.{mi}.{patch + 1}"


def step(label: str, ok: bool, note: str = "") -> bool:
    print(f"  {'✓' if ok else '✗'} {label}" + (f"｜{note}" if note else ""))
    return ok


def syntax() -> bool:
    bad = []
    for p in sorted((KIT / "engine" / "scripts").glob("*.py")) + sorted((KIT / "tools").glob("*.py")):
        try:
            py_compile.compile(str(p), doraise=True, cfile=str(Path(tempfile.gettempdir()) / "spec_kit_compile.pyc"))
        except py_compile.PyCompileError as e:
            bad.append(f"{p.name}：{str(e).splitlines()[-1]}")
    return step("語法檢查", not bad, "；".join(bad[:3]))


def selftest() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        r = run_py([str(KIT / "tools" / "init_project.py"), str(Path(tmp) / "selftest"), "--name", "自我測試"])
        lines = [x for x in (r.stdout + r.stderr).splitlines() if "check.py" in x]
        return step("空白專案自我測試", r.returncode == 0, lines[-1].strip() if lines else "")


def ai_docs() -> bool:
    r = run_py([str(KIT / "tools" / "check_ai_docs.py"), "--workspace", str(KIT.parent)])
    out = (r.stdout + r.stderr).strip().splitlines()
    return step("AI 入口容量與同步", r.returncode == 0, out[-1] if out else "")


def evals() -> bool:
    r = run_py([str(KIT / "tools" / "eval_kit.py")])
    out = (r.stdout + r.stderr).strip().splitlines()
    fails = [x.strip() for x in out if x.strip().startswith("✗")]
    return step("回歸評測", r.returncode == 0, (out[-1] if out else "") + ("；" + "；".join(fails[:3]) if fails else ""))


def upgrade_tests(projects: list[str]) -> bool:
    if not projects:
        return True
    r = run_py([str(KIT / "tools" / "eval_kit.py"), "--upgrade", *projects])
    out = (r.stdout + r.stderr).strip().splitlines()
    fails = [x.strip() for x in out if x.strip().startswith("✗")]
    return step("既有專案升級測試", r.returncode == 0, (out[-1] if out else "") + ("；" + "；".join(fails[:3]) if fails else ""))


UPLOAD_LIMIT = 95   # GitHub 網頁上傳一次最多 100 個檔案，留一點餘裕


def batches(files: list[str], base: str = "") -> list[tuple[str, list[tuple[str, int]]]]:
    """把要上傳的檔案依最上層的資料夾／檔案分批，每批不超過 UPLOAD_LIMIT；單一資料夾太大時往下一層拆。
    回傳 [(要在哪一層頁面上傳, [(拖曳的資料夾或檔案, 檔案數)…])…]。"""
    groups: dict[str, list[str]] = {}
    for f in files:
        top, _, rest = f.partition("/")
        groups.setdefault(top + ("/" if rest else ""), []).append(rest)
    out, cur, n = [], [], 0
    if not base and "engine/" in groups and len(groups["engine/"]) <= UPLOAD_LIMIT:   # 固定分法：engine 一批、其餘一批，每次上傳習慣一樣
        out.append(("", [("engine/", len(groups.pop("engine/")))]))
    for name, items in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(items) > UPLOAD_LIMIT:   # 這個資料夾自己就超過：進到它裡面分批
            out += batches([i for i in items], base + name)
            continue
        if n + len(items) > UPLOAD_LIMIT:
            out.append((base, cur))
            cur, n = [], 0
        cur.append((name, len(items)))
        n += len(items)
    if cur:
        out.append((base, cur))
    return out


def upload_plan() -> None:
    """備好手動上傳用的資料夾：工具組旁邊的「<資料夾>_上傳/第N批/<資料夾>/…」，每批一個資料夾，整個拖進 GitHub 就好。
    使用者的做法：GitHub 上整個工具組資料夾刪掉，再一批一批全部重新上傳（不用比對哪些檔案改過）。"""
    import json
    import shutil
    files = [ln.strip() for ln in (KIT / update_kit.MANIFEST).read_text(encoding="utf-8").splitlines() if ln.strip()] + [update_kit.MANIFEST]
    loc = json.loads((KIT / "tools" / "location.json").read_text(encoding="utf-8"))
    folder = loc.get("folder", "").strip("/")
    stage = KIT.parent / f"{folder or KIT.name}_上傳"
    if stage.exists():
        shutil.rmtree(stage)
    plan = batches(files)
    for i, (base, items) in enumerate(plan, 1):
        root = stage / f"第{i}批" / folder if folder else stage / f"第{i}批"
        for name, _ in items:
            for f in files:
                rel = base + name
                if f == rel or (rel.endswith("/") and f.startswith(rel)):
                    dst = root / f
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(KIT / f, dst)
    plugin = KIT / ".claude-plugin"
    if plugin.exists():   # 隱藏資料夾：放最後一批（Finder 預設看不到，GitHub 也常略過；沒上傳也能用）
        shutil.copytree(plugin, (stage / f"第{len(plan)}批" / folder if folder else stage / f"第{len(plan)}批") / ".claude-plugin")
    repo = f"https://github.com/{loc['owner']}/{loc['repo']}"
    print(f"\n上傳 GitHub（網頁一次最多 100 個檔案；共 {len(files)} 個，分 {len(plan)} 批）：已備好 {stage}")
    print(f"  1. 打開 {repo}，把 {folder or '工具組的檔案'} 整個刪除（資料夾右上角 … › Delete directory）")
    for i, (_, items) in enumerate(plan, 1):
        n = sum(c for _, c in items)
        what = f"「{stage.name}/第{i}批」裡的 {folder} 資料夾" if folder else f"「{stage.name}/第{i}批」裡的全部項目"
        print(f"  {i + 1}. 回到 {repo} 首頁 › Add file › Upload files，拖曳{what}（{n} 個）→ Commit changes")
    print(f"  版本號與檔案清單（VERSION、FILES.txt）在最後一批，全部傳完更新才會生效。{stage.name} 下次發版會重新產生，用完可以刪掉。")


def main() -> int:
    args = sys.argv[1:]
    if "--upload" in args:
        upload_plan()
        return 0
    projects = [args[i + 1] for i, a in enumerate(args) if a == "--project" and i + 1 < len(args)]
    print(f"發版檢查（目前版本 {version()}）")
    ok = syntax() and ai_docs() and selftest()
    if ok and "--quick" not in args:
        ok = evals()
    if ok:
        ok = upgrade_tests(projects)
    if not ok:
        print("停止｜有檢查沒通過，修正後再執行；版本未變更")
        return 1
    if "--check" in args:
        print("全部通過（--check，未升版）")
        return 0
    old = version()
    new = bump(old, "--minor" in args)
    (KIT / "VERSION").write_text(new + "\n", encoding="utf-8")
    pj = KIT / ".claude-plugin" / "plugin.json"
    if pj.exists():
        pj.write_text(re.sub(r'"version":\s*"[^"]+"', f'"version": "{new}"', pj.read_text(encoding="utf-8"), count=1), encoding="utf-8")
    update_kit.write_manifest(KIT)
    print(f"已升版｜{old} → {new}")
    print(f"提醒｜在 CHANGELOG.md 最上方寫一行 {new}：改了什麼、為什麼；手動上傳 GitHub 後，各專案以 upgrade_project.py 升級。")
    upload_plan()
    return 0


if __name__ == "__main__":
    sys.exit(main())
