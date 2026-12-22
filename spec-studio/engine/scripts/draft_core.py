"""全自動起稿：範例、常數、描述檢查與共用的讀寫工具（由 draft_apply.py 拆出；指令仍用 draft_apply.py）"""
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

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
SPEC_NAME = "畫面與流程文字規格.md"
MARK = "〔AI 起稿・第 {} 階段：待審閱〕"
TODAY = datetime.date.today().isoformat()

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

EXAMPLE = {
    "_說明": "格式範例（頁數很少，只示範欄位寫法）；實際頁數依 scale，並照 規範/新專案_全自動.md「完整度清單」補齊。"
             "系統管理區（column admin）以外的每一頁都會另產生手機版示意圖（頁面可用 mobile_blocks 調整手機版版面）；頁面可加 stepper/step、price、choices、media、map、tiles、"
             "hero_art/preview、result 與 blocks（元件見 規範/mockup.md）。",
    "summary": "提供營業人開立、作廢、折讓與查詢電子發票的加值服務平台，並以 API 讓營業人系統串接。",
    "short_name": "電子發票平台",
    "scale": "精簡",
    "tagline": "營業人電子發票開立與串接服務",
    "language": "一律使用繁體中文（台灣用語）",
    "brand": {"primary": "#1F6FB2"},
    "answers": [["主要客戶", "營業人（企業）"], ["對外 API", "需要", "需求說明.docx 第 2 節"]],
    "refs": [{"file": "需求說明.docx", "about": "業務單位提供的需求說明：申辦、開立、作廢與 API 串接",
              "used_for": "核心功能、對外 API、業務規則"}],
    "_refs_說明": "refs、各項的 source 只有資料起稿（使用者先放參考資料）時才寫；全自動與階段式省略。source 寫「檔名＋頁碼或章節」。",
    "roles": [
        {"name": "訪客", "regions": ["前台"], "desc": "瀏覽方案與申辦"},
        {"name": "營業人管理者", "regions": ["會員中心"], "desc": "開立與管理發票、設定串接"},
        {"name": "平台管理者", "regions": ["後台"], "desc": "審核申辦、管理營業人與系統設定"},
    ],
    "rules": ["一張發票開立後只能作廢或折讓，不可直接修改",
              {"rule": "申辦審核於 3 個工作天內完成", "source": "需求說明.docx 第 4 節"}],
    "regions": [
        {"name": "前台", "column": "public", "prefix": "A", "desc": "官網、方案介紹與申辦",
         "nodes": [{"title": "方案與申辦", "desc": "介紹服務方案並受理申辦。", "pages": [
             {"id": "A01", "name": "首頁", "desc": "服務特色與方案入口。", "kind": "landing", "module": "申辦與方案",
              "headline": "電子發票，開立、上傳一次完成", "buttons": ["立即申辦", "查看方案"],
              "cards": [{"title": "線上開立與作廢", "meta": "網頁或 API 開立，自動上傳整合服務平台", "button": "了解更多"},
                        {"title": "ERP／POS 串接", "meta": "提供開立、作廢、查詢 API", "button": "了解更多"},
                        {"title": "報表與對帳", "meta": "依期別彙總銷項，一鍵匯出", "button": "了解更多"}]},
             {"id": "A02", "name": "線上申辦", "desc": "填寫營業人資料申請開通。", "kind": "form", "module": "申辦與方案",
              "fields": ["公司名稱*", "統一編號*", "聯絡人*", "Email*", ["營業登記文件", "拖曳 PDF 或圖片到這裡", "upload"], "備註"],
              "stepper": ["填寫資料", "確認送出", "申辦完成"], "step": 1,
              "steps": [["填寫營業人資料", "約 3 分鐘"], ["平台審核", "1–3 個工作天"], ["開通後設定字軌", "收到通知信後登入"]],
              "rules": ["同一統一編號只能有一筆審核中的申辦", "送出後寄送申辦編號到聯絡 Email"],
              "buttons": [["取消", "回首頁 A01"], ["送出申辦", "申辦完成提示，顯示申辦編號"]],
              "pending": ["需要上傳哪些證明文件"], "source": "需求說明.docx 第 3 節",
              "writes": ["新增申辦資料（狀態：審核中）"],
              "acceptance": ["統一編號格式錯誤時不送出", "送出成功後顯示申辦編號並寄出通知信"], "manage": ["C01"]},
             {"id": "A03", "name": "申辦完成", "desc": "顯示申辦編號與後續審核方式。", "kind": "result", "module": "申辦與方案",
              "stepper": ["填寫資料", "確認送出", "申辦完成"], "step": 3,
              "result": {"tone": "ok", "title": "申辦已送出", "text": "審核結果會寄到 service@daxin.com.tw，通常 1–3 個工作天。"},
              "fields": [["申辦編號", "AP-20261123-0042"], ["公司名稱", "大新商行有限公司"], ["送出時間", "2026-11-23 10:42"]],
              "buttons": ["回首頁", "查看申辦進度"], "manage": ["C01"]}]}]},
        {"name": "會員中心", "column": "org", "prefix": "B", "backend": True, "desc": "營業人的發票作業後台",
         "nodes": [{"title": "發票作業", "desc": "開立、查詢與作廢發票。", "pages": [
             {"id": "B01", "name": "發票列表", "desc": "查詢已開立的發票。", "kind": "list", "module": "發票開立與管理",
              "columns": ["發票號碼", "開立日期", "買受人", "金額", "狀態"],
              "sample": [["AB-12345678", "2026-11-20", "大同商行", "12,600", "已上傳"],
                         ["AB-12345677", "2026-11-19", "晨光咖啡", "3,480", "待上傳"],
                         ["AB-12345676", "2026-11-18", "宏達工程", "58,000", "作廢"]],
              "tabs": [["全部", 128], ["待上傳", 6], ["作廢", 3]], "pending": ["上傳失敗時的重送方式"]},
             {"id": "B02", "name": "開立發票", "desc": "輸入買受人與品項開立發票。", "kind": "form", "module": "發票開立與管理",
              "fields": ["買受人統編", "品項", "數量", "單價"], "similar": ["B01"]}]}]},
        {"name": "後台", "column": "admin", "prefix": "C", "backend": True, "desc": "平台管理者後台",
         "nodes": [{"title": "營業人管理", "desc": "審核申辦與管理營業人。", "pages": [
             {"id": "C01", "name": "申辦審核", "desc": "審核營業人申辦資料。", "kind": "list", "module": "申辦與方案",
              "columns": ["申請日", "公司名稱", "統一編號", "狀態"]}]}]},
        {"name": "API", "column": "api", "prefix": "API", "backend": True, "desc": "營業人系統串接",
         "apis": [{"id": "API01", "name": "開立發票 API", "caller": "營業人系統", "desc": "營業人系統呼叫以開立發票。",
                   "module": "發票開立與管理"}]},
    ],
    "modules": [{"name": "申辦與方案"}, {"name": "發票開立與管理"}],
    "services": [{"name": "通知服務", "use": "Email 通知", "external": "Email 服務"}],
    "externals": [
        {"name": "財政部電子發票整合服務平台", "category": "系統需求", "data": "發票上傳、作廢、折讓", "basis": "B02",
         "status": "介接方式與規範待確認"},
        {"name": "Email 服務", "category": "系統需求", "data": "通知信", "basis": "通知服務", "status": "供應商待確認"}],
    "flows": [{"key": "invoice_issue", "title": "開立發票", "order": "B01,B02",
               "summary": "營業人從發票列表進入開立，送出後由平台上傳整合服務平台。",
               "steps": ["營業人管理者 -> 發票列表 B01 : 點「開立發票」",
                         "發票列表 B01 -> 開立發票 B02 : 開啟表單",
                         "營業人管理者 -> 開立發票 B02 : 填寫買受人與品項後送出",
                         "開立發票 B02 -> 發票服務 : 建立發票",
                         "發票服務 -> 財政部電子發票整合服務平台 : 上傳（方式待確認）",
                         "alt 上傳成功",
                         "財政部電子發票整合服務平台 --> 發票服務 : 上傳成功",
                         "發票服務 --> 開立發票 B02 : 顯示開立完成",
                         "else 上傳失敗",
                         "財政部電子發票整合服務平台 --> 發票服務 : 錯誤代碼",
                         "發票服務 --> 開立發票 B02 : 顯示失敗原因並可重送",
                         "end",
                         "note right of 發票服務 : 上傳時限與重送規則待確認"]}],
    "journeys": [
        {"role": "訪客", "task": "申辦電子發票服務",
         "steps": ["A01 首頁點「立即申辦」", "A02 填寫公司資料並上傳營業登記文件", "A03 看到申辦編號與審核時間"],
         "exceptions": ["統一編號已有審核中的申辦 → A02 顯示提示與查詢進度連結", "文件格式不符 → A02 上傳欄位顯示錯誤"]},
        {"role": "營業人管理者", "task": "開立一張發票",
         "steps": ["B01 發票列表點「開立發票」", "B02 輸入買受人與品項後送出", "B01 列表出現新發票，狀態待上傳"],
         "exceptions": ["上傳整合服務平台失敗 → B01 狀態顯示上傳失敗並可重送"]},
        {"role": "平台管理者", "task": "審核申辦",
         "steps": ["C01 申辦審核列表篩選「待審核」", "C01 檢視申辦資料並核准或退回"], "exceptions": ["資料不全 → 退回並填寫原因"]}],
    "benchmark": [
        {"feature": "線上申辦與審核", "scope": "第一版", "pages": ["A02", "A03", "C01"]},
        {"feature": "網頁開立發票", "scope": "第一版", "pages": ["B02"]},
        {"feature": "API 開立", "scope": "第一版", "pages": ["API01"]},
        {"feature": "折讓單", "scope": "之後", "note": "第一版先作廢重開"}],
    "glossary": [
        {"term": "營業人", "meaning": "使用本平台開立電子發票的公司或商號", "aliases": ["商家", "店家"], "note": "指帳號時用「營業人帳號」"},
        {"term": "作廢", "meaning": "發票開立後取消，原發票保留紀錄並標示作廢", "note": "不是刪除；金額部分調整用「折讓」"},
        {"term": "折讓", "meaning": "發票開立後部分金額退回時開立的折讓單", "aliases": ["部分退款"]},
        {"term": "加值服務中心", "meaning": "經核准代營業人處理電子發票的服務業者（即本平台）", "aliases": ["加值中心"]},
        {"term": "載具", "meaning": "消費者用來歸戶電子發票的工具，例如手機條碼", "avoid": ["載體"]}],
    "pending": ["加值服務中心的申請資格與營運規範", "與財政部電子發票整合服務平台的介接方式與上傳期限"],
    "migration": {"system": "", "scope": ""},
    "regulations": "auto",
    "other_laws": [],
}

