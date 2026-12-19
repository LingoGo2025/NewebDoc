#!/usr/bin/env python3
"""法規可行性初查：把 AI 的初查結果（JSON）寫進規格「相關法規（選填）」章與首頁「相關法規」區塊。

用法：
  python3 scripts/law_apply.py --example            # 印出 JSON 範例
  python3 scripts/law_apply.py <法規.json> --check   # 只檢查格式與提醒，不寫檔
  python3 scripts/law_apply.py <法規.json>           # 寫入（規格章節與 index.html 內容區 regulations 整段換掉）
  python3 scripts/law_apply.py <法規.json> --review  # 寫入並加「〔AI 起稿・第 12 階段：待審閱〕」標記（階段式訪談用）
  python3 scripts/law_apply.py --export              # 把規格目前的法規章轉回 JSON（印出）
  python3 scripts/law_apply.py --merge <補查.json>   # 補查：依法規名稱新增或取代、可行性項目依項目名稱新增或取代，其餘保留
  python3 scripts/law_apply.py --tags                # 列出各頁命中的涉及功能標籤，與法規清單沒有涵蓋的標籤

補查 JSON 可以只有要新增或修改的部分：regulations、feasibility（overall、items）、others、
exempt_tags（[{"tag": "退款", "reason": "捐款不退費，使用者決定"}]：確認不需要補查的標籤）。
impact.py 與 check.py 也用本檔的函式（parse_spec、tag_hits、uncovered）比對法規清單。

做法與界線見 規範/regulations.md：每部法規有官方來源網址與查詢日期才寫條號與設計要求；
沒有查證的法規只寫名稱字串。結果一律標「AI 初步研究，須法務或主管機關確認」。
draft_apply.py 起稿時也用本檔的函式寫同一章。
"""
from __future__ import annotations

import datetime
import html as htmllib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TODAY = datetime.date.today().isoformat()
HEADING = "## 相關法規（選填）"
REVIEW_MARK = "〔AI 起稿・第 12 階段：待審閱〕"

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

LEVELS = ["可行", "有條件可行", "高風險", "無法判斷"]
VERDICTS = ["可能適用", "需確認是否適用", "使用者提供"]
TAGS = ["個資收集", "敏感資料", "身分驗證", "未成年", "金流收款", "代收代付", "儲值與點數", "退款", "發票收據",
        "捐款與勸募", "政治獻金", "線上交易", "行銷通知", "廣告與促銷", "電子簽署", "資料保存與刪除", "跨境",
        "資訊安全", "無障礙", "產業特許"]
OFFICIAL = ("law.moj.gov.tw", ".gov.tw")
STALE_DAYS = 180   # 保留給舊工具相容；check.py 不再主動提醒法規更新（使用者要求時用 law_add.py update）

# 涉及功能標籤 → 頁面規格裡會出現的關鍵字（規範/regulations.md 第 5 節）；「產業特許」靠 AI 判斷，不比對關鍵字
TAG_KEYWORDS = {
    "個資收集": ["身分證", "出生日期", "生日", "住址", "手機號碼", "電子信箱", "Email", "個資"],
    "敏感資料": ["病歷", "醫療", "健康檢查", "基因", "前科", "犯罪紀錄", "指紋", "人臉", "生物特徵"],
    "身分驗證": ["實名", "OTP", "驗證碼", "自然人憑證", "證件上傳", "身分驗證"],
    "未成年": ["未成年", "未滿 18", "未滿18", "兒童", "學童", "法定代理人"],
    "金流收款": ["付款", "刷卡", "信用卡", "轉帳", "金流"],
    "代收代付": ["撥款", "撥付", "分潤", "代收", "代付"],
    "儲值與點數": ["儲值", "集點", "點數兌換", "紅利點數", "禮物卡", "電子票證"],
    "退款": ["退款", "退費", "退貨"],
    "發票收據": ["發票", "收據", "扣抵"],
    "捐款與勸募": ["捐款", "勸募", "募款", "募資"],
    "政治獻金": ["政治獻金", "擬參選人", "政黨"],
    "線上交易": ["購物車", "結帳", "訂單", "鑑賞期"],
    "行銷通知": ["電子報", "行銷", "推播"],
    "廣告與促銷": ["抽獎", "贈品", "促銷", "優惠券", "折扣碼"],
    "電子簽署": ["電子簽章", "線上簽署", "電子合約", "電子簽名"],
    "資料保存與刪除": ["刪除帳號", "註銷", "保存期限", "資料保存"],
    "跨境": ["海外", "外幣", "跨境", "境外"],
    "資訊安全": ["資安", "資通安全"],
    "無障礙": ["無障礙"],
}

