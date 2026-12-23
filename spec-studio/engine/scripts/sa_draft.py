#!/usr/bin/env python3
"""SA 批次起稿與摘要審閱：使用者要求補 SA 時，先由工具把能從現有資料推出的部分寫好，AI 只補需要判斷的地方。

用法：
  python3 scripts/sa_draft.py A02 A08            # 預覽起稿（不寫檔）
  python3 scripts/sa_draft.py --module 捐款交易    # 名稱含關鍵字的業務模組的所有頁面
  python3 scripts/sa_draft.py --journey 申請月租   # 規格「使用情境走查」任務名稱含關鍵字的情境經過的頁面（一個建置切片）
  python3 scripts/sa_draft.py --all              # 全部頁面
  加 --write                                      # 把「SA 規格（待補）」換成起稿，標記改（試做）；已補（試做或完成）的頁面不動
  加 --review                                     # 不起稿，改印「摘要審閱表」：只有頁面目的、關鍵規則、本頁待確認與相關決策，給使用者審閱

工具填的（來源）：頁面目的與入口（規格、網站地圖、流程上一步）、使用者與權限（系統層權限表）、本頁待確認（原有的列＋影響本頁的
D 編號決策）、頁面區塊與欄位（screens/desc/<ID>.json；沒有或示意圖已手改時用 SVG 區塊與畫面文字）、按鈕與導向（描述的按鈕、
流程下一步）、畫面狀態（畫面上的狀態詞、系統層狀態表）、資料寫入（系統層業務物件）、驗收條件骨架（流程分支、共用驗收條件）。
需要判斷的地方寫「〔AI 補：…〕」，AI 逐項換成內容（check.py 會列出還沒補完的頁面）。

前提：規格「系統層規格」章已補（試做或完成）；還是待補時先補系統層（規範/spec-writing.md「系統層規格」），本工具會停止。
寫法見 規範/spec-writing.md「SA 批次起稿與審閱」。
"""
from __future__ import annotations

import re
import sys

import dev_notes
from _common import (PAGE_ID, PAGE_RE, SPEC, TEXT_MARKER, architecture_spec, decisions_spec, draft_pages, expand_ids, flow_list, page_desc, read,
                     sitemap_tree, spec_sections, system_spec)
from sa_context import svg_blocks
from system_context import STATUS_WORD

AI = "〔AI 補：{}〕"
SA_MARK = re.compile(r"\*\*SA 規格(?:（([^）]*)）)?\*\*")
TYPE_NAME = {"text": "輸入", "select": "下拉", "date": "日期", "textarea": "多行", "upload": "上傳", "radio": "單選",
             "checkbox": "複選", "switch": "開關"}


def field_dict(f) -> dict:
    from mockup import _field
    return _field(f)


def desc_blocks(desc: dict) -> list[dict]:
    blocks = []
    for row in desc.get("rows", []) or []:
        for b in row if isinstance(row, list) else [row]:
            if isinstance(b, dict):
                blocks.append(b)
    for b in desc.get("blocks", []) or []:
        if isinstance(b, dict):
            blocks.append(b)
    return blocks


def flow_neighbors(pid: str) -> tuple[list[str], list[str], list[str]]:
    """(上一步頁面, 下一步頁面, 與本頁有關的分支標籤)。"""
    prev, nxt, branches = [], [], []
    for f in flow_list():
        order = f["order"] or [[p] for p in f["pages"]]
        for i, step in enumerate(order):
            if pid in step:
                if i:
                    prev += order[i - 1]
                if i + 1 < len(order):
                    nxt += order[i + 1]
        if pid in f["pages"]:
            branches += [f"{f['title']}：{s.strip()}" for s in f["source"].split("\n")
                         if re.match(r"^\s*(alt|else)\b", s) and s.strip() not in ("else",)]
    return list(dict.fromkeys(prev)), list(dict.fromkeys(nxt)), branches