# 區域欄位 → 架構圖與流程類別配色（與範本一致）
REGION_COLORS = {"public": ("#C8EEDF", "#0B8A6B"), "org": ("#D6E0FF", "#3D5BD9"), "admin": ("#FFD9B8", "#D9701E"),
                 "api": ("#E8D5FA", "#8B3FD1")}
EXTRA_COLORS = [("#CFF0F5", "#0F8FA3"), ("#FDE2EC", "#C2416B"), ("#E5F0D0", "#5E8A1E")]
FLOW_CATS = [("front", "#E3F2EE", "#087E78"), ("member", "#E7EBFA", "#5468C4"), ("mgr", "#FCEBDD", "#B87542"),
             ("cross", "#F4F0EA", "#8C7B6B"), ("api", "#F1E8F7", "#8A5BB0"), ("service", "#EAF3F6", "#4F7A86"),
             ("external", "#FFF4D6", "#B8901A"), ("data", "#F1F4F3", "#6E827A")]
COLUMN_CAT = {"public": "front", "org": "member", "admin": "mgr", "api": "api"}
PLATFORM = ("#F2FBF7", "#087E78")
EXTERNAL = ("#FFF4D6", "#B8901A")
ENTRY_FRAME = ("#F0FAF6", "#0B8A6B")
MODULE_FRAME, MODULE_BOX = ("#FFF9F2", "#E0663A"), ("#D9E8FF", "#2F6FD6")
SERVICE_FRAME, SERVICE_BOX = ("#F3F5F7", "#5F7380"), ("#E6EBEE", "#5F7380")
STEP_RE = re.compile(r"^(.+?)\s*(-->|->)\s*(.+?)\s*:\s*(.*)$")
PASS_RE = re.compile(r"^(alt|else|end|opt|loop|group|note|== )")