EXAMPLE = {
    "_說明": "法規初查結果（規範/regulations.md 第 7 節）。regulations 每部法規一個物件；沒查證的只寫名稱字串。"
             "tags 用 regulations.md 第 5 節的標籤；pages 寫已存在的頁面 ID，還沒有頁面時寫功能名稱。",
    "scope": "中華民國（台灣）現行法規；依主題與第一版核心功能",
    "feasibility": {
        "overall": "有條件可行",
        "items": [
            {"item": "線上募款", "verdict": "有條件可行", "reason": "對外募款可能需要勸募許可；平台需檢核受捐單位的許可字號",
             "pages": ["D04", "D18"]},
            {"item": "會員註冊與捐款資料", "verdict": "可行", "reason": "依告知同意與遮罩做法設計即可", "pages": ["D21"]}]},
    "regulations": [
        {"name": "個人資料保護法", "authority": "個人資料保護委員會（第 1-1 條）", "verdict": "可能適用",
         "url": "https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=I0050021", "checked": "2026-11-30",
         "tags": ["個資收集", "行銷通知"],
         "requirements": [
             {"articles": "第 8 條", "summary": "蒐集個資前告知蒐集目的、類別、利用方式與當事人權利；表單旁顯示告知事項並記錄同意時間",
              "pages": ["D04", "D21"]}]},
        "消費者保護法"],
    "others": ["電子簽章法"],
}


# ---------- 檢查 ----------

def validate(d: dict, known_ids: set[str] | None = None) -> tuple[list[str], list[str]]:
    """回傳（錯誤、提醒）。錯誤會擋寫入：沒有來源卻寫了條號、初判等級不在清單內。"""
    errs, warns = [], []
    regs = d.get("regulations") or []
    if not isinstance(regs, list):
        return ["regulations 要是清單"], []
    feas = d.get("feasibility") or {}
    checked_any = False
    for r in regs:
        if isinstance(r, str):
            continue
        if not isinstance(r, dict) or not r.get("name"):
            errs.append(f"法規項目缺少 name：{r}")
            continue
        n = r["name"]
        url = r.get("url", "")
        if url:
            checked_any = True
            if not any(h in url for h in OFFICIAL):
                warns.append(f"「{n}」的來源不是全國法規資料庫或政府網站（{url}）：請改用官方來源")
            if not r.get("checked"):
                warns.append(f"「{n}」沒有查詢日期（checked），會用今天 {TODAY}")
        reqs = r.get("requirements") or []
        if reqs and not url and r.get("verdict") != "使用者提供":
            errs.append(f"「{n}」沒有來源網址卻寫了設計要求／條號：沒有來源就只寫法規名稱（regulations.md 第 1 節）")
        if r.get("verdict") and r["verdict"] not in VERDICTS:
            errs.append(f"「{n}」的 verdict「{r['verdict']}」只能用：{'、'.join(VERDICTS)}")
        if r.get("verdict") == "使用者提供":
            checked_any = True
        bad = [t for t in r.get("tags", []) if t not in TAGS]
        if bad:
            warns.append(f"「{n}」的標籤不在 regulations.md 第 5 節：{'、'.join(bad)}")
        if url and not r.get("tags"):
            warns.append(f"「{n}」沒有 tags（涉及功能標籤），之後設計功能時無法比對")
        for q in reqs:
            if not q.get("summary"):
                errs.append(f"「{n}」有設計要求缺少 summary")
            if known_ids is not None:
                miss = [p for p in q.get("pages", []) if re.fullmatch(r"[A-Z]+\d+", p) and p not in known_ids]
                if miss:
                    warns.append(f"「{n}」設計要求寫了不存在的頁面：{'、'.join(miss)}")
    bad_ex = [x.get("tag") for x in d.get("exempt_tags", []) if x.get("tag") not in TAGS]
    if bad_ex:
        warns.append(f"不需補查的標籤不在 regulations.md 第 5 節：{'、'.join(map(str, bad_ex))}")
    if regs and not feas and checked_any:
        warns.append("沒有 feasibility（可行性初判）：寫 overall 與各項目")
    if feas:
        ov = feas.get("overall", "")
        if not any(ov.startswith(x) for x in LEVELS):
            errs.append(f"feasibility.overall「{ov}」要以四個等級之一開頭：{'、'.join(LEVELS)}")
        for it in feas.get("items", []):
            if not any(str(it.get("verdict", "")).startswith(x) for x in LEVELS):
                errs.append(f"可行性項目「{it.get('item')}」的 verdict 要以四個等級之一開頭")
            if known_ids is not None:
                miss = [p for p in it.get("pages", []) if re.fullmatch(r"[A-Z]+\d+", p) and p not in known_ids]
                if miss:
                    warns.append(f"可行性項目「{it.get('item')}」寫了不存在的頁面：{'、'.join(miss)}")
    try:   # 內建法規強制用法規庫：來源或查詢日期和法規庫不同，代表另外上網查了
        import law_match
        lib = {c["name"]: c for c in law_match.load_library()}
    except Exception:   # noqa: BLE001（找不到專案設定或法規庫時不檢查）
        lib = {}
    for r in regs:
        if isinstance(r, dict) and r.get("name") in lib:
            c = lib[r["name"]]
            if (r.get("url") and r["url"] != c.get("url")) or (r.get("checked") and r["checked"] != c.get("checked")):
                errs.append(f"「{r['name']}」是內建法規：來源與查詢日期要用法規庫的（law_match.py），不要另外上網查")
        elif isinstance(r, str) and r in lib:
            warns.append(f"「{r}」是內建法規：用 law_match.py 產生的卡片內容，不要只寫名稱")
    if regs and not checked_any:
        warns.append("所有法規都沒有查證來源：能上網時依 regulations.md 第 3 節做初查；確定不能上網時可接受（第 8 節）")
    if not regs:
        warns.append("regulations 是空的：依 regulations.md 第 3 節做法規初查")
    return errs, warns


