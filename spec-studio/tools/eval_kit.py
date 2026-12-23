#!/usr/bin/env python3
"""工具組回歸評測：在暫存資料夾用固定題材從頭跑一遍「建立專案 → 全自動起稿 → 系統層 → SA 起稿 → 決策 → 驗收劇本 → 匯出 → SD」，
另跑一次資料起稿（--refs → refs.py 擷取 → 摘要檢查 → 出處寫入），逐步檢查結果，確認改了引擎或範本後整條路線還走得通。不需要 AI、不連網、不改任何專案。

用法：
  python3 tools/eval_kit.py                   # 用 evals/ 裡的所有 fixture_*.json
  python3 tools/eval_kit.py evals/fixture_電子發票.json --keep   # 指定題材；--keep 保留暫存專案（印出路徑）
  python3 tools/eval_kit.py --upgrade "<專案資料夾>"   # 既有專案升級測試：複製到暫存資料夾、用目前工具組升級、跑 check.py（原專案不動）

每一步印「通過／失敗／略過」，最後一行是總結；有失敗時結束代碼為 1。發版前由 tools/release_kit.py 呼叫（上傳 GitHub 之前）。
AI 本身的表現（提問品質、推測界線、設計提醒）另依 evals/README.md 的人工評測流程。
"""
from __future__ import annotations

import datetime
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _kit import APP_FILES, KIT, PY_ENV, locate, run_py, workspace_name  # noqa: E402

RESULTS: list[tuple[str, str, str]] = []


def layout_ok(outer: Path) -> bool:
    """新結構：外層看得到的只有「開啟設計文件」與工作區（以「.」開頭的不算）。"""
    seen = {p.name for p in outer.iterdir() if not p.name.startswith(".")}
    _, work, layout = locate(outer)
    if layout != "new" or seen != {*APP_FILES, work.name}:
        return False
    name = json.loads((work / "project.json").read_text(encoding="utf-8"))["name"]
    return work.name == workspace_name(name)


def record(step: str, ok: bool | None, note: str = "") -> bool:
    RESULTS.append((step, "通過" if ok else ("略過" if ok is None else "失敗"), note))
    print(f"  {'✓' if ok else ('-' if ok is None else '✗')} {step}" + (f"｜{note}" if note else ""))
    return bool(ok)


def py(project: Path, *args: str):
    r = run_py([f"scripts/{args[0]}", *args[1:]], cwd=project)
    return r.returncode, (r.stdout + r.stderr)


