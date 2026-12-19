#!/usr/bin/env python3
"""法規庫比對：拿專案內容和法規庫比對，不上網、不花 AI token。法規庫＝工具組內建的 法規庫/法規庫.json
＋本案法規庫 法規/專案法規庫.json（scripts/law_add.py 下載整理的本案法規；同名時以本案為準）。

用法：
  python3 scripts/law_match.py                    # 摘要：法規庫中可能涉及的法規、條文命中頁數與可能未符合的數量
  python3 scripts/law_match.py --gaps [ID…]       # 可能未符合：頁面觸發了某條要求，卻找不到符合跡象（AI 只看這些）
  python3 scripts/law_match.py --draft [--out <檔案>]        # 產生初查 JSON 草稿（給 law_apply.py；可行性初判由 AI 補）
  python3 scripts/law_match.py --draft --from <起稿描述.json 或需求文字檔>   # 還沒有頁面時，用需求文字比對
  python3 scripts/law_match.py --summary [--from <檔案>]   # 初查摘要：每部法規一行（預設可行性、條件、要求編號），AI 只讀這個
  python3 scripts/law_match.py --apply [--review] [--others "甲法、乙法"]   # 依法規庫直接寫入規格法規章與首頁（含可行性初判）
  python3 scripts/law_match.py --apply --refresh "甲法" ["乙法"…]   # 法規更新後：用最新卡片重寫清單裡這幾部法規（其他不動）
  python3 scripts/law_match.py --law <法規名稱>    # 印出法規庫某部法規的卡片（取代上網查）
  python3 scripts/law_match.py --list              # 列出法規庫（標出工具組內建或本案）
  python3 scripts/law_match.py --recheck <ID…>     # 功能變更後重查：這些頁面觸發的要求、符合狀態、沒涵蓋的標籤，最後一行是建議

比對方式（見 規範/regulations.md 第 11 節）：
  1. 門檻：專案文字出現卡片的 gate 關鍵字，才考慮這部法規。
  2. 觸發：要求的 trigger 關鍵字出現在某頁（scope page）或任一頁（scope project）；trigger 分組時每組都要出現。
     否定說法（「不出現購物車」）與每頁的格式行（「手機版示意圖」）不算。
  3. 符合跡象：該頁（scope page）或整份規格（scope project）出現 evidence 關鍵字就算有，否則列為「可能未符合」。
     AI 確認不適用或已用其他方式符合時，在該頁開發說明寫「【法規比對】<要求編號>：原因」，之後就不再列出。
  可行性初判直接用卡片的 feasibility（整體取最嚴重的等級）。法規庫有的法規一律用卡片內容，不上網查。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass


def library_dir() -> Path | None:
    """法規庫位置：project.json › kit.path 的 法規庫/，找不到時用 ~/NewebDoc/spec-studio/法規庫。"""
    cfg = json.loads((ROOT / "project.json").read_text(encoding="utf-8"))
    cands = []
    if (cfg.get("kit") or {}).get("path"):
        cands.append((ROOT / Path(cfg["kit"]["path"]).expanduser()).resolve() / "法規庫")
    cands.append(Path("~/NewebDoc/spec-studio/法規庫").expanduser())
    return next((c for c in cands if c.is_dir()), None)


def load_kit_library() -> list[dict]:
    """工具組 法規庫/法規庫.json 的所有卡片（舊版工具組是一部一個 JSON，也讀得到）。"""
    lib = library_dir()
    if not lib:
        return []
    single = lib / "法規庫.json"
    if single.exists():
        cards = json.loads(single.read_text(encoding="utf-8"))["laws"]
    else:
        cards = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(lib.glob("*.json"))]
    return [{**c, "_origin": "工具組"} for c in cards]


PROJECT_LIB = ROOT / "法規" / "專案法規庫.json"   # scripts/law_add.py 維護


def load_project_library() -> list[dict]:
    if not PROJECT_LIB.exists():
        return []
    return [{**c, "_origin": "本案"} for c in json.loads(PROJECT_LIB.read_text(encoding="utf-8")).get("laws", [])]


def load_library() -> list[dict]:
    """比對用的法規庫：工具組內建＋本案法規庫（同名時以本案為準）。"""
    proj = load_project_library()
    names = {c["name"] for c in proj}
    return [c for c in load_kit_library() if c["name"] not in names] + proj


META = ("- 手機版示意圖：", "- SVG 畫面原稿：", "- 區域：")   # 每頁都有的格式行，不參與比對（例如「手機版」不是手機號碼）
NEGATION = ("不", "非", "無", "未", "沒有", "禁止", "避免")


def project_pages() -> dict[str, str]:
    """{頁面 ID: 規格段落文字＋畫面文字清單}（略過 META 格式行）。"""
    from _common import spec_sections
    out = {}
    for s in spec_sections():
        if re.fullmatch(r"[A-Z]+\d+", s.key):
            body = "\n".join(ln for ln in s.body.split("\n") if not ln.strip().startswith(META))
            out[s.key] = body + "\n" + "\n".join(s.text_list)
    return out


def text_pages(path: Path) -> dict[str, str]:
    """--from：起稿描述 JSON（取各頁文字）或一般文字檔（整份當成一頁「需求」）。"""
    raw = path.read_text(encoding="utf-8")
    try:
        d = json.loads(raw)
    except ValueError:
        return {"需求": raw}
    return desc_pages(d)


def desc_pages(d: dict) -> dict[str, str]:
    """起稿描述（dict）→ {頁面 ID: 文字}，另加「需求」（頁面以外的描述）。略過 _ 開頭的欄位（工具加的參照）。"""
    def flat(o) -> str:
        if isinstance(o, str):
            return o
        if isinstance(o, dict):
            return " ".join(flat(v) for k, v in o.items() if not str(k).startswith("_"))
        if isinstance(o, list):
            return " ".join(flat(v) for v in o)
        return ""
    pages = {p["id"]: flat(p) for r in d.get("regions", []) for n in r.get("nodes", []) for p in n.get("pages", [])}
    pages["需求"] = flat({k: v for k, v in d.items() if k not in ("regions", "regulations", "feasibility")})
    return pages


def _hit(words: list[str], text: str) -> list[str]:
    return [w for w in words if w in text]


def _affirm(words: list[str], text: str) -> list[str]:
    """出現、而且不是否定說法的字：同一個子句（往前到句號、分號、冒號或換行，最多 25 字）有「不、無、未、禁止…」的不算，
    例如「不得出現售價、庫存、購物車、小物結帳」裡的購物車與結帳。"""
    out = []
    for w in words:
        for m in re.finditer(re.escape(w), text):
            before = re.split(r"[。；：:\n]", text[max(0, m.start() - 25):m.start()])[-1]
            if not any(n in before for n in NEGATION):
                out.append(w)
                break
    return out


def _trig(trigger: list, text: str, near: bool = False) -> list[str]:
    """trigger 是字串清單時任一出現即觸發；是清單的清單時，每一組都要至少出現一個字（near：要在同一行）。否定說法不算。"""
    if near and trigger and isinstance(trigger[0], list):
        return list(dict.fromkeys(w for ln in text.split("\n") for w in _trig(trigger, ln)))
    if trigger and isinstance(trigger[0], list):
        groups = [_affirm(g, text) for g in trigger]
        return [w for g in groups for w in g] if all(groups) else []
    return _affirm(trigger, text)


def match(pages: dict[str, str], library: list[dict], spec_text: str = "") -> list[dict]:
    """每部過門檻的法規 → 每條要求的觸發頁面、有符合跡象的頁面、可能未符合的頁面。"""
    corpus = "\n".join(pages.values())
    # 符合跡象不看規格「相關法規」章本身（那裡就是要求的摘要，會讓要求自己滿足自己）
    spec_text = re.sub(r"\n## 相關法規.*?(?=\n## |\Z)", "\n", spec_text, flags=re.S)
    whole = corpus + "\n" + spec_text
    out = []
    for c in library:
        gate = _affirm(c.get("gate", []), corpus)
        if not gate:
            continue
        reqs = []
        for q in c["requirements"]:
            trig = {pid: h for pid, t in pages.items() if (h := _trig(q["trigger"], t, q.get("near", False)))}
            if not trig:
                continue
            done = re.compile(rf"【法規比對】[^\n]*{re.escape(q['id'])}")   # 已確認不適用或用其他方式符合
            if q["scope"] == "page":
                met = [pid for pid in trig if _hit(q["evidence"], pages[pid]) or done.search(pages[pid])]
                gaps = [pid for pid in trig if pid not in met]
            else:
                met = list(trig) if _hit(q["evidence"], whole) or done.search(whole) else []
                gaps = [] if met else ["（全案）"]
            reqs.append({"req": q, "trigger": trig, "met": met, "gaps": gaps})
        out.append({"card": c, "gate": gate, "reqs": reqs})
    return out


SEVERITY = ["可行", "有條件可行", "高風險"]


def draft(results: list[dict], max_pages: int = 8, others: list[str] | None = None) -> dict:
    """初查 JSON（law_apply.py 格式）：法規與要求來自卡片，可行性初判用卡片的 feasibility，整體取最嚴重的等級。"""
    regs, items = [], []
    for r in results:
        c = r["card"]
        if not r["reqs"]:
            continue
        item = {"name": c["name"], "authority": c["authority"], "verdict": c.get("verdict", "可能適用"),
                "tags": c["tags"], "requirements": []}
        if c.get("url"):
            item["url"], item["checked"] = c["url"], c["checked"]
        else:   # 不在全國法規資料庫、由使用者提供的文件（例如作業規範）
            item["verdict"] = "使用者提供"
            item["authority"] = c["authority"]
        for m in r["reqs"]:
            ids = [p for p in m["trigger"] if re.fullmatch(r"[A-Z]+\d+", p)]
            item["requirements"].append({"articles": m["req"]["articles"], "summary": m["req"]["summary"],
                                         "pages": sorted(ids)[:max_pages]})
        regs.append(item)
        fe = c.get("feasibility") or {"verdict": "無法判斷", "reason": "法規庫沒有預設初判"}
        pages = sorted({p for m in r["reqs"] for p in m["trigger"] if re.fullmatch(r"[A-Z]+\d+", p)})
        items.append({"item": c["name"], "verdict": fe["verdict"], "reason": fe["reason"], "pages": pages[:6]})
    levels = [it["verdict"] for it in items if it["verdict"] in SEVERITY]
    overall = max(levels, key=SEVERITY.index) if levels else "無法判斷"
    out = {"scope": "中華民國（台灣）現行法規；依內建法規庫比對（各法規查詢日期見來源欄）",
           "regulations": regs, "feasibility": {"overall": overall, "items": items}}
    if others:
        out["others"] = others
    return out


def summary_lines(d: dict) -> list[str]:
    """初查摘要：AI 只讀這幾行（不讀整份 JSON）。"""
    reqs = {r["name"]: r["requirements"] for r in d["regulations"]}
    lines = [f"整體初判：{d['feasibility']['overall']}（{len(d['regulations'])} 部法規、{sum(len(v) for v in reqs.values())} 條設計要求）"]
    for it in sorted(d["feasibility"]["items"], key=lambda x: -SEVERITY.index(x["verdict"]) if x["verdict"] in SEVERITY else 1):
        arts = "、".join(q["articles"] for q in reqs.get(it["item"], []))
        lines.append(f"{it['verdict']}｜{it['item']}｜{it['reason']}｜{arts}｜{' '.join(it['pages']) or '—'}")
    if d.get("others"):
        lines.append(f"其他可能涉及（法規庫沒有，未查證）：{'、'.join(d['others'])}")
    return lines


def project_results(pages: dict[str, str] | None = None) -> list[dict]:
    """專案目前的比對結果；規格已有法規清單時，只比對清單內的法規（使用者刪掉的不再提）。"""
    import law_apply
    from _common import SPEC, read
    spec = read(SPEC)
    res = match(pages if pages is not None else project_pages(), load_library(), spec)
    cur = law_apply.parse_spec(spec)
    if law_apply.verified(cur):
        names = {r["name"] for r in cur["regulations"] if isinstance(r, dict)}
        res = [r for r in res if r["card"]["name"] in names]
    return res


def page_gaps(pid: str, results: list[dict]) -> list[tuple[str, dict]]:
    return [(r["card"]["name"], m["req"]) for r in results for m in r["reqs"] if pid in m["gaps"]]


def all_gaps(results: list[dict]) -> list[tuple[str, dict, list[str]]]:
    return [(r["card"]["name"], m["req"], m["gaps"]) for r in results for m in r["reqs"] if m["gaps"]]


def recheck(ids: list[str], library: list[dict]) -> int:
    """功能變更後重查：只看這些頁面。AI 依最後一行的建議決定要不要處理（規範/修改專案.md「法規判斷」）。"""
    import law_apply
    from _common import SPEC, read, spec_sections
    if not ids:
        print("用法：python3 scripts/law_match.py --recheck <頁面ID…>（這次新增或修改的頁面）")
        return 2
    spec = read(SPEC)
    pages = project_pages()
    missing = [i for i in ids if i not in pages]
    if missing:
        print(f"找不到頁面：{'、'.join(missing)}（新頁面請先建立規格段落）")
    cur = law_apply.parse_spec(spec)
    listed = {r["name"] for r in cur.get("regulations", []) if isinstance(r, dict)} if law_apply.verified(cur) else set()
    res = match(pages, library, spec)
    touched, gaps, outside = [], [], []
    for r in res:
        for m in r["reqs"]:
            hit = [i for i in ids if i in m["trigger"]] or (["（全案）"] if m["req"]["scope"] == "project" and set(ids) & set(m["trigger"]) else [])
            if not hit:
                continue
            name = r["card"]["name"]
            g = [i for i in ids if i in m["gaps"]] or (["（全案）"] if "（全案）" in m["gaps"] else [])
            state = "可能未符合" if g else "有符合跡象"
            touched.append(f"{m['req']['id']}｜{name} {m['req']['articles']}｜{state}｜{'、'.join(hit)}")
            if g:
                gaps.append(m["req"]["id"])
            if listed and name not in listed:
                outside.append(name)
    hits = law_apply.tag_hits([s for s in spec_sections(spec) if s.key in ids])
    uncovered = sorted(t for t in hits if t not in law_apply.covered_tags(cur)) if law_apply.verified(cur) else sorted(hits)
    print(f"# 法規重查：{'、'.join(ids)}\n")
    print("## 這些頁面觸發的法規要求\n")
    print("\n".join(f"- {t}" for t in touched) or "（沒有觸發任何法規要求）")
    if outside:
        print(f"\n## 觸發了規格法規清單以外的法規：{'、'.join(dict.fromkeys(outside))}（law_match.py --apply 補進清單）")
    print(f"\n## 涉及功能標籤（規範/regulations.md 第 5 節）：{'、'.join(sorted(hits)) or '—'}")
    if uncovered:
        print(f"法規清單沒有涵蓋：{'、'.join(uncovered)}")
    need = bool(gaps or uncovered or outside)
    reason = "；".join(x for x in [f"{len(gaps)} 條可能未符合（{'、'.join(gaps[:6])}）" if gaps else "",
                                   f"標籤沒有涵蓋：{'、'.join(uncovered)}" if uncovered else "",
                                   "觸發清單以外的法規" if outside else ""] if x)
    print("\n建議：" + (f"需要處理——{reason}；依 規範/regulations.md 第 10 節確認或提醒" if need else
                         f"不需要另外處理——{len(touched)} 條相關要求都找得到符合跡象，標籤都已涵蓋；更新紀錄寫一行「法規：已重查 {'、'.join(ids)}，無缺口」"))
    return 0


def main() -> int:
    args = sys.argv[1:]
    library = load_library()
    if not library:
        print("找不到法規庫（project.json › kit.path 的 法規庫/，或 ~/NewebDoc/spec-studio/法規庫）→ 依 SETUP.md 更新工具組")
        return 1
    if "--list" in args:
        for c in library:
            print(f"{c['_origin']}｜{c['group']}｜{c['name']}｜{len(c['requirements'])} 條要求｜{'、'.join(c['tags'])}｜查詢 {c['checked']}")
        return 0
    if "--recheck" in args:
        return recheck([a.upper() for a in args if re.fullmatch(r"[A-Za-z]+\d+", a)], library)
    if "--law" in args:
        name = " ".join(a for a in args if not a.startswith("--"))
        c = next((c for c in library if c["name"] == name), None) or next((c for c in library if name in c["name"]), None)
        if not c:
            print(f"法規庫沒有「{name}」→ 依 規範/regulations.md 第 12 節用 scripts/law_add.py 下載條文、整理成本案法規（search → fetch → add）")
            return 1
        print(f"{c['name']}（{c['_origin']}法規庫｜{c['kind']}｜{c['authority']}｜修正 {c.get('amended') or '—'}｜查詢 {c['checked']}）")
        print(f"來源：{c.get('url') or c.get('source')}")
        print(f"可能適用：{c['when']}｜標籤：{'、'.join(c['tags'])}")
        print(f"預設初判：{c['feasibility']['verdict']}｜{c['feasibility']['reason']}")
        for q in c["requirements"]:
            print(f"- {q['id']} {q['articles']}：{q['summary']}")
        if c.get("note"):
            print(f"備註：{c['note']}")
        return 0
    files = [a for a in args if not a.startswith("--") and not re.fullmatch(r"[A-Z]+\d+", a)]
    src = Path(args[args.index("--from") + 1]) if "--from" in args else None
    pages = text_pages(src) if src else None
    others = []
    if "--others" in args:
        others = [x.strip() for x in re.split(r"[、,，]", args[args.index("--others") + 1]) if x.strip()]
    if "--apply" in args or ("--summary" in args and not src):
        from _common import SPEC, read
        results = match(pages if pages is not None else project_pages(), library, read(SPEC))   # 初查看全部法規庫
    else:
        results = project_results(pages) if not src else match(pages, library)
    if "--summary" in args:
        print("\n".join(summary_lines(draft(results, others=others))))
        return 0
    if "--apply" in args:
        import law_apply
        from _common import SPEC, read
        new = draft(results, others=others)
        cur = law_apply.parse_spec(read(SPEC))
        if law_apply.verified(cur):   # 已有法規清單：只補法規庫中尚未列入的法規，不覆蓋既有內容
            have = {r["name"] for r in cur["regulations"] if isinstance(r, dict)}
            if "--refresh" in args:   # 法規更新後，這幾部用最新卡片重寫
                i = args.index("--refresh") + 1
                while i < len(args) and not args[i].startswith("--"):
                    have.discard(args[i])
                    i += 1
            add = {"regulations": [r for r in new["regulations"] if r["name"] not in have],
                   "feasibility": {"items": [it for it in new["feasibility"]["items"] if it["item"] not in have]},
                   "others": others}
            new = law_apply.merge({k: v for k, v in cur.items() if not k.startswith("_")}, add)
            levels = [it["verdict"] for it in new["feasibility"]["items"] if it["verdict"] in SEVERITY]
            new["feasibility"]["overall"] = max(levels, key=SEVERITY.index) if levels else new["feasibility"].get("overall", "無法判斷")
        errs, warns = law_apply.validate(new)
        if errs:
            print("\n".join("錯誤｜" + e for e in errs))
            return 1
        law_apply.apply(new, SPEC, ROOT / "index.html", "--review" in args or cur.get("_review", False))
        print("\n".join(summary_lines(new)))
        print("已寫入｜規格「相關法規（選填）」章與首頁法規區塊 → 規格更新紀錄加一行，執行 inventory.py、check.py")
        return 0
    if "--draft" in args:
        out = json.dumps(draft(results, others=others), ensure_ascii=False, indent=2)
        if "--out" in args:
            Path(args[args.index("--out") + 1]).write_text(out + "\n", encoding="utf-8")
            n = sum(1 for r in results if r["reqs"])
            print(f"已寫出草稿｜{n} 部法規、{sum(len(r['reqs']) for r in results)} 條要求（可行性初判已依卡片填好）→ law_apply.py --check")
        else:
            print(out)
        return 0
    if "--gaps" in args:
        ids = [a.upper() for a in args if re.fullmatch(r"[A-Za-z]+\d+", a)]
        gaps = all_gaps(results)
        if ids:
            gaps = [(n, q, [p for p in g if p in ids]) for n, q, g in gaps]
            gaps = [x for x in gaps if x[2]]
        for name, q, g in gaps:
            print(f"{q['id']}｜{name} {q['articles']}｜{q['summary'][:50]}…｜{' '.join(g[:10])}{' …' if len(g) > 10 else ''}"
                  f"｜沒找到：{'、'.join(q['evidence'][:4])}")
        print(f"可能未符合 {len(gaps)} 項（關鍵字比對，請 AI 逐項確認：已符合就補寫進該頁說明，真的缺就依 regulations.md 第 10 節提醒）")
        return 0
    del files
    for r in results:
        c = r["card"]
        n_gap = sum(1 for m in r["reqs"] if m["gaps"])
        print(f"{c['group']}｜{c['name']}｜門檻：{'、'.join(r['gate'][:4])}｜觸發 {len(r['reqs'])}/{len(c['requirements'])} 條｜可能未符合 {n_gap} 條")
    print(f"法規庫 {len(library)} 部，{len(results)} 部可能涉及 → --summary 初查摘要、--apply 寫入、--gaps 看可能未符合")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "scripts"))
    raise SystemExit(main())
