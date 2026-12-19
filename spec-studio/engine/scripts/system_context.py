#!/usr/bin/env python3
"""補「系統層規格」的素材：從各頁、流程與系統架構章整理寫系統層需要的資料（唯讀；--skeleton 例外）。

系統層規格是 SA 的一部分，初版（全自動、階段式）保留「待補」；使用者要求補 SA 時先補本章，再逐頁補 SA。
寫法見 規範/spec-writing.md「系統層規格」。

用法：
  python3 scripts/system_context.py                 # 六個小節的素材全部列出
  python3 scripts/system_context.py 物件 狀態        # 只列某幾節：物件、狀態、權限、通知、排程、服務水準
  python3 scripts/system_context.py --module 捐款交易  # 只看名稱含關鍵字的業務模組涵蓋的頁面
  python3 scripts/system_context.py --skeleton      # 規格沒有「系統層規格」章時，加入待補骨架（放在 API 介接章之前）

素材來源：
  - 共同：規格「系統架構 › 使用者、業務模組、外部系統」表、「名詞對照」章、目前的系統層規格
  - 物件：已補 SA 頁面的「明細｜資料寫入」、流程中與資料（database）參與者的往來、開發說明提到建立／寫入的句子
  - 狀態：已補 SA 頁面的「明細｜畫面狀態」與資料寫入的初始狀態、畫面文字中的狀態詞（待…、已…、…中）、流程的分支
  - 權限：使用者表、已補 SA 頁面的「使用者與權限」、開發說明提到角色與權限的句子、各模組涵蓋頁面與區域，並印出權限表骨架
  - 通知：開發說明、SA、流程中提到通知、Email、簡訊、推播的句子；外部系統表的通知服務
  - 排程：開發說明、SA、流程中提到排程、每日／每月、定期、自動、逾期、對帳、重試的句子
  - 服務水準：全站共用規則的非功能需求、相關法規章提到保存期限的句子
"""
from __future__ import annotations

import re
import sys
from collections import OrderedDict

import dev_notes
from _common import (PAGE_RE, SPEC, SYSTEM_HEADING, SYSTEM_SKELETON, architecture_spec, draft_pages, flow_list, glossary_spec, read, spec_sections, system_spec)

TOPICS = OrderedDict([("物件", "業務物件"), ("狀態", "狀態與生命週期"), ("權限", "角色權限"),
                      ("通知", "通知"), ("排程", "排程與批次作業"), ("服務水準", "使用量與服務水準")])
KEYWORDS = {
    "物件": r"建立|新增|寫入|儲存|產生|紀錄|保存|刪除|作廢",
    "權限": r"權限|角色|僅限|只有|管理者|可檢視|可編輯|可匯出|遮罩|本組織|本人",
    "通知": r"通知|Email|E-mail|email|信件|寄送|寄出|簡訊|推播|提醒|Webhook",
    "排程": r"排程|每日|每天|每月|每週|每年|定期|批次|自動|到期|逾期|對帳|重試|補送|失效",
}
STATUS_WORD = re.compile(r"^(?:(?:待|已|未)[一-鿿]{1,5}|[一-鿿]{1,4}(?:中|失敗|成功|逾期|過期)"
                         r"|停用|啟用|草稿|上架|下架|退回|駁回|核准|作廢|暫停|終止|取消|有效|無效|公開|隱藏)$")
MSG_RE = re.compile(r"^(\w+)\s*(-+(?:\[[^\]]*\])?-*>+)\s*(\w+)\s*:\s*(.*)$")


def clip(text: str, n: int = 110) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[:n] + "…"


def sa_tables(note: dict, title: str) -> list[dict]:
    for sec in (note.get("sa") or {}).get("sections", []):
        if sec["title"].split("（")[0].endswith(title):
            return [b for b in sec["blocks"] if b["type"] == "table"]
    return []


