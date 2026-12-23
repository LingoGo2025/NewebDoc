"""版本差異：把差異整理成修改設計文件（給 RD 的 HTML、給 AI 的 Markdown）。由 versions.py 使用，指令也用 versions.py。"""
from __future__ import annotations

import base64
import difflib
import html
import re
from dataclasses import dataclass, field

from _common import API_RE, PAGE_RE

SEP = " › "          # 差異的索引：「範圍 › 部分 › 項目」
NO_SA = ("待補", "缺少", "", None)
ORDER = ["流程", "全站共用規則", "系統層規格", "決策清單", "系統架構", "共用選單", "相關法規", "名詞對照"]
PARTS = ["頁面", "基本", "API", "流程", "摘要", "明細", "開發說明", "步驟", "畫面文字", "畫面"]
RULE_PARTS = ("摘要｜關鍵規則", "明細｜欄位規格", "明細｜按鈕與導向", "明細｜本頁錯誤文案", "明細｜資料寫入")


# 頁面、規則、欄位、驗收條件等編號：HTML 不在編號中間換行（BR-B60-02、B60-Q01、AC02）
ID_RE = re.compile(r"(?<![A-Za-z0-9_-])(?:[A-Z]{1,6}\d{0,4}(?:-[A-Z]{0,4}\d{1,4}){1,2}|[A-Z]{1,4}\d{2,4})(?![A-Za-z0-9_-])")


def _ids(markup: str) -> str:
    return ID_RE.sub(r'<span class="id">\g<0></span>', markup)


def split_key(key: str) -> list[str]:
    return key.split(SEP, 2)


@dataclass
class Item:
    kind: str                                   # 新增、修改、刪除
    part: str
    label: str
    before: list = field(default_factory=list)  # [(欄位名稱, 文字)]
    after: list = field(default_factory=list)
    fill: bool = False                          # SA 原本待補，這一版補寫的規格（程式不一定要改）


@dataclass
class Group:
    scope: str
    items: list
    whole: str = ""     # 整頁新增或刪除
    details: list = field(default_factory=list)


def _lines(value, only=None) -> list:
    if value is None:
        return []
    if isinstance(value, dict):
        return [(k, v) for k, v in value.items() if (k in only if only is not None else v not in ("", "—"))]
    return [("", value)]


def _label(part: str, item: str, value) -> str:
    """項目名稱：欄位、規則等有編號的列，加上第二欄的名稱方便閱讀。"""
    item = re.sub(r"#\d+$", "", item)
    part = part.split("｜")[-1]
    if not isinstance(value, dict):
        return part if part in ("開發說明", "步驟", "基本", "流程", "API", "頁面") and not item else (item if part == "基本" else f"{part} {item if len(item) <= 24 else ''}".strip())
    values = list(value.values())
    name = values[1] if part in ("欄位規格", "業務物件", "通知", "排程與批次作業") and len(values) > 1 and len(values[1]) <= 20 else ""
    return f"{part} {item}" + (f" {name}" if name else "")


def _item(key: str, change: dict, fill: bool) -> Item:
    _, part, item = split_key(key)
    before, after = change["before"], change["after"]
    kind = "新增" if before is None else "刪除" if after is None else "修改"
    only = None
    if isinstance(before, dict) and isinstance(after, dict):
        only = [k for k in dict.fromkeys([*before, *after]) if before.get(k, "") != after.get(k, "")]
    out = Item(kind, part, _label(part, item, after if after is not None else before), _lines(before, only), _lines(after, only))
    if only is None and isinstance(after or before, dict):   # 整列新增或刪除：編號已寫在項目名稱，不重複
        head = next(iter(after or before))
        out.before, out.after = ([x for x in side if x[0] != head] for side in (out.before, out.after))
    out.fill = fill and (kind == "新增" and part.startswith(("摘要", "明細")) or item == "SA 狀態")
    if part == "畫面":
        out.label, out.before, out.after = f"畫面 {item}", [], []
    return out


def _sort(scope: str) -> tuple:
    if API_RE.match(scope):
        return 1, 0, scope
    if PAGE_RE.match(scope):
        return 0, 0, scope
    head = scope.split(":")[0]
    return 2, ORDER.index(head) if head in ORDER else len(ORDER), scope