# ---------- 產生 ----------

def _cell(s: str) -> str:
    return str(s).replace("|", "／").replace("\n", " ").strip()


def _pages(xs: list[str]) -> str:
    return "、".join(xs) if xs else "—"


def overall(d: dict) -> str:
    feas = d.get("feasibility") or {}
    if feas.get("overall"):
        return feas["overall"]
    regs = d.get("regulations") or []
    if regs and all(isinstance(r, str) for r in regs):
        return "無法判斷（未做線上查證）"
    return "無法判斷"


def spec_lines(d: dict, mark: str = "") -> list[str]:
    """規格「相關法規（選填）」章的內容（含錨點）。"""
    regs = d.get("regulations") or []
    dates = sorted({r.get("checked") or TODAY for r in regs if isinstance(r, dict) and r.get("url")})
    when = dates[-1] if dates else TODAY
    out = ['<a id="regulations"></a>', "",
           f"- 狀態：AI 初步研究（{when}），須法務或主管機關確認。{mark}",
           "- 首頁對應：`index.html`「相關法規」折疊區塊（由 `law_apply.py` 產生，不手改）。",
           f"- 研究範圍：{d.get('scope') or '中華民國（台灣）現行法規；依主題與第一版核心功能'}。", "",
           f"**可行性初判：{overall(d)}**", ""]
    items = (d.get("feasibility") or {}).get("items") or []
    if items:
        out += ["| 項目 | 初判 | 原因與條件 | 影響頁面 |", "|---|---|---|---|"]
        out += [f"| {_cell(it.get('item', ''))} | {_cell(it.get('verdict', ''))} | {_cell(it.get('reason', ''))} | "
                f"{_pages(it.get('pages', []))} |" for it in items]
        out.append("")
    if regs:
        out += ["**法規清單**", "", "| 法規 | 主管機關 | 涉及功能 | 初判 | 來源（查詢日期） |", "|---|---|---|---|---|"]
        for r in regs:
            if isinstance(r, str):
                out.append(f"| {_cell(r)} | 待確認 | — | 需確認是否適用 | 未查證 |")
                continue
            if r.get("url"):
                src = f"[{'全國法規資料庫' if 'law.moj.gov.tw' in r['url'] else '官方網站'}]({r['url']})（{r.get('checked') or TODAY}）"
            else:
                src = "使用者提供" if r.get("verdict") == "使用者提供" else "未查證"
            out.append(f"| {_cell(r['name'])} | {_cell(r.get('authority') or '待確認')} | {'、'.join(r.get('tags', [])) or '—'} | "
                       f"{r.get('verdict') or '需確認是否適用'} | {src} |")
        out.append("")
    reqs = [(r["name"], q) for r in regs if isinstance(r, dict) for q in r.get("requirements") or []]
    if reqs:
        out += ["**設計要求**", "", "| 法規 | 條文 | 要求摘要 | 影響頁面 |", "|---|---|---|---|"]
        out += [f"| {_cell(n)} | {_cell(q.get('articles') or '—')} | {_cell(q['summary'])} | {_pages(q.get('pages', []))} |"
                for n, q in reqs]
        out.append("")
    if d.get("others"):
        out.append(f"- 其他可能涉及（未查證）：{'、'.join(d['others'])}")
    if d.get("exempt_tags"):
        out.append("- 不需補查的標籤：" + "、".join(f"{x['tag']}（{x.get('reason') or '使用者確認'}）" for x in d["exempt_tags"]))
    return out


