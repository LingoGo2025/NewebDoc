#!/usr/bin/env python3
"""全自動起稿：依一份起稿描述（JSON）一次產生整個新專案的初稿。

用法：
  python3 scripts/draft_apply.py --example           # 印出描述範例（給 AI 參考格式）
  python3 scripts/draft_apply.py <描述.json> --check  # 只檢查描述與品質提醒，不寫檔
  python3 scripts/draft_apply.py <描述.json> --accept-warnings  # 有品質提醒仍寫入（須向使用者說明原因）
  python3 scripts/draft_apply.py <描述.json>          # 寫入（只用於剛建立、尚無頁面的專案）
  python3 scripts/draft_apply.py <描述.json> --screens A03,B05   # 檢查後重畫指定頁面（或 all；只用於未手動調整的初稿）

會做的事：
  1. 改寫 project.json（區域、ID、配色、各區版型）、網站地圖.md（區域、節點、按鈕、共用選單）、
     專案規則.md、規格（使用者、外部系統、業務模組、共用服務、流程參與者、全站共用規則預設值、
     API、各頁段落（SA 規格只列本頁待確認）、跨頁流程、尚待確認、舊系統移轉與相關法規）、architecture/ 兩張架構圖、
     flows/ 流程原稿、index.html 首頁副標與選填兩區
  2. 每頁以 mockup.py 產生 SVG 初稿（依頁面 kind 組合元件，或用描述裡的 blocks）
  3. 依序執行 sync_screen_text、index_build、flow_sync、本機 plantuml、dev_notes、svg_bundle、inventory、check

資料起稿（使用者先放參考資料）時，描述另寫 refs（讀過的檔案）與各項的出處：answers 第三欄、rules 的 source、
頁面與 pending 的 source、benchmark 的 source；寫進規格「規格範圍 › 參考資料」與各頁開發說明【依據資料】。

AI 推測的內容一律標「〔AI 起稿・第 n 階段：待審閱〕」，審閱確認後由 AI 刪除標記；interview_status.py
把這些階段列為「待審閱」。API 欄位、金流、商業政策只列「待確認」，不寫具體內容；法規寫法規初查結果
（regulations 寫 "auto" 時依內建法規庫比對產生，含可行性初判；也可以寫 law_apply.py 格式的清單，見 規範/regulations.md）。
"""
from __future__ import annotations

import colorsys
import datetime
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import law_apply
from draft_core import *  # noqa: F401,F403
from draft_screens import *  # noqa: F401,F403
from draft_write import *  # noqa: F401,F403
from draft_quality import *  # noqa: F401,F403


def draw_screens(pages: list[dict]) -> bool:
    """以 mockup.py 產生頁面 SVG；彙整截斷等提醒。"""
    ok, notes, n_mobile = True, [], 0
    with tempfile.TemporaryDirectory() as tmp:
        for p in pages:
            for folder in (ROOT / "screens", ROOT / "screens" / "mobile"):
                for old in folder.glob(f"{p['id']}_*.svg"):
                    if old.name != f"{p['id']}_{p['name']}.svg" or (folder.name == "mobile" and not page_mobile(p)):
                        old.unlink()
            jp = Path(tmp) / f"{p['id']}.json"
            jp.write_text(json.dumps(mockup_desc(p), ensure_ascii=False), encoding="utf-8")
            variants = [([], "")] + ([(["--mobile"], "手機版")] if page_mobile(p) else [])
            for extra, label in variants:
                r = subprocess.run([sys.executable, "scripts/mockup.py", str(jp), "--force", *extra], cwd=ROOT,
                                   capture_output=True, text=True, encoding="utf-8", errors="replace")
                n_mobile += bool(extra)
                if r.returncode != 0:
                    ok = False
                    print(f"  mockup {p['id']}{label}：失敗\n" + (r.stdout + r.stderr)[-600:])
                cut = [ln for ln in r.stdout.splitlines() if "截斷" in ln]
                if cut:
                    notes.append(f"{p['id']}{label}（{len(cut)} 處，例如{cut[0].split('：', 1)[-1]}）")
    print(f"  mockup.py：已產生 {len(pages)} 張頁面 SVG" + (f"，另有 {n_mobile} 張手機版（screens/mobile/）" if n_mobile else ""))
    if notes:
        print("  文字被截斷（縮短文字或調整欄寬）：" + "、".join(notes[:10]))
    return ok


def regenerate_screens(dr: Draft, which: str) -> int:
    """檢查後重畫：只重產指定頁面的 SVG（尚未手動調整過的初稿），再同步畫面文字與首頁資料。"""
    if not which:
        print("用法：draft_apply.py <描述.json> --screens A03,B05（或 all）")
        return 2
    ids = [p["id"] for p in dr.pages] if which == "all" else [x.strip() for x in which.split(",") if x.strip()]
    pages = [dr.page_by_id[i] for i in ids if i in dr.page_by_id]
    unknown = [i for i in ids if i not in dr.page_by_id]
    if unknown:
        print("找不到頁面：" + "、".join(unknown))
        return 1
    if not (ROOT / "screens").exists() or not list((ROOT / "screens").glob("*.svg")):
        print("停止｜專案還沒有起稿；--screens 只用於起稿後重畫")
        return 1
    ok = draw_screens(pages)
    ok &= run(["scripts/sync_screen_text.py", *ids], "sync_screen_text.py")
    for tool in ("svg_bundle.py", "inventory.py", "conflicts.py", "versions.py", "check.py"):
        ok &= run([f"scripts/{tool}"], tool)
    return 0 if ok else 1