def common_ids(spec_text: str, prefix: str) -> list[str]:
    return re.findall(rf"^\| ({prefix}-\d+) \|", spec_text, re.M)


def cf_rule(label: str, spec_text: str) -> tuple[str, str]:
    """欄位名稱對到共用欄位規則 CF（表：編號｜欄位｜規則｜錯誤）。"""
    for m in re.finditer(r"^\| (CF-\d+) \| ([^|]+) \| [^|]+ \| ([^|]*) \|", spec_text, re.M):
        names = [x.strip() for x in re.split(r"[／/、]", m.group(2))]
        if any(n and (n in label or label in n) for n in names):
            return m.group(1), m.group(3).strip()
    return "", ""


def draft_page(sec, ctx) -> list[str]:
    pid = sec.key
    spec_text, sysspec, notes = ctx["spec"], ctx["system"], ctx["notes"]
    desc, desc_state = page_desc(pid)
    raw = ctx["drafts"].get(pid, {})   # 全自動起稿描述的原始頁面：rules、writes、acceptance、buttons 的導向
    region, node, button = ctx["buttons"].get(pid, ("", "", None))
    use_desc = desc is not None and desc_state == "最新"
    m = re.search(r"^- 目前說明：(.*)$", sec.body, re.M)
    purpose = m.group(1).strip() if m else AI.format("頁面目的一句")
    prev, nxt, branches = flow_neighbors(pid)
    # 權限：系統層權限表涵蓋本頁的列
    perm = sysspec.sections.get("角色權限")
    users = []
    # 只列會用到本頁所在區域的角色（系統架構 › 使用者表的「使用區域」）
    areas = {r[0]: r[1] for r in ctx["arch"].tables.get("使用者", {}).get("rows", []) if len(r) > 1}
    in_region = lambda role: not region or not areas or any(region in v for k, v in areas.items() if k in role or role in k)
    if perm:
        for r in perm.rows:
            if pid in expand_ids(r[1] if len(r) > 1 else ""):
                users += [f"{role}：{cell}" for role, cell in zip(perm.head[2:], r[2:])
                          if cell and cell not in ("—", "-") and in_region(role)]
    users_txt = "；".join(dict.fromkeys(users)) or AI.format("使用者與權限，依系統層角色權限表")
    # 業務物件
    objs = [r for r in sysspec.rows("業務物件") if pid in expand_ids(r.get("建立與維護頁面", ""))]
    states = sysspec.states()
    manage = [b for b, mans in ctx["managed_by"].items() if pid in mans]
    out = ["**SA 規格（試做）**", "",
           "> 試做：sa_draft.py 起稿、AI 補完，待使用者審閱摘要。「摘要」給人審閱，「明細」給開發使用；通用規則見[全站共用規則](#common-rules)，"
           "跨頁的物件、狀態、權限、通知、排程見[系統層規格](#system-spec)。", ""]
    # 摘要｜頁面目的與入口
    entry = []
    if region:
        entry.append(f"網站地圖「{region}／{node}」")
    if prev:
        entry.append(f"流程上一步 {'、'.join(prev)}")
    out += ["#### 摘要｜頁面目的與入口", "", f"- {purpose}",
            f"- 使用者：{users_txt}", f"- 進入：{'；'.join(entry) or AI.format('從哪裡進入')}", ""]
    # 摘要｜關鍵規則
    out += ["#### 摘要｜關鍵規則", "", "| 編號 | 規則 |", "|---|---|"]
    rules = list(raw.get("rules", []))
    out += [f"| BR-{pid}-{i:02d} | {r}（預設規則） |" for i, r in enumerate(rules, 1)]
    out += [f"| BR-{pid}-{len(rules) + 1:02d} | {AI.format('其他顯示條件、互斥、限制、計算、權限；沒有就刪掉這列')} |", ""]
    out += ["#### 摘要｜已定案", "", "- 尚無", ""]
    # 摘要｜本頁待確認：原有的列＋影響本頁的待確認決策
    old = re.search(r"#### 摘要｜本頁待確認\n(.*?)(?=\n#### |\Z)", sec.body, re.S)
    from difflib import SequenceMatcher
    items = []   # [問題, 影響]；起稿時的通用問題「欄位、規則與導向是否符合實際作業」在補 SA 時就處理了，不保留
    for ln in (old.group(1).split("\n") if old else []):
        if re.match(r"^\| Q\d+", ln):
            c = [x.strip() for x in ln.strip().strip("|").split("|")] + ["", ""]
            if "是否符合實際作業" not in c[1]:
                items.append([c[1], c[2] or pid])
    for d in ctx["decisions"]:
        if d.status != "待確認" or pid not in expand_ids(d.impact) or any(d.id in q for q, _ in items):
            continue
        same = next((it for it in items if not re.match(r"D-\d+", it[0]) and
                     SequenceMatcher(None, it[0], d.item).ratio() > 0.6 or (it[0] and it[0] in d.item)), None)
        if same:   # 和決策清單是同一件事：改寫成引用 D 編號
            same[0], same[1] = f"{d.id}：{same[0]}", d.impact
        else:
            items.append([f"{d.id}：{d.item[:60]}", d.impact])
    rows = [f"| Q{i:02d} | {q} | {imp} |" for i, (q, imp) in enumerate(items, 1)]
    out += ["#### 摘要｜本頁待確認", ""]
    out += (["| 編號 | 問題 | 影響 |", "|---|---|---|", *rows] if rows else ["- 尚無"]) + [""]
    # 明細｜基本資訊
    blocks = desc_blocks(desc) if use_desc else []
    if blocks:
        layout = " → ".join(b.get("title") or b.get("type", "") for b in blocks)
    else:
        layout = " → ".join(k for k, _ in svg_blocks(pid)) or AI.format("頁面區塊，依 SVG 由上而下")
    post = "；".join(f"{o['業務物件']}：{(states.get(o['業務物件']) or ['—'])[0]}" for o in objs)
    out += ["#### 明細｜基本資訊", "", "| 項目 | 內容 |", "|---|---|",
            f"| 進入方式 | {'；'.join(entry) or AI.format('進入方式')} |",
            f"| 網址格式 | {AI.format('網址格式；未定寫待確認')} |",
            f"| 使用者與權限 | {users_txt} |",
            f"| 前置條件 | {AI.format('前置條件')} |",
            f"| 後置條件 | {('建立或更新 ' + post) if post else AI.format('後置條件')} |",
            f"| 頁面區塊 | {layout} |",
            f"| 資料來源 | {('由 ' + '、'.join(manage) + ' 管理') if manage else AI.format('資料來源')} |", ""]
    # 明細｜欄位規格
    fields, columns, buttons = [], [], []
    for b in blocks:
        t = b.get("type")
        if t in ("form", "filters"):
            fields += [field_dict(f) for f in b.get("fields", [])]
        if t == "table":
            columns += [str(c) for c in b.get("columns", [])]
            buttons += [f"{b.get('title', '表格')}：{a}" for a in b.get("actions", [])]
            buttons += [f"每列：{a}" for a in b.get("row_actions", [])]
        if t != "table":
            buttons += [x["label"] if isinstance(x, dict) else (x[0] if isinstance(x, list) else str(x)) for x in b.get("buttons", []) or []]
            buttons += [str(x) for x in b.get("actions", []) or [] if isinstance(x, str)]
        if t in ("choice",) and b.get("items"):
            fields.append({"label": b.get("title", "選項"), "type": "radio", "required": True,
                           "options": [i[0] if isinstance(i, list) else (i.get("title") if isinstance(i, dict) else i) for i in b["items"]]})
    out += ["#### 明細｜欄位規格", ""]
    if fields:
        out += ["| 編號 | 欄位 | 元件 | 必填 | 預設值 | 規則 | 錯誤 |", "|---|---|---|---|---|---|---|"]
        for i, f in enumerate(fields, 1):
            comp = TYPE_NAME.get(f.get("type"), "輸入")
            if f.get("options"):
                comp += "：" + "／".join(str(o) for o in f["options"])
            cf, err = cf_rule(f["label"], spec_text)
            errs = "、".join(x for x in (("CE-01" if f.get("required") else ""), err) if x) or "—"
            out.append(f"| F{i:02d} | {f['label']} | {comp} | {'是' if f.get('required') else '否'} | "
                       f"{AI.format('預設值') if f.get('type') in ('select', 'radio') else '空'} | {cf or f.get('rule') or AI.format('規則')} | {errs} |")
    elif not blocks:
        out.append(f"- {AI.format('依畫面文字與示意圖列出輸入欄位（F01 起，依 SVG 由上而下）；沒有輸入欄位寫「本頁沒有輸入欄位」')}")
    else:
        out.append("- 本頁沒有輸入欄位。")
    if columns:
        out.append(f"- 列表欄位：{'、'.join(columns)}（排序、分頁依 CB）")
    out.append("")
    # 明細｜按鈕與導向
    out += ["#### 明細｜按鈕與導向", "", "| 元件 | 條件 | 動作 |", "|---|---|---|"]
    targets = {b[0]: b[1] for b in raw.get("buttons", []) if isinstance(b, (list, tuple)) and len(b) > 1}
    for btn in dict.fromkeys(buttons):
        out.append(f"| {btn} | — | {targets.get(btn) or AI.format('導向頁面 ID、開啟的視窗或後端動作')} |")
    covered = set(re.findall(PAGE_ID, " ".join(targets.values())))
    if nxt and not set(nxt) <= covered:
        out.append(f"| {AI.format('前往下一步的按鈕')} | — | 前往 {'、'.join(p for p in nxt if p not in covered)}（流程下一步） |")
    if not buttons and not nxt:
        out.append(f"| {AI.format('按鈕、連結、頁籤、每列操作')} | — | {AI.format('動作')} |")
    out.append("")
    # 明細｜畫面狀態
    words = [t.strip() for t in sec.text_list if STATUS_WORD.match(t.strip()) and t.strip() not in ("待確認", "待補")]
    out += ["#### 明細｜畫面狀態", "", "| 狀態 | 條件 | 呈現 |", "|---|---|---|"]
    for o in objs:
        for st in states.get(o["業務物件"], []):
            out.append(f"| {o['業務物件']}．{st} | 見系統層狀態表 | {AI.format('本頁怎麼呈現')} |")
    for w in dict.fromkeys(words):
        if not any(w in x for x in out[-20:]):
            out.append(f"| {w} | {AI.format('條件')} | {AI.format('呈現')} |")
    out.append("| 共用狀態 | 載入、空資料、送出中、系統錯誤 | 依全站共用規則 |")
    out.append("")
    # 明細｜本頁錯誤文案
    out += ["#### 明細｜本頁錯誤文案（建議文案，待確認）", ""]
    if fields or not blocks:
        out += ["| 代碼 | 觸發 | 文案 |", "|---|---|---|", f"| E01 | {AI.format('本頁特有的錯誤情境；沒有就把本小節改寫成「本頁沒有特有錯誤，共用錯誤依 CE。」')} | {AI.format('文案')} |"]
    else:
        out.append("- 本頁沒有特有錯誤，共用錯誤依 CE。")
    out.append("")
    # 明細｜資料寫入
    out += ["#### 明細｜資料寫入", ""]
    writes = raw.get("writes", [])
    if writes:
        out += ["| 情境 | 寫入資料 | 初始狀態 |", "|---|---|---|"]
        for w in writes:
            m = re.search(r"[（(]狀態[：:]\s*([^）)]+)[）)]", w)
            text = re.sub(r"[（(]狀態[：:][^）)]+[）)]", "", w).strip()
            obj = next((o for o in sorted(sysspec.rows("業務物件"), key=lambda o: -len(o["業務物件"])) if o["業務物件"] in text), None)
            data = f"{obj['業務物件']}：{obj.get('主要資料', '')}" if obj else AI.format(f"「{text}」對應的業務物件：資料")
            out.append(f"| {text} | {data} | {m.group(1).strip() if m else AI.format('初始狀態')} |")
    elif objs:
        out += ["| 情境 | 寫入資料 | 初始狀態 |", "|---|---|---|"]
        for o in objs:
            out.append(f"| {AI.format('情境；唯讀時寫「讀取」')} | {o['業務物件']}：{o.get('主要資料', '')} | "
                       f"{(states.get(o['業務物件']) or ['—'])[0]} |")
    else:
        out.append(f"- {AI.format('寫入的業務物件；唯讀頁寫「本頁不寫入資料」')}")
    out.append("")
    # 明細｜驗收條件
    out += ["#### 明細｜驗收條件", "", "| 編號 | 前提 | 操作 | 預期結果 |", "|---|---|---|---|",
            ]
    acc = list(raw.get("acceptance", []))
    for i, a in enumerate(acc, 1):
        out.append(f"| AC{i:02d} | {AI.format('前提')} | {AI.format('操作')} | {a} |")
    if not acc:
        out.append(f"| AC01 | {AI.format('主要情境的前提')} | {AI.format('操作')} | {AI.format('預期結果')} |")
    start = max(len(acc), 1) + 1
    for i, br in enumerate(branches[:6], start):
        out.append(f"| AC{i:02d} | {br[:60]} | {AI.format('操作')} | {AI.format('預期結果')} |")
    cac = common_ids(spec_text, "CAC")
    out += ["", f"- 另須通過共用驗收條件 {('、'.join(cac)) if cac else 'CAC（全站共用規則）'}。", ""]
    return out