def fill_test(project: Path, first: str, second: str) -> None:
    spec = project / "畫面與流程文字規格.md"
    pending = project / "assets" / "fill_pending.js"
    history_path = project / "AI處理紀錄.json"
    missing = first[:-2] + "99"
    repeated = "同文字的舊版說明"
    data = {
        first: {"before": [repeated, repeated, "舊版文案"], "notes": [repeated, "新版文案", "新增提醒"],
                "from": [repeated, "舊版文案", None], "fromIndex": [1, 2, None]},
        second: {"before": ["編輯時的說明"], "notes": ["未併入的第二頁說明"], "from": ["編輯時的說明"]},
        "流程:eval": {"before": [], "notes": ["新增流程補充"], "from": [None]},
        missing: {"before": [], "notes": ["缺頁補充"]},
    }

    def save_pending(notes: dict) -> None:
        pending.write_text("window.FILL_PENDING=" + json.dumps({"notes": notes}, ensure_ascii=False) + ";\n", encoding="utf-8")

    legacy = project / "設計者補充.md"
    legacy.write_text("### 區塊:eval-legacy｜舊補充\n- 設計者補充：\n  - 保留舊意見\n"
                      "    - AI 已處理（2026-12-18）：仍然適用\n", encoding="utf-8")
    code, _ = py(project, "dev_notes.py")
    if not record("既有 AI 回覆取得固定編號", code == 0 and history_path.exists()
                  and "[AI-0000-01]：仍然適用" in legacy.read_text(encoding="utf-8")):
        return
    py(project, "fill_apply.py", "--start-round", "既有補充", "--targets", first)
    save_pending({first: {"before": [], "notes": data[first]["before"]}})
    _, seeded = py(project, "fill_apply.py")
    removed_reply, _ = py(project, "fill_apply.py", "--reply", first, "1", "已處理", "已更新示意圖")
    retained_reply, _ = py(project, "fill_apply.py", "--reply", first, "2", "已處理", "另一筆同文字補充的回覆")
    if "已併入 1 處" not in seeded or removed_reply or retained_reply:
        record("建立既有設計者補充供對帳", False, seeded.strip())
        return
    py(project, "fill_apply.py", "--finish-round", "已更新示意圖及核對另一筆舊說明")
    with_notes = spec.read_text(encoding="utf-8")
    save_pending(data)
    start, opened = py(project, "fill_apply.py", "--start-round", "跨頁意見", "--all")
    again, resumed = py(project, "fill_apply.py", "--start-round")
    record("同一批交辦可以接續同一輪", start == again == 0 and "AI-0002" in opened and "AI-0002" in resumed)
    code, out = py(project, "fill_apply.py", "--dry-run")
    journal = project / "設計者補充刪除紀錄.json"
    record("設計者補充第一次對帳", code == 0 and "新增 3 條、修改 2 條、刪除 1 條、併入失敗 2 處" in out
           and spec.read_text(encoding="utf-8") == with_notes and not journal.exists(),
           next((line for line in out.splitlines() if line.startswith("差異")), out.strip()))
    _, out = py(project, "fill_apply.py")
    status, todo = py(project, "fill_apply.py", "--check")
    saved = json.loads(pending.read_text(encoding="utf-8").split("window.FILL_PENDING=", 1)[1].rstrip(";\n"))["notes"]
    record("設計者補充保留刪除舊回覆及併入失敗", "已併入 2 處" in out and status == 1 and saved == {second: data[second], missing: data[missing]}
           and all(value in todo for value in ("未回填 3 條", "刪除待核對 1 條", "併入失敗 2 處", "DEL-001", "已更新示意圖", "缺頁補充", "編輯時的說明"))
           and "另一筆同文字補充的回覆" in spec.read_text(encoding="utf-8"))
    _, out = py(project, "check.py")
    record("一致性檢查提示補充尚未對帳", "[設計者補充] 未回填 3 條" in out)
    replies = [(first, "2", "已處理", "已核對新版文案"), (first, "3", "待確認", "這條提醒是否全站共用？"),
               ("流程:eval", "1", "不處理", "現有流程已涵蓋"), ("DEL-001", "已處理", "已核對撤回範圍")]
    replied = [py(project, "fill_apply.py", "--reply", *reply)[0] for reply in replies]
    status, todo = py(project, "fill_apply.py", "--check")
    record("已回填仍追蹤併入失敗", not any(replied) and status == 1 and "未回填 0 條" in todo and "併入失敗 2 處" in todo)
    save_pending({})  # 模擬設計者確認後，撤回兩個無法併入的暫存項目
    status, todo = py(project, "fill_apply.py", "--check")
    history = json.loads(journal.read_text(encoding="utf-8")) if journal.exists() else []
    record("設計者補充第二次對帳", status == 0 and "已回填待確認 1 條" in todo and "這條提醒是否全站共用？" in todo
           and len(history) == 1 and history[0].get("reply", [None])[0] == "已處理")
    _, ended = py(project, "fill_apply.py", "--finish-round", "首頁已更新，等使用者決定是否全站共用")
    round_two = json.loads(history_path.read_text(encoding="utf-8"))["rounds"][-1]
    question = next((row for row in round_two["entries"] if row.get("state") == "待確認"), {})
    failures = [row for row in round_two["entries"] if row["kind"] == "併入失敗"]
    record("結束輪次仍保留刪除與併入失敗的歷史", "AI-0002" in ended and bool(round_two.get("closed"))
           and {row["target"] for row in failures} == {second, missing}
           and any(row["kind"] == "刪除" and row["previous"].startswith("AI-0001-") for row in round_two["entries"]))
    current = data[first]["notes"]
    answer = current[-1] + "（回答：全站共用）"
    save_pending({first: {"before": current, "notes": [*current[:-1], answer], "from": current}})
    py(project, "fill_apply.py", "--start-round", "設計者答覆", "--targets", first)
    py(project, "fill_apply.py")
    py(project, "fill_apply.py", "--reply", first, "3", "已處理", "已同步全站用語")
    py(project, "fill_apply.py", "--finish-round", "各頁共用提醒已同步")
    py(project, "dev_notes.py")
    rounds = json.loads(history_path.read_text(encoding="utf-8"))["rounds"]
    result = next((row for row in rounds[-1]["entries"] if row["kind"] == "回覆"), {})
    bundle = (project / "assets" / "dev_notes.js").read_text(encoding="utf-8")
    record("下一輪回覆可回查舊問題，燈箱帶最新編號", rounds[-1]["id"] == "AI-0003" and bool(result and question)
           and result.get("previous") == question.get("id") and result["id"] in bundle and question in rounds[-2]["entries"])

    current = [*current[:-1], answer]
    outside = {second: {"before": [], "notes": ["下一輪的頁面補充"], "from": [None], "at": "驗證用"},
               "流程:eval-next": {"before": [], "notes": ["下一輪的流程補充"], "fromIndex": [None]}}
    picked = {"before": current, "notes": [*current, "僅處理這一頁"], "from": [*current, None]}
    save_pending({first: picked, **outside})
    before = pending.read_bytes()
    code, preview = py(project, "fill_apply.py", "--dry-run", "--targets", first)
    no_scope, _ = py(project, "fill_apply.py")
    record("未鎖定時只能預覽，指定頁面預覽不讀出其他意見", code == 0 and no_scope == 2 and pending.read_bytes() == before
           and "僅處理這一頁" in preview and "下一輪的頁面補充" not in preview and "下一輪的流程補充" not in preview)
    started, _ = py(project, "fill_apply.py", "--start-round", "只處理一頁", "--targets", first)
    changed_scope, _ = py(project, "fill_apply.py", "--start-round", "--targets", second)
    foreign_preview, _ = py(project, "fill_apply.py", "--dry-run", "--targets", second)
    foreign_reply, _ = py(project, "fill_apply.py", "--reply", second, "1", "已處理", "這條不得回填")
    record("活動輪次拒絕更換範圍、越界預覽與回填", started == 0 and changed_scope == foreign_preview == foreign_reply == 2
           and pending.read_bytes() == before)

    # 外部檔案的範圍外衝突不影響本輪，也不可覆蓋原專案暫存。
    external = project.parent / "外部補充.json"
    external.write_text(json.dumps({"notes": {first: picked, second: {"before": [], "notes": ["其他來源的第二頁"]}}},
                                   ensure_ascii=False), encoding="utf-8")
    external_before = external.read_bytes()
    status, merged = py(project, "fill_apply.py", str(external))
    remaining = json.loads(pending.read_text(encoding="utf-8").split("window.FILL_PENDING=", 1)[1].rstrip(";\n"))["notes"]
    record("指定頁面併入後，其他頁面、流程和外部檔案原樣保留", status == 0 and "已併入 1 處" in merged
           and remaining == outside and external.read_bytes() == external_before
           and "下一輪的頁面補充" not in spec.read_text(encoding="utf-8"))
    within_reply, _ = py(project, "fill_apply.py", "--reply", first, str(len(current) + 1), "已處理", "只更新指定頁面")
    within_check, scoped = py(project, "fill_apply.py", "--check")
    global_check, global_audit = py(project, "fill_apply.py", "--check", "--all")
    finished, _ = py(project, "fill_apply.py", "--finish-round", "只更新指定頁面")
    scoped_round = json.loads(history_path.read_text(encoding="utf-8"))["rounds"][-1]
    record("收尾只對帳本輪，另外可查全案待辦", within_reply == within_check == finished == 0 and global_check == 1
           and "範圍外待併入｜2 處" in scoped and "下一輪的頁面補充" not in scoped
           and "下一輪的頁面補充" in global_audit and scoped_round["targets"] == [first]
           and all(key["target"] == first for key in scoped_round["entries"]) and not any(scoped_round["counts"].values()))

    py(project, "fill_apply.py", "--start-round", "下一頁", "--targets", second)
    journal_before = journal.read_bytes()
    deleted_reply, _ = py(project, "fill_apply.py", "--reply", "DEL-001", "已處理", "不得覆蓋另一頁的刪除結果")
    record("刪除編號按原對象拒絕越界回填", deleted_reply == 2 and journal_before == journal.read_bytes())
    py(project, "fill_apply.py", "--finish-round", "待下一次再處理")