def slot_html(d: dict, mark: bool = False) -> str:
    """index.html 內容區 regulations 的 HTML。"""
    esc = htmllib.escape
    regs = d.get("regulations") or []
    badge = "AI 起稿・待審閱" if mark else "AI 初步研究・須法務確認"
    parts = [f'<p class="arch-intro"><span class="ext-badge">{badge}</span> 可行性初判：<b>{esc(overall(d))}</b>。'
             "以下是 AI 依主題查證的初步結果，不是法律意見；設計要求與條文見規格「相關法規（選填）」章。</p>"]
    items = (d.get("feasibility") or {}).get("items") or []
    td = 'style="padding:6px 10px;border-top:1px solid #e3e8e6;vertical-align:top;text-align:left"'
    td_nw = td[:-1] + ';white-space:nowrap"'
    if items:
        rows = "".join(f"<tr><td {td}>{esc(it.get('item', ''))}</td><td {td_nw}>{esc(it.get('verdict', ''))}</td>"
                       f"<td {td}>{esc(it.get('reason', ''))}</td></tr>" for it in items)
        parts.append(f'<table style="width:100%;border-collapse:collapse;font-size:13.5px;margin:0 0 14px">'
                     f"<thead><tr><th {td}>項目</th><th {td}>初判</th><th {td}>原因與條件</th></tr></thead><tbody>{rows}</tbody></table>")
    if regs:
        lis = []
        for r in regs:
            if isinstance(r, str):
                lis.append(f"<li>{esc(r)}（未查證）</li>")
            elif r.get("url"):
                lis.append(f'<li><a href="{esc(r["url"])}" target="_blank" rel="noopener">{esc(r["name"])}</a>'
                           f"（{esc(r.get('authority') or '主管機關待確認')}；查詢日期 {esc(r.get('checked') or TODAY)}）</li>")
            else:
                lis.append(f"<li>{esc(r['name'])}（{esc(r.get('verdict') or '未查證')}）</li>")
        parts.append(f'<ul class="arch-intro" style="padding-left:20px">{"".join(lis)}</ul>')
    return "".join(parts)


# ---------- 解析與比對（impact.py、check.py 共用） ----------

def chapter_lines(text: str) -> list[str]:
    lines = text.split("\n")
    if HEADING not in lines:
        return []
    out = []
    for ln in lines[lines.index(HEADING) + 1:]:
        if re.match(r"^#{1,2} ", ln):
            break
        out.append(ln)
    return out


def _rows(lines: list[str], start: int) -> list[list[str]]:
    """start 之後第一張表的資料列（略過表頭與分隔列）。"""
    rows, seen = [], False
    for ln in lines[start:]:
        if ln.startswith("|"):
            seen = True
            rows.append([c.strip() for c in ln.strip().strip("|").split("|")])
        elif seen:
            break
        elif ln.startswith("**"):
            break
    return rows[2:]


def _split(cell: str) -> list[str]:
    return [] if cell in ("", "—") else [x.strip() for x in re.split(r"[、,，]", cell) if x.strip()]


