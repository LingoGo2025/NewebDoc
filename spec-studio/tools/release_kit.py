#!/usr/bin/env python3
"""維護者：發版前檢查與升版。工具組（本資料夾）是引擎、範本與共用規範的唯一來源，直接在這裡修改：
  engine/scripts/（專案工具）、engine/index.template.html（index.html 引擎；內容區定義在 tools/slots.py）、
  規範/（共用設計規範）、template/（空白專案骨架）、tools/、法規庫/。
改完執行本工具，全部通過才升版；之後各專案以 upgrade_project.py 升級。

用法：
  python3 tools/release_kit.py --check                     # 只檢查，不升版
  python3 tools/release_kit.py                             # 檢查通過後修訂號 +1（例如 0.29.2 → 0.29.3）
  python3 tools/release_kit.py --minor                     # 新功能：次版號 +1（例如 0.29.2 → 0.30.0）
  python3 tools/release_kit.py --project "../捐款平台_全頁面示意圖"   # 另做既有專案升級測試（可寫多個 --project）
  python3 tools/release_kit.py --quick                     # 略過回歸評測（只做語法與空白專案自我測試）

會做的事：
  1. 語法檢查：engine/scripts 與 tools 的每支 Python 都能編譯
  2. 自我測試：在暫存資料夾用範本建空白專案並跑 check.py
  3. 回歸評測：tools/eval_kit.py（evals/fixture_*.json 從建立專案跑到 SD 骨架）
  4. 既有專案升級測試（有 --project 時）：把專案複製到暫存資料夾，用目前的工具組升級後跑 check.py，原專案不動
  5. 全部通過且不是 --check 時：VERSION 與 .claude-plugin/plugin.json 升版、重產 FILES.txt，提醒寫更新紀錄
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


def main() -> int:
    args = sys.argv[1:]
    projects = [args[i + 1] for i, a in enumerate(args) if a == "--project" and i + 1 < len(args)]
    print(f"發版檢查（目前版本 {version()}）")
    ok = syntax() and selftest()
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
    print(f"提醒｜在 README.md「更新紀錄」最上方寫一行 {new}：改了什麼、為什麼；手動上傳 GitHub 後，各專案以 upgrade_project.py 升級。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
