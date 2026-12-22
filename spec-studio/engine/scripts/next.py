#!/usr/bin/env python3
"""下一步指引：看專案目前的狀態，告訴 AI 下一步做什麼、該讀規範的哪一節（只讀那一節，不必整份規範讀完）。

用法：
  python3 scripts/next.py                       # 目前狀態與建議的下一步
  python3 scripts/next.py --tasks               # 列出常見任務
  python3 scripts/next.py --analysis-scope      # 讀取 App 設定，列出 AI 主動分析略過的首頁區塊
  python3 scripts/next.py --task 補SA            # 某個任務的步驟、要讀的規範段落與指令
  python3 scripts/next.py --read spec-writing.md 系統層規格   # 只印出規範某一節（## 或 ### 標題含關鍵字）

規範仍以 規範/ 為準；本工具只是導覽，任務清單改了流程時要同步這裡的 TASKS。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from _common import PAGE_RE, ROOT, SPEC, read, spec_sections, system_spec, version_baseline

RULES = ROOT / "規範"
PY = sys.executable
SCRIPTS = Path(__file__).resolve().parent
HOME_SETTINGS = ROOT / "assets/fill_home_visibility.json"

# 任務 → (說明, [要讀的規範段落 (檔名, 標題關鍵字)], [步驟])
TASKS: dict[str, tuple[str, list[tuple[str, str]], list[str]]] = {
    "補參考資料": ("資料起稿後，使用者在參考資料放了新檔案",
              [("新專案_全自動.md", "資料起稿")],
              ["python3 scripts/refs.py 擷取新檔（專案外的資料加 --from <資料夾>），更新 參考資料/_資料摘要.md → refs.py --check",
               "已起稿的專案不重跑 draft_apply.py：把和現有內容不同的地方整理成修改需求",
               "依 修改專案.md 先回報影響範圍，使用者同意後才改 → python3 scripts/sync.py"]),
    "重建": ("網站重建：讀現有網站（建議用測試站）反向產生規格與接近現況的示意圖（新專案模式 D）",
           [("網站重建.md", "2. 原則"), ("網站重建.md", "4. 步驟"), ("網站重建.md", "5. 描摹示意圖")],
           ["python3 scripts/rebuild.py --doctor",
            "python3 scripts/rebuild.py add <站台> <測試站網址> --region <區域> [--login]"
            "（看不出是測試站時 add 會停下印出風險：問使用者，確認仍要讀才加 --production-ok）",
            "python3 scripts/rebuild.py crawl <站台>（遇到登入：login <站台>，請使用者自己登入後回覆，再 crawl）",
            "讀完先停：回報讀到的摘要＋建議換較強模型的提示（網站重建.md 第 4 節第 3 步），問完就停；使用者回覆「繼續」後才往下",
            "python3 scripts/rebuild.py summary <站台> 讀全站摘要（不逐頁 show）→ 確認題（一則訊息，問完就停）",
            "python3 scripts/rebuild.py plan <站台>（set 修改 ID、名稱、略過）",
            "新專案：rebuild.py draft <站台> → 併入起稿描述 → draft_apply.py；既有專案略過這步",
            "python3 scripts/rebuild.py build <站台>（產生 SVG、規格段落、網站地圖按鈕、共用選單；有手機版面的頁面一併產生手機版，沒有的規格寫明原因；並執行 sync.py）",
            "整理網站地圖節點、歸入業務模組、補流程 → python3 scripts/sync.py"]),
    "追加重建站台": ("既有專案再加一個要重建的網址（例如第二波的後台）",
               [("網站重建.md", "6. 追加站台"), ("網站重建.md", "4. 步驟")],
               ["區域不存在時先依 修改專案.md 新增區域",
                "python3 scripts/rebuild.py add <站台> <網址> --region <區域> [--login]",
                "crawl → 讀完先停（回報＋建議換較強模型的提示，問完就停）→ summary → 確認題 → plan → build（只處理這個站台，已有頁面不動）",
                "rebuild.py status 看「連到其他站台」，把跨站連結補進網站地圖與流程 → python3 scripts/sync.py"]),
    "重新擷取": ("網站改版後重新擷取已重建的站台",
             [("網站重建.md", "6. 追加站台")],
             ["python3 scripts/rebuild.py crawl <站台> --update（列出變動、讀不到的頁面）",
              "回報影響範圍，使用者同意後：沒手改的頁面 rebuild.py build <站台> 重畫；手改過的依 show 的內容局部修改",
              "消失的頁面問使用者，不自動刪除 → python3 scripts/sync.py"]),
    "上線對照": ("系統上線後讀它的網址，對照規格（SA）的差異，逐條由使用者決定改 SA 或系統待修",
             [("上線對照.md", "2. 原則"), ("上線對照.md", "3. 步驟"), ("網站重建.md", "2. 原則")],
             ["使用者只給網址說要比對（第一次或系統修好後重跑都一樣）：python3 scripts/compare.py start <網址> [--login]（沒給網址、說「再比一次」時不帶網址：只有一個對照站台就重跑，好幾個會列出來請使用者選），照它印的下一步做（第一次也會直接比對高把握的配對，最後附配對確認題）。網站一律由工具讀：不用 AI 自己的瀏覽器或截圖逐頁看、自己比對；被沙盒擋住就用允許連網／提升權限重跑同一個指令。以下是它包起來的步驟",
              "python3 scripts/rebuild.py --doctor",
              "python3 scripts/rebuild.py add <新站台代號> <網址> --region <區域> --compare [--login]"
              "（看不出是測試站時 add 會停下印出風險：問使用者，確認仍要讀才加 --production-ok）",
              "python3 scripts/rebuild.py crawl <站台>（遇到登入：login <站台>，請使用者自己登入後回覆，再 crawl）",
              "python3 scripts/rebuild.py summary <站台> → 回報讀到的頁面",
              "python3 scripts/compare.py match <站台> → 確認題（要確認的逐頁問、兩個「沒有」的清單請使用者看，問完就停）"
              "→ 回覆後 compare.py match <站台> --set '#序號=ID' … [--accept]",
              "python3 scripts/compare.py diff <站台> → 回報全站摘要（不逐條貼細節；要看哪頁 diff <站台> <ID>）",
              "python3 scripts/compare.py decide <站台> --ask → 確認題（一次 30 條，問完就停）→ 回覆後 decide <站台> --set 'D005=改SA' 'A03=待修:說明' …；還有沒決定的再 --ask",
              "python3 scripts/compare.py apply <站台> 預覽 → impact.py 回報影響範圍（問完就停）→ 同意後 apply <站台> --write [--new]；示意圖差太多問要不要 apply --retrace <ID>",
              "人工待辦依 修改專案.md 局部修改 → decide <站台> --set 'Dxxx=完成' → compare.py diff <站台> 確認差異消失 → python3 scripts/sync.py",
              "python3 scripts/compare.py report <站台> → 重建/<站台>/待修報告.md、.csv 交給使用者（怎麼給開發由使用者決定）",
              "系統修好後：rebuild.py crawl <站台> --update → compare.py diff <站台> 看「再次對照」（修好、又出現、新的差異、沒比到）→ 新的差異 decide → apply、report",
              "決定改 SA 的依 修改專案.md 局部修改 → python3 scripts/sync.py；對照用站台不 plan、不 build"]),
    "新專案": ("從零建立新專案（全自動、資料起稿或階段式）",
            [("新專案.md", "步驟"), ("questioning.md", "1. 通用原則"), ("design-review.md", "4. 提醒怎麼寫"), ("regulations.md", "3. 初查步驟")],
            ["問專案名稱、資料夾、主題、模式（一則訊息，問完就停）",
             "python3 <plugin>/tools/init_project.py <資料夾> --name <名稱>",
             "全自動：一輪最多 10 題 → 法規初查 → 寫起稿描述 → draft_apply.py --check → 寫入 → preview.py --lint → 回報",
             "資料起稿：init_project.py 加 --refs → 使用者放資料 → refs.py → 填 參考資料/_資料摘要.md → refs.py --check → "
             "確認題（附出處）→ 之後同全自動（起稿描述加 refs 與 source）",
             "階段式：依 interview_status.py 逐階段問、回放、寫入",
             "選定模式後讀該模式的規範：全自動、資料起稿 → 新專案_全自動.md；階段式 → 新專案_階段式.md（next.py --read 只取需要的一節）"]),
    "審閱起稿": ("全自動起稿後逐階段審閱",
             [("新專案_全自動.md", "審閱起稿"), ("design-review.md", "3. 常見情況對照")],
             ["python3 scripts/interview_status.py 找「待審閱」的階段", "把該階段初稿整理成表格請使用者逐項保留、修改、刪除",
              "依 修改專案.md 修改 → 刪除該階段 AI 起稿標記 → python3 scripts/sync.py"]),
    "修改": ("修改既有頁面、流程、網站地圖、架構",
           [("修改專案.md", "標準流程"), ("修改專案.md", "收尾清單"), ("questioning.md", "2. 修改既有專案的五種問題"), ("design-review.md", "1. 判斷要不要提醒")],
           ["python3 scripts/impact.py <ID或關鍵字>", "回報影響範圍，使用者同意後才改", "python3 scripts/section.py <ID> 只讀需要的段落",
            "改 Markdown → 局部改 SVG／流程 → 更新紀錄", "python3 scripts/sync.py"]),
    "新增頁面": ("新增一頁（規格段落、SVG 初稿、手機版、網站地圖）",
             [("修改專案.md", "收尾清單"), ("mockup.md", "頁面描述"), ("workflow.md", "網站地圖寫法"), ("diagrams.md", "頁面與流程連動"), ("diagrams.md", "頁面與架構連動")],
             ["python3 scripts/page_stub.py <ID> <名稱> --desc …", "寫頁面描述 JSON → python3 scripts/mockup.py <描述.json>（會存到 screens/desc/）",
              "非系統管理頁再加 --mobile", "網站地圖加按鈕、歸入業務模組、需要時加進流程", "python3 scripts/preview.py --lint <ID>", "python3 scripts/sync.py"]),
    "衝突檢查": ("使用者要求檢查文件裡邏輯、欄位或文字描述的衝突；或回覆衝突要怎麼處理",
             [("衝突檢查.md", "1. 什麼算衝突"), ("衝突檢查.md", "2. 檢查步驟"), ("衝突檢查.md", "3. 使用者回覆後")],
             ["python3 scripts/conflicts.py --list 先看工具比對結果與已登錄的項目（不重複登錄）",
              "依 衝突檢查.md 的範圍讀內容（section.py、sa_context.py、impact.py），找出邏輯與描述衝突",
              "每一項用 python3 scripts/conflicts.py --add --type … --title … --pages … --detail … --suggest … 登錄",
              "回報：請使用者在「開啟設計文件」工具列的「衝突檢查」逐項回覆（問完就停，不先改）",
              "使用者回覆後：照建議或指定方式改 → conflicts.py --resolve C-xxx --note …；不是衝突 → --dismiss C-xxx --note …",
              "python3 scripts/sync.py"]),
    "修改設計文件": ("把一或多個版本的差異整理成給 RD 的修改設計文件",
               [("版本差異.md", "2. 補上給 RD 的說明"), ("版本差異.md", "3. 產出給 RD 的修改設計文件")],
               ["python3 scripts/versions.py list 找出要交付的版本；範圍不明確時請使用者確認", "python3 scripts/versions.py show <版本> 核對差異與「動工前要注意」",
                "SA 待補、驗收條件沒跟著改、待確認事項 → 先問使用者要不要補；補完執行 sync.py",
                "python3 scripts/versions.py note <版本> <對象> \"<給 RD 的說明>\"", "python3 scripts/versions.py doc <版本…> --title \"<標題>\"",
                "回報 修改設計.html 的位置與工具印出的提醒"]),
    "決策": ("整理與詢問全案決策清單（待確認事項）",
           [("spec-writing.md", "決策清單"), ("questioning.md", "1. 通用原則")],
           ["python3 scripts/decisions.py --collect 找出該進決策清單的待確認", "python3 scripts/decisions.py --ask 產生一次問完的題目（問完就停）",
            "使用者回答後寫成 JSON → python3 scripts/decisions.py --apply <答案.json>", "依工具列出的位置改規格內容 → python3 scripts/sync.py"]),
    "補系統層": ("補「系統層規格」章（使用者要求補 SA 時的第一步）",
              [("spec-writing.md", "系統層規格")],
              ["python3 scripts/system_context.py（或指定 物件 狀態 權限 通知 排程 服務水準）", "寫六個小節，標記改（試做）",
               "一次一節請使用者確認", "python3 scripts/sync.py"]),
    "補SA": ("使用者要求補 SA（全部、某模組或某頁）",
            [("spec-writing.md", "系統層規格"), ("spec-writing.md", "依示意圖與流程補 SA"), ("spec-writing.md", "SA 批次起稿與審閱")],
            ["系統層規格還是待補 → 先做任務「補系統層」",
             "python3 scripts/sa_draft.py --module <模組> --write（或 --journey <情境任務> 補成一個可開發的切片；工具先填機械部分，留下〔AI 補〕）",
             "逐頁把〔AI 補〕換成內容（python3 scripts/sa_context.py <ID> 看素材）",
             "python3 scripts/sa_draft.py --module <模組> --review 產生摘要審閱表，請使用者只看摘要與決策",
             "跨頁的待確認進決策清單（任務「決策」）", "python3 scripts/sync.py"]),
    "驗收劇本": ("產生給業務人員看的情境驗收劇本",
             [("spec-writing.md", "情境驗收劇本")],
             ["python3 scripts/uat.py（寫 驗收劇本.md）", "請使用者在「開啟設計文件」的第二層工具列選「點按鈕換頁」，依劇本走一遍示意圖並回報不對的地方"]),
    "匯出": ("匯出機器可讀的 SA（給 AI 產 SD 與寫程式）",
           [("spec-writing.md", "追溯編號"), ("spec-writing.md", "匯出 sa.json")],
           ["python3 scripts/export_sa.py", "交付 export/sa.json 與 export/README.md"]),
    "產SD": ("依 SA 產生系統設計（SD）",
            [("sd.md", "什麼時候做"), ("sd.md", "步驟")],
            ["確認 SA 已補（至少第一個建置切片的頁面）", "python3 scripts/export_sa.py",
             "python3 scripts/sd_init.py（產生 SD/ 骨架）", "依 sd.md 逐份補內容，每項標 SA 追溯編號", "python3 scripts/check.py"]),
    "法規": ("法規可行性初查、比對與補查；功能變更後要不要重查",
           [("regulations.md", "3. 初查步驟"), ("regulations.md", "10. 設計功能時"), ("regulations.md", "功能變更時")],
           ["python3 scripts/law_match.py --summary --from <需求文字檔>", "python3 scripts/impact.py <ID> 看頁面相關的設計要求",
            "功能變更後：python3 scripts/law_match.py --recheck <ID…>，依最後一行建議處理，結果寫進更新紀錄"]),
    "更新法規": ("使用者要求檢查或更新某幾部法規（內建或本案）",
             [("regulations.md", "更新法規")],
             ["python3 scripts/law_add.py update <法規名稱…>（全部用 --all；要連網，被擋就用允許連網的權限重跑）",
              "沒有新版：告訴使用者已是最新", "有新版：核對工具印出的條文，摘要要改就改卡片後 law_add.py add",
              "回報更新了哪幾部，問使用者要不要重新做一次法規比對（問完就停）",
              "同意後：python3 scripts/law_match.py --apply --refresh <法規名稱…>，再 --gaps，更新紀錄寫一行"]),
    "新增法規": ("案子需要法規庫沒有的法規：下載官方條文、整理成本案法規",
             [("regulations.md", "12. 本案法規庫")],
             ["使用者沒指定法規時，先列 3–6 部候選法規（附原因）給使用者挑，問完就停",
              "python3 scripts/law_add.py search <名稱> → fetch <pcode>（要連網，被擋就用允許連網的權限重跑）",
              "law_add.py find <pcode> <關鍵字…> 找條號，article 只讀那幾條", "照 law_add.py example 寫卡片 → law_add.py add <卡片.json>",
              "python3 scripts/law_match.py --apply 寫進規格，--gaps 看可能未符合，更新紀錄寫一行"]),
}


def read_section(fname: str, keyword: str) -> str:
    path = RULES / fname
    if not path.exists():
        return f"（找不到 規範/{fname}）"
    lines = read(path).split("\n")
    for i, line in enumerate(lines):
        m = re.match(r"^(#{2,3}) ", line)
        if m and keyword in line:
            level = len(m.group(1))
            end = next((j for j in range(i + 1, len(lines))
                        if (mm := re.match(r"^(#{2,3}) ", lines[j])) and len(mm.group(1)) <= level), len(lines))
            return f"<!-- 規範/{fname} L{i + 1}–{end} -->\n" + "\n".join(lines[i:end]).strip()
    return f"（規範/{fname} 沒有含「{keyword}」的標題）"


def show_task(name: str) -> int:
    key = next((k for k in TASKS if k == name or name in k or k in name), None)
    if not key:
        print(f"沒有任務「{name}」；可用：{'、'.join(TASKS)}")
        return 1
    desc, docs, steps = TASKS[key]
    print(f"# 任務：{key}｜{desc}\n\n## 只讀這些規範段落\n")
    for f, kw in docs:
        print(f"- python3 scripts/next.py --read {f} {kw.split('.')[-1].strip()}")
    print("\n## 步驟\n")
    for i, s in enumerate(steps, 1):
        print(f"{i}. {s}")
    print("\n開始前一律先讀 專案規則.md 與規格「名詞對照」章（python3 scripts/section.py 名詞對照）。")
    return 0


def analysis_scope() -> int:
    try:
        prefs = json.loads(read(HOME_SETTINGS))
    except FileNotFoundError:
        prefs = {}
    except (OSError, ValueError):
        print("錯誤｜無法讀取首頁區塊設定。")
        return 1
    excluded = prefs.get("analysisExcludedSections", []) if isinstance(prefs, dict) else None
    if not isinstance(excluded, list) or not all(isinstance(section, str) for section in excluded):
        print("錯誤｜首頁區塊設定的分析範圍格式不正確。")
        return 1
    if excluded:
        print("AI 主動分析略過的首頁區塊 ID：" + "、".join(dict.fromkeys(excluded)))
    else:
        print("AI 主動分析範圍：所有首頁區塊。")
    return 0


def status() -> int:
    print("# 專案現況與下一步\n")
    r = subprocess.run([PY, str(SCRIPTS / "check.py"), "--errors"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    errs = [ln for ln in r.stdout.split("\n") if ln.startswith("✗")]
    stale = [e for e in errs if "已過期" in e or "不一致" in e or "未同步" in e]
    print(f"- check.py：錯誤 {len(errs)}" + (f"（其中 {len(stale)} 項是產生檔過期 → python3 scripts/sync.py）" if stale else ""))
    r = subprocess.run([PY, str(SCRIPTS / "interview_status.py")], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    lines = [ln for ln in r.stdout.split("\n") if ln.strip()]
    tail = [ln for ln in lines if not ln.startswith("|")]
    sections = spec_sections()
    pages = [s for s in sections if PAGE_RE.match(s.key)]
    sa = {"待補": 0, "試做": 0, "完成": 0}
    for s in pages:
        m = re.search(r"\*\*SA 規格(?:（([^）]*)）)?\*\*", s.body)
        if m:
            sa[m.group(1) or "完成"] = sa.get(m.group(1) or "完成", 0) + 1
    sysspec = system_spec()
    print(f"- 頁面 {len(pages)} 頁；SA：完成 {sa['完成']}、試做 {sa['試做']}、待補 {sa['待補']}；系統層規格：{sysspec.status or '缺少'}")
    spec_text = read(SPEC)
    open_d = len(re.findall(r"^\| D-\d+ \|[^\n]*\| 待確認 \|", spec_text, re.M))
    if "## 決策清單" in spec_text or open_d:
        print(f"- 決策清單：待確認 {open_d} 項（任務「決策」可一次問完）")
    try:
        import conflicts
        cdata = conflicts.load()
        copen = sum(i["status"] == conflicts.OPEN for i in cdata["items"])
        if copen:
            print(f"- 衝突檢查：待確認 {copen} 項（「開啟設計文件」工具列；任務「衝突檢查」）")
    except Exception:
        pass
    print()
    for ln in tail:
        print(ln)
    print("\n## 依使用者的要求選任務（python3 scripts/next.py --task <任務>）\n")
    for k, (desc, _, _) in TASKS.items():
        print(f"- {k}：{desc}")
    if errs and len(errs) > len(stale):
        print("\n先修正 check.py 的錯誤（python3 scripts/check.py）。")
    return 0


def main() -> int:
    args = sys.argv[1:]
    version_baseline()
    if "--analysis-scope" in args:
        return analysis_scope()
    if "--read" in args:
        i = args.index("--read")
        if len(args) < i + 3:
            print("用法：python3 scripts/next.py --read <規範檔名> <標題關鍵字>")
            return 2
        print(read_section(args[i + 1], " ".join(args[i + 2:])))
        return 0
    if "--tasks" in args:
        for k, (desc, _, _) in TASKS.items():
            print(f"- {k}：{desc}")
        return 0
    if "--task" in args:
        i = args.index("--task")
        return show_task(args[i + 1] if i + 1 < len(args) else "")
    return status()


if __name__ == "__main__":
    sys.exit(main())
