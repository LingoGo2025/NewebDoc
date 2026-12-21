"""網站重建：使用者補的檔案與截圖（由 rebuild.py 拆出；指令仍用 rebuild.py）。

- file：工具不下載檔案（下載連結一律略過），使用者自己下載後交給工具：存到 重建/<站台>/_下載/，擷取文字（遮蔽個資），
  在連結所在頁面的規格寫【下載內容】。
- image：使用者自己截的圖（工具瀏覽器重現不了的畫面）：存到 重建/<站台>/_截圖/，在待補清單加一項「截圖待畫」，
  由 AI 照截圖畫成向量示意圖（新頁面、某頁的狀態圖，或替換某頁示意圖）。截圖本身不放進 screens/ 與 index.html。
待補清單（todo）在 rebuild_summary。
"""
from __future__ import annotations

import csv
import io
import re
import shutil
from pathlib import Path

from _common import SCREENS, SPEC, STATES_DIR, read

from rebuild_core import *  # noqa: F401,F403
from rebuild_summary import *  # noqa: F401,F403
from rebuild_crawl import *  # noqa: F401,F403
from rebuild_build import *  # noqa: F401,F403

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic"}
TABLE_EXT = {"xlsx", "xlsm", "csv", "tsv"}


def mask_text(text: str) -> tuple[str, int]:
    """下載檔多半是真實資料：身分證字號、卡號、Email、手機一律換成示意值。回傳（遮蔽後文字, 替換處數）。"""
    from trace_svg import MASKS, MASKS_DATA
    n = 0
    for rx, rep in MASKS + MASKS_DATA:
        text, k = rx.subn(rep, text)
        n += k
    return text, n


def table_sheets(text: str, ext: str) -> list[tuple[str, list[list[str]]]]:
    if ext in ("csv", "tsv"):
        delim = "\t" if ext == "tsv" or ("\t" in text[:2000] and "," not in text[:2000]) else ","
        return [("", [r for r in csv.reader(io.StringIO(text), delimiter=delim)])]
    out: list[tuple[str, list[list[str]]]] = []
    for ln in text.splitlines():
        m = re.fullmatch(r"--- 工作表：(.*) ---", ln)
        if m:
            out.append((m.group(1), []))
        elif out and ln.strip():
            out[-1][1].append(ln.split("\t"))
    return out


def describe_file(text: str, ext: str) -> str:
    """【下載內容】的一句話：表格寫工作表、欄位與列數；文件寫頁數與開頭。"""
    if not text.strip():
        return ""
    if ext in TABLE_EXT:
        sheets = [(n, [r for r in rows if any(c.strip() for c in r)]) for n, rows in table_sheets(text, ext)]
        sheets = [(n, rows) for n, rows in sheets if rows]
        parts = []
        for name, rows in sheets[:3]:
            head = [c.strip() for c in rows[0] if c.strip()]
            parts.append((f"工作表「{name}」" if name else "") + f"欄位 {'、'.join(head[:15])}"
                         + (f"…共 {len(head)} 欄" if len(head) > 15 else "") + f"，資料 {len(rows) - 1} 列")
        return "；".join(parts) + (f"；另 {len(sheets) - 3} 個工作表" if len(sheets) > 3 else "")
    pages = len(re.findall(r"^--- 第 \d+ 頁 ---", text, re.M)) or (text.count("\f") + 1 if "\f" in text else 0)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("--- ")]
    head = re.sub(r"\s+", " ", lines[0])[:30] if lines else ""
    return (f"{pages} 頁，" if pages else "") + (f"開頭「{head}」，" if head else "") + f"約 {len(text)} 字"


