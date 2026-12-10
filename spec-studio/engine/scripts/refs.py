#!/usr/bin/env python3
"""資料起稿：整理使用者放進專案的參考資料（需求文件、簡報、試算表、舊系統截圖、會議紀錄），轉成各家 AI 都讀得到的純文字。

用法：
  python3 scripts/refs.py --init                 # 建立 參考資料/ 與說明檔（init_project.py --refs 會自動執行）
  python3 scripts/refs.py                        # 列出 參考資料/ 的檔案，並把文字擷取到 參考資料/_text/
  python3 scripts/refs.py --from "<資料夾>"       # 先把專案外的資料夾（含子資料夾）複製進 參考資料/，再擷取
  python3 scripts/refs.py --check                # 檢查 _資料摘要.md 是否已寫完（沒有〔待填〕）

支援：.md .txt .csv .tsv .json .html（直接讀）、.docx .pptx .xlsx（只用 Python 標準函式庫解析）、
.pdf（有本機 pdftotext 或 pypdf 時擷取，沒有時標「AI 直接讀」）。圖片與舊版 Office 檔（.doc .xls .ppt）
不擷取，標「AI 直接讀」或請使用者另存新格式。

擷取結果放 參考資料/_text/<原檔名>.txt，同一個檔案沒變就不重做；另產生 參考資料/_資料摘要.md 骨架
（第一次執行時），由 AI 讀完資料後填寫。以「_」或「.」開頭的檔案與資料夾是工具產生的，不算參考資料。
規則見 規範/新專案_全自動.md「資料起稿」。
"""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
REFS = ROOT / "參考資料"
TEXT_DIR = REFS / "_text"
SUMMARY = REFS / "_資料摘要.md"
README = REFS / "_說明.md"
TODO = "〔待填〕"

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

PLAIN = {".md", ".txt", ".csv", ".tsv", ".json", ".puml", ".log"}
HTML = {".html", ".htm"}
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".bmp", ".tif", ".tiff", ".svg"}
OLD_OFFICE = {".doc", ".xls", ".ppt", ".pages", ".numbers", ".key"}
IGNORE = {".DS_Store", "desktop.ini", "Thumbs.db"}

README_TEXT = """# 參考資料

把這個系統的現有資料放進這個資料夾（可以有子資料夾），放好後回到 AI 工具說「資料放好了」。

適合放的資料：

- 需求說明、企劃書、RFP、會議紀錄（Word、PDF、Markdown、純文字）
- 簡報（PowerPoint）
- 欄位清單、費率表、名詞表、報表範例（Excel、CSV）
- 舊系統或參考網站的截圖（PNG、JPG）

注意：

- 舊版 Office 檔（.doc、.xls、.ppt）請先另存成 .docx、.xlsx、.pptx。
- 含個資、帳號密碼的檔案請先遮蔽再放進來。
- 以「_」開頭的檔案與資料夾（`_text/`、`_資料摘要.md`）是工具產生的，不要手動修改 `_text/`。
"""

SUMMARY_TEXT = """# 資料摘要

> AI 讀完 `參考資料/` 後填寫（資料起稿，見 `規範/新專案_全自動.md`）。之後換 AI 或換對話時，先讀這份摘要，需要細節再回頭查原檔。
> 寫法：每項標出處（檔名＋頁碼、章節或工作表）；資料沒寫的不要推測，寫在「資料沒提到」。

## 檔案清單

〔待填〕每個檔案一行：檔名｜內容一句話｜可信度（正式文件／草稿／會議紀錄／截圖）｜日期。

## 對應起稿問題

〔待填〕依 規範/新專案_全自動.md 全自動的 10 題，逐題寫資料裡的答案與出處；資料沒寫就寫「資料沒提到」。

| 題目 | 資料裡的答案 | 出處 |
|---|---|---|
| 主要使用者或客戶 | | |
| 需要的區域 | | |
| 第一版的核心功能 | | |
| 規模 | | |
| 後台角色分工 | | |
| 已知要串接的外部系統 | | |
| 是否提供對外 API | | |
| 品牌主色 | | |
| 要移轉的舊系統 | | |
| 特殊業務規則、禁用用語、容易混淆的名詞 | | |

## 頁面與功能線索

〔待填〕資料裡提到的畫面、表單、報表、欄位、狀態、流程步驟（附出處）。

## 規則、數字與期限

〔待填〕資料明寫的費率、金額、期限、天數、資格條件與法規（附出處）；只寫資料裡有的。

## 名詞

〔待填〕資料裡的專有名詞、同一件事的不同說法。

## 互相矛盾

〔待填〕不同檔案說法不一致的地方（兩邊各寫出處）；沒有就寫「無」。這些一定要在起稿提問時問使用者。

## 資料沒提到

〔待填〕起稿需要、但資料沒寫的事；起稿提問時照全自動的方式給 AI 建議。
"""


