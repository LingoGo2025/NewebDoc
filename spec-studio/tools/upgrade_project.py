#!/usr/bin/env python3
"""把專案的引擎升級到目前 plugin 版本（scripts/ 與 index.html 引擎部分）。

用法：
  python3 tools/upgrade_project.py <專案資料夾> --dry-run   # 只列出會變的檔案
  python3 tools/upgrade_project.py <專案資料夾>             # 備份後升級

會做的事（工具組比專案舊時直接停止，不會降版）：
  0. 舊結構（外層就是專案）先完整備份，再把內容搬進 〈專案名稱〉_設計文件_AI工作區/（外層只留「開啟設計文件」）；給外層或工作區的路徑都可以
  1. 備份 scripts/、index.html、project.json 到 <專案>/.engine_backup/<舊版>-to-<新版>-<時間>/
  2. 以 engine/scripts/ 覆蓋同名工具（專案自己多出的工具保留並列出）
  3. 規範/ 整份換成 plugin 的共用規範；舊版專案沒有 專案規則.md 時，把原本的 AGENTS.md 改名為 專案規則.md（之後由 ai_entry.py 產生入口檔）
  3b. index.html 換成新版範本，保留內容區（<!-- [slot:…] -->）與產生區（網站地圖、專案設定、流程資料）
  3c. 外層放入「開啟設計文件」執行檔（engine/app/：Mac .app、Windows .exe；依平台加上 _Mac 或 _Win），移除舊名稱「開啟示意圖」
  4. project.json › engine_version 改成新版
  5. 重跑 index_build、flow_sync、dev_notes、svg_bundle、inventory，最後 check.py
重產開發說明時會為舊的設計者補充回覆加上歷程編號，保留原文與日期。SVG、流程、架構圖照舊。
"""
from __future__ import annotations

import datetime
import filecmp
import json
import re
import shutil
import sys
from pathlib import Path

from _kit import APP_NAME, ENGINE, KIT, PROJECT_SKILLS, REGENERATE, RULES, WORKDIR, install_app, install_skills, locate, merge_index, migrate_layout, move_browser_profile, run_tools, set_engine_version, version, workspace_name