def cmd_file(a) -> int:
    """使用者自己下載的檔案：存檔、擷取文字、寫【下載內容】、待補清單標已補。"""
    import refs
    st = load_state(a.site)
    src = Path(a.file).expanduser()
    if not src.is_file():
        print(f"錯誤｜找不到檔案：{src}")
        return 1
    refresh_todo(a.site, st)
    item = q = None
    if re.fullmatch(r"[Tt]\d+", a.ref):
        item = find_todo(st, a.ref)
        if item["kind"] != "下載檔案":
            print(f"錯誤｜T{item['n']} 是「{item['kind']}」，不是下載檔案；畫面用 snap 或 image 補")
            return 1
        q = page_index(st).get(item.get("dl") or "")
    else:
        q = resolve(st, a.ref)
    if q and q.get("download"):
        page, label = q.get("from"), a.label or re.sub(r"\s+", " ", q.get("link_text") or "").strip() or Path(urlparse(q["url"]).path).name
        dl = q["url"]
    elif q and q["status"] == "已讀":   # 網站上的下載鈕不是連結（工具認不出來）：掛在這一頁，要寫連結文字
        if not a.label:
            print("錯誤｜這一頁不是下載連結：要掛在這一頁時加 --label 「頁面上的按鈕或連結文字」（例如 --label 匯出 Excel）")
            return 1
        page, label, dl = q["url"], a.label, None
    else:
        print(f"錯誤｜{a.ref} 不是下載連結也不是已讀頁面（rebuild.py todo {a.site} 看下載項目的 T 編號）")
        return 1
    if item is None:   # 用序號指定時，找對應的待補項目一併標已補
        item = next((t for t in st.get("todo", []) if dl and t.get("dl") == dl), None)
    folder = WORK / a.site / "_下載"
    folder.mkdir(parents=True, exist_ok=True)
    ext = src.suffix.lower().lstrip(".") or "檔案"
    dest = folder / f"{safe_name(label) or 'download'}{src.suffix.lower()}"
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)
    text, how = refs.extract(dest)
    text, masked = mask_text(text)
    txt = None
    if text.strip():
        txt = dest.name + ".txt"
        (folder / txt).write_text(text, encoding="utf-8")
    desc = describe_file(text, ext) or f"沒有擷取到文字（{how}），內容待 AI 看檔案後補充"
    rec = {"label": label, "from": page, "dl": dl, "file": dest.name, "text": txt, "ext": ext, "desc": desc, "added": TODAY}
    downs = st.setdefault("downloads", [])
    downs[:] = [d for d in downs if not (d.get("from") == page and d["label"] == label)] + [rec]
    if item:
        mark_todo(st, f"T{item['n']}", "已補", f"使用者提供 {dest.name}")
    doc = read(SPEC)
    doc2, done = apply_downloads(a.site, st, doc)
    if doc2 != doc:
        SPEC.write_text(doc2, encoding="utf-8")
    save_state(a.site, st)
    ref = todo_ref(st)
    print(f"已存下載檔：重建/{a.site}/_下載/{dest.name}（{ref(page)}「{label}」）｜{desc}")
    if txt:
        print(f"文字：重建/{a.site}/_下載/{txt}" + (f"（{masked} 處疑似個資已換成示意值）" if masked else "")
              + "；AI 寫規格只讀這個 .txt，不讀原檔")
    else:
        print(f"沒有擷取到文字（{how}）：AI 直接看原檔一次，把版面與欄位補進規格【下載內容】（真實個資換成示意值）")
    if done:
        print(f"規格：{' '.join(done)} 已寫【下載內容】；表格的欄位定義要細到 SA 時，依 .txt 補進該頁 SA")
    else:
        print("規格：連結所在頁面還沒編號或還沒有規格段落，之後 build 會寫【下載內容】")
    if item:
        print(f"待補清單 T{item['n']} 標為已補")
    print("提醒：下載檔可能含真實資料，原檔只放在 重建/ 底下（不進 index.html）；含個資時請使用者確認能否留在專案裡")
    return 0


