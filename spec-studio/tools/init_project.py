#!/usr/bin/env python3
"""建立空白的畫面規格專案（範本＋引擎）。

用法：
  python3 tools/init_project.py <新資料夾> --name "<專案名稱>" [--subtitle "<頁首副標>"] [--footer "<頁尾說明>"] [--refs] [--rebuild]

  --rebuild：網站重建模式，另建立 重建/，之後以 scripts/rebuild.py 讀現有網站（見 規範/網站重建.md）
  --refs：資料起稿模式，另建立 參考資料/（含說明檔），請使用者把現有資料放進去後再執行 scripts/refs.py

專案結構：<新資料夾>/ 外層只有「開啟設計文件」（Mac .app、Windows .exe，分別以 _Mac 和 _Win 標示），
其餘都在 <新資料夾>/〈專案名稱〉_設計文件_AI工作區/（以下說的專案根目錄都是這一層；AI 打開這一層工作）。

會做的事：
  1. 在 〈專案名稱〉_設計文件_AI工作區/ 複製 template/（規格、網站地圖、專案規則.md、project.json、架構圖骨架、screens/ flows/ assets/）與共用規範 規範/
  2. 複製 engine/scripts/ 到 scripts/，engine/index.template.html 成為 index.html
  3. 代入 {{name}} {{subtitle}} {{footer}} {{date}} {{engine_version}}
  4. 有本機 plantuml 時渲染架構圖（不送線上伺服器）
  5. 外層放入「開啟設計文件」執行檔
  6. 執行 ai_entry（產生 AGENTS.md、CLAUDE.md 等入口檔）、index_build、flow_sync、dev_notes、svg_bundle、inventory、conflicts，最後 check.py
之後依 spec-new 訪談（questioning.md 第 3 節）逐步填入內容。
"""
from __future__ import annotations

import argparse
import os
import datetime
import shutil
import subprocess
import sys
from pathlib import Path

from _kit import APP_NAME, ENGINE, KIT, RULES, TEMPLATE, find_tool, install_app, install_skills, is_workspace_name, kit_path, locate, run_py, run_tools, version, workspace_name

TEXT_SUFFIXES = {".md", ".json", ".puml", ".html"}