def group(changes: dict) -> list[Group]:
    scopes: dict[str, dict] = {}
    for key, change in changes.items():
        scopes.setdefault(split_key(key)[0], {})[key] = change
    out = []
    for scope in sorted(scopes, key=_sort):
        own = scopes[scope]
        status = own.get(SEP.join((scope, "基本", "SA 狀態")))
        fill = bool(status) and status["before"] in NO_SA and status["after"] not in NO_SA
        items, texts = [], {"before": [], "after": []}
        for key, change in own.items():
            if split_key(key)[1] == "畫面文字":
                for side in texts:
                    texts[side] += [change[side]] if change[side] is not None else []
                continue
            items.append(_item(key, change, fill))
        if any(texts.values()):
            items.append(Item("修改" if all(texts.values()) else "新增" if texts["after"] else "刪除", "畫面文字", "畫面文字",
                              *([("", "、".join(texts[side]))] if texts[side] else [] for side in ("before", "after"))))
        rank = {name: n for n, name in enumerate(PARTS)}
        items.sort(key=lambda i: rank.get(i.part.split("｜")[0], 5))
        name = next((own[k] for k in (SEP.join((scope, part, "")) for part in ("頁面", "API", "流程")) if k in own), None)
        if name and (name["before"] is None or name["after"] is None):
            whole = "新增" if name["before"] is None else "刪除"
            what = "API" if API_RE.match(scope) else "流程" if scope.startswith("流程:") else "頁面"
            title = [("", name["after"] or name["before"])]
            out.append(Group(scope, [Item(whole, "頁面", f"{whole}{what}", *(([], title) if whole == "新增" else (title, [])))], whole,
                             [i for i in items if i.part not in ("頁面", "API")]))
        else:
            out.append(Group(scope, items))
    return out


def _mark(text: str, other: str | None, tag: str) -> str:
    """HTML：和另一邊不同的字加底色；差太多時不逐字標，整段對照比較好讀。"""
    if not other or len(text) + len(other) > 1600:
        return html.escape(text)
    old, new = (text, other) if tag == "del" else (other, text)
    match = difflib.SequenceMatcher(None, old, new, autojunk=False)
    if match.ratio() < 0.4:
        return html.escape(text)
    out = ""
    for op, a1, a2, b1, b2 in match.get_opcodes():
        part = html.escape(old[a1:a2] if tag == "del" else new[b1:b2])
        out += part if op == "equal" or not part else f"<{tag}>{part}</{tag}>"
    return out


