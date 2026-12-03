#!/usr/bin/env python3
"""系統設計（SD）骨架：依 SA（export_sa.py 的資料）在 SD/ 產生十份文件的骨架，能推出的表格先填好。

用法：
  python3 scripts/sd_init.py                 # 建立缺少的 SD 文件（已存在的不覆蓋）
  python3 scripts/sd_init.py --only 02,09    # 只處理某幾份（檔名開頭的編號；README 用 00）
  python3 scripts/sd_init.py --force         # 覆寫（只用於還沒手改過的骨架）
  python3 scripts/sd_init.py --dry-run       # 只列出會寫哪些檔案

前提：規格「系統層規格」章已補（試做或完成）；沒有時停止。SA 還是待補的頁面不產生 API 與測試，只在建置計畫列為「等 SA」。
需要判斷的地方寫「〔AI 補：…〕」；每列的「依據」是 SA 追溯編號。寫法見 規範/sd.md。
"""
from __future__ import annotations

import re
import sys

import export_sa
import uat
from _common import CONFIG, PAGE_ID, ROOT, SPEC, read

SD_DIR = ROOT / "SD"
AI = "〔AI 補：{}〕"


def esc(text: str) -> str:
    return str(text).replace("|", "／").replace("\n", " ").strip()


def table(head: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]]


def header(title: str, note: str) -> list[str]:
    return [f"# {title}", "", f"> 由 `scripts/sd_init.py` 依 SA 產生骨架；「〔AI 補：…〕」由 AI 依 `規範/sd.md` 補完。{note}", ""]


def filled_pages(data: dict) -> list[dict]:
    return [p for p in data["pages"] if p["sa_status"] in ("試做", "完成")]


def sec_rows(page: dict, prefix: str) -> list[dict]:
    for title, sec in page["sa"].items():
        if title.startswith(prefix):
            return sec["rows"]
    return []


def doc_readme(data: dict) -> list[str]:
    stack = CONFIG.get("sd", {}).get("stack") or {}
    filled = filled_pages(data)
    waiting = [p["id"] for p in data["pages"] if p["sa_status"] not in ("試做", "完成")]
    out = header(f"{data['project']['name']} 系統設計（SD）", "業務人員不必審 SD；技術選型由使用者或公司資訊人員決定。")
    out += ["## 技術棧（project.json › sd.stack）", ""]
    out += [f"- {k}：{v}" for k, v in stack.items()] or ["- 待確認：還沒有設定 `project.json › sd.stack`（規範/sd.md「技術選型」）"]
    out += ["", "## 文件", "", *table(["文件", "內容", "狀態"], [
        ["01_技術架構.md", "技術棧、部署、模組切分、介接方式", "骨架"], ["02_資料庫設計.md", "業務物件 → 資料表", "骨架"],
        ["03_API設計.md", "頁面動作 → API 端點", "骨架"], ["04_權限設計.md", "角色、權限矩陣、資料範圍", "骨架"],
        ["05_狀態機與排程.md", "狀態轉換、排程、通知事件", "骨架"], ["06_外部介接.md", "外部系統介接元件與模擬服務", "骨架"],
        ["07_非功能與安全.md", "規模、可用性、稽核、個資、法規", "骨架"], ["08_設定與待確認.md", "決策清單 → 設定鍵、功能開關", "骨架"],
        ["09_測試計畫.md", "驗收條件 → 測試案例", "骨架"], ["10_建置計畫.md", "依情境切片的建置順序", "骨架"]])]
    out += ["", "## 範圍", "", f"- SA 已補（試做以上）：{len(filled)} 頁" + (f"（{'、'.join(p['id'] for p in filled)}）" if filled else ""),
            f"- 還沒有 SA、不寫 SD 的頁面：{len(waiting)} 頁" + (f"（{'、'.join(waiting[:30])}{'…' if len(waiting) > 30 else ''}）" if waiting else ""),
            f"- 系統層規格：{data['system'].get('status')}", ""]
    return out


def doc_arch(data: dict) -> list[str]:
    stack = CONFIG.get("sd", {}).get("stack") or {}
    out = header("技術架構", "")
    out += ["## 技術棧", ""] + ([f"- {k}：{v}" for k, v in stack.items()] or ["- 待確認（project.json › sd.stack）"])
    out += ["", "## 模組切分（依業務模組）", "", *table(["業務模組", "涵蓋頁面", "後端模組／服務", "依據"],
            [[m["name"], "、".join(m["pages"]), AI.format("模組名稱與責任"), "系統架構 › 業務模組"] for m in data["modules"]])]
    out += ["", "## 共用服務", "", *table(["共用服務", "用途", "實作方式", "依據"],
            [[r.get("共用服務", ""), r.get("用途", ""), AI.format("實作方式"), "系統架構 › 共用服務"] for r in data["shared_services"]])]
    out += ["", "## 部署", "", f"- {AI.format('環境（開發、測試、正式）、部署方式、網域與憑證；依技術棧')}", ""]
    return out