def proposal_test(project: Path, page: str) -> None:
    sources = [project / name for name in ("畫面與流程文字規格.md", "AI處理紀錄.json", "assets/fill_pending.js")]
    original = [path.read_bytes() if path.exists() else None for path in sources]
    screen = next((project / "screens").glob(f"{page}_*.svg"))
    screen_original = screen.read_bytes()
    code, out = py(project, "propose.py", "note", page, "待審閱的新建議")
    preview, diff = py(project, "fill_apply.py", "--dry-run", "--targets", page)
    path = project / "assets/ai_note_proposals.js"
    notes = json.loads(path.read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\n")) if path.exists() else {}
    record("AI 代填補充先等待審閱", code == preview == 0 and "AI 代填・待審閱" in out
           and notes.get(page, [{}])[0].get("text") == "待審閱的新建議" and "待審閱的新建議" not in diff)

    code, out = py(project, "propose.py", "design", page, str(screen), "--title", "排版提案")
    folder = project / "assets" / ".designs" / page
    staged = list((folder / ".ai_proposals").glob("*.json"))
    draft = json.loads(staged[0].read_text(encoding="utf-8")) if len(staged) == 1 else {}
    image = folder / (str(draft.get("id")) + ".svg")
    record("AI 代填設計稿保留正式規格、示意圖與處理輪次", code == 0 and "AI 代填・待審閱" in out
           and draft.get("title") == "排版提案" and not draft.get("target") and image.exists()
           and image.read_bytes() == screen_original == screen.read_bytes()
           and original == [path.read_bytes() if path.exists() else None for path in sources])


def page_summary_test(project: Path, first: str, second: str) -> None:
    spec = project / "畫面與流程文字規格.md"
    pending = project / "assets/fill_pending.js"
    proposals = project / "assets/ai_note_proposals.js"
    designs = project / "assets" / ".designs" / first
    stage = next((designs / ".ai_proposals").glob("*.json"))
    note_id = json.loads(proposals.read_text(encoding="utf-8").split("=", 1)[1].rstrip(";\n"))[first][0]["id"]
    source = spec.read_text(encoding="utf-8")
    decision = f"| D-990 | 決策原文測試文字 | 業務規則 | — | {first} | 待確認 | — |"
    question = "| Q990 | 單頁問題原文測試文字 | — |"
    source = re.sub(r"^(## 尚待確認[^\n]*)\n", rf"\1\n\n{decision}\n", source, count=1, flags=re.M)
    start = source.index(f"### {first}｜")
    heading = "#### 摘要｜本頁待確認\n"
    start = source.index(heading, start) + len(heading)
    source = source[:start] + question + "\n" + source[start:]
    spec.write_text(source, encoding="utf-8")
    decision_line, question_line = (source.splitlines().index(line) + 1 for line in (decision, question))

    paths = [spec, pending, proposals, stage, project / "AI處理紀錄.json", project / "設計者補充刪除紀錄.json"]
    before = [path.read_bytes() for path in paths]
    code, out = py(project, "page_summary.py", first.lower(), first)
    record("頁面摘要只列狀態、D／Q 正確行號與原文索引，查詢唯讀",
           code == 0 and out.count(f"{first}｜") == 1 and all(s in out for s in (
               f"D-990@L{decision_line}", f"Q990@L{question_line}", "已處理", "DEL-001",
               f"ai_note_proposals.js#{first}/{note_id}", f".ai_proposals/{stage.name}", f"{stage.stem}.svg"))
           and not any(s in out for s in ("待審閱的新建議", "排版提案", "新版文案", "決策原文測試文字", "單頁問題原文測試文字",
                                          f"#notes/{second}"))
           and before == [path.read_bytes() for path in paths] and not (designs / "index.json").exists(), out.strip() if code else "")

    data = json.loads(pending.read_text(encoding="utf-8").split("window.FILL_PENDING=", 1)[1].rstrip(";\n"))
    data["proposalReviews"] = {note_id: "略過"}
    data["notes"][second]["before"] = ["編輯時的不同版本"]
    pending.write_text("window.FILL_PENDING=" + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    draft = json.loads(stage.read_text(encoding="utf-8"))
    draft.update(origin="ai", reviewed=True, reply="設計稿回覆原文測試文字")
    (designs / "index.json").write_text(json.dumps([draft], ensure_ascii=False), encoding="utf-8")
    code, out = py(project, "page_summary.py", first, second, "INVALID")
    record("頁面摘要區分併入失敗、已審閱與缺頁",
           code == 1 and f"併入失敗" in out and f"#notes/{second}" in out and "找不到頁面 INVALID" in out
           and f"AI 代填・已審閱／AI 已回覆 @{designs.relative_to(project)}/index.json#{stage.stem}" in out
           and "ai_note_proposals.js" not in out and stage.name not in out and draft["reply"] not in out)


def fill_system(project: Path) -> None:
    """用起稿結果組一份最小但一致的系統層規格（試做），供後續步驟使用。"""
    spec = project / "畫面與流程文字規格.md"
    text = spec.read_text(encoding="utf-8")
    mods = re.findall(r"^\| ([^|]+) \| ((?:[A-Z]+\d{2}[ 、]*)+) \|$", text.split("#### 業務模組", 1)[1].split("#### 共用服務", 1)[0], re.M)
    users = re.findall(r"^\| ([^|]+) \| [^|]+ \| [^|]* \|$", text.split("#### 使用者", 1)[1].split("#### ", 1)[0], re.M)
    roles = [u.strip() for u in users if u.strip() not in ("使用者", "---")]
    objs = ["| 編號 | 業務物件 | 說明 | 主要資料 | 關聯 | 建立與維護頁面 | 保存期限 |", "|---|---|---|---|---|---|---|"]
    states = ["| 業務物件 | 狀態 | 進入條件 | 可執行的動作（角色） | 可轉到 |", "|---|---|---|---|---|"]
    for i, (m, ids) in enumerate(mods, 1):
        name = f"{m.strip()}紀錄"
        objs.append(f"| OBJ-{i:02d} | {name} | 評測用 | 編號、內容 | — | {ids.strip()} | 待確認 |")
        states += [f"| {name} | 已送出 | 送出 | — | 已完成 |", f"| {name} | 已完成 | 處理完成 | — | 結束 |"]
    perm = ["| 功能 | 涵蓋頁面 | " + " | ".join(roles) + " |", "|" + "---|" * (2 + len(roles))]
    perm += [f"| {m.strip()} | {ids.strip()} | " + " | ".join("檢視" for _ in roles) + " |" for m, ids in mods]
    first = re.search(r"^### ([A-Z]+\d{2})｜", text, re.M).group(1)
    body = "\n".join(["**系統層規格（試做）**", "", "> 評測用。", "", "#### 業務物件", "", *objs, "", "#### 狀態與生命週期", "", *states, "",
                      "#### 角色權限", "", *perm, "", "#### 通知", "",
                      "| 編號 | 觸發時機 | 通知對象 | 管道 | 內容重點 | 相關頁面／流程 |", "|---|---|---|---|---|---|",
                      f"| NT-01 | 送出成功 | 使用者 | Email | 編號 | {first} |", "", "#### 排程與批次作業", "", "- 本案沒有排程作業（評測）。", "",
                      "#### 使用量與服務水準", "", "| 項目 | 答案 | 說明 |", "|---|---|---|", "| 帳號規模 | 待確認 | |", ""])
    start = text.index("**系統層規格（待補）**")
    end = text.index("\n## ", start)
    spec.write_text(text[:start] + body + text[end:], encoding="utf-8")


def run_fixture(fixture: Path, keep: bool) -> None:
    print(f"\n# 題材：{fixture.name}")
    d = json.loads(fixture.read_text(encoding="utf-8"))
    pages = [p["id"] for r in d.get("regions", []) for n in r.get("nodes", []) for p in n.get("pages", [])]
    tmp = Path(tempfile.mkdtemp(prefix="spec-eval-"))
    project = tmp / "專案"
    try:
        r = run_py([str(KIT / "tools" / "init_project.py"), str(project), "--name", "評測專案"])
        if not record("建立空白專案", r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[-1] if r.stdout else ""):
            return
        if not record("新專案結構（外層只有開啟設計文件與工作區）", layout_ok(project)):
            return
        project = locate(project)[1]
        code, out = py(project, "draft_apply.py", str(fixture), "--accept-warnings")
        no_puml = "找不到本機 plantuml" in out
        record("全自動起稿", code == 0 or no_puml, "沒有 plantuml，流程圖未渲染" if no_puml else "")
        spec = (project / "畫面與流程文字規格.md").read_text(encoding="utf-8")
        record("系統層規格初版待補", "**系統層規格（待補）**" in spec)
        pending = len(re.findall(r"\*\*SA 規格（待補）\*\*", spec))
        record("每頁 SA 初版待補", pending == len(pages), f"{pending}/{len(pages)} 頁")
        drows = len(re.findall(r"^\| D-\d{3} \|", spec, re.M))
        record("待確認寫成決策清單", drows == len(d.get("pending", [])), f"{drows} 項")
        descs = [p for p in pages if (project / "screens" / "desc" / f"{p}.json").exists()]
        record("保存頁面描述與起稿描述", len(descs) == len(pages) and (project / "screens/desc/_起稿描述.json").exists(),
               f"{len(descs)}/{len(pages)} 頁")
        code, out = py(project, "preview.py", "--lint")
        record("SVG 語法與畫面文字", code == 0, out.strip().splitlines()[-1] if out.strip() else "")
        code, out = py(project, "next.py")
        record("next.py 下一步指引", code == 0 and "任務" in out)
        code, out = py(project, "sync.py")
        record("sync.py 一鍵同步（0 錯誤）", code == 0 or no_puml, out.strip().splitlines()[-1] if out.strip() else "")
        code, out = py(project, "sa_draft.py", "--all", "--write")
        record("系統層待補時 SA 起稿會停止", code == 1 and "系統層" in out)
        code, out = py(project, "system_context.py")
        record("system_context.py 素材", code == 0 and "權限表骨架" in out)
        fill_system(project)
        code, out = py(project, "check.py")
        bad = [ln for ln in out.splitlines() if "[系統層]" in ln]
        record("系統層規格格式與交叉檢查", not bad, bad[0] if bad else "")
        code, out = py(project, "sa_draft.py", "--all", "--write")
        record("SA 批次起稿", code == 0 and "已起稿" in out, out.strip().splitlines()[0] if out.strip() else "")
        code, out = py(project, "sa_draft.py", "--all", "--review")
        record("SA 摘要審閱表", code == 0 and "摘要審閱" in out)
        code, out = py(project, "decisions.py", "--add", "評測用決策：每月上限", "--category", "費率金額", "--impact", pages[0])
        did = re.search(r"D-\d{3}", out)
        ans = tmp / "ans.json"
        ans.write_text(json.dumps({did.group(): "評測答案"} if did else {}, ensure_ascii=False), encoding="utf-8")
        code2, out2 = py(project, "decisions.py", "--apply", str(ans))
        spec = (project / "畫面與流程文字規格.md").read_text(encoding="utf-8")
        record("決策清單新增與回填", bool(did) and code2 == 0 and re.search(rf"^\| {did.group()} \|.*\| 已決定 \|", spec, re.M) is not None)
        code, out = py(project, "decisions.py", "--ask")
        record("決策一次問完的題目", code == 0 and "回答方式" in out)
        card = {"name": "評測用作業規範", "kind": "作業規範", "group": "本案", "authority": "評測", "source": "評測用（不連網）",
                "tags": ["個資收集"], "gate": ["申辦"], "when": "評測", "requirements": [
                    {"id": "EVAL-01", "articles": "第 1 點", "summary": "評測用要求", "tags": ["個資收集"], "scope": "project",
                     "trigger": ["申辦"], "evidence": ["評測不存在的字"]}],
                "feasibility": {"verdict": "可行", "reason": "評測"}}
        cf = tmp / "law.json"
        cf.write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")
        code, out = py(project, "law_add.py", "add", str(cf))
        code2, out2 = py(project, "law_match.py", "--list")
        record("本案法規庫加入卡片並一起比對", code == 0 and "本案｜本案｜評測用作業規範" in out2, out.strip().splitlines()[0] if out.strip() else "")
        code, out = py(project, "law_match.py", "--recheck", pages[0])
        record("功能變更法規重查", code == 0 and "建議：" in out, [ln for ln in out.splitlines() if ln.startswith("建議")][0][:40] if "建議：" in out else "")
        code, out = py(project, "uat.py")
        record("情境驗收劇本", code == 0 and (project / "驗收劇本.md").exists() and "情境 1" in (project / "驗收劇本.md").read_text(encoding="utf-8"))
        code, out = py(project, "export_sa.py")
        data = json.loads((project / "export" / "sa.json").read_text(encoding="utf-8")) if code == 0 else {}
        acs = [k for k in data.get("trace", {}) if re.match(r"^[A-Z]+\d{2}-AC\d+$", k)]
        record("匯出 sa.json 與追溯編號", code == 0 and len(data.get("pages", [])) == len(pages) and acs, f"追溯編號 {len(data.get('trace', {}))} 個")
        code, out = py(project, "sd_init.py")
        sd = sorted(p.name for p in (project / "SD").glob("*.md")) if (project / "SD").exists() else []
        record("SD 骨架十一份", code == 0 and len(sd) == 11, f"{len(sd)} 份")
        code, out = py(project, "sync.py")
        errs = [ln for ln in out.splitlines() if ln.strip().startswith("✗") and "plantuml" not in ln]
        record("最後檢查 0 錯誤", not errs or no_puml, errs[0].strip() if errs else (out.strip().splitlines()[-1].strip() if out.strip() else ""))
        version_test(project, pages[0], pages[1])
        downgrade_test(project)
        fill_test(project, pages[0], pages[1])
        proposal_test(project, pages[0])
        page_summary_test(project, pages[0], pages[1])
    finally:
        if keep:
            print(f"  （保留暫存專案：{project}）")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def version_test(project: Path, first: str, second: str) -> None:
    """版本差異：直接修改、同一件事併版、還原、輪次、兩位成員各改一頁、同步時編號接續、合成修改設計文件。在複本上執行，不影響其他測試。"""
    copy = project.parent / "版本測試"
    shutil.copytree(project, copy)
    project = copy
    spec = project / "畫面與流程文字規格.md"
    home = project / "export" / "版本"

    def edit(work: Path, page: str, old: str, new: str, log: str = "") -> None:
        path = work / spec.name
        text = path.read_text(encoding="utf-8")
        i = text.index(f"\n### {page}｜")
        text = text[:i] + text[i:].replace("目前說明：" + old, "目前說明：" + new, 1)
        if log:
            text = text.replace("## 更新紀錄\n", f"## 更新紀錄\n\n- 2026-01-02：{log}\n", 1)
        path.write_text(text, encoding="utf-8")

    def versions(work: Path = project) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((work / "export" / "版本").glob("V*/version.json"))]

    def about(page: str) -> str:
        text = spec.read_text(encoding="utf-8")
        return re.search(r"^- 目前說明：(.+)$", text[text.index(f"\n### {page}｜"):], re.M).group(1)

    py(project, "versions.py", "save", "前面步驟的修改")
    before = {v["id"] for v in versions()}
    new = lambda work=project: [v for v in versions(work) if v["id"] not in before]   # noqa: E731
    one, two = about(first), about(second)
    py(project, "versions.py")
    record("沒有修改時不存版", not new())
    edit(project, first, one, one + "評測新增說明。", "評測調整第一頁說明。只改文字（BR-A01-02）")
    code, out = py(project, "versions.py")
    rows = new()
    record("修改後自動存版並以更新紀錄為標題", code == 0 and len(rows) == 1 and rows[0]["title"] == "評測調整第一頁說明"
           and [c["after"] for c in rows[0]["changes"].values()] == [one + "評測新增說明。"], out.strip())
    edit(project, first, one + "評測新增說明。", one + "評測修正說明。")
    py(project, "versions.py")
    rows = new()
    record("同一件事的後續修正併在同一版", len(rows) == 1 and [(c["before"], c["after"]) for c in rows[0]["changes"].values()] == [(one, one + "評測修正說明。")])
    svg = next((project / "screens").glob(f"{second}_*.svg"))
    drawing = svg.read_text(encoding="utf-8")
    svg.write_text(drawing.replace("</svg>", '<text x="9" y="9">評測按鈕</text></svg>'), encoding="utf-8")
    py(project, "versions.py")
    page = (home / rows[0]["id"] / "修改設計.html").read_text(encoding="utf-8")
    pair = re.findall(r'src="\.\./圖/([^"]+)"', page)
    record("示意圖留下修改前後的畫面", len(pair) == 2 and "評測按鈕" not in (home / "圖" / pair[0]).read_text(encoding="utf-8")
           and "評測按鈕" in (home / "圖" / pair[1]).read_text(encoding="utf-8"))
    record("修改設計文件的編號不在中間換行", all(f'<span class="id">{x}</span>' in page for x in (first, "BR-A01-02")) and ".id{white-space:nowrap}" in page)
    svg.write_text(drawing, encoding="utf-8")
    edit(project, first, one + "評測修正說明。", one)
    py(project, "versions.py")
    record("全部改回原樣後不留版本與圖檔", not new() and not any((home / "圖" / name).exists() for name in pair))

    # 輪次：進行中不存，收尾時一輪一版
    (project / "assets" / "fill_pending.js").write_text("window.FILL_PENDING=" + json.dumps(
        {"notes": {first: {"before": [], "notes": ["評測補充甲", "評測補充乙"], "from": [None, None]}}}, ensure_ascii=False) + ";\n", encoding="utf-8")
    code, out = py(project, "fill_apply.py", "--start-round", "評測輪次", "--targets", first)
    py(project, "fill_apply.py")
    todo = py(project, "fill_apply.py", "--todo", first)[1]
    slot = {name: (re.search(rf"#(\d+)｜[^\n]*{name}", todo) or [None, "0"])[1] for name in ("評測補充甲", "評測補充乙")}
    py(project, "fill_apply.py", "--reply", first, slot["評測補充甲"], "已處理", "評測結果甲")
    py(project, "fill_apply.py", "--reply", first, slot["評測補充乙"], "不處理", "評測原因乙")
    edit(project, first, one, one + "輪次修改。")
    py(project, "sync.py", "--generated-only")
    during = new()
    code2, out2 = py(project, "fill_apply.py", "--finish-round", "評測輪次完成")
    rows = new()
    record("輪次進行中不存版、收尾存成一版", code == code2 == 0 and not during and len(rows) == 1 and rows[0].get("round", {}).get("summary") == "評測輪次完成"
           and rows[0]["title"] == "評測輪次", (out + out2).strip().splitlines()[-1])
    doc = {ext: (home / rows[0]["id"] / f"修改設計.{ext}").read_text(encoding="utf-8") if rows else "" for ext in ("md", "html")}
    record("修改原因每條補充只列一次並附處理結果", all(doc["md"].count(x) == 1 for x in ("評測補充甲", "評測補充乙"))
           and "評測補充甲\n  - AI 已處理：評測結果甲" in doc["md"] and "評測補充乙<br>AI 不處理：評測原因乙" in doc["html"])

    # 另一位成員：沒有比較基準的電腦先讀規格就會建立；同步後兩邊各自的修改只記一次
    other = project.parent / "成員乙"
    shutil.copytree(project, other, ignore=shutil.ignore_patterns(".versions", "node_modules"))
    py(other, "section.py", second)
    edit(other, second, two, two + "成員乙的說明。", "成員乙調整第二頁說明")
    py(other, "versions.py")
    edit(project, first, one + "輪次修改。", one + "成員甲的說明。", "成員甲調整第一頁說明")
    py(project, "versions.py")
    theirs = [v for v in new(other) if v["id"] not in {x["id"] for x in new()}]
    edit(project, second, two, two + "成員乙的說明。", "成員乙調整第二頁說明")
    for v in theirs:
        shutil.copytree(other / "export" / "版本" / v["id"], home / v["id"], dirs_exist_ok=True)
    count = len(new())
    py(project, "sync.py")
    code, out = py(project, "versions.py", "--check")
    record("同步其他成員的版本後不重複記錄", len(theirs) == 1 and theirs[0]["title"] == "成員乙調整第二頁說明" and len(new()) == count == 3 and code == 0, out.strip())

    # 兩人同時新增同一個 D 編號：App 同步時把後同步的一方改接在後面，規格與版本檔一起改寫
    code, out = py(project, "decisions.py", "--add", "成員甲的決策", "--category", "其他", "--impact", first)
    number = re.search(r"D-\d{3}", out).group()
    py(project, "versions.py", "save", "成員甲新增決策")
    mine = max(new(), key=lambda v: v["created"])
    py(other, "decisions.py", "--add", "成員乙的決策", "--category", "其他", "--impact", second)
    py(other, "versions.py", "save", "成員乙新增決策")
    added = max(new(other), key=lambda v: v["created"])
    row = next(ln for ln in (other / spec.name).read_text(encoding="utf-8").splitlines() if ln.startswith(f"| {number} |"))
    for path in (spec, home / mine["id"] / "version.json"):
        path.write_text(re.sub(rf"\b{number}\b", "D-987", path.read_text(encoding="utf-8")), encoding="utf-8")
    spec.write_text(re.sub(r"^(\| D-987 \|)", lambda m: row + "\n" + m.group(1), spec.read_text(encoding="utf-8"), flags=re.M), encoding="utf-8")
    shutil.copytree(other / "export" / "版本" / added["id"], home / added["id"], dirs_exist_ok=True)
    count = len(new())
    py(project, "versions.py")
    code, out = py(project, "versions.py", "--check")
    record("同步改寫撞號的決策後不多記一版，文件跟著更新", len(new()) == count and code == 0
           and "D-987" in (home / mine["id"] / "修改設計.html").read_text(encoding="utf-8"), out.strip())

    ids = [v["id"] for v in new()]
    note = py(project, "versions.py", "note", theirs[0]["id"], second, "評測給 RD 的說明")[0] if theirs else 1
    code, out = py(project, "versions.py", "doc", *ids, "--title", "評測修改設計")
    made = sorted((project / "export" / "修改設計").glob("*/修改設計.md"))
    text = made[-1].read_text(encoding="utf-8") if made else ""
    record("多版合成修改設計文件", note == code == 0 and "評測給 RD 的說明" in text and one + "成員甲的說明。" in text and "輪次修改。" not in text.split("## 逐項修改")[-1]
           and "../圖/" not in made[-1].with_suffix(".html").read_text(encoding="utf-8"), out.strip().splitlines()[0] if out.strip() else "")
    code, out = py(project, "check.py")
    left = [ln for ln in out.splitlines() if "[版本差異]" in ln]
    record("版本差異的檢查沒有錯誤與提醒", not left, left[0] if left else "")
    shutil.rmtree(other, ignore_errors=True)
    shutil.rmtree(copy, ignore_errors=True)


def downgrade_test(project: Path) -> None:
    """GitHub 或工具組比專案舊時：不提醒更新，升級工具拒絕降版。查詢結果預先寫進假的工具組資料夾，不連網。"""
    config = project / "project.json"
    original = config.read_text(encoding="utf-8")
    fake = project.parent / "假工具組"
    fake.mkdir()
    env = {k: v for k, v in PY_ENV.items() if k != "SPEC_KIT_OFFLINE"}
    wrong = []
    try:
        for remote, local, mine, state, warned in (
                ("0.77.0", "0.65.0", "0.82.0", "最新", False), ("0.82.0", "0.65.0", "0.82.0", "有新版", True), ("0.83.0", "0.82.0", "0.82.0", "有新版", True),
                ("0.77.0", "0.82.0", "0.81.0", "可升級", True), ("0.77.0", "0.82.0", "0.82.0", "最新", False), ("0.100.0", "0.99.0", "0.99.0", "有新版", True)):
            data = json.loads(original)
            data["engine_version"], data["kit"] = mine, {"path": str(fake)}
            config.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            (fake / "VERSION").write_text(local, encoding="utf-8")
            (fake / ".version_check.json").write_text(json.dumps({"checked_at": datetime.datetime.now().isoformat(), "remote": remote}), encoding="utf-8")
            said, checked = (subprocess.run([sys.executable, f"scripts/{name}"], cwd=project, env=env, capture_output=True, text=True,
                                            encoding="utf-8").stdout for name in ("kit_version.py", "check.py"))
            if not said.startswith(state + "｜") or ("[引擎]" in checked) != warned:
                wrong.append(f"GitHub {remote}、工具組 {local}、專案 {mine}：{said.strip()[:60]}")
        record("版本提醒不會建議降版", not wrong, wrong[0] if wrong else "")
        data["engine_version"] = "999.0.0"
        config.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        files = lambda: {p.relative_to(project.parent): p.read_bytes() for p in project.parent.rglob("*") if p.is_file()}   # noqa: E731
        before = files()
        runs = [run_py([str(KIT / "tools" / "upgrade_project.py"), str(project), *extra]) for extra in ([], ["--dry-run"])]
        record("工具組比專案舊時拒絕升級且不動專案", all(r.returncode == 1 and "降版" in r.stdout for r in runs) and files() == before, runs[0].stdout.strip()[:80])
    finally:
        config.write_text(original, encoding="utf-8")
        shutil.rmtree(fake, ignore_errors=True)


def make_refs(folder: Path) -> None:
    """資料起稿評測用的參考資料：Word（含表格）、Excel、PowerPoint、Markdown、圖片。"""
    (folder / "附件").mkdir(parents=True, exist_ok=True)
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    with zipfile.ZipFile(folder / "需求說明.docx", "w") as z:
        z.writestr("word/document.xml", f'<w:document {w}><w:body><w:p><w:r><w:t>評測需求：月租申請</w:t></w:r></w:p>'
                   '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>欄位</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>車牌號碼</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                   '</w:body></w:document>')
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    with zipfile.ZipFile(folder / "簡報.pptx", "w") as z:
        for i in (1, 2):
            z.writestr(f"ppt/slides/slide{i}.xml", f'<p:sld xmlns:p="p" {a}><a:p><a:r><a:t>評測投影片{i}</a:t></a:r></a:p></p:sld>')
    x = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(folder / "附件" / "費率.xlsx", "w") as z:
        z.writestr("xl/sharedStrings.xml", f'<sst {x}><si><t>月租</t></si></sst>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {x}><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
                   '<c r="B1"><v>2400</v></c></row></sheetData></worksheet>')
    (folder / "會議紀錄.md").write_text("# 評測會議\n- 決議：先做月租", encoding="utf-8")
    (folder / "舊系統.png").write_bytes(b"\x89PNG\r\n")


def refs_test(fixture: Path, keep: bool) -> None:
    """資料起稿：建立專案（--refs）→ refs.py 擷取 → 摘要檢查 → 起稿描述的出處提醒 → 寫入後規格有參考資料與出處。"""
    print(f"\n# 資料起稿：{fixture.name}")
    tmp = Path(tempfile.mkdtemp(prefix="spec-refs-"))
    project = tmp / "專案"
    try:
        r = run_py([str(KIT / "tools" / "init_project.py"), str(project), "--name", "評測專案", "--refs"])
        project = locate(project)[1]
        if not record("建立專案並建立參考資料夾", r.returncode == 0 and (project / "參考資料" / "_說明.md").exists()):
            return
        make_refs(tmp / "外部資料")
        code, out = py(project, "refs.py", "--from", str(tmp / "外部資料"))
        texts = {p.name for p in (project / "參考資料" / "_text").glob("*.txt")}
        want = {"需求說明.docx.txt", "簡報.pptx.txt", "附件__費率.xlsx.txt", "會議紀錄.md.txt"}
        record("refs.py 擷取 Word、PowerPoint、Excel、Markdown", code == 0 and want <= texts and "舊系統.png" in out,
               f"{len(texts)} 個文字檔")
        body = "".join((project / "參考資料" / "_text" / n).read_text(encoding="utf-8") for n in want & texts)
        record("擷取內容正確（表格、投影片、儲存格）", all(k in body for k in ("車牌號碼", "評測投影片2", "2400")))
        code, out = py(project, "refs.py", "--check")
        record("摘要未寫完時 --check 不通過", code == 1 and "〔待填〕" in out)
        summary = project / "參考資料" / "_資料摘要.md"
        summary.write_text("# 資料摘要\n\n需求說明.docx、簡報.pptx、附件/費率.xlsx、會議紀錄.md、舊系統.png\n", encoding="utf-8")
        code, out = py(project, "refs.py", "--check")
        record("摘要寫完後 --check 通過", code == 0, out.strip().splitlines()[-1] if out.strip() else "")
        code, out = py(project, "draft_apply.py", str(fixture), "--check")
        record("有參考資料卻沒寫 refs 會提醒", "沒有 refs" in out)
        d = json.loads(fixture.read_text(encoding="utf-8"))
        d["refs"] = [{"file": f, "about": "評測"} for f in ("需求說明.docx", "簡報.pptx", "附件/費率.xlsx", "會議紀錄.md", "舊系統.png")]
        if d.get("answers"):
            d["answers"][0] = list(d["answers"][0])[:2] + ["會議紀錄.md"]
        d["rules"] = list(d.get("rules", [])) + [{"rule": "評測規則：月租 2400 元", "source": "附件/費率.xlsx"}]
        first = d["regions"][0]["nodes"][0]["pages"][0]
        first["source"] = "簡報.pptx 投影片 1"
        d["pending"] = list(d.get("pending", [])) + [{"item": "評測待確認：是否含稅", "source": "需求說明.docx"}]
        desc = tmp / "refs_draft.json"
        desc.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        code, out = py(project, "draft_apply.py", str(desc), "--check")
        left = [ln.strip() for ln in out.splitlines() if re.search(r"refs|source|_資料摘要|參考資料/", ln)]
        record("寫好 refs 與出處後沒有資料起稿提醒", code == 0 and not left, left[0] if left else "")
        code, out = py(project, "draft_apply.py", str(desc), "--accept-warnings")
        spec = (project / "畫面與流程文字規格.md").read_text(encoding="utf-8")
        rules = (project / "專案規則.md").read_text(encoding="utf-8")
        ok = ("#### 參考資料" in spec and f"【依據資料】簡報.pptx 投影片 1" in spec and "評測待確認：是否含稅（依：需求說明.docx）" in spec
              and "評測規則：月租 2400 元（依：附件/費率.xlsx）" in rules and (project / "參考資料" / "需求說明.docx").exists())
        record("起稿寫入參考資料清單與出處", ok)
        code, out = py(project, "interview_status.py")
        record("interview_status 正常", code == 0)
    finally:
        if keep:
            print(f"  （保留暫存專案：{project}）")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def upgrade_test(src: Path, keep: bool) -> None:
    """既有專案升級測試：手改過的 SVG、舊格式內容是自動題材測不到的情況。"""
    print(f"\n# 既有專案升級測試：{src.name}")
    src, _, layout = locate(src)
    if not layout:
        record("找到專案", False, f"{src} 沒有 project.json")
        return
    tmp = Path(tempfile.mkdtemp(prefix="spec-upgrade-"))
    project = tmp / src.name
    try:
        shutil.copytree(src, project, ignore=shutil.ignore_patterns(".engine_backup", "__pycache__", ".DS_Store"))
        r = run_py([str(KIT / "tools" / "upgrade_project.py"), str(project)])
        out = (r.stdout + r.stderr).strip()
        record("升級到目前工具組", r.returncode == 0, [x for x in out.splitlines() if "check.py" in x][-1:] and [x for x in out.splitlines() if "check.py" in x][-1].strip() or (out.splitlines()[-1] if out else ""))
        record("升級後為新結構" + ("（由舊結構搬移）" if layout == "old" else ""), layout_ok(project))
        project = locate(project)[1]
        code, out = py(project, "sync.py")
        errs = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("✗")]
        record("升級後 sync.py 0 錯誤", code == 0 and not errs, errs[0] if errs else (out.strip().splitlines()[-1].strip() if out.strip() else ""))
    finally:
        if keep:
            print(f"  （保留暫存專案：{project}）")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    args = sys.argv[1:]
    if "--upgrade" in args:
        for a in args[args.index("--upgrade") + 1:]:
            if not a.startswith("--"):
                upgrade_test(Path(a).resolve(), "--keep" in args)
        fail = [r for r in RESULTS if r[1] == "失敗"]
        print(f"\n升級測試結果：通過 {sum(1 for r in RESULTS if r[1] == '通過')}、失敗 {len(fail)}")
        return 1 if fail else 0
    fixtures = [Path(a).resolve() for a in args if a.endswith(".json")] or sorted((KIT / "evals").glob("fixture_*.json"))
    if not fixtures:
        print("沒有評測題材（evals/fixture_*.json）")
        return 2
    for f in fixtures:
        run_fixture(f, "--keep" in args)
    refs_test(fixtures[0], "--keep" in args)
    fail = [r for r in RESULTS if r[1] == "失敗"]
    print(f"\n評測結果：通過 {sum(1 for r in RESULTS if r[1] == '通過')}、失敗 {len(fail)}、略過 {sum(1 for r in RESULTS if r[1] == '略過')}")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