# ---------- 描述檢查 ----------

def resolve_laws(d: dict) -> None:
    """regulations 寫 "auto"（建議）時，依起稿描述的頁面比對內建法規庫，填入法規清單與可行性初判（不上網）。
    other_laws 可列法規庫沒有、但可能涉及的法規名稱（寫進「其他可能涉及（未查證）」）。"""
    if d.get("regulations") != "auto":
        return
    import law_match
    library = law_match.load_library()
    if not library:
        print("提醒｜找不到法規庫，regulations 改為空白；請更新工具組後重跑")
        d["regulations"] = []
        return
    laws = law_match.draft(law_match.match(law_match.desc_pages(d), library), others=d.get("other_laws") or [])
    d["regulations"], d["feasibility"] = laws["regulations"], laws["feasibility"]
    if laws.get("others"):
        d["others"] = laws["others"]
    print("法規庫比對｜" + law_match.summary_lines(laws)[0])


def _source(x) -> str:
    """出處文字（字串或清單）。"""
    if not x:
        return ""
    return "、".join(map(str, x)) if isinstance(x, (list, tuple)) else str(x)


def answer_parts(a) -> tuple[str, str, str]:
    """answers 每項：[題目, 回答] 或 [題目, 回答, 出處]。"""
    a = list(a) + ["", "", ""]
    return str(a[0]), str(a[1]), _source(a[2])