def page_lines(note: dict, pattern: str) -> list[str]:
    """開發說明（AI 補充）與 SA 各小節中符合關鍵字的句子。"""
    out = [t for t in note.get("ai", []) if re.search(pattern, t)]
    for sec in (note.get("sa") or {}).get("sections", []):
        for b in sec["blocks"]:
            if b["type"] == "list":
                out += [t for t in b["items"] if re.search(pattern, t)]
            else:
                out += ["｜".join(r) for r in b["rows"] if re.search(pattern, "｜".join(r))]
    return list(dict.fromkeys(out))


def flow_messages(pattern: str | None = None, data_only: bool = False) -> list[str]:
    out = []
    for f in flow_list():
        alias = dict(re.findall(r'^(?:actor|participant|database|queue|collections|boundary|control|entity) "([^"]+)" as (\w+)',
                                f["source"], re.M))
        name = {v: k for k, v in alias.items()}
        data = set(re.findall(r'^database "[^"]+" as (\w+)', f["source"], re.M))
        branch = ""
        for raw in f["source"].split("\n"):
            s = raw.strip()
            if re.match(r"^(alt|else|opt)\b", s):
                branch = s
                continue
            m = MSG_RE.match(s)
            if not m or m.group(1) not in name or m.group(3) not in name:
                continue
            if data_only and not ({m.group(1), m.group(3)} & data):
                continue
            if pattern and not re.search(pattern, m.group(4)):
                continue
            where = f"【{branch}】" if branch and branch != "end" else ""
            out.append(f"{f['title']}：{name[m.group(1)]} → {name[m.group(3)]}：{clip(m.group(4), 80)}{where}")
    return out


def flow_branches() -> list[str]:
    out = []
    for f in flow_list():
        labels = [s.strip() for s in f["source"].split("\n") if re.match(r"^\s*(alt|else|opt)\b", s)]
        if labels:
            out.append(f"{f['title']}：{'｜'.join(clip(x, 40) for x in labels)}")
    return out


def print_table(head: list[str], rows: list[list[str]]) -> None:
    print("| " + " | ".join(head) + " |")
    print("|" + "---|" * len(head))
    for r in rows:
        print("| " + " | ".join(r + [""] * (len(head) - len(r))) + " |")


def common(arch, gloss, system) -> None:
    print("# 系統層規格素材\n")
    print(f"- 目前狀態：{system.status if system.exists else '規格沒有本章（先執行 --skeleton）'}")
    print("- 寫法：規範/spec-writing.md「系統層規格」；推測處標「（預設規則）」，不可推測的標「待確認」。\n")
    users = arch.tables.get("使用者", {})
    if users.get("rows"):
        print("## 使用者與角色（系統架構 › 使用者）\n")
        print_table(users["head"], users["rows"])
        print()
    if arch.modules:
        print("## 業務模組（系統架構 › 業務模組）\n")
        for mod, ids in arch.modules:
            print(f"- {mod}：{'、'.join(ids)}")
        print()
    if gloss:
        print("## 名詞對照（統一用詞；物件、狀態、角色一律用這裡的說法）\n")
        print("、".join(f"{g.term}（{clip(g.meaning, 24)}）" for g in gloss))
        print()


def topic_objects(pages, notes) -> None:
    print("## 業務物件的素材\n")
    rows = []
    for pid in pages:
        for t in sa_tables(notes.get(pid, {}), "資料寫入"):
            rows += [[pid] + r for r in t["rows"]]
    if rows:
        print("### 已補 SA 頁面的「資料寫入」（寫入資料開頭「XX：」就是業務物件）\n")
        print_table(["頁面", "情境", "寫入資料", "初始狀態"], rows)
        print()
    drafts = draft_pages()
    writes = [(pid, w) for pid in pages for w in drafts.get(pid, {}).get("writes", [])]
    if writes:
        print("### 全自動起稿描述的資料寫入（writes；括號內的狀態是初始狀態）\n")
        print("\n".join(f"- {pid}：{w}" for pid, w in writes))
        print()
    rules = [(pid, r) for pid in pages for r in drafts.get(pid, {}).get("rules", [])]
    if rules:
        print("### 全自動起稿描述的頁面業務規則（rules；常含物件的唯一性、狀態與限制）\n")
        print("\n".join(f"- {pid}：{r}" for pid, r in rules))
        print()
    msgs = flow_messages(data_only=True)
    if msgs:
        print("### 流程中與資料（database）的往來\n")
        print("\n".join(f"- {m}" for m in msgs))
        print()
    print("### 開發說明與 SA 提到建立、寫入、保存的句子\n")
    hits = [(pid, page_lines(notes.get(pid, {}), KEYWORDS["物件"])) for pid in pages]
    print("\n".join(f"- {pid}：{'／'.join(clip(x, 70) for x in ls[:4])}" for pid, ls in hits if ls) or "（無）")
    print()