def parse_spec(text: str) -> dict:
    """規格「相關法規（選填）」章 → 與 law_apply JSON 相同的結構；沒有法規清單時 regulations 為空清單。"""
    lines = chapter_lines(text)
    d: dict = {"regulations": [], "_review": any(REVIEW_MARK in ln for ln in lines)}
    regs: dict[str, dict | str] = {}
    for i, ln in enumerate(lines):
        if ln.startswith("- 研究範圍："):
            d["scope"] = ln.split("：", 1)[1].rstrip("。")
        elif m := re.match(r"\*\*可行性初判：(.+)\*\*", ln):
            d["feasibility"] = {"overall": m.group(1), "items": [
                {"item": r[0], "verdict": r[1], "reason": r[2], "pages": _split(r[3])} for r in _rows(lines, i + 1) if len(r) >= 4]}
        elif ln.startswith("**法規清單**"):
            for r in _rows(lines, i + 1):
                if len(r) < 5:
                    continue
                name, auth, tags, verdict, src = r[:5]
                link = re.search(r"\]\((https?://[^)]+)\)（([^）]*)）", src)
                if link:
                    regs[name] = {"name": name, "authority": auth, "verdict": verdict, "url": link.group(1),
                                  "checked": link.group(2), "tags": _split(tags), "requirements": []}
                elif src == "使用者提供" or verdict == "使用者提供":
                    regs[name] = {"name": name, "authority": "" if auth == "待確認" else auth, "verdict": "使用者提供",
                                  "tags": _split(tags), "requirements": []}
                else:
                    regs[name] = name
        elif ln.startswith("**設計要求**"):
            for r in _rows(lines, i + 1):
                if len(r) < 4:
                    continue
                q = {"articles": "" if r[1] == "—" else r[1], "summary": r[2], "pages": _split(r[3])}
                if isinstance(regs.get(r[0]), dict):
                    regs[r[0]]["requirements"].append(q)
                else:   # 法規清單沒有、或未查證的法規：check.py 報錯
                    d.setdefault("_orphans", []).append((r[0], q))
        elif ln.startswith("- 其他可能涉及（未查證）："):
            d["others"] = _split(ln.split("：", 1)[1])
        elif ln.startswith("- 不需補查的標籤："):
            d["exempt_tags"] = [{"tag": t.strip(), "reason": why} for t, why in
                                re.findall(r"([^（、]+)（([^）]*)）", ln.split("：", 1)[1])]
    d["regulations"] = list(regs.values())
    return d


def verified(d: dict) -> bool:
    """法規清單裡至少有一部查證過（或使用者提供）的法規；只有領域名稱時不比對標籤涵蓋。"""
    return any(isinstance(r, dict) for r in d.get("regulations", []))


def covered_tags(d: dict) -> set[str]:
    tags = {t for r in d.get("regulations", []) if isinstance(r, dict) for t in r.get("tags", [])}
    return tags | {x["tag"] for x in d.get("exempt_tags", [])}


def tag_hits(sections) -> dict[str, dict[str, list[str]]]:
    """{標籤: {頁面 ID: [命中的關鍵字]}}：只看頁面與 API 段落（不含畫面文字清單）。"""
    out: dict[str, dict[str, list[str]]] = {}
    for s in sections:
        if not re.fullmatch(r"[A-Z]+\d+", s.key):
            continue
        for tag, words in TAG_KEYWORDS.items():
            hit = [w for w in words if w in s.body]
            if hit:
                out.setdefault(tag, {})[s.key] = hit
    return out


def words_tags(text: str) -> dict[str, list[str]]:
    """一段文字（關鍵字或需求描述）命中的標籤 → 關鍵字。"""
    return {t: hit for t, ws in TAG_KEYWORDS.items() if (hit := [w for w in ws if w in text])}


def laws_for(d: dict, pid: str | None = None, tags: set[str] | None = None) -> list[tuple[str, dict]]:
    """影響頁面含 pid 的設計要求，加上涉及功能有 tags 的法規的全部設計要求（去重）。"""
    out, seen = [], set()
    for r in d.get("regulations", []):
        if not isinstance(r, dict):
            continue
        tag_match = bool(tags and set(r.get("tags", [])) & tags)
        for q in r.get("requirements", []):
            if (pid and pid in q.get("pages", [])) or tag_match:
                key = (r["name"], q.get("articles"), q.get("summary"))
                if key not in seen:
                    seen.add(key)
                    out.append((r["name"], q))
    return out


def uncovered(d: dict, hits: dict[str, dict[str, list[str]]]) -> dict[str, dict[str, list[str]]]:
    """頁面命中、但法規清單（含不需補查的標籤）沒有涵蓋的標籤。"""
    cov = covered_tags(d)
    return {t: pages for t, pages in hits.items() if t not in cov}