def rule_parts(r) -> tuple[str, str]:
    """rules 每項：字串，或 {"rule", "source"}。"""
    if isinstance(r, dict):
        return str(r.get("rule") or r.get("text") or ""), _source(r.get("source"))
    return str(r), ""


def with_source(text: str, src: str) -> str:
    return f"{text}（依：{src}）" if src else text


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(d: dict) -> list[str]:
    errs: list[str] = []
    regions = d.get("regions") or []
    if not d.get("summary"):
        errs.append("缺少 summary（一段專案說明）")
    if not regions:
        errs.append("缺少 regions")
    prefixes, ids, names = set(), [], set()
    for r in regions:
        for k in ("name", "prefix"):
            if not r.get(k):
                errs.append(f"區域缺少 {k}：{r}")
        if r.get("prefix") in prefixes:
            errs.append(f"區域字首重複：{r.get('prefix')}")
        prefixes.add(r.get("prefix"))
        names.add(r.get("name"))
        is_api = r.get("prefix") == "API"
        for node in r.get("nodes", []):
            if not node.get("title"):
                errs.append(f"{r.get('name')} 有節點缺少 title")
            for p in node.get("pages", []):
                pid = p.get("id", "")
                if is_api:
                    ok = re.fullmatch(r"[A-Z]\d{2}", pid) is not None   # API 區可放其他區字首的頁面（API 開啟的頁面）
                else:
                    ok = re.fullmatch(rf"{re.escape(r.get('prefix', ''))}\d{{2}}", pid) is not None
                if not ok:
                    errs.append(f"頁面 ID「{pid}」不符合 {r.get('name')} 的字首 {r.get('prefix')}＋兩位數字")
                if not p.get("name") or not p.get("desc"):
                    errs.append(f"頁面 {pid} 缺少 name 或 desc")
                if re.search(r'[\\/:*?"<>|]', p.get("name", "")):
                    errs.append(f"頁面 {pid} 名稱含有不能當檔名的字元")
                ids.append(pid)
        for a in r.get("apis", []):
            if not re.fullmatch(r"API\d{2}", a.get("id", "")):
                errs.append(f"API ID「{a.get('id')}」須為 API＋兩位數字")
            if not a.get("name"):
                errs.append(f"{a.get('id')} 缺少 name")
            ids.append(a.get("id", ""))
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        errs.append("ID 重複：" + "、".join(dup))
    for role in d.get("roles", []):
        for rn in role.get("regions", []):
            if rn not in names:
                errs.append(f"角色「{role.get('name')}」的區域「{rn}」不在 regions")
    owner: dict[str, str] = {}
    terms = [g.get("term", "") for g in d.get("glossary", [])]
    seen_terms: set[str] = set()
    for g in d.get("glossary", []):
        if not g.get("term") or not g.get("meaning"):
            errs.append(f"名詞對照缺少 term 或 meaning：{g}")
        if g.get("term") in seen_terms:
            errs.append(f"名詞對照的統一用詞重複：{g.get('term')}")
        seen_terms.add(g.get("term"))
        for a in g.get("aliases", []):
            if a in terms:
                errs.append(f"名詞對照：「{a}」是統一用詞，不能同時是「{g.get('term')}」的別名")
            elif owner.setdefault(a, g.get("term")) != g.get("term"):
                errs.append(f"名詞對照：別名「{a}」同時對應「{owner[a]}」與「{g.get('term')}」；有歧義的說法改寫在 note")
    known = set(ids)
    for j in d.get("journeys", []):
        for pid in re.findall(r"\b[A-Z]+\d{2}\b", " ".join(map(str, j.get("steps", []) + j.get("exceptions", [])))):
            if pid not in known:
                errs.append(f"情境走查「{j.get('task')}」提到不存在的頁面 {pid}")
    for b in d.get("benchmark", []):
        for pid in b.get("pages", []):
            if pid not in known:
                errs.append(f"功能範圍比對「{b.get('feature')}」的 pages 有不存在的頁面 {pid}")
        if b.get("scope") not in ("第一版", "之後", "不做"):
            errs.append(f"功能範圍比對「{b.get('feature')}」的 scope 須為 第一版／之後／不做")
    for f in d.get("flows", []):
        if not re.fullmatch(r"[a-z0-9_]+", f.get("key", "")):
            errs.append(f"流程 key「{f.get('key')}」只能用小寫英文、數字與底線")
        for pid in re.findall(r"[A-Z]+\d+", f.get("order", "")):
            if pid not in known:
                errs.append(f"流程 {f.get('key')} 的 order 有不存在的頁面 {pid}")
        for s in f.get("steps", []):
            if not (STEP_RE.match(s) or PASS_RE.match(s)):
                errs.append(f"流程 {f.get('key')} 的步驟格式不對（應為「甲 -> 乙 : 說明」）：{s}")
    for a in d.get("answers", []):
        if not isinstance(a, (list, tuple)) or len(a) not in (2, 3):
            errs.append(f"answers 每項要寫 [題目, 回答] 或 [題目, 回答, 出處]：{a}")
    for r in d.get("rules", []):
        if not rule_parts(r)[0]:
            errs.append(f"rules 有空白項目：{r}")
    for x in d.get("refs", []):
        if not isinstance(x, dict) or not x.get("file"):
            errs.append(f"refs 每項要有 file（參考資料/ 裡的檔名）：{x}")
    errs += [f"法規初查｜{e}" for e in law_apply.validate(d)[0]]
    return errs