def version_key(text: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", text or "")[:3]) or (0,)


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__)
        return 2
    dry = "--dry-run" in sys.argv
    outer, project, layout = locate(Path(args[0]))
    if not layout or not (project / "index.html").exists():
        print(f"錯誤｜{project} 不是畫面規格專案（缺 project.json 或 index.html）")
        return 1
    current = json.loads((project / "project.json").read_text(encoding="utf-8")).get("engine_version", "")
    if version_key(version()) < version_key(current):   # 在搬移、備份之前就停，專案完全不動
        print(f"錯誤｜本專案已是 {current}，這份工具組只有 {version()}（{KIT}），升級會變成降版，已停止，專案沒有變更。"
              "請先更新工具組（tools/update_kit.py）；GitHub 上也還是舊版時，等新版上傳後再升級。")
        return 1
    if layout == "old":   # 舊結構：外層就是專案 → 搬進 〈專案名稱〉_設計文件_AI工作區/
        project = migrate_layout(outer, dry)
        if dry:
            project = outer
    config = json.loads((project / "project.json").read_text(encoding="utf-8"))
    old = config.get("engine_version", "未標示")
    named = outer / workspace_name(config.get("name") or outer.name)
    rename_workspace = layout == "new" and project.name == WORKDIR
    if rename_workspace:
        if named.exists():
            print(f"錯誤｜工作區路徑已存在：{named}")
            return 1
        print(f"  工作區：{project.name} → {named.name}")
    new = version()
    engine_files = sorted([*(ENGINE / "scripts").glob("*.py"), *(ENGINE / "scripts").glob("*.js")])
    changed = [p.name for p in engine_files
               if not (project / "scripts" / p.name).exists() or not filecmp.cmp(p, project / "scripts" / p.name, shallow=False)]
    extras = sorted({p.name for p in [*(project / "scripts").glob("*.py"), *(project / "scripts").glob("*.js")]} - {p.name for p in engine_files})
    index_old = (project / "index.html").read_text(encoding="utf-8")
    index_new, notes = merge_index((ENGINE / "index.template.html").read_text(encoding="utf-8"), index_old)
    print(f"引擎版本：{old} → {new}")
    print(f"  工具：{'、'.join(changed) if changed else '無變更'}")
    mine = {q.name: q for q in (project / "規範").glob("*.md")} if (project / "規範").exists() else {}
    added = sorted(q.name for q in RULES.glob("*.md") if q.name not in mine)
    updated = sorted(q.name for q in RULES.glob("*.md") if q.name in mine and not filecmp.cmp(q, mine[q.name], shallow=False))
    removed = sorted(set(mine) - {q.name for q in RULES.glob("*.md")})
    parts = [f"新增 {len(added)} 份" if added else "", f"更新 {'、'.join(updated)}" if updated else "", f"移除 {'、'.join(removed)}" if removed else ""]
    print(f"  規範：{'；'.join(x for x in parts if x) or '無變更'}")
    print(f"  專案 Skill：同步 {'、'.join(PROJECT_SKILLS)}")
    print(f"  index.html：{'引擎部分有變更' if index_new != index_old else '無變更'}")
    for n in notes:
        print("  提醒｜" + n)
    if extras:
        print(f"  保留專案自有工具：{'、'.join(extras)}")
    if dry:
        return 0
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = project / ".engine_backup" / f"{old}-to-{new}-{stamp}"
    backup.mkdir(parents=True)
    shutil.copytree(project / "scripts", backup / "scripts")
    shutil.copy2(project / "index.html", backup / "index.html")
    shutil.copy2(project / "project.json", backup / "project.json")
    for name in ("規範", ".github"):
        if (project / name).exists():
            shutil.copytree(project / name, backup / name)
    for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "專案規則.md"):
        if (project / name).exists():
            shutil.copy2(project / name, backup / name)
    print(f"  已備份到 {backup}")
    for p in engine_files:
        shutil.copy2(p, project / "scripts" / p.name)
    (project / "index.html").write_text(index_new, encoding="utf-8")
    if (project / "規範").exists():
        shutil.rmtree(project / "規範")
    shutil.copytree(RULES, project / "規範")
    install_skills(project, backup)
    agents = project / "AGENTS.md"
    if not (project / "專案規則.md").exists() and agents.exists() and "由 scripts/ai_entry.py 產生" not in agents.read_text(encoding="utf-8"):
        agents.rename(project / "專案規則.md")
        print("  已把原本的 AGENTS.md 改名為 專案規則.md；請刪掉其中「載入 skill」等通用規則段落（已在 規範/）")
    apps = install_app(outer)
    if apps:
        print(f"  外層已放入「{APP_NAME}」（Mac 與 Windows 版本皆可見）")
    set_engine_version(project, new)
    ok = run_tools(project, REGENERATE + ["check.py"])
    todo = followups(project)
    if ok and rename_workspace:
        project.rename(named)
        move_browser_profile(project, named)
        project = named
        print(f"  已更名工作區：{project}")
    if todo:
        print("\n升級後要處理（新功能需要的格式或資料；先列給使用者，同意後再做）：")
        for label, how in todo:
            print(f"  - {label} → {how}")
    else:
        print("\n升級後沒有需要另外處理的項目。")
    if layout == "old":
        print(f"\n專案結構已調整：外層只有「{APP_NAME}」，內容在 {project}。"
              f"\n請使用者之後用 AI 工具打開「{project.name}」這一層。")
    return 0 if ok else 1


# check.py 提醒 → (給使用者看的說明, 做法)。只列舊專案升級後常見、和新功能有關的項目。
FOLLOWUPS = [
    ("[系統層] 規格沒有「系統層規格」章", "規格加入「系統層規格」章的待補骨架（不改既有內容）",
     "python3 scripts/system_context.py --skeleton"),
    ("[決策] 「尚待確認」章還是條列", "「尚待確認」改成決策清單（D 編號表，文字照抄，之後可以一次問完）",
     "python3 scripts/decisions.py --migrate --dry-run 先預覽，同意後去掉 --dry-run"),
    ("[法規] 規格「相關法規」章還沒有法規清單", "還沒做法規可行性初查（用內建法規庫比對，不上網）",
     "依 規範/regulations.md 第 3 節：law_match.py --summary 看摘要，同意後 --apply"),
    ("[名詞對照]", "名詞對照有需要調整的用詞", "依 check.py 提醒與 規範/glossary.md 處理"),
    ("[手機版]", "有頁面還沒有手機版示意圖", "依 check.py 提醒以 mockup.py --mobile 補上"),
]


def followups(project: Path) -> list[tuple[str, str]]:
    from _kit import run_py
    r = run_py(["scripts/check.py"], cwd=project)
    lines = (r.stdout + r.stderr).splitlines()
    out = []
    for key, label, how in FOLLOWUPS:
        if any(key in ln for ln in lines):
            out.append((label, how))
    return out


if __name__ == "__main__":
    sys.exit(main())