class Document:
    def __init__(self, title: str, project: str, versions: list[dict], changes: dict, context: dict, images: dict, embed: bool):
        """images：{索引: (修改前的圖, 修改後的圖)}；embed＝圖直接放進 HTML（給 RD 的單一檔案），否則引用 ../圖/。"""
        self.title, self.project, self.versions, self.context, self.images, self.embed = title, project, versions, context, images, embed
        self.changes = changes
        self.groups = group(changes)

    def name(self, scope: str) -> str:
        name = self.context.get(scope, {}).get("name", "")
        if not name:
            change = next((self.changes[k] for k in (SEP.join((scope, part, "")) for part in ("頁面", "API", "流程")) if k in self.changes), {})
            name = change.get("before") or ""
        if scope.startswith("流程:"):
            return f"流程｜{name or scope[3:]}"
        return f"{scope}｜{name}" if name else scope

    def flags(self, g: Group) -> list[str]:
        """RD 動工前要先補齊的事。"""
        info = self.context.get(g.scope, {})
        if g.whole == "刪除" or not PAGE_RE.match(g.scope) or API_RE.match(g.scope):
            return []
        out = []
        if info.get("sa") in NO_SA:
            out.append("SA 規格待補：目前只有說明與畫面，還不能直接開發")
        elif info["sa"] != "完成":
            out.append(f"SA 規格是「{info['sa']}」，內容待使用者確認")
        parts = {i.part for i in g.items if not i.fill}
        if any(p in parts for p in RULE_PARTS) and "明細｜驗收條件" not in parts:
            out.append("規則、欄位或按鈕有改，驗收條件沒有跟著改，請確認是否要補")
        waiting = [next(iter(r.values()), "") for r in info.get("pending", [])] + [d["id"] for d in info.get("decisions", [])]
        if waiting and info.get("sa") not in NO_SA:
            out.append("還有待確認事項：" + "、".join(waiting))
        return out

    def warnings(self) -> list[str]:
        out = [f"{g.scope}：{flag}" for g in self.groups for flag in self.flags(g)]
        noted = {t for v in self.versions for t in v["notes"]}
        missing = [g.scope for g in self.groups if any(not i.fill for i in g.items) and not noted & {g.scope, "全部"}]
        if missing:
            out.append(f"還沒寫給 RD 的說明：{'、'.join(missing[:12])}{'…' if len(missing) > 12 else ''}（versions.py note）")
        return out

    # 內容只組一次，再輸出成 Markdown 或 HTML。
    def blocks(self) -> list[tuple]:
        out: list[tuple] = []
        meta = [("專案", self.project)] if self.project else []
        meta.append(("版本", "、".join(v["id"] for v in self.versions)))
        dates = [v["at"][:16].replace("T", " ") for v in self.versions]
        meta.append(("修改時間", dates[0] if len(set(dates)) == 1 else f"{min(dates)} ～ {max(dates)}"))
        people = "、".join(dict.fromkeys(v["author"] for v in self.versions if v.get("author")))
        meta += [("修改者", people)] if people else []
        rounds = "、".join(v["round"]["id"] for v in self.versions if v.get("round"))
        meta += [("AI 處理輪次", rounds)] if rounds else []
        out.append(("meta", meta))
        out.append(("h2", "修改摘要"))
        rows = []
        for g in self.groups:
            real = [i for i in g.items if not i.fill]
            points = "、".join(dict.fromkeys((i.kind if not g.whole else "") + i.label for i in real[:6])) + ("…" if len(real) > 6 else "")
            fills = sum(i.fill for i in g.items)
            points = "；".join(x for x in (points, f"補寫規格 {fills} 項" if fills else "") if x)
            rows.append([self.name(g.scope), points, "\n".join(self.flags(g)) or "—"])
        out.append(("table", ["對象", "修改內容", "動工前要注意"], rows, "summary"))
        reasons = self.reasons()
        if reasons:
            out += [("h2", "修改原因"), ("list", reasons)]
        general = [v["notes"]["全部"] for v in self.versions if v["notes"].get("全部")]
        if general:
            out += [("h2", "給 RD 的說明"), ("list", general)]
        real = [g for g in self.groups if any(not i.fill for i in g.items)]
        if real:
            out.append(("h2", "逐項修改"))
        for g in real:
            out += self.group_blocks(g)
        fills = [(g, [i for i in g.items if i.fill]) for g in self.groups if any(i.fill for i in g.items)]
        if fills:
            out += [("h2", "補寫的規格"), ("p", "這些頁面原本沒有 SA，這一版才把規格補上。內容不一定代表程式要改，請和現有系統核對，不一致時再確認。")]
            for g, items in fills:
                out += [("h3", self.name(g.scope)), self.table(items)]
        return out

    def reasons(self) -> list[str]:
        out = []
        for v in self.versions:
            info = v.get("round") or {}
            if info.get("summary"):
                out.append(f"{info['id']} {info['title']}：{info['summary']}")
            # 同一條補充在紀錄裡有「意見」與「回覆」兩筆：合成一條，結果以最後一筆為準（之後又改過或刪除的要重新回覆）
            notes: dict[tuple, dict] = {}
            for e in info.get("entries", []):
                notes[e.get("target", ""), e.get("note", "")] = e
            for (target, note), e in notes.items():
                place = self.name(target) if target.startswith("流程:") else target
                removed = "刪除補充：" if e.get("kind", "").startswith("刪除") else ""
                result = "：".join(x for x in (e.get("state") or "尚未回覆", e.get("detail", "")) if x)
                out.append(f"{e['id']}｜{place}｜{removed}{note}\nAI {result}")
            out += v["log"]
        return list(dict.fromkeys(out))

    def table(self, items: list[Item]) -> tuple:
        return ("table", ["項目", "類型", "修改前", "修改後"], [[i.label, i.kind, (i, "del"), (i, "ins")] for i in items], "diff")

    def group_blocks(self, g: Group) -> list[tuple]:
        info = self.context.get(g.scope, {})
        out: list[tuple] = [("h3", self.name(g.scope))]
        flags = self.flags(g)
        if flags:
            out.append(("warn", flags))
        notes = [v["notes"][g.scope] for v in self.versions if v["notes"].get(g.scope)]
        if notes:
            out.append(("note", "給 RD 的說明", notes))
        impact = [(label, "、".join(info[key][:30]) + ("…" if len(info[key]) > 30 else "")) for label, key in
                  (("所在流程", "flows"), ("業務模組", "modules"), ("相關頁面", "refs"), ("SD 文件", "sd")) if info.get(key)]
        if info.get("place"):
            impact.insert(0, ("位置", info["place"]))
        if impact and g.whole != "刪除":
            out.append(("meta", impact))
        items = [i for i in g.items if not i.fill and i.part != "畫面"]
        if g.whole == "新增":
            items = [i for i in g.details if i.part != "畫面"]
        if items:
            out.append(self.table(items))
        shown = 0
        for key, (before, after) in self.images.items():
            scope, _, item = split_key(key)
            if scope == g.scope and key in self.changes and (before or after):
                out.append(("image", f"{item}示意圖" if item in ("電腦版", "手機版") or item.startswith("頁籤") else item, before, after))
                shown += 1
        if not shown and any(i.part == "畫面" for i in [*g.items, *g.details]):
            out.append(("p", "畫面有修改；這一版改到的圖太多，沒有保留前後畫面，請看設計文件的示意圖。"))
        if g.whole != "刪除" and info.get("accept") and not (g.whole == "新增"):
            head = list(info["accept"][0])
            out += [("h4", "驗收條件（修改後的完整清單）"), ("table", head, [[r.get(h, "") for h in head] for r in info["accept"]], "plain")]
        waiting = [" ".join(v for v in r.values() if v) for r in info.get("pending", [])] + [f"{d['id']} {d['item']}" for d in info.get("decisions", [])]
        if waiting and g.whole != "刪除" and info.get("sa") not in NO_SA:
            out += [("h4", "待確認事項（先不要自行決定，做成設定或保留介面）"), ("list", waiting)]
        return out

    # ---------- 輸出 ----------

    def markdown(self) -> str:
        def cell(value) -> str:
            if isinstance(value, tuple):
                item, side = value
                lines = item.before if side == "del" else item.after
                value = "\n".join(f"{k}：{v}" if k else v for k, v in lines) or "—"
            return str(value).replace("|", "／").replace("\n", "<br>")

        out = [f"# 修改設計文件｜{self.title}", ""]
        for kind, *body in self.blocks():
            if kind in ("h2", "h3", "h4"):
                out += ["#" * int(kind[1]) + " " + body[0], ""]
            elif kind == "p":
                out += [body[0], ""]
            elif kind == "meta":
                out += [f"- {k}：{v}" for k, v in body[0]] + [""]
            elif kind == "list":
                out += ["- " + x.replace("\n", "\n  - ") for x in body[0]] + [""]
            elif kind == "warn":
                out += [f"> 注意：{x}" for x in body[0]] + [""]
            elif kind == "note":
                out += [f"**{body[0]}**", "", *(f"- {x}" for x in body[1]), ""]
            elif kind == "table":
                head, rows = body[0], body[1]
                out += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(map(cell, r)) + " |" for r in rows), ""]
            elif kind == "image":
                out += [f"- {body[0]}有修改，前後對照見同資料夾的 修改設計.html", ""]
        return "\n".join(out).rstrip() + "\n"

    def html(self) -> str:
        esc = html.escape

        def cell(value) -> str:
            if not isinstance(value, tuple):
                return _ids(esc(str(value))).replace("\n", "<br>")
            item, tag = value
            mine, other = (item.before, item.after) if tag == "del" else (item.after, item.before)
            pairs = dict(other)
            return "".join(f"<div>{f'<b>{esc(k)}</b>' if k else ''}{_ids(_mark(v, pairs.get(k), tag))}</div>" for k, v in mine) or '<span class="none">—</span>'

        def picture(path, label: str) -> str:
            if not path or not path.exists():
                return f'<figure><figcaption>{label}</figcaption><p class="none">（{"沒有保留圖檔" if path else "無"}）</p></figure>'
            src = f"data:image/svg+xml;base64,{base64.b64encode(path.read_bytes()).decode()}" if self.embed else f"../圖/{path.name}"
            return f'<figure><figcaption>{label}</figcaption><img alt="{label}" src="{src}"></figure>'

        out = []
        for kind, *body in self.blocks():
            if kind in ("h2", "h3", "h4"):
                out.append(f"<{kind}>{esc(body[0])}</{kind}>")
            elif kind == "p":
                out.append(f"<p>{esc(body[0])}</p>")
            elif kind == "meta":
                out.append('<dl class="meta">' + "".join(f"<div><dt>{esc(k)}</dt><dd>{_ids(esc(v))}</dd></div>" for k, v in body[0]) + "</dl>")
            elif kind == "list":
                out.append("<ul>" + "".join(f"<li>{_ids(esc(x))}</li>".replace("\n", "<br>") for x in body[0]) + "</ul>")
            elif kind == "warn":
                out.append('<ul class="warn">' + "".join(f"<li>{_ids(esc(x))}</li>" for x in body[0]) + "</ul>")
            elif kind == "note":
                out.append(f'<div class="note"><strong>{esc(body[0])}</strong>' + "".join(f"<p>{_ids(esc(x))}</p>" for x in body[1]) + "</div>")
            elif kind == "table":
                head, rows, style = body
                line = lambda r: "".join(f'<td class="k-{esc(c)}"><span>{esc(c)}</span></td>' if style == "diff" and n == 1 else f"<td>{cell(c)}</td>"
                                         for n, c in enumerate(r))
                out.append(f'<div class="wrap"><table class="{style}"><thead><tr>' + "".join(f"<th>{esc(h)}</th>" for h in head) + "</tr></thead><tbody>"
                           + "".join(f"<tr>{line(r)}</tr>" for r in rows) + "</tbody></table></div>")
            elif kind == "image":
                out.append(f'<h4>{esc(body[0])}</h4><div class="pair">{picture(body[1], "修改前")}{picture(body[2], "修改後")}</div>')
        return PAGE.replace("{title}", esc(f"修改設計文件｜{self.title}")).replace("{heading}", esc(self.title)).replace("{body}", "\n".join(out))