# ---------- 擷取 ----------

def _xml(z: zipfile.ZipFile, name: str) -> ET.Element | None:
    try:
        return ET.fromstring(z.read(name))
    except (KeyError, ET.ParseError):
        return None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _para_text(p: ET.Element) -> str:
    out = []
    for el in p.iter():
        t = _local(el.tag)
        if t == "t" and el.text:
            out.append(el.text)
        elif t == "tab":
            out.append("\t")
        elif t in ("br", "cr"):
            out.append("\n")
    return "".join(out)


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        root = _xml(z, "word/document.xml")
    if root is None:
        return ""
    body = next((el for el in root if _local(el.tag) == "body"), root)
    lines: list[str] = []
    for el in body:
        t = _local(el.tag)
        if t == "p":
            lines.append(_para_text(el))
        elif t == "tbl":
            for tr in (x for x in el.iter() if _local(x.tag) == "tr"):
                cells = [" ".join(_para_text(p) for p in tc.iter() if _local(p.tag) == "p").strip()
                         for tc in tr if _local(tc.tag) == "tc"]
                lines.append("| " + " | ".join(c.replace("|", "／") for c in cells) + " |")
            lines.append("")
    return "\n".join(lines)


def _slide_no(name: str) -> str:
    return re.search(r"(\d+)\.xml$", name).group(1)


def pptx_text(path: Path) -> str:
    out: list[str] = []
    with zipfile.ZipFile(path) as z:
        names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                       key=lambda n: int(_slide_no(n)))
        for n in names:
            root = _xml(z, n)
            if root is None:
                continue
            out.append(f"--- 投影片 {_slide_no(n)} ---")
            out += [t for t in (_para_text(p).strip() for p in root.iter() if _local(p.tag) == "p") if t]
            note = _xml(z, n.replace("slides/slide", "notesSlides/notesSlide"))
            if note is not None:
                notes = [t for t in (_para_text(p).strip() for p in note.iter() if _local(p.tag) == "p") if t and not t.isdigit()]
                if notes:
                    out.append("（備忘稿）" + " ".join(notes))
            out.append("")
    return "\n".join(out)


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref or "A")
    n = 0
    for ch in letters.group(0) if letters else "A":
        n = n * 26 + ord(ch) - 64
    return n - 1


