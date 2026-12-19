#!/usr/bin/env python3
"""專案法規庫：把工具組法規庫沒有、但這個案子需要的法規，從全國法規資料庫下載條文、整理成卡片，變成本案內建的法規。

用法（需要連網的指令：search、fetch、check；被 AI 工具的沙盒擋住時，用允許連網的權限重新執行）：
  python3 scripts/law_add.py search <關鍵字>          # 查法規名稱與代碼（pcode），標出已廢止
  python3 scripts/law_add.py fetch <pcode>            # 下載全部條文到 法規/條文/<pcode>_<名稱>.txt（之後不必再上網）
  python3 scripts/law_add.py article <pcode> <條號…>  # 印出指定條文（先讀已下載的檔案）
  python3 scripts/law_add.py find <pcode> <關鍵字…>   # 在已下載的條文裡找含關鍵字的條號（只讀相關條文，不整部讀）
  python3 scripts/law_add.py example                  # 印出卡片範本（格式同工具組 法規庫/README.md）
  python3 scripts/law_add.py add <卡片.json>          # 檢查格式後加入 法規/專案法規庫.json（同名卡片會更新）
  python3 scripts/law_add.py list                     # 列出本案法規庫（與工具組法規庫）
  python3 scripts/law_add.py remove <法規名稱>         # 從本案法規庫移除
  python3 scripts/law_add.py check                    # 本案法規和全國法規資料庫比對修正日期，有修法或廢止就列出（不改檔）
  python3 scripts/law_add.py update <法規名稱…>        # 使用者要求更新某幾部法規（內建或本案）：線上有新版就下載條文、更新本案法規庫
  python3 scripts/law_add.py update --all             # 同上，檢查全部內建與本案法規

加入後，scripts/law_match.py 會把本案法規庫和工具組法規庫一起比對（同名時以本案為準）：
  python3 scripts/law_match.py --apply 寫進規格「相關法規」章，--gaps 看可能未符合，--recheck <ID…> 功能變更後重查。
寫法見 規範/regulations.md 第 12 節。卡片內容是 AI 依官方條文整理的初步研究，不是法律意見。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAW_DIR = ROOT / "法規"
PROJECT_LIB = LAW_DIR / "專案法規庫.json"
TEXT_DIR = LAW_DIR / "條文"
GROUPS = ["本案", "通用", "金流支付", "發票收據", "捐款"]

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

EXAMPLE = {
    "name": "停車場法",
    "pcode": "K0040011",
    "kind": "法律",
    "group": "本案",
    "authority": "交通部（第 2 條）；直轄市、縣（市）政府",
    "amended": "YYYY-MM-DD（fetch 印出的修正日期）",
    "tags": ["產業特許"],
    "gate": ["停車場", "停車費", "停車位"],
    "when": "經營收費停車場，或提供停車繳費服務",
    "verdict": "可能適用",
    "requirements": [
        {"id": "PARK-01", "articles": "第 N 條", "summary": "用自己的話寫和畫面、流程有關的要點（不整段抄條文）",
         "tags": ["產業特許"], "scope": "project", "trigger": ["停車費", "收費"], "evidence": ["收費標準", "公告"]}
    ],
    "feasibility": {"verdict": "有條件可行", "reason": "一句話說明條件"},
    "note": "選填：需要專業判斷的地方",
}


def load_project() -> list[dict]:
    if not PROJECT_LIB.exists():
        return []
    return json.loads(PROJECT_LIB.read_text(encoding="utf-8")).get("laws", [])


def save_project(laws: list[dict]) -> None:
    LAW_DIR.mkdir(exist_ok=True)
    laws = sorted(laws, key=lambda c: (GROUPS.index(c["group"]) if c.get("group") in GROUPS else 99, c["name"]))
    data = {"_說明": "本案法規庫：工具組法規庫沒有、這個案子需要的法規卡片（格式同工具組 法規庫/README.md）。"
                    "由 scripts/law_add.py 維護，scripts/law_match.py 會和工具組法規庫一起比對（同名時以本案為準）。"
                    "內容是 AI 依官方條文整理的初步研究，不是法律意見。",
            "laws": laws}
    PROJECT_LIB.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def kit_library() -> list[dict]:
    import law_match
    return law_match.load_kit_library()


def text_file(pcode: str) -> Path | None:
    return next(iter(sorted(TEXT_DIR.glob(f"{pcode}_*.txt"))), None) if TEXT_DIR.exists() else None


def read_articles(pcode: str) -> tuple[str, dict[str, str]]:
    """已下載的條文 → (標頭, {條號: 內容})。"""
    f = text_file(pcode)
    if not f:
        return "", {}
    text = f.read_text(encoding="utf-8")
    head, _, body = text.partition("\n\n第 ")
    arts = {}
    for m in re.finditer(r"(?:^|\n\n)第 ([^\s]+) 條\n(.*?)(?=\n\n第 [^\s]+ 條\n|\Z)", "第 " + body if body else "", re.S):
        arts[m.group(1)] = m.group(2).strip()
    return head, arts


def online(fn, *a):
    import law_fetch
    try:
        return fn(*a)
    except Exception as e:   # noqa: BLE001
        print(f"錯誤｜連不上全國法規資料庫（{type(e).__name__}）。AI 工具的沙盒常擋網路：請用允許連網的權限重新執行同一個指令；"
              "仍不行時請使用者在自己的終端機執行。")
        raise law_fetch.Offline() from e


def cmd_search(args: list[str]) -> int:
    import law_fetch
    kw = " ".join(args)
    rows = online(law_fetch.search, kw)
    have = {c.get("pcode"): "工具組" for c in kit_library()} | {c.get("pcode"): "本案" for c in load_project()}
    for r in rows[:20]:
        mark = f"｜已在{have[r['pcode']]}法規庫" if r["pcode"] in have else ""
        print(f"{r['pcode']}｜{r['name']}｜{r['date']}{'｜已廢止' if r['abolished'] else ''}{mark}")
    print(f"共 {len(rows)} 筆{'（只列前 20 筆）' if len(rows) > 20 else ''}；下一步：python3 scripts/law_add.py fetch <pcode>")
    return 0


def cmd_fetch(args: list[str]) -> int:
    import law_fetch
    pcode = args[0]
    info = online(law_fetch.law_page, pcode)
    if not info["articles"]:
        print(f"錯誤｜{pcode} 讀不到條文（代碼錯誤，或網站格式改變）")
        return 1
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    for old in TEXT_DIR.glob(f"{pcode}_*.txt"):
        old.unlink()
    f = TEXT_DIR / f"{pcode}_{info['name']}.txt"
    head = (f"法規名稱：{info['name']}\n{info['date_kind']}：{info['amended']}\n法規類別：{info['category']}\n"
            f"來源：{info['url']}\n下載日期：{law_fetch.TODAY}{'｜已廢止' if info['abolished'] else ''}")
    f.write_text(head + "\n\n" + "\n\n".join(f"第 {k} 條\n{v}" for k, v in info["articles"].items()) + "\n", encoding="utf-8")
    print(f"已下載｜{info['name']}｜{info['date_kind']} {info['amended']}｜{len(info['articles'])} 條"
          f"{'｜已廢止' if info['abolished'] else ''}｜{f.relative_to(ROOT)}")
    print("下一步：用 find 找相關條號、article 只讀那幾條，照 example 寫卡片，再 add。不要整部讀完。")
    return 0


def cmd_article(args: list[str]) -> int:
    import law_fetch
    pcode, nos = args[0], args[1:]
    head, arts = read_articles(pcode)
    if not arts:
        info = online(law_fetch.law_page, pcode)
        head, arts = f"{info['name']}（{info['date_kind']} {info['amended']}，線上）", info["articles"]
    print(head.split("\n")[0])
    for no in nos:
        print(f"\n第 {no} 條\n{arts.get(no, '（找不到這一條）')}")
    return 0


def cmd_find(args: list[str]) -> int:
    pcode, words = args[0], args[1:]
    head, arts = read_articles(pcode)
    if not arts:
        print(f"還沒下載 {pcode}：先執行 python3 scripts/law_add.py fetch {pcode}")
        return 1
    hits = [(no, [w for w in words if w in t]) for no, t in arts.items()]
    hits = [(no, ws) for no, ws in hits if ws]
    for no, ws in hits:
        first = next(line for line in arts[no].split("\n") if any(w in line for w in ws))
        print(f"第 {no} 條｜{'、'.join(ws)}｜{first[:70]}")
    print(f"共 {len(hits)} 條含關鍵字；用 article {pcode} <條號…> 讀全文")
    return 0


def cmd_add(args: list[str]) -> int:
    import law_fetch
    data = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    new = data if isinstance(data, list) else data.get("laws", [data])
    laws = load_project()
    kit = {c["name"]: c for c in kit_library()}
    mine = {n["name"] for n in new} | {c["name"] for c in laws}   # 本案版本取代的內建法規不算重複
    ids = {q["id"] for c in kit.values() if c["name"] not in mine for q in c.get("requirements", [])}
    ids |= {q["id"] for c in laws for q in c.get("requirements", []) if c["name"] not in {n["name"] for n in new}}
    bad = 0
    for c in new:
        c.setdefault("checked", law_fetch.TODAY)
        c.setdefault("verdict", "可能適用")
        c.setdefault("group", "本案")
        if c.get("pcode") and not c.get("url"):
            c["url"] = f"{law_fetch.BASE}/LawClass/LawAll.aspx?pcode={c['pcode']}"
        c["origin"] = "本案新增（AI 依官方條文整理）"
        errs = law_fetch.validate_card(c, ids, GROUPS)
        if c["name"] in kit and "--override" not in args and c["name"] not in {x["name"] for x in laws}:
            errs.append("工具組法規庫已有這部法規：直接用工具組的卡片（law_match.py --law）；確定要用本案版本取代時加 --override")
        if c.get("pcode") and not text_file(c["pcode"]):
            errs.append(f"還沒下載條文：先執行 python3 scripts/law_add.py fetch {c['pcode']}（卡片的條號要以官方條文為準）")
        if re.search(r"YYYY|第 N 條|用自己的話寫", json.dumps(c, ensure_ascii=False)):
            errs.append("還留著範本的佔位文字（YYYY-MM-DD、第 N 條…）")
        if errs:
            bad += 1
            print(f"✗ {c.get('name', '?')}：" + "；".join(errs))
    if bad:
        print("未加入，請修正卡片後再 add")
        return 1
    names = {c["name"] for c in new}
    save_project([c for c in laws if c["name"] not in names] + new)
    for c in new:
        print(f"已加入本案法規庫｜{c['name']}｜{len(c['requirements'])} 條要求｜{'、'.join(c['tags'])}")
    print("下一步：python3 scripts/law_match.py --apply 寫進規格「相關法規」章，再 law_match.py --gaps 看可能未符合；規格更新紀錄寫一行")
    return 0


def cmd_list() -> int:
    for c in load_project():
        print(f"本案｜{c['name']}｜{len(c['requirements'])} 條要求｜{'、'.join(c['tags'])}｜修正 {c.get('amended') or '—'}｜查詢 {c['checked']}")
    kit = kit_library()
    print(f"本案法規庫 {len(load_project())} 部；工具組法規庫另有 {len(kit)} 部（python3 scripts/law_match.py --list）")
    return 0


def cmd_remove(args: list[str]) -> int:
    name = " ".join(args)
    laws = load_project()
    keep = [c for c in laws if c["name"] != name]
    if len(keep) == len(laws):
        print(f"本案法規庫沒有「{name}」")
        return 1
    save_project(keep)
    print(f"已移除｜{name}（規格「相關法規」章裡已寫入的內容不會自動刪除，要刪時用 law_apply.py --export 修改後寫回）")
    return 0


def cmd_check() -> int:
    import law_fetch
    changed = 0
    for c in load_project():
        if not c.get("pcode"):
            print(f"略過｜{c['name']}：沒有 pcode，請人工確認（{c.get('source', '')}）")
            continue
        info = online(law_fetch.law_page, c["pcode"])
        if info["abolished"]:
            changed += 1
            print(f"✗ {c['name']}：線上顯示已廢止")
        elif info["amended"] != c.get("amended"):
            changed += 1
            print(f"! {c['name']}：線上 {info['date_kind']} {info['amended']}，卡片記錄 {c.get('amended')} → "
                  f"重新 fetch，看相關條文是否改變，更新卡片後再 add")
    print(f"本案法規庫 {len(load_project())} 部：{changed} 部需要更新")
    return 0


def cmd_update(args: list[str]) -> int:
    """使用者要求時才執行：比對線上修正日期，有新版就下載條文、把卡片寫進本案法規庫（內建法規也一樣，不擋、不警告）。"""
    import law_fetch
    kit = {c["name"]: c for c in kit_library()}
    proj = {c["name"]: c for c in load_project()}
    every = {**kit, **proj}
    if "--all" in args:
        names = list(every)
    else:
        want = " ".join(a for a in args if not a.startswith("--"))
        names = [n for n in every if n == want] or [n for n in every if want and want in n]
        if not names:
            print(f"法規庫沒有「{want}」→ 不在內建或本案法規庫的法規，用 search／fetch／add 新增（規範/regulations.md 第 12 節）")
            return 1
    updated, same, skipped = [], [], []
    laws = load_project()
    for name in names:
        c = json.loads(json.dumps(every[name]))
        if c.get("pcode"):
            info = online(law_fetch.law_page, c["pcode"])
        elif "law-out.mof.gov.tw" in c.get("url", ""):
            info = online(law_fetch.mof_page, c["url"])
            info.setdefault("articles", {})
        else:
            skipped.append(f"{name}（沒有可自動比對的官方網頁：{c.get('source', '')}）")
            continue
        if not info.get("abolished") and info.get("amended") and info["amended"] <= (c.get("amended") or ""):
            same.append(f"{name}（線上 {info.get('date_kind', '修正日期')} {info['amended']}）")
            continue
        old_date = c.get("amended") or "—"
        if info.get("articles"):
            TEXT_DIR.mkdir(parents=True, exist_ok=True)
            for f in TEXT_DIR.glob(f"{c['pcode']}_*.txt"):
                f.unlink()
            f = TEXT_DIR / f"{c['pcode']}_{info['name'] or name}.txt"
            head = (f"法規名稱：{info['name'] or name}\n{info['date_kind']}：{info['amended']}\n法規類別：{info.get('category', '')}\n"
                    f"來源：{info.get('url') or c.get('url')}\n下載日期：{law_fetch.TODAY}{'｜已廢止' if info.get('abolished') else ''}")
            f.write_text(head + "\n\n" + "\n\n".join(f"第 {k} 條\n{v}" for k, v in info["articles"].items()) + "\n", encoding="utf-8")
        c = {k: v for k, v in c.items() if not k.startswith("_")}
        c["amended"] = info.get("amended") or c.get("amended")
        c["checked"] = law_fetch.TODAY
        c["origin"] = f"本案更新（{'工具組版本' if name in kit else '本案原版'}修正日期 {old_date}，線上 {c['amended']}）"
        if info.get("abolished"):
            c["note"] = (c.get("note", "") + "；" if c.get("note") else "") + f"線上顯示已廢止（{law_fetch.TODAY} 查詢）"
        laws = [x for x in laws if x["name"] != name] + [c]
        arts = sorted({a for q in c["requirements"] for seg in re.findall(r"第\s*([0-9、，,\s\-]+?)\s*條", q["articles"])
                       for a in re.findall(r"\d+(?:-\d+)?", seg)}, key=lambda x: [int(y) for y in x.split("-")])
        updated.append((c, old_date, arts, info.get("articles", {})))
    if updated:
        save_project(laws)
    for c, old_date, arts, texts in updated:
        print(f"已更新｜{c['name']}｜修正日期 {old_date} → {c['amended']}{'｜線上顯示已廢止' if '已廢止' in c.get('note', '') else ''}"
              f"｜寫進本案法規庫（法規/專案法規庫.json）" + ("、條文已下載到 法規/條文/" if texts else ""))
        if texts and arts:
            print(f"  卡片引用的條文（請核對各要求的摘要是否還正確，要改就改卡片後 law_add.py add）：")
            for a in arts:
                body = texts.get(a)
                print(f"  - 第 {a} 條：{(body or '（這一條已不存在，請檢查）').replace(chr(10), ' ')[:160]}")
    for x in same:
        print(f"已是最新｜{x}")
    for x in skipped:
        print(f"略過｜{x}")
    if updated:
        print("下一步：核對上面的條文後，問使用者要不要重新做一次法規比對；同意後執行 "
              "python3 scripts/law_match.py --apply --refresh " + " ".join(f'"{c["name"]}"' for c, *_ in updated)
              + "，再 law_match.py --gaps，規格更新紀錄寫一行")
    return 0


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return 2
    cmd, rest = a[0], a[1:]
    try:
        if cmd == "search" and rest:
            return cmd_search(rest)
        if cmd == "fetch" and rest:
            return cmd_fetch(rest)
        if cmd == "article" and len(rest) > 1:
            return cmd_article(rest)
        if cmd == "find" and len(rest) > 1:
            return cmd_find(rest)
        if cmd == "example":
            print(json.dumps(EXAMPLE, ensure_ascii=False, indent=2))
            return 0
        if cmd == "add" and rest:
            return cmd_add(rest)
        if cmd == "list":
            return cmd_list()
        if cmd == "remove" and rest:
            return cmd_remove(rest)
        if cmd == "check":
            return cmd_check()
        if cmd == "update" and rest:
            return cmd_update(rest)
    except Exception as e:   # noqa: BLE001
        if type(e).__name__ == "Offline":
            return 3
        raise
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