PAGE = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#22332d;font:15px/1.7 system-ui,-apple-system,"PingFang TC","Microsoft JhengHei",sans-serif}
main{max-width:1120px;margin:0 auto;padding:28px 28px 64px}
.kind{margin:0;color:#5b6f67;font-size:14px}
h1{margin:0 0 14px;font-size:26px;line-height:1.35;text-wrap:balance}
h2{margin:40px 0 12px;padding-bottom:6px;border-bottom:2px solid #cfdcd5;font-size:20px}
h3{margin:30px 0 10px;font-size:17px}
h4{margin:20px 0 8px;font-size:15px;color:#3f564d}
ul{margin:8px 0;padding-left:22px}
.meta{display:flex;flex-wrap:wrap;gap:4px 24px;margin:8px 0 12px;font-size:14px}
.meta div{display:flex;gap:8px;min-width:0}.meta dt{flex:none;color:#5b6f67}.meta dd{margin:0;overflow-wrap:anywhere}
.warn{margin:10px 0;padding:10px 14px 10px 32px;border-radius:8px;background:#fdf3e1;color:#6b4a12}
.note{margin:10px 0;padding:10px 14px;border-radius:8px;background:#e9f1fb;color:#1f3f66}.note p{margin:4px 0 0}
.wrap{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{padding:8px 10px;border:1px solid #d6e0db;text-align:left;vertical-align:top;overflow-wrap:anywhere}
th{background:#eff5f2;font-weight:650;white-space:nowrap}
.diff{min-width:600px;table-layout:fixed}.diff th:nth-child(1){width:22%}.diff th:nth-child(2){width:64px}
.summary{min-width:600px}.summary td:first-child{width:26%}.summary td:last-child{width:32%}
td b{margin-right:6px;color:#5b6f67;font-weight:600}
[class^=k-],.id{white-space:nowrap}[class^=k-] span{font-weight:650}
.k-新增 span{color:#17694f}.k-修改 span{color:#24558f}.k-刪除 span{color:#a03328}
ins{background:#cdebd9;text-decoration:none}del{background:#f8d9d3;text-decoration:line-through}
.none{color:#8a9a93}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:14px}
figure{margin:0;min-width:0}figcaption{margin-bottom:4px;color:#5b6f67;font-size:13px}
img{display:block;width:100%;height:auto;border:1px solid #d6e0db}
@media(max-width:720px){main{padding:18px 16px 40px}.pair{grid-template-columns:1fr}}
@media print{main{max-width:none;padding:0}h2,h3,h4{break-after:avoid}tr,figure{break-inside:avoid}.diff,.summary{min-width:0}ins,del,th,.warn,.note{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
</style></head>
<body><main><p class="kind">修改設計文件</p><h1>{heading}</h1>
{body}
</main></body></html>
"""