def main() -> int:
    ap = argparse.ArgumentParser(description="建立空白的畫面規格專案")
    ap.add_argument("target")
    ap.add_argument("--name", required=True)
    ap.add_argument("--subtitle", default="〔待訪談第 1 階段：一句話說明〕｜資訊架構與全頁面介面示意")
    ap.add_argument("--footer", default="依訪談內容整理；標示待確認者尚未定案。示意圖不是正式規格。")
    ap.add_argument("--refs", action="store_true", help="資料起稿：建立 參考資料/ 給使用者放現有資料")
    ap.add_argument("--rebuild", action="store_true", help="網站重建：建立 重建/，之後以 scripts/rebuild.py 讀現有網站（建議用測試站）")
    a = ap.parse_args()
    target = Path(a.target).resolve()
    if is_workspace_name(target.name):   # 給成工作區的路徑時，改用外層
        target = target.parent
    for parent in [target, *target.parents]:   # 不把新專案建在另一個畫面規格專案裡面
        if locate(parent)[2]:
            print(f"錯誤｜{target} 位在另一個畫面規格專案（{parent}）裡面；請把新專案建在其他資料夾")
            return 1
    # 問卷工具（ask.py）放在 .ssk-ask/ 的暫存檔與系統隱藏檔不算內容
    ignorable = {".ssk-ask", ".DS_Store", "desktop.ini", "Thumbs.db"}
    if target.exists() and any(p for p in target.iterdir() if p.name not in ignorable):
        print(f"錯誤｜{target} 已存在且不是空資料夾，不覆蓋")
        return 1
    project = target / workspace_name(a.name)
    project.mkdir(parents=True, exist_ok=True)
    ver = version()
    values = {"{{name}}": a.name, "{{subtitle}}": a.subtitle, "{{footer}}": a.footer,
              "{{date}}": datetime.date.today().isoformat(), "{{engine_version}}": ver,
              "{{kit_path}}": kit_path(project)}
    shutil.rmtree(target / ".ssk-ask", ignore_errors=True)   # 建立前的問卷暫存已用不到
    shutil.copytree(TEMPLATE, project, dirs_exist_ok=True)
    for sub in ("screens", "flows", "assets", "architecture"):   # 手動上傳 GitHub 會漏掉只有 .gitkeep 的空資料夾
        (project / sub).mkdir(exist_ok=True)
    shutil.copytree(ENGINE / "scripts", project / "scripts")
    shutil.copytree(RULES, project / "規範")
    shutil.copy2(ENGINE / "index.template.html", project / "index.html")
    for p in project.rglob("*"):
        if p.is_file() and p.suffix in TEXT_SUFFIXES:
            s = p.read_text(encoding="utf-8")
            for k, v in values.items():
                s = s.replace(k, v)
            p.write_text(s, encoding="utf-8")
    install_app(target)
    install_skills(project)
    print(f"已建立｜{target}（screen-spec-kit {ver}）\n  外層：{APP_NAME}（雙擊看文件）｜內容：{project.name}/（之後的指令都在這一層執行；"
          f"請使用者之後用 AI 工具打開 {project}）")
    plantuml = find_tool("plantuml")   # 完整路徑：Windows 的 plantuml.cmd 才執行得到；也找安裝腳本的 env/bin
    if plantuml:
        r = subprocess.run([plantuml, "-tsvg", *[str(p) for p in sorted((project / "architecture").glob("*.puml"))]],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print("  plantuml：" + ("架構圖已渲染" if r.returncode == 0 else "渲染失敗 " + r.stderr.strip()[:200]))
    else:
        print("  提醒：找不到本機 plantuml，架構圖 SVG 未產生；安裝後執行 plantuml -tsvg architecture/*.puml")
    ok = run_tools(project, ["ai_entry.py", "index_build.py", "flow_sync.py", "dev_notes.py", "svg_bundle.py", "inventory.py", "conflicts.py", "versions.py", "check.py"])
    if ok and a.refs:
        r = run_py(["scripts/refs.py", "--init"], cwd=project)
        print("  refs.py：" + ((r.stdout + r.stderr).strip().splitlines() or ["（無輸出）"])[-1])
        ok = r.returncode == 0
    if ok and a.rebuild:
        (project / "重建").mkdir(exist_ok=True)
        (project / "重建" / "_說明.md").write_text(
            "# 重建\n\n網站重建（規範/網站重建.md）的擷取資料：每個站台一個資料夾，內含 pages.json（擷取清單）與 _擷取/（版面原始資料）。\n"
            "由 scripts/rebuild.py 產生與維護，不要手改；不放進 index.html。瀏覽器登入狀態存在專案外，不在這裡。\n", encoding="utf-8")
        r = run_py(["scripts/rebuild.py", "--doctor"], cwd=project)
        print("  rebuild.py --doctor：" + " ／ ".join((r.stdout + r.stderr).strip().splitlines()[:2]))
        print("下一步｜網站重建：執行 scripts/rebuild.py add <站台> <測試站網址> --region <區域>（需要登入加 --login），"
              "再依 規範/網站重建.md 第 4 節 crawl → 確認題 → plan → 起稿 → build。只讀使用者提供的網址（建議測試站；看不出是測試站時 add 會先提醒風險，使用者確認才加 --production-ok）。")
    elif ok and a.refs:
        print("下一步｜資料起稿：請使用者把現有資料放進 參考資料/（或告訴你資料在哪個資料夾），說「放好了」之後執行 "
              "scripts/refs.py（資料在專案外時加 --from \"<資料夾>\"），讀完資料、填好 參考資料/_資料摘要.md，"
              "再依 規範/新專案_全自動.md「資料起稿」問確認題。放好之前不要開始提問。")
    elif ok:
        print("下一步｜若還沒問過使用者，先問要用「全自動」「資料起稿」或「階段式」（規範/新專案.md 第 2 步），選定前不要開始任何訪談；"
              "全自動：一次問完最多 10 題後執行 scripts/draft_apply.py；資料起稿：執行 scripts/refs.py --init 請使用者放資料；"
              "階段式：從第 1 階段開始。")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