def doc_db(data: dict) -> list[str]:
    objs = data["system"].get("業務物件", {}).get("rows", [])
    states = {}
    for r in data["system"].get("狀態與生命週期", {}).get("rows", []):
        states.setdefault(r.get("業務物件", ""), []).append(r.get("狀態", ""))
    out = header("資料庫設計", "欄位名稱可另取英文，但要在「名稱對照」欄寫統一用詞。")
    for o in objs:
        code, name = o.get("編號", ""), o.get("業務物件", "")
        out += [f"## {code} {name}", "", f"- 說明：{o.get('說明', '')}", f"- 關聯：{o.get('關聯', '')}",
                f"- 保存期限：{o.get('保存期限', '')}", f"- 資料表：{AI.format('資料表英文名稱')}", ""]
        cols = [["id", AI.format("型別"), "是", "主鍵", code]]
        for c in [x.strip() for x in re.split(r"[、，,]", o.get("主要資料", "")) if x.strip()]:
            cols.append([AI.format(f"{c} 的英文欄位名"), AI.format("型別與長度"), AI.format("必填"), c, code])
        if states.get(name):
            cols.append(["status", "列舉：" + "／".join(states[name]), "是", "狀態（見 05_狀態機與排程.md）", f"{name}．狀態"])
        cols += [["created_at", "時間", "是", "建立時間", "—"], ["updated_at", "時間", "是", "最後更新時間", "—"]]
        out += table(["欄位", "型別", "必填", "名稱對照／說明", "依據"], cols) + ["", f"- 索引：{AI.format('查詢條件對應的索引（看列表頁的查詢條件）')}", ""]
    if not objs:
        out += ["- 系統層規格還沒有業務物件。", ""]
    return out


BACKEND_ACT = re.compile(r"建立|送出|核准|退回|付款|儲存|更新|終止|登入|刪除|上傳|退款|修正|停權|新增|匯出|寄送|發送")


def doc_api(data: dict) -> list[str]:
    """每頁：一個讀取端點（有資料來源時）＋每個會動到後端的按鈕一個端點；單純換頁的按鈕不列。"""
    out = header("API 設計", "前後端之間的 API；對外 API 見規格「API 介接」。SA 待補的頁面不列；單純換頁的按鈕不是 API。")
    for p in filled_pages(data):
        writes = ["：".join(list(w.values())[1:2]).split("：")[0] for w in sec_rows(p, "明細｜資料寫入")]
        writes = [w for w in writes if w and "〔AI 補" not in w]
        rows = [[AI.format("GET 路徑"), "讀取本頁資料", AI.format("回應欄位"), "CE-05", AI.format("權限（依 04_權限設計.md）"), f"{p['id']} 基本資訊"]]
        for b in sec_rows(p, "明細｜按鈕與導向"):
            vals = list(b.values())
            if not vals or not BACKEND_ACT.search(vals[-1]):   # 看動作欄；只有換頁的按鈕不是 API
                continue
            target = f"；寫入 {'、'.join(dict.fromkeys(writes))}" if writes else ""
            rows.append([AI.format("方法 路徑"), f"{vals[0]}：{vals[-1]}{target}", AI.format("請求（欄位規格 F 編號）／回應"),
                         AI.format("錯誤碼（本頁 E、共用 CE）"), AI.format("權限"), f"{p['id']} 按鈕與導向、資料寫入"])
        out += [f"## {p['id']} {p['name']}", ""] + table(["端點", "用途", "請求／回應", "錯誤", "權限", "依據"], rows) + [""]
    if not filled_pages(data):
        out += ["- 還沒有補完 SA 的頁面。", ""]
    if data["apis"]:
        out += ["## 對外 API", "", *table(["API", "名稱", "對應頁面", "依據"],
                [[a["id"], a["name"], "、".join(a["pages"]), f"規格 API 介接 {a['id']}"] for a in data["apis"]]), ""]
    return out


