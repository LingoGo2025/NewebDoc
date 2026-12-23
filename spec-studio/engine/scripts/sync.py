#!/usr/bin/env python3
"""一鍵同步：依固定順序檢查每個產生檔，過期的才重產，最後跑 check.py。改完任何東西後執行這一個指令就好。

用法：
  python3 scripts/sync.py            # 同步全部（只重產過期的）並檢查
  python3 scripts/sync.py --dry-run  # 只列出哪些過期、會執行哪些工具，不寫檔
  python3 scripts/sync.py --generated-only  # 更新打包與統計資料，保留各頁規格、SVG 與流程原稿

順序（前一步的結果會影響後一步）：
  1. nav.py              共用選單（會改 SVG 文字）
  2. sync_screen_text.py 只同步「規格清單與 SVG 不一致」的頁面
  3. index_build.py      網站地圖區塊與專案設定
  4. flow_sync.py        流程圖例、樣式與 index.html 流程資料
  5. plantuml -tsvg      PUML 比 SVG 新的流程與架構圖（本機 plantuml；找不到時列出指令，不送線上）
  6. svg_bundle.py       燈箱用的 SVG 打包
  7. dev_notes.py        開發說明、SA、系統層規格、名詞打包
  8. uat.py              驗收劇本.md（已產生過才更新）；export_sa.py：export/sa.json（已匯出過才更新）
  9. inventory.py        文件完整度（每次都會比對）
  9b. conflicts.py      衝突檢查的工具比對（問題消失自動結案；AI 判斷的衝突不會在這裡新增）
  9c. versions.py       版本差異：有修改就自動存一版，附修改設計文件（AI 處理輪次進行中不存，收尾時才存）
  10. check.py           一致性檢查（錯誤須修正，提醒回報使用者）
不會做的事：產生新頁面 SVG（mockup.py）、新增規格段落（page_stub.py）、法規（law_apply.py）、更新紀錄——這些仍依規範各自執行。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from _common import ARCH, FLOWS, ROOT, screen_files, spec_sections, svg_texts

PY = sys.executable
SCRIPTS = Path(__file__).resolve().parent


def run(args: list[str], quiet: bool = False) -> tuple[int, str]:
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    out = (r.stdout + r.stderr).strip()
    if out and not quiet:
        print("    " + out.replace("\n", "\n    "))
    return r.returncode, out


def stale_tool(name: str) -> bool:
    code, _ = run([PY, str(SCRIPTS / name), "--check"], quiet=True)
    return code != 0


def stale_texts() -> list[str]:
    files = screen_files()
    return [s.key for s in spec_sections() if s.key in files and s.text_list and s.text_list != svg_texts(files[s.key])]


def stale_puml() -> list[Path]:
    out = []
    for folder in (FLOWS, ARCH):
        for p in sorted(folder.glob("*.puml")):
            svg = p.with_suffix(".svg")
            if not svg.exists() or svg.stat().st_mtime < p.stat().st_mtime:
                out.append(p)
    return out


def plantuml_cmd() -> list[str] | None:
    exe = shutil.which("plantuml")
    if exe:
        return [exe]
    for cand in (Path.home() / "NewebDoc" / "env" / "plantuml" / "plantuml",
                 Path.home() / "NewebDoc" / "env" / "plantuml" / "plantuml.exe",
                 Path.home() / "NewebDoc" / "env" / "plantuml" / "bin" / "plantuml"):
        if cand.exists():
            return [str(cand)]
    return None


def sync_sources(dry: bool) -> None:
    if stale_tool("nav.py"):
        print("  ▸ 共用選單（nav.py）")
        if not dry:
            run([PY, str(SCRIPTS / "nav.py")])
    ids = stale_texts()   # 選單改過 SVG 文字後才比對
    if ids:
        print(f"  ▸ 畫面文字（sync_screen_text.py {' '.join(ids)}）")
        if not dry:
            run([PY, str(SCRIPTS / "sync_screen_text.py"), *ids], quiet=True)
    for name, label in (("index_build.py", "網站地圖區塊"), ("flow_sync.py", "流程資料")):
        if stale_tool(name):
            print(f"  ▸ {label}（{name}）")
            if not dry:
                run([PY, str(SCRIPTS / name)])
    puml = stale_puml()
    if puml:
        cmd = plantuml_cmd()
        names = " ".join(str(p.relative_to(ROOT)) for p in puml)
        if not cmd:
            print(f"  ! 找不到本機 plantuml，請自行渲染：plantuml -tsvg {names}（不要用線上渲染）")
        else:
            print(f"  ▸ 渲染 {names}")
            if not dry:
                for p in puml:
                    run([*cmd, "-tsvg", str(p.relative_to(ROOT))])


def main() -> int:
    dry = "--dry-run" in sys.argv
    generated_only = "--generated-only" in sys.argv
    print(("同步打包與統計資料" if generated_only else "一鍵同步") + ("（只列出，不寫檔）" if dry else ""))
    if not generated_only:
        sync_sources(dry)
    for name, label in (("svg_bundle.py", "SVG 打包"), ("dev_notes.py", "開發說明打包"), ("uat.py", "驗收劇本（已產生過才更新）"),
                        ("export_sa.py", "export/sa.json（已匯出過才更新）"),
                        ("inventory.py", "完整度"), ("conflicts.py", "衝突檢查（工具比對）")):
        if stale_tool(name):
            print(f"  ▸ {label}（{name}）")
            if not dry:
                flags = ["--no-history-migration"] if generated_only and name == "dev_notes.py" else []
                run([PY, str(SCRIPTS / name), *flags], quiet=True)
    if dry:
        if stale_tool("versions.py"):
            print("  ▸ 版本差異（versions.py）")
        return 0
    run([PY, str(SCRIPTS / "versions.py")])
    print("  ▸ 檢查（check.py）")
    code, _ = run([PY, str(SCRIPTS / "check.py")])
    return code


if __name__ == "__main__":
    sys.exit(main())