def merge(cur: dict, add: dict) -> dict:
    """補查結果併入目前的法規章：法規依名稱、可行性項目依項目名稱、不需補查的標籤依標籤取代或新增。"""
    out = json.loads(json.dumps(cur))
    names = [r if isinstance(r, str) else r["name"] for r in out.get("regulations", [])]
    for r in add.get("regulations", []):
        n = r if isinstance(r, str) else r["name"]
        if n in names:
            out["regulations"][names.index(n)] = r
        else:
            out["regulations"].append(r)
            names.append(n)
    fa = add.get("feasibility") or {}
    if fa:
        fo = out.setdefault("feasibility", {"overall": "", "items": []})
        if fa.get("overall"):
            fo["overall"] = fa["overall"]
        items = [it["item"] for it in fo.setdefault("items", [])]
        for it in fa.get("items", []):
            if it["item"] in items:
                fo["items"][items.index(it["item"])] = it
            else:
                fo["items"].append(it)
                items.append(it["item"])
    checked = {r["name"] for r in out["regulations"] if isinstance(r, dict)}
    others = [x for x in out.get("others", []) + add.get("others", []) if x not in checked]
    out["others"] = list(dict.fromkeys(others))
    ex = {x["tag"]: x for x in out.get("exempt_tags", [])}
    for x in add.get("exempt_tags", []):
        ex[x["tag"]] = x
    out["exempt_tags"] = [x for t, x in ex.items() if t not in {t for r in out["regulations"] if isinstance(r, dict) for t in r.get("tags", [])}]
    if "scope" in add:
        out["scope"] = add["scope"]
    return out


def replace_section(text: str, heading: str, body: list[str]) -> str:
    lines = text.split("\n")
    if heading not in lines:
        raise SystemExit(f"錯誤｜規格找不到「{heading}」章")
    i = lines.index(heading)
    j = i + 1
    while j < len(lines) and not re.match(r"^#{1,2} ", lines[j]):
        j += 1
    return "\n".join(lines[:i + 1] + [""] + body + [""] + lines[j:])


def apply(d: dict, spec_path: Path, index_path: Path, mark: bool = False) -> None:
    text = spec_path.read_text(encoding="utf-8")
    text = replace_section(text, HEADING, spec_lines(d, REVIEW_MARK if mark else ""))
    spec_path.write_text(text, encoding="utf-8")
    html = index_path.read_text(encoding="utf-8")
    new, n = re.subn(r"(<!-- \[slot:regulations\] -->).*?(<!-- \[/slot:regulations\] -->)",
                     lambda m: m.group(1) + slot_html(d, mark) + m.group(2), html, flags=re.S)
    if not n:
        raise SystemExit("錯誤｜index.html 找不到內容區 regulations")
    index_path.write_text(new, encoding="utf-8")


def main() -> int:
    args = sys.argv[1:]
    if "--example" in args:
        print(json.dumps(EXAMPLE, ensure_ascii=False, indent=2))
        return 0
    sys.path.insert(0, str(ROOT / "scripts"))
    from _common import SPEC, spec_sections
    sections = spec_sections()
    cur = parse_spec(SPEC.read_text(encoding="utf-8"))
    if "--export" in args:
        cur.pop("_review", None)
        cur.pop("_orphans", None)
        print(json.dumps(cur, ensure_ascii=False, indent=2))
        return 0
    if "--tags" in args:
        hits = tag_hits(sections)
        miss = uncovered(cur, hits)
        for tag, pages in sorted(hits.items(), key=lambda x: -len(x[1])):
            words = sorted({w for ws in pages.values() for w in ws})
            mark = "✗ 未涵蓋" if tag in miss else "✓"
            print(f"{mark}｜{tag}：{len(pages)} 頁（{'、'.join(words)}）{' '.join(sorted(pages)[:12])}{' …' if len(pages) > 12 else ''}")
        if not verified(cur):
            print("規格還沒有查證過的法規清單（以上都算未涵蓋）：依 規範/regulations.md 第 3 節做法規初查")
        return 0
    files = [a for a in args if not a.startswith("--")]
    if len(files) != 1:
        print(__doc__)
        return 2
    d = json.loads(Path(files[0]).read_text(encoding="utf-8"))
    review = "--review" in args
    if "--merge" in args:
        review = review or cur.get("_review", False)
        d = merge({k: v for k, v in cur.items() if not k.startswith("_")}, d)
    known = {s.key for s in sections}
    errs, warns = validate(d, known)
    for e in errs:
        print(f"錯誤｜{e}")
    for w in warns:
        print(f"提醒｜{w}")
    if errs:
        return 1
    if "--check" in args:
        print(f"檢查完成｜{len(warns)} 個提醒；可行性初判：{overall(d)}")
        return 0
    apply(d, SPEC, ROOT / "index.html", review)
    print(f"已寫入｜規格「相關法規（選填）」章與 index.html 相關法規區塊；可行性初判：{overall(d)}")
    print("下一步｜設計要求反映到相關頁面（依 規範/修改專案.md），規格更新紀錄加一行，執行 inventory.py 與 check.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