# ---------- 共用 ----------

def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def write(p: Path, s: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s, encoding="utf-8")


def replace_section(text: str, heading: str, body: str) -> str:
    """把 heading 那一行之後、到下一個同層或更高層標題之前的內容換成 body。"""
    lines = text.split("\n")
    level = len(heading) - len(heading.lstrip("#"))
    try:
        i = lines.index(heading)
    except ValueError:
        raise SystemExit(f"錯誤｜找不到標題「{heading}」；這個專案可能不是用範本建立的")
    j = i + 1
    while j < len(lines):
        m = re.match(r"^(#+) ", lines[j])
        if m and len(m.group(1)) <= level:
            break
        j += 1
    return "\n".join(lines[:i + 1] + [""] + body.strip("\n").split("\n") + [""] + lines[j:])


def section_body(text: str, heading: str) -> list[str]:
    """heading 之後、到下一個同層或更高層標題之前的各行（找不到時回傳空清單）。"""
    lines = text.split("\n")
    if heading not in lines:
        return []
    level = len(heading) - len(heading.lstrip("#"))
    out = []
    for ln in lines[lines.index(heading) + 1:]:
        m = re.match(r"^(#+) ", ln)
        if m and len(m.group(1)) <= level:
            break
        out.append(ln)
    return out