def replace_sa(text: str, sec, new_block: list[str]) -> str:
    lines = text.split("\n")
    a, b = sec.start - 1, sec.end
    block = lines[a:b]
    s = next(i for i, ln in enumerate(block) if SA_MARK.match(ln.strip()))
    e = next(i for i, ln in enumerate(block) if ln.strip() == TEXT_MARKER)
    lines[a:b] = block[:s] + new_block + block[e:]
    return "\n".join(lines)


def review(pages, ctx) -> None:
    """摘要審閱表：使用者只看摘要（目的、關鍵規則、待確認）與相關決策。"""
    print("# SA 摘要審閱（請逐頁回答：保留、修改或刪除；明細由 AI 依自查清單與 check.py 檢查）\n")
    for sec in pages:
        notes = ctx["notes"].get(sec.key, {}).get("sa", {})
        print(f"## {sec.heading}\n")
        for s in notes.get("sections", []):
            if not s["title"].startswith("摘要｜") or s["title"].endswith("已定案"):
                continue
            print(f"**{s['title'][3:]}**\n")
            for b in s["blocks"]:
                if b["type"] == "table":
                    for r in b["rows"]:
                        print(f"- {r[0]}：{'｜'.join(r[1:])}")
                else:
                    for it in b["items"]:
                        print(f"- {it}")
            print()
    ds = [d for d in ctx["decisions"] if d.status == "待確認" and any(s.key in expand_ids(d.impact) for s in pages)]
    if ds:
        print("## 這批頁面相關的待確認決策（可用 decisions.py --ask " + " ".join(d.id for d in ds[:10]) + " 一次問完）\n")
        for d in ds:
            print(f"- {d.id}｜{d.category}｜{d.item[:80]}")