def xlsx_text(path: Path) -> str:
    out: list[str] = []
    with zipfile.ZipFile(path) as z:
        shared: list[str] = []
        sroot = _xml(z, "xl/sharedStrings.xml")
        if sroot is not None:
            for si in (x for x in sroot if _local(x.tag) == "si"):
                shared.append("".join(t.text or "" for t in si.iter() if _local(t.tag) == "t"))
        wb = _xml(z, "xl/workbook.xml")
        rels = _xml(z, "xl/_rels/workbook.xml.rels")
        target = {r.get("Id"): r.get("Target", "") for r in (rels if rels is not None else [])}
        sheets = []
        if wb is not None:
            for s in (x for x in wb.iter() if _local(x.tag) == "sheet"):
                rid = next((v for k, v in s.attrib.items() if _local(k) == "id"), "")
                t = target.get(rid, "").lstrip("/")
                sheets.append((s.get("name", ""), t if t.startswith("xl/") else "xl/" + t))
        if not sheets:
            sheets = [(Path(n).stem, n) for n in sorted(z.namelist()) if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
        for name, part in sheets:
            root = _xml(z, part)
            if root is None:
                continue
            out.append(f"--- 工作表：{name} ---")
            for row in (x for x in root.iter() if _local(x.tag) == "row"):
                cells: dict[int, str] = {}
                for c in (x for x in row if _local(x.tag) == "c"):
                    kind = c.get("t")
                    v = next((x for x in c if _local(x.tag) == "v"), None)
                    if kind == "s" and v is not None and (v.text or "").isdigit():
                        val = shared[int(v.text)] if int(v.text) < len(shared) else ""
                    elif kind == "inlineStr":
                        val = "".join(t.text or "" for t in c.iter() if _local(t.tag) == "t")
                    else:
                        val = v.text if v is not None and v.text else ""
                    if val.strip():
                        cells[_col_index(c.get("r", ""))] = val.strip().replace("\n", " ")
                if cells:
                    width = max(cells) + 1
                    out.append("\t".join(cells.get(i, "") for i in range(width)))
            out.append("")
    return "\n".join(out)


def pdf_text(path: Path) -> tuple[str, str]:
    """回傳（文字, 方法）；本機沒有可用工具時文字為空。"""
    tool = shutil.which("pdftotext")
    if tool:
        r = subprocess.run([tool, "-layout", "-enc", "UTF-8", str(path), "-"], capture_output=True)
        if r.returncode == 0:
            return r.stdout.decode("utf-8", errors="replace"), "pdftotext"
    try:
        import pypdf   # 選用，沒有安裝就略過
        reader = pypdf.PdfReader(str(path))
        return "\n".join(f"--- 第 {i} 頁 ---\n{(pg.extract_text() or '').strip()}"
                         for i, pg in enumerate(reader.pages, 1)), "pypdf"
    except Exception:   # 未安裝或檔案加密、損毀
        return "", ""


def html_text(path: Path) -> str:
    s = path.read_text(encoding="utf-8", errors="replace")
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n\s*\n+", "\n\n", html.unescape(s)).strip()


def extract(path: Path) -> tuple[str, str]:
    """回傳（文字或空字串, 狀態說明）。"""
    suf = path.suffix.lower()
    try:
        if suf in PLAIN:
            return path.read_text(encoding="utf-8", errors="replace"), "已擷取"
        if suf in HTML:
            return html_text(path), "已擷取"
        if suf == ".docx":
            return docx_text(path), "已擷取"
        if suf == ".pptx":
            return pptx_text(path), "已擷取"
        if suf == ".xlsx" or suf == ".xlsm":
            return xlsx_text(path), "已擷取"
        if suf == ".pdf":
            text, how = pdf_text(path)
            if text.strip():
                return text, f"已擷取（{how}）"
            return "", "AI 直接讀（本機沒有 pdftotext／pypdf，或是掃描檔）"
    except (zipfile.BadZipFile, OSError, ET.ParseError) as e:
        return "", f"讀取失敗：{e.__class__.__name__}（請使用者確認檔案能否正常開啟）"
    if suf in IMAGES:
        return "", "AI 直接看圖"
    if suf in OLD_OFFICE:
        return "", "請另存為 .docx／.xlsx／.pptx（或由 AI 直接讀）"
    return "", "不支援的格式（請使用者說明內容或轉成 PDF）"


# ---------- 主流程 ----------

def ref_files(base: Path = REFS) -> list[Path]:
    """參考資料（不含 _ 或 . 開頭的檔案與資料夾）。"""
    out = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if not p.is_file() or p.name in IGNORE or any(part.startswith(("_", ".")) for part in rel.parts):
            continue
        out.append(p)
    return out


def init() -> None:
    REFS.mkdir(exist_ok=True)
    if not README.exists():
        README.write_text(README_TEXT, encoding="utf-8")
    print(f"已建立｜{REFS.relative_to(ROOT)}/（說明見 {README.name}）")


def copy_from(src: Path) -> int:
    src = src.expanduser().resolve()
    if not src.is_dir():
        print(f"錯誤｜找不到資料夾 {src}")
        return 1
    if src == REFS.resolve():
        return 0
    init()
    n = 0
    for p in ref_files(src):
        dest = REFS / p.relative_to(src)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or dest.stat().st_size != p.stat().st_size or dest.stat().st_mtime < p.stat().st_mtime:
            shutil.copy2(p, dest)
            n += 1
    print(f"已複製｜{src} → {REFS.relative_to(ROOT)}/（{n} 個檔案更新）")
    return 0


def size_text(n: int) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"


def scan() -> int:
    if not REFS.is_dir():
        print("找不到 參考資料/；先執行 python3 scripts/refs.py --init，請使用者把資料放進去")
        return 1
    files = ref_files()
    if not files:
        print(f"{REFS.relative_to(ROOT)}/ 還沒有資料；請使用者把需求文件、簡報、截圖等放進去（說明見 {README.name}）")
        return 1
    TEXT_DIR.mkdir(exist_ok=True)
    rows, direct, total = [], [], 0
    for p in files:
        rel = p.relative_to(REFS)
        out = TEXT_DIR / (rel.as_posix().replace("/", "__") + ".txt")
        if out.exists() and out.stat().st_mtime >= p.stat().st_mtime:
            text, status = out.read_text(encoding="utf-8").split("\n\n", 1)[-1], "已擷取（沿用）"
        else:
            text, status = extract(p)
            if text.strip():
                out.write_text(f"# 來源：參考資料/{rel.as_posix()}\n\n{text.strip()}\n", encoding="utf-8")
            elif out.exists():
                out.unlink()
        chars = len(text.strip())
        total += chars
        if not chars:
            direct.append(rel.as_posix())
        if not chars and status.startswith("已擷取"):
            status = "沒有文字（AI 直接讀）"
        rows.append((rel.as_posix(), p.suffix.lower().lstrip(".") or "—", size_text(p.stat().st_size),
                     f"{chars:,}" if chars else "—", status))
    print(f"參考資料｜{len(files)} 個檔案，擷取文字共 {total:,} 字（放在 {TEXT_DIR.relative_to(ROOT)}/）\n")
    print("| 檔案 | 類型 | 大小 | 擷取字數 | 狀態 |\n|---|---|---|---|---|")
    for r in rows:
        print("| " + " | ".join(r) + " |")
    if direct:
        print(f"\n要由 AI 直接讀的檔案（{len(direct)} 個）：{'、'.join(direct)}")
        print("  圖片與掃描檔用 AI 工具的讀檔功能直接看；讀不了的請使用者用一兩句話說明內容。")
    if not SUMMARY.exists():
        SUMMARY.write_text(SUMMARY_TEXT, encoding="utf-8")
        print(f"\n已建立｜{SUMMARY.relative_to(ROOT)}（AI 讀完資料後填寫，每項標出處）")
    print("\n下一步｜讀 _text/ 的文字與上面要直接讀的檔案 → 填寫 _資料摘要.md → python3 scripts/refs.py --check → "
          "依 規範/新專案_全自動.md「資料起稿」出確認題")
    return 0


def check() -> int:
    if not SUMMARY.exists():
        print("還沒有 _資料摘要.md；先執行 python3 scripts/refs.py")
        return 1
    text = SUMMARY.read_text(encoding="utf-8")
    todo = [ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("## ")
            and TODO in text.split(ln, 1)[1].split("\n## ", 1)[0]]
    names = [p.relative_to(REFS).as_posix() for p in ref_files()]
    missing = [n for n in names if n not in text and Path(n).name not in text]
    ok = True
    if todo:
        print("摘要還沒寫完（仍有〔待填〕）：" + "、".join(todo))
        ok = False
    if missing:
        print("摘要的檔案清單沒有提到：" + "、".join(missing))
        ok = False
    if ok:
        print(f"資料摘要 OK｜{len(names)} 個檔案都已列入，沒有〔待填〕")
    return 0 if ok else 1


def main() -> int:
    args = sys.argv[1:]
    if "--help" in args or "-h" in args:
        print(__doc__)
        return 0
    if "--init" in args:
        init()
        return 0
    if "--check" in args:
        return check()
    if "--from" in args:
        i = args.index("--from")
        if i + 1 >= len(args):
            print("錯誤｜--from 後面要接資料夾路徑")
            return 2
        if copy_from(Path(args[i + 1])):
            return 1
    return scan()


if __name__ == "__main__":
    sys.exit(main())