def doc_perm(data: dict) -> list[str]:
    perm = data["system"].get("角色權限", {})
    out = header("權限設計", "")
    out += ["## 角色", "", *table(["角色", "說明", "依據"], [[r.get("使用者", ""), r.get("說明", ""), "系統架構 › 使用者"] for r in data["roles"]])]
    out += ["", "## 權限矩陣（實作）", ""]
    if perm.get("rows"):
        head = perm["head"] + ["實作（權限代碼）"]
        out += table(head, [[r.get(h, "") for h in perm["head"]] + [AI.format("權限代碼")] for r in perm["rows"]])
    else:
        out.append("- 系統層規格還沒有權限表。")
    out += ["", f"- 資料範圍（本組織、本人）的實作：{AI.format('查詢時如何限制資料範圍')}",
            f"- 後台存取限制（網路、MFA 等）：{AI.format('依頁面 SA 與全站共用規則')}", ""]
    return out


def doc_state(data: dict) -> list[str]:
    sysd = data["system"]
    out = header("狀態機與排程", "")
    out += ["## 狀態轉換", "", *table(["業務物件", "狀態", "進入條件", "可執行的動作（角色）", "可轉到", "觸發通知", "依據"],
            [[r.get("業務物件", ""), r.get("狀態", ""), r.get("進入條件", ""), r.get("可執行的動作（角色）", ""), r.get("可轉到", ""),
              AI.format("NT 編號或無"), f"{r.get('業務物件', '')}．{r.get('狀態', '')}"] for r in sysd.get("狀態與生命週期", {}).get("rows", [])])]
    out += ["", "## 排程作業", "", *table(["編號", "作業", "執行時機", "實作（排程器、鎖、重試）", "失敗時", "依據"],
            [[r.get("編號", ""), r.get("作業", ""), r.get("執行時機", ""), AI.format("實作"), r.get("失敗時", ""), r.get("編號", "")]
             for r in sysd.get("排程與批次作業", {}).get("rows", [])])]
    out += ["", "## 通知事件", "", *table(["編號", "觸發時機", "對象", "管道", "事件名稱與範本", "依據"],
            [[r.get("編號", ""), r.get("觸發時機", ""), r.get("通知對象", ""), r.get("管道", ""), AI.format("事件名稱、範本"), r.get("編號", "")]
             for r in sysd.get("通知", {}).get("rows", [])]), ""]
    return out


def doc_ext(data: dict) -> list[str]:
    out = header("外部介接", "介接細節待確認的系統先做模擬服務（mock）或 sandbox，正式介接等規格確定後替換。")
    rows = []
    for r in data["external_systems"]:
        vals = list(r.values())
        status = r.get("狀態", "")
        rows.append([vals[0] if vals else "", r.get("交換資料", ""), status, AI.format("介接元件名稱與介面"),
                     "模擬服務" if "待確認" in status else AI.format("正式或 sandbox"), "系統架構 › 外部系統"])
    out += table(["外部系統", "交換資料", "SA 狀態", "介接元件", "開發階段做法", "依據"], rows) + [""]
    return out


def doc_nfr(data: dict) -> list[str]:
    out = header("非功能與安全", "")
    svc = data["system"].get("使用量與服務水準", {}).get("rows", [])
    out += ["## 使用量與服務水準 → 設計", "", *table(["項目", "SA 答案", "設計對應", "依據"],
            [[r.get("項目", ""), r.get("答案", ""), AI.format("規模、架構或維運對應"), "使用量與服務水準"] for r in svc])]
    nfr = [it for t, sec in data["common_rules"].items() if "非功能" in t for it in sec["items"]]
    out += ["", "## 全站非功能需求", ""] + [f"- {x} → {AI.format('設計對應')}" for x in nfr] + [""]
    reqs = [(r.get("name", ""), q) for r in data["regulations"].get("regulations", []) if isinstance(r, dict)
            for q in r.get("requirements", []) if isinstance(q, dict)]
    out += ["## 法規設計要求", ""]
    out += table(["法規", "條號", "要求", "影響頁面", "設計對應"],
                 [[n, q.get("articles", ""), q.get("summary", ""), "、".join(q.get("pages", [])), AI.format("怎麼做到")] for n, q in reqs]) \
        if reqs else ["- 規格沒有查證過的法規設計要求。"]
    out += ["", f"- 稽核紀錄：{AI.format('哪些操作要記、保存多久')}", f"- 個資保護：{AI.format('加密、遮罩、存取紀錄')}", ""]
    return out


def doc_config(data: dict) -> list[str]:
    out = header("設定與待確認", "待確認的決策不可替使用者決定：做成設定值、功能開關或模擬服務；決定後依本表更新。")
    rows = []
    for d in data["decisions"]:
        if d["status"] == "不適用":
            continue
        rows.append([d["id"], d["status"], d["category"], d["item"][:60],
                     AI.format("設定鍵／功能開關／模擬服務") if d["status"] == "待確認" else AI.format("常數或規則位置"),
                     "待確認（保守預設）" if d["status"] == "待確認" else d["decided"][:40], d["impact"]])
    out += table(["決策", "狀態", "類別", "事項", "實作方式", "目前值", "影響頁面"], rows) + [""]
    return out