def nested_project() -> Path | None:
    """專案位在另一個畫面規格專案裡面時，回傳外層專案路徑。"""
    for parent in ROOT.parents:
        if (parent / "project.json").exists() and (parent / "規範").is_dir():
            return parent
    return None


def main() -> int:
    args = sys.argv[1:]
    if "--example" in args:
        print(json.dumps(EXAMPLE, ensure_ascii=False, indent=2))
        return 0
    skip = {args.index("--screens") + 1} if "--screens" in args else set()   # --screens 的頁面清單不是檔案
    files = [a for i, a in enumerate(args) if not a.startswith("--") and i not in skip]
    if len(files) != 1:
        print(__doc__)
        return 2
    d = load(Path(files[0]))
    resolve_laws(d)
    errs = validate(d)
    if errs:
        print("描述有問題，未寫入：")
        print("\n".join(f"  - {e}" for e in errs))
        return 1
    dr = Draft(d)
    print(f"描述 OK｜{len(dr.regions)} 區、{len(dr.pages)} 頁、{len(dr.apis)} 支 API、{len(dr.flows)} 條流程、"
          f"{len(module_list(dr))} 個業務模組")
    warns = quality(dr)
    w2, h2 = quality_flow(dr)
    w3, h3 = quality_screens(dr)
    w4, h4 = quality_refs(dr)
    warns += w2 + w3 + w4
    hints = h2 + h3 + h4
    if warns:
        print(f"品質提醒（{len(warns)} 項，依 規範/新專案_全自動.md「完整度清單」補強描述後再檢查）：")
        print("\n".join(f"  - {x}" for x in warns))
    if hints:
        print(f"建議（{len(hints)} 項，不擋寫入）：")
        print("\n".join(f"  - {x}" for x in hints))
    outer = nested_project()
    if outer:
        print(f"停止｜這個專案位在另一個畫面規格專案（{outer}）裡面；請把專案建在其他資料夾")
        return 1
    if "--check" in args:
        return 0
    if "--screens" in args:
        return regenerate_screens(dr, args[args.index("--screens") + 1] if len(args) > args.index("--screens") + 1 else "")
    if warns and "--accept-warnings" not in args:
        print("停止｜還有品質提醒，未寫入。補強描述後再試；確定要保留（例如使用者選了精簡）才加 --accept-warnings，並向使用者說明原因")
        return 1
    if list((ROOT / "screens").glob("*.svg")) and "--force" not in args:
        print("停止｜專案已有頁面示意圖；起稿只用於剛建立的專案（既有專案請依 規範/修改專案.md 修改）")
        return 1
    name = json.loads(read(ROOT / "project.json")).get("name", "")
    apply_project(dr)
    apply_sitemap(dr)
    apply_rules(dr)
    apply_hero(dr)
    apply_summary_card(dr)
    legend = apply_architecture(dr, name)
    cats = apply_flows(dr)
    apply_spec(dr, legend, cats)
    apply_optional(dr)
    draft_copy = ROOT / "screens" / "desc" / "_起稿描述.json"   # 保存整份起稿描述（之後審閱、SA 起稿、回歸評測會用到）
    draft_copy.parent.mkdir(parents=True, exist_ok=True)
    draft_copy.write_text(Path(files[0]).read_text(encoding="utf-8"), encoding="utf-8")
    print("已寫入｜project.json、網站地圖.md、專案規則.md、規格、architecture/、flows/、screens/desc/_起稿描述.json")
    ok = draw_screens(dr.pages)
    if dr.pages:
        ok &= run(["scripts/sync_screen_text.py", *[p["id"] for p in dr.pages]], "sync_screen_text.py")
    ok &= run(["scripts/index_build.py"], "index_build.py")
    ok &= run(["scripts/flow_sync.py"], "flow_sync.py")
    puml = find_plantuml()
    targets = [str(p) for p in sorted((ROOT / "flows").glob("*.puml")) + sorted((ROOT / "architecture").glob("*.puml"))]
    if puml:
        r = subprocess.run([puml, "-tsvg", *targets], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print("  plantuml：" + ("已渲染流程與架構圖" if r.returncode == 0 else "渲染失敗 " + (r.stdout + r.stderr)[-400:]))
        ok &= r.returncode == 0
    else:
        print("  plantuml：找不到本機 plantuml，流程與架構圖 SVG 未產生（執行安裝腳本後再跑 plantuml -tsvg flows/*.puml architecture/*.puml）")
        ok = False
    for tool in ("ai_entry.py", "dev_notes.py", "svg_bundle.py", "inventory.py", "conflicts.py", "versions.py", "check.py"):
        ok &= run([f"scripts/{tool}"], tool)
    print("起稿完成｜下一步：python3 scripts/preview.py --lint 檢查 SVG 語法與畫面文字（不做目視檢查，除非使用者要求），"
          "有問題改描述後用 --screens 重畫，再請使用者打開 index.html。"
          if ok else "起稿有錯誤，見上方訊息")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