def topic_states(pages, notes, sections) -> None:
    print("## 狀態與生命週期的素材\n")
    rows = []
    for pid in pages:
        for t in sa_tables(notes.get(pid, {}), "畫面狀態"):
            rows += [[pid] + r for r in t["rows"]]
    if rows:
        print("### 已補 SA 頁面的「畫面狀態」\n")
        print_table(["頁面", "狀態", "條件", "呈現"], rows)
        print()
    words: dict[str, list[str]] = {}
    for pid in pages:
        sec = sections.get(pid)
        for t in (sec.text_list if sec else []):
            t = t.strip()
            if STATUS_WORD.match(t) and t not in ("待確認", "待補"):
                words.setdefault(t, [])
                if pid not in words[t]:
                    words[t].append(pid)
    if words:
        print("### 畫面文字中的狀態詞（詞｜出現的頁面）\n")
        for w, ps in sorted(words.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            print(f"- {w}｜{'、'.join(ps[:12])}{'…' if len(ps) > 12 else ''}")
        print()
    br = flow_branches()
    if br:
        print("### 流程的分支（成功、失敗、退回等，常對應狀態轉換）\n")
        print("\n".join(f"- {b}" for b in br))
        print()


def topic_roles(pages, notes, arch, system) -> None:
    print("## 角色權限的素材\n")
    rows = []
    for pid in pages:
        for t in sa_tables(notes.get(pid, {}), "基本資訊"):
            rows += [[pid, r[1]] for r in t["rows"] if len(r) > 1 and "權限" in r[0]]
    if rows:
        print("### 已補 SA 頁面的「使用者與權限」\n")
        print_table(["頁面", "使用者與權限"], rows)
        print()
    print("### 開發說明與 SA 提到角色、權限的句子\n")
    hits = [(pid, page_lines(notes.get(pid, {}), KEYWORDS["權限"])) for pid in pages]
    print("\n".join(f"- {pid}：{'／'.join(clip(x, 70) for x in ls[:3])}" for pid, ls in hits if ls) or "（無）")
    print()
    roles = system.roles() or [r[0] for r in arch.tables.get("使用者", {}).get("rows", [])]
    print("### 權限表骨架（功能＝業務模組；角色欄依使用者表，細分角色時一個角色一欄）\n")
    head = ["功能", "涵蓋頁面"] + (roles or ["<角色>"])
    print_table(head, [[m, " ".join(ids)] for m, ids in arch.modules if set(ids) & set(pages)])
    print("\n儲存格寫：檢視、新增、修改、刪除、審核、匯出（可加資料範圍，例如「檢視（本組織）」），不能用的寫「—」。\n")


def topic_keyword(key: str, pages, notes, arch) -> None:
    label = TOPICS[key]
    print(f"## {label}的素材\n")
    hits = [(pid, page_lines(notes.get(pid, {}), KEYWORDS[key])) for pid in pages]
    print("### 開發說明與 SA 的相關句子\n")
    print("\n".join(f"- {pid}：{'／'.join(clip(x, 70) for x in ls[:4])}" for pid, ls in hits if ls) or "（無）")
    print()
    msgs = flow_messages(KEYWORDS[key])
    if msgs:
        print("### 流程中的相關步驟\n")
        print("\n".join(f"- {m}" for m in msgs))
        print()
    if key == "通知":
        ext = arch.tables.get("外部系統", {})
        hit = [r for r in ext.get("rows", []) if re.search(KEYWORDS["通知"], "｜".join(r))]
        if hit:
            print("### 外部系統表的通知服務\n")
            print_table(ext["head"], hit)
            print()


def topic_service(spec_text: str) -> None:
    print("## 使用量與服務水準的素材\n")
    start = spec_text.find("#### 非功能需求")
    if start >= 0:
        block = spec_text[start:spec_text.find("\n## ", start)]
        items = [ln[2:] for ln in block.split("\n") if ln.startswith("- ")]
        print("### 全站共用規則 › 非功能需求\n")
        print("\n".join(f"- {clip(x, 120)}" for x in items) or "（無）")
        print()
    start = spec_text.find("## 相關法規")
    if start >= 0:
        block = spec_text[start:spec_text.find("\n## ", start + 1)]
        hits = [ln.strip() for ln in block.split("\n") if re.search(r"保存|保留|年", ln) and len(ln.strip()) > 6]
        if hits:
            print("### 相關法規章提到保存期限的句子（可引用，寫法規名稱與條號）\n")
            print("\n".join(f"- {clip(x, 140)}" for x in hits[:12]))
            print()
    print("### 要問使用者的項目（選擇題，見 spec-writing.md；AI 不推測數字）\n")
    print("帳號規模、尖峰同時上線人數、尖峰時段、每月交易量、可停機維護時段、服務中斷可接受多久、"
          "資料遺失可接受範圍、資料保存年限、備份頻率\n")


def add_skeleton() -> int:
    text = read(SPEC)
    if re.search(rf"^{re.escape(SYSTEM_HEADING)}", text, re.M):
        print("略過｜規格已有「系統層規格」章")
        return 0
    pos = text.find("\n## API 介接")
    if pos < 0:
        pos = text.find("\n## 頁面")
    if pos < 0:
        print("錯誤｜找不到「## API 介接」章，無法決定位置；請手動把骨架放在「全站共用規則」章之後")
        return 1
    text = text[:pos + 1] + SYSTEM_SKELETON + "\n" + text[pos + 1:]
    SPEC.write_text(text, encoding="utf-8")
    print(f"已加入「系統層規格（待補）」骨架到 {SPEC.name}；接著執行 dev_notes.py、inventory.py、check.py，並在更新紀錄寫一行")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--skeleton" in args:
        return add_skeleton()
    module = None
    if "--module" in args:
        i = args.index("--module")
        module = args[i + 1] if i + 1 < len(args) else ""
        del args[i:i + 2]
    unknown = [a for a in args if a not in TOPICS]
    if unknown:
        print(f"錯誤｜不認得 {'、'.join(unknown)}；可用：{'、'.join(TOPICS)}")
        return 2
    topics = args or list(TOPICS)
    spec_text = read(SPEC)
    sections = {s.key: s for s in spec_sections(spec_text)}
    arch = architecture_spec(spec_text)
    pages = [k for k in sections if PAGE_RE.match(k)]
    if module is not None:
        wanted = {i for m, ids in arch.modules if module in m for i in ids}
        if not wanted:
            print(f"錯誤｜沒有名稱含「{module}」的業務模組")
            return 1
        pages = [p for p in pages if p in wanted]
    notes = dev_notes.parse()
    system = system_spec(spec_text)
    common(arch, glossary_spec(spec_text), system)
    for key in topics:
        if key == "物件":
            topic_objects(pages, notes)
        elif key == "狀態":
            topic_states(pages, notes, sections)
        elif key == "權限":
            topic_roles(pages, notes, arch, system)
        elif key == "服務水準":
            topic_service(spec_text)
        else:
            topic_keyword(key, pages, notes, arch)
    print("---\n寫法：規範/spec-writing.md「系統層規格」（六個小節的表頭、編號、推測界線、與頁面 SA 的對應）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