def doc_test(data: dict) -> list[str]:
    out = header("測試計畫", "每條驗收條件一個測試案例，測試名稱用驗收條件編號；SA 待補的頁面不列。")
    rows = []
    for code, t in data["trace"].items():
        if re.match(rf"^{PAGE_ID}-AC\d+$", code):
            r = list(t["row"].values())
            op = r[2] if len(r) > 2 else ""
            level = "E2E（預設）" if re.search(r"開啟|點|進入|頁籤|返回|回到", op) else "API（預設）"
            rows.append([code, t["page"], r[1] if len(r) > 1 else "", op, r[3] if len(r) > 3 else "", level])
        elif re.match(r"^CAC-\d+$", code):
            r = list(t["row"].values())
            rows.append([code, "全站", r[1] if len(r) > 1 else "", r[2] if len(r) > 2 else "", r[3] if len(r) > 3 else "",
                         AI.format("層級")])
    out += table(["測試案例", "頁面", "前提", "操作", "預期結果", "層級"], rows) if rows else ["- 還沒有驗收條件（SA 待補）。"]
    out.append("")
    return out


def doc_plan(data: dict) -> list[str]:
    status = {p["id"]: p["sa_status"] for p in data["pages"]}
    objs = data["system"].get("業務物件", {}).get("rows", [])
    slices = []
    for j in uat.journeys(read(SPEC)):
        pages = list(dict.fromkeys(re.findall(PAGE_ID, " ".join(j["steps"]))))
        slices.append((f"{j['role']}：{j['task']}", pages))
    if not slices:
        slices = [(f["title"], [p for p in f["pages"] if re.fullmatch(PAGE_ID, p)]) for f in data["flows"] if len(f["pages"]) > 1]
    out = header("建置計畫", "每個切片從畫面到資料庫一起做完、測試通過才算完成；SA 還沒補的切片標「等 SA」。")
    rows = []
    for i, (name, pages) in enumerate(slices, 1):
        ready = all(status.get(p) in ("試做", "完成") for p in pages)
        used = [o.get("編號", "") for o in objs if set(re.findall(PAGE_ID, o.get("建立與維護頁面", ""))) & set(pages)]
        rows.append([f"S{i:02d}", name, "、".join(pages), "、".join(used) or "—",
                     "可開始" if ready and pages else "等 SA（" + "、".join(p for p in pages if status.get(p) not in ("試做", "完成")) + "）",
                     "該切片頁面的驗收條件測試全部通過"])
    out += table(["切片", "情境", "頁面", "業務物件", "狀態", "完成條件"], rows) + ["",
            f"- 建議順序：{AI.format('先做最主要的情境，再做管理端與例外')}", ""]
    return out


DOCS = [("00", "README.md", doc_readme), ("01", "01_技術架構.md", doc_arch), ("02", "02_資料庫設計.md", doc_db),
        ("03", "03_API設計.md", doc_api), ("04", "04_權限設計.md", doc_perm), ("05", "05_狀態機與排程.md", doc_state),
        ("06", "06_外部介接.md", doc_ext), ("07", "07_非功能與安全.md", doc_nfr), ("08", "08_設定與待確認.md", doc_config),
        ("09", "09_測試計畫.md", doc_test), ("10", "10_建置計畫.md", doc_plan)]


def main() -> int:
    args = sys.argv[1:]
    data = export_sa.build()
    if data["system"].get("status") not in ("試做", "完成"):
        print("停止｜規格「系統層規格」章還是待補；SD 要等系統層與要建置頁面的 SA 補好（規範/sd.md「什麼時候做」）。")
        return 1
    only = set(args[args.index("--only") + 1].split(",")) if "--only" in args else None
    force, dry = "--force" in args, "--dry-run" in args
    SD_DIR.mkdir(exist_ok=True) if not dry else None
    wrote, kept = [], []
    for num, name, fn in DOCS:
        if only and num not in only:
            continue
        path = SD_DIR / name
        if path.exists() and not force:
            kept.append(name)
            continue
        if not dry:
            path.write_text("\n".join(fn(data)).rstrip() + "\n", encoding="utf-8")
        wrote.append(name)
    print(f"{'會寫' if dry else '已寫'}｜{len(wrote)} 份：{'、'.join(wrote) or '—'}" + (f"；已存在不覆蓋：{'、'.join(kept)}" if kept else ""))
    if wrote and not dry:
        print("接著：依 規範/sd.md 補完「〔AI 補：…〕」，每列寫依據；完成後 python3 scripts/check.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