def main() -> int:
    args = sys.argv[1:]
    spec_text = read(SPEC)
    sections = [s for s in spec_sections(spec_text) if PAGE_RE.match(s.key)]
    arch = architecture_spec(spec_text)
    if "--all" in args:
        pages = sections
    elif "--journey" in args:
        import uat
        kw = args[args.index("--journey") + 1] if args.index("--journey") + 1 < len(args) else ""
        hit = [j for j in uat.journeys(spec_text) if kw and kw in j["role"] + j["task"]]
        ids = {i for j in hit for i in re.findall(PAGE_ID, " ".join(j["steps"] + j["exceptions"]))}
        pages = [s for s in sections if s.key in ids]
        if not pages:
            print(f"錯誤｜規格「使用情境走查」沒有任務含「{kw}」的情境")
            return 1
    elif "--module" in args:
        kw = args[args.index("--module") + 1] if args.index("--module") + 1 < len(args) else ""
        ids = {i for m, ids in arch.modules if kw and kw in m for i in ids}
        pages = [s for s in sections if s.key in ids]
        if not pages:
            print(f"錯誤｜沒有名稱含「{kw}」的業務模組")
            return 1
    else:
        want = [a.upper() for a in args if PAGE_RE.match(a.upper())]
        pages = [s for s in sections if s.key in want]
        if not pages:
            print(__doc__)
            return 2
    tree = sitemap_tree()
    ctx = {"spec": spec_text, "system": system_spec(spec_text), "notes": dev_notes.parse(),
           "decisions": decisions_spec(spec_text)[0], "drafts": draft_pages(), "arch": arch,
           "buttons": {b.id: (r.name, n.title, b) for r in tree for n in r.nodes for b in n.buttons},
           "managed_by": {b.id: b.manage for r in tree for n in r.nodes for b in n.buttons}}
    if "--review" in args:
        review(pages, ctx)
        return 0
    if not ctx["system"].filled:
        print("停止｜規格「系統層規格」章還是待補。使用者要求補 SA 時，先補系統層（python3 scripts/next.py --task 補系統層），再執行本工具。")
        return 1
    write = "--write" in args
    text = spec_text
    done, skipped = [], []
    for sec in pages:
        m = SA_MARK.search(sec.body)
        if not m or m.group(1) != "待補":
            skipped.append(sec.key)
            continue
        block = draft_page(sec, ctx)
        if write:
            cur = next(s for s in spec_sections(text) if s.key == sec.key)
            text = replace_sa(text, cur, block)
        else:
            print(f"## {sec.heading}\n")
            print("\n".join(block))
        done.append(sec.key)
    if write and done:
        SPEC.write_text(text, encoding="utf-8")
    if "--module" in args:   # 建置切片常跨模組：提醒同一情境還需要哪些頁面
        import uat
        ids = {s.key for s in pages}
        need = set()
        for j in uat.journeys(spec_text):
            jp = set(re.findall(PAGE_ID, " ".join(j["steps"])))
            if jp & ids:
                need |= {p for p in jp - ids if SA_MARK.search(next((x.body for x in sections if x.key == p), "")) and
                         SA_MARK.search(next(x.body for x in sections if x.key == p)).group(1) == "待補"}
        if need:
            print(f"提醒｜這個模組的情境還經過 SA 待補的頁面：{'、'.join(sorted(need))}；要做成可開發的切片時一併補（--journey <任務> 或指定頁面 ID）")
    print(f"{'已起稿' if write else '預覽'}｜{len(done)} 頁：{'、'.join(done) or '—'}"
          + (f"；略過已補或沒有 SA 區塊的 {len(skipped)} 頁：{'、'.join(skipped[:12])}" if skipped else ""))
    if write and done:
        print("接著：逐頁把「〔AI 補：…〕」換成內容（python3 scripts/sa_context.py <ID> 看素材），"
              "再用 --review 產生摘要審閱表給使用者；完成後 python3 scripts/sync.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