def ids_text(ids: list[str], per_line: int = 5) -> str:
    rows = [" ".join(ids[i:i + per_line]) for i in range(0, len(ids), per_line)]
    return "\\n".join(rows)


def shade(hex_color: str, light: float | None = None, sat: float | None = None) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = light if light is not None else l
    s = sat if sat is not None else s
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return "#{:02x}{:02x}{:02x}".format(round(r * 255), round(g * 255), round(b * 255))


class Draft:
    def __init__(self, d: dict):
        self.d = d
        self.regions = d["regions"]
        for i, r in enumerate(self.regions):
            if r["prefix"] == "API":
                r.setdefault("column", "api")
                r["backend"] = True
            r.setdefault("column", ["public", "org", "admin"][i] if i < 3 else f"r{i + 1}")
            r.setdefault("backend", r["column"] != "public")
            if r["column"] != "admin":   # 只有系統管理頁（MGR）不做手機版，其他區域一律有手機版
                r["device"] = "mobile"
        self.pages: list[dict] = []
        self.apis: list[dict] = []
        for r in self.regions:
            for node in r.get("nodes", []):
                for p in node.get("pages", []):
                    p["_region"], p["_node"] = r, node
                    self.pages.append(p)
            for a in r.get("apis", []):
                a["_region"] = r
                self.apis.append(a)
        self.page_by_id = {p["id"]: p for p in self.pages}
        self.region_of_prefix = {r["prefix"]: r for r in self.regions}
        self.flows = list(d.get("flows", []))
        flowed_apis = {a for f in self.flows for a in f.get("apis", [])}
        for a in self.apis:   # 每支 API 都要有流程圖（網站地圖 API 按鈕開啟）
            if a["id"] in flowed_apis or a.get("flow"):
                a.setdefault("flow", next((f["key"] for f in self.flows if a["id"] in f.get("apis", [])), a.get("flow")))
                continue
            key = f"api_{a['id'].lower()}"
            a["flow"] = key
            caller = a.get("caller") or "呼叫端系統"
            opened = a.get("pages", [])
            steps = [f"{caller} -> {a['name']} : 呼叫（網址、欄位與驗證方式待確認）",
                     f"{a['name']} -> {a.get('service', '平台服務')} : 檢核與處理"]
            for pid in opened:
                pname = self.page_by_id.get(pid, {}).get("name", pid)
                steps.append(f"{a['name']} -> {pname} {pid} : 開啟頁面")
            steps += [f"{a.get('service', '平台服務')} --> {a['name']} : 處理結果",
                      f"{a['name']} --> {caller} : 回傳結果（格式待確認）"]
            self.flows.append({"key": key, "title": f"{a['name']}流程", "summary": a.get("desc", f"{caller}呼叫 {a['name']}。"),
                               "order": ",".join(opened), "steps": steps, "apis": [a["id"]], "_auto": True})
        self.region_ext = {e["name"] for e in d.get("externals", [])}
        self.services = d.get("services", [])

    # ----- 區域與配色 -----
    def region_color(self, r: dict) -> tuple[str, str]:
        if r["column"] in REGION_COLORS:
            return REGION_COLORS[r["column"]]
        extras = [x for x in self.regions if x["column"] not in REGION_COLORS]
        return EXTRA_COLORS[extras.index(r) % len(EXTRA_COLORS)]

    def region_pages(self, r: dict) -> list[str]:
        out = [p["id"] for node in r.get("nodes", []) for p in node.get("pages", [])]
        return [a["id"] for a in r.get("apis", [])] + out

    def page_region(self, pid: str) -> dict | None:
        p = self.page_by_id.get(pid)
        if p:
            return self.region_of_prefix.get(re.match(r"[A-Z]+", pid).group(0), p["_region"])
        if pid.startswith("API"):
            return self.region_of_prefix.get("API")
        return None


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