def cmd_image(a) -> int:
    """使用者自己截的圖：存到 _截圖/，加一項「截圖待畫」，印出 AI 接著要做的事。"""
    st = load_state(a.site)
    src = Path(a.file).expanduser()
    if not src.is_file():
        print(f"錯誤｜找不到檔案：{src}")
        return 1
    if src.suffix.lower() not in IMAGE_EXT:
        print(f"錯誤｜{src.name} 不是圖片（可用：{'、'.join(sorted(IMAGE_EXT))}）；PDF、Excel 這類檔案用 rebuild.py file")
        return 1
    if a.state_of and a.replace:
        print("錯誤｜--state-of 與 --replace 只能擇一")
        return 1
    refresh_todo(a.site, st)
    if a.todo:
        find_todo(st, a.todo)
    target = resolve(st, a.state_of or a.replace) if (a.state_of or a.replace) else None
    if target and not target.get("id"):
        print(f"錯誤｜{a.state_of or a.replace} 還沒有頁面 ID：先 plan（或 set --id）編號，再掛截圖")
        return 1
    folder = WORK / a.site / "_截圖"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{TODAY}_{safe_name(a.name) or 'screen'}{src.suffix.lower()}"
    shutil.copy2(src, dest)
    rel = f"重建/{a.site}/_截圖/{dest.name}"
    pid = target["id"] if target else ""
    if a.state_of:
        states = target.setdefault("states", [])
        old = next((x for x in states if x["label"] == a.name), None)
        if old and old.get("file") and not a.force:
            print(f"錯誤｜{pid} 已有照實際畫面擷取的狀態「{a.name}」（snap）；要改用截圖加 --force，或換一個名稱")
            return 1
        x = old or {"label": a.name}
        if not old:
            states.append(x)
        for k in ("file", "hash", "svg_sha", "svg_bsha", "changed"):
            x.pop(k, None)
        x.update(image=dest.name, manual=True, added=TODAY)
        svg = f"screens/states/{pid}_{target['name']}__{safe_name(a.name)}.svg"
        what = f"依截圖畫 {pid} 的狀態「{a.name}」"
        steps = [f"複製 `{screen_rel(pid)}` 為 `{svg}`，照截圖局部修改內容（共用區塊 `<g data-nav>` 不動）",
                 f"規格 {pid} 的「- 頁籤狀態圖：」加上「{a.name}」`{svg}`（沒有這一行時，在手機版示意圖下一行加 "
                 f"`- 頁籤狀態圖：預設「初始畫面」；「{a.name}」`{svg}``）"]
    elif a.replace:
        bak = WORK / a.site / "_備份" / TODAY
        olds = sorted(SCREENS.glob(f"{pid}_*.svg"))
        for f in olds:
            bak.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, bak / f.name)
        target["image"] = {"file": dest.name, "added": TODAY}
        what = f"依截圖改 {pid} 的示意圖"
        steps = [f"照截圖局部修改 `{screen_rel(pid)}`（只改不同的地方；舊檔已備份到 重建/{a.site}/_備份/{TODAY}/）",
                 f"規格 {pid} 的開發說明（AI 補充）加【依據資料】使用者提供的截圖 `{rel}`（{TODAY}）；欄位、按鈕有增減時同步改規格與 SA"]
    else:
        what = f"依截圖新增頁面「{a.name}」"
        steps = ["依 修改專案.md 新增頁面（編 ID、page_stub.py、網站地圖），示意圖用 mockup.py 畫成向量（不要把截圖嵌進 SVG）",
                 f"規格開發說明（AI 補充）加【依據資料】使用者提供的截圖 `{rel}`（{TODAY}）"]
    t = add_todo(st, target["url"] if target else None, "截圖待畫", what, image=dest.name)
    by = mark_todo(st, a.todo, "已補", f"使用者截圖「{a.name}」→T{t['n']}")
    save_state(a.site, st)
    print(f"已存截圖：{rel}" + (f"；待補清單 T{by['n']} 標為已補" if by else "") + f"；新增待補 T{t['n']}「{what}」")
    print("接著（AI）：")
    print(f"  0. 讀截圖 {rel} 一次（只在畫這一張時讀）；截圖上的真實個資換成示意值，網站文字照抄")
    for i, s in enumerate(steps, 1):
        print(f"  {i}. {s}")
    print(f"  {len(steps) + 1}. check.py 通過後 rebuild.py todo {a.site} --done T{t['n']}")
    print("提醒：截圖只放在 重建/ 底下（不進 index.html）；截圖畫的示意圖不是描摹，回報時說明哪些頁面依截圖、準確度較低")
    return 0


def screen_rel(pid: str) -> str:
    f = next(iter(sorted(SCREENS.glob(f"{pid}_*.svg"))), None)
    return f"screens/{f.name}" if f else f"screens/{pid}_….svg"


__all__ = [n for n in dir() if not n.startswith("__")]   # 連底線開頭的名稱也給上層模組用
