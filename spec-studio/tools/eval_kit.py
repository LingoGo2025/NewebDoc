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

import json
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _kit import APP_FILES, KIT, WORKDIR, locate, run_py  # noqa: E402

RESULTS: list[tuple[str, str, str]] = []


def layout_ok(outer: Path) -> bool:
    """新結構：外層看得到的只有「開啟設計文件」與工作區（以「.」開頭的不算）。"""
    seen = {p.name for p in outer.iterdir() if not p.name.startswith(".")}
    return seen == {*APP_FILES, WORKDIR} and (outer / WORKDIR / "project.json").exists()


def record(step: str, ok: bool | None, note: str = "") -> bool:
    RESULTS.append((step, "通過" if ok else ("略過" if ok is None else "失敗"), note))
    print(f"  {'✓' if ok else ('-' if ok is None else '✗')} {step}" + (f"｜{note}" if note else ""))
    return bool(ok)


def py(project: Path, *args: str):
    r = run_py([f"scripts/{args[0]}", *args[1:]], cwd=project)
    return r.returncode, (r.stdout + r.stderr)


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
        project = project / WORKDIR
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
    finally:
        if keep:
            print(f"  （保留暫存專案：{project}）")
        else:
            shutil.rmtree(tmp, ignore_errors=True)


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
        project = project / WORKDIR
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
        project = project / WORKDIR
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
    fixtures = [Path(a) for a in args if a.endswith(".json")] or sorted((KIT / "evals").glob("fixture_*.json"))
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
