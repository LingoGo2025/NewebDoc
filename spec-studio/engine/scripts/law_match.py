#!/usr/bin/env python3
"""法規庫比對：拿專案內容和 plugin 內建的法規庫（法規庫/*.json）比對，不上網、不花 AI token。

用法：
  python3 scripts/law_match.py                    # 摘要：法規庫中可能涉及的法規、條文命中頁數與可能未符合的數量
  python3 scripts/law_match.py --gaps [ID…]       # 可能未符合：頁面觸發了某條要求，卻找不到符合跡象（AI 只看這些）
  python3 scripts/law_match.py --draft [--out <檔案>]        # 產生初查 JSON 草稿（給 law_apply.py；可行性初判由 AI 補）
  python3 scripts/law_match.py --draft --from <起稿描述.json 或需求文字檔>   # 還沒有頁面時，用需求文字比對
  python3 scripts/law_match.py --law <法規名稱>    # 印出法規庫某部法規的卡片（取代上網查）
  python3 scripts/law_match.py --list              # 列出法規庫

比對方式（見 規範/regulations.md 第 11 節）：
  1. 門檻：專案文字出現卡片的 gate 關鍵字，才考慮這部法規。
  2. 觸發：要求的 trigger 關鍵字出現在某頁（scope page）或任一頁（scope project）；trigger 分組時每組都要出現。
     否定說法（「不出現購物車」）與每頁的格式行（「手機版示意圖」）不算。
  3. 符合跡象：該頁（scope page）或整份規格（scope project）出現 evidence 關鍵字就算有，否則列為「可能未符合」。
     AI 確認不適用或已用其他方式符合時，在該頁開發說明寫「【法規比對】<要求編號>：原因」，之後就不再列出。
  關鍵字比對會誤判，結果一律由 AI 審閱後才寫入規格。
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


def load_library() -> list[dict]:
    lib = library_dir()
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(lib.glob("*.json"))] if lib else []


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

    def flat(o) -> str:
        if isinstance(o, str):
            return o
        if isinstance(o, dict):
            return " ".join(flat(v) for v in o.values())
        if isinstance(o, list):
            return " ".join(flat(v) for v in o)
        return ""
    pages = {p["id"]: flat(p) for r in d.get("regions", []) for n in r.get("nodes", []) for p in n.get("pages", [])}
    pages["需求"] = flat({k: v for k, v in d.items() if k != "regions"})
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


def draft(results: list[dict], max_pages: int = 8) -> dict:
    """初查 JSON 草稿（law_apply.py 格式）。可行性初判留給 AI 依結果補寫。"""
    regs = []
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
    return {"_說明": "law_match.py 依法規庫產生的草稿：刪掉不相關的法規與要求、補 feasibility（可行性初判），再交給 law_apply.py。",
            "scope": "中華民國（台灣）現行法規；依法規庫比對（法規庫查詢日期見各法規）",
            "regulations": regs, "feasibility": {"overall": "", "items": []}}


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


def main() -> int:
    args = sys.argv[1:]
    library = load_library()
    if not library:
        print("找不到法規庫（project.json › kit.path 的 法規庫/，或 ~/NewebDoc/spec-studio/法規庫）→ 依 SETUP.md 更新工具組")
        return 1
    if "--list" in args:
        for c in library:
            print(f"{c['group']}｜{c['name']}｜{len(c['requirements'])} 條要求｜{'、'.join(c['tags'])}｜查詢 {c['checked']}")
        return 0
    if "--law" in args:
        name = " ".join(a for a in args if not a.startswith("--"))
        c = next((c for c in library if c["name"] == name), None) or next((c for c in library if name in c["name"]), None)
        if not c:
            print(f"法規庫沒有「{name}」→ 依 規範/regulations.md 第 3 節上網查證")
            return 1
        print(f"{c['name']}（{c['kind']}｜{c['authority']}｜修正 {c.get('amended') or '—'}｜查詢 {c['checked']}）")
        print(f"來源：{c.get('url') or c.get('source')}")
        print(f"可能適用：{c['when']}｜標籤：{'、'.join(c['tags'])}")
        for q in c["requirements"]:
            print(f"- {q['id']} {q['articles']}：{q['summary']}")
        if c.get("note"):
            print(f"備註：{c['note']}")
        return 0
    files = [a for a in args if not a.startswith("--") and not re.fullmatch(r"[A-Z]+\d+", a)]
    src = Path(args[args.index("--from") + 1]) if "--from" in args else None
    pages = text_pages(src) if src else None
    results = project_results(pages) if not src else match(pages, library)
    if "--draft" in args:
        out = json.dumps(draft(results), ensure_ascii=False, indent=2)
        if "--out" in args:
            Path(args[args.index("--out") + 1]).write_text(out + "\n", encoding="utf-8")
            n = sum(1 for r in results if r["reqs"])
            print(f"已寫出草稿｜{n} 部法規、{sum(len(r['reqs']) for r in results)} 條要求 → 刪改後補 feasibility，再 law_apply.py --check")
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
    print(f"法規庫 {len(library)} 部，{len(results)} 部可能涉及 → --gaps 看可能未符合、--draft 產生初查草稿")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "scripts"))
    raise SystemExit(main())
