#!/usr/bin/env python3
"""網站重建：讀現有網站（建議用測試站），反向產生頁面規格與接近現況版面的 SVG 示意圖；
也可以讀上線後的新系統，和既有規格對照（上線對照，--compare；對照用 compare.py）。規範見 規範/網站重建.md、規範/上線對照.md。

不需要安裝套件：只用 Python 標準函式庫，加上電腦上已有的 Chrome 或 Edge。只讀不寫：只前往連結，
不送出表單、不點按鈕；登入一律由使用者自己在瀏覽器視窗操作。

用法（<站台> 是 project.json › rebuild › sites 的 key）：
  python3 scripts/rebuild.py --doctor                           # 檢查找不找得到 Chrome／Edge
  python3 scripts/rebuild.py add <站台> <網址> --region <區域> [--name 名稱] [--login] [--limit 100] [--exclude /logout ...] [--images all|small|none]
       [--compare]                                                # 上線對照用：只讀來和既有規格比，不編號、不產生示意圖
       [--production-ok]                                          # 網址看不出是測試站時，使用者已知風險仍要讀
  python3 scripts/rebuild.py crawl <站台> [--limit N] [--no-mobile]  # 探索並擷取（無視窗；已用 login 開視窗時沿用它）；
                                                                  # 每頁也以手機寬度（390、手機 User-Agent）讀一次，判斷有沒有手機版面
       [--max-minutes 8] [--max-pages N] [--verbose]              # 分批：預設每次最多 8 分鐘，進度存檔，再執行 crawl 接著讀；
                                                                  # 背景執行要一次讀完時加 --max-minutes 0
  python3 scripts/rebuild.py crawl <站台> --update               # 網站改版後重新擷取，列出新增、變動、消失的頁面
  python3 scripts/rebuild.py crawl <站台> --update --images all   # 圖片照實際畫面嵌入的範圍（記在站台設定）：all 全部、small 只嵌入
                                                                 #   小圖示與 Logo（需登入的站台預設，避免個資）、none 都畫灰框
  python3 scripts/rebuild.py crawl <站台> --mobile               # 只重新判斷與擷取手機版（已讀頁面全部重做）
  python3 scripts/rebuild.py login <站台>                        # 開有視窗的瀏覽器，請使用者自己登入或操作到要擷取的畫面
  python3 scripts/rebuild.py snap <站台> --name <名稱> [--state-of <頁面ID>] [--todo T3]
                                                                 # 擷取有視窗瀏覽器目前的畫面（不點擊、不送出）；--state-of 當成該頁
                                                                 #   操作後的狀態（查詢結果、送出後、彈窗），不加就是新頁面
  python3 scripts/rebuild.py snap <站台> --tab-of <頁面ID> --name <頁籤名稱> [--as 頁面|狀態]
                                                                 # 工具點了內容沒出來的頁籤：請使用者點到該頁籤後擷取，接到那個頁籤上
  python3 scripts/rebuild.py todo <站台> [--all] [--done T3 ...] [--skip T5 ...] [--reopen T6 ...]
                                                                 # 待補清單：網址到不了、要使用者補的畫面與下載檔（編號 T1、T2…）
  python3 scripts/rebuild.py file <站台> <T編號|#序號|頁面ID> --file <路徑> [--label 連結文字]
                                                                 # 使用者自己下載的檔案：擷取文字（遮蔽個資），規格寫【下載內容】
  python3 scripts/rebuild.py image <站台> --file <截圖> --name <名稱> [--state-of <頁面ID> | --replace <頁面ID>] [--todo T3]
                                                                 # 使用者自己截的圖：存到 _截圖/，加一項待 AI 照圖畫的待補
  python3 scripts/rebuild.py status [<站台>] [--full]            # 摘要（依路徑分組計數＋要留意的頁面；--full 逐頁列出）
  python3 scripts/rebuild.py summary <站台>                      # 全站摘要：選單樹、分組、頁名、欄位、按鈕、表格、點開才看得到的內容（確認題與編號用）
  python3 scripts/rebuild.py show <站台> <#序號|頁面ID|網址> [--brief]  # 單頁內容（--brief 只列標題、欄位、按鈕、表格、點開才看得到的內容，約 200 token）
  python3 scripts/rebuild.py plan <站台> [--full]                # 為已讀頁面編頁面 ID 與名稱（之後可用 set 修改）
  python3 scripts/rebuild.py set <站台> <#序號|ID|網址> [--id A05] [--name 名稱] [--desc 說明] [--skip] [--include]
                                     [--tab 頁籤名稱=頁面|狀態|略過] [--tab-name 頁籤名稱=新名稱]   # 頁籤當獨立頁面或頁籤狀態圖
  python3 scripts/rebuild.py draft <站台>                        # 產生起稿描述片段（新專案搭配 draft_apply.py）
  python3 scripts/rebuild.py build <站台> [--no-mobile] [--dry-run]  # 產生 SVG、規格段落、網站地圖按鈕、共用選單，最後執行 sync.py；
                                                                  # 有手機版面的頁面一併產生 screens/mobile/，沒有的規格寫「無相關設計（現有網站沒有手機版面）」
  python3 scripts/rebuild.py build <站台> --mobile               # 只產生手機版
  python3 scripts/rebuild.py build <站台> --redraw B06 B60 | all  # 手改過（或被換回舊版）的 SVG 也照網站重畫、熱區一併更新；舊檔先備份

擷取資料放在 重建/<站台>/（pages.json 清單與 _擷取/ 原始資料，不放進 index.html）；
瀏覽器設定檔（含登入狀態）放在專案外 ~/.screen-spec-kit/browser/，不進專案。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlparse, urlunparse

import _cdp
from _common import (CONFIG, CONFIG_PATH, MOBILE_DIR, MOBILE_KEY, PAGE_RE, REGIONS, ROOT, SCREENS, SITEMAP, SPEC, _DIGITS,
                     expected_region, file_sha, read, screen_files, sitemap_buttons, spec_sections)

from rebuild_core import *  # noqa: F401,F403
from rebuild_summary import *  # noqa: F401,F403
from rebuild_crawl import *  # noqa: F401,F403
from rebuild_build import *  # noqa: F401,F403
from rebuild_extra import *  # noqa: F401,F403


# ---------- 站台設定與環境 ----------

def cmd_add(a) -> int:
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    rb = cfg.setdefault("rebuild", {"sites": []})
    rb.setdefault("sites", [])
    if not re.fullmatch(r"[a-z][a-z0-9_]*", a.site):
        print("錯誤｜站台代號只能用小寫英文、數字與底線（例如 front、mgr）")
        return 1
    region = a.region
    if region.strip().startswith("{"):
        region = json.loads(region)
    names = {r["name"] for r in cfg["regions"]} | {r.get("column") for r in cfg["regions"]}
    for reg in (region.values() if isinstance(region, dict) else [region]):
        if reg not in names:
            print(f"錯誤｜區域「{reg}」不在 project.json › regions（可用：{'、'.join(r['name'] for r in cfg['regions'])}）；新區域先依 修改專案.md 新增")
            return 1
    prod = not looks_like_test(a.url)
    if prod and not a.production_ok:
        print(f"提醒｜{urlparse(a.url).hostname} 看不出是測試環境（網址沒有 test、staging、dev、uat 這類字樣），可能是正式站。建議改用測試站：{PROD_RISK}。")
        print("請先問使用者：有測試站就改用測試站網址；使用者確認仍要讀這個網址（或它其實是測試站），加 --production-ok 再執行一次 add。")
        return 2
    entry = {"key": a.site, "name": a.name or a.site, "url": norm(a.url), "region": region, "login": a.login,
             "wave": a.wave or (max([s.get("wave", 1) for s in rb["sites"]] or [0]) + 1), "limit": a.limit or 100, "exclude": a.exclude or []}
    if prod:
        entry["production"] = True
    if a.compare:
        entry["purpose"] = "compare"
    if a.images:
        entry["images"] = a.images
    rb["sites"] = [s for s in rb["sites"] if s.get("key") != a.site] + [entry]
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (WORK / a.site).mkdir(parents=True, exist_ok=True)
    print(f"已加入站台 {a.site}（第 {entry['wave']} 波）：{entry['url']} → {region}" + ("，需登入" if a.login else "")
          + ("；上線對照用：只讀來和既有規格比，不編號、不產生示意圖與規格" if a.compare else "")
          + ("；看不出是測試站（使用者已確認），讀取會放慢" if prod else ""))
    print(f"下一步：python3 scripts/rebuild.py " + (f"login {a.site}（請使用者登入後再 crawl）" if a.login else f"crawl {a.site}"))
    return 0


def cmd_doctor(_a=None) -> int:
    exe = _cdp.find_browser()
    print(f"Python {sys.version.split()[0]}：OK")
    if exe:
        print(f"瀏覽器：OK（{exe}）")
    else:
        print("瀏覽器：找不到 Chrome 或 Edge → Windows 用內建的 Edge；Mac 安裝 Chrome（拖進「應用程式」即可，不需管理員權限），"
              "或設定環境變數 SPEC_BROWSER 指向瀏覽器執行檔")
    print(f"瀏覽器設定檔（含登入狀態，不進專案）：{profile()}")
    print("視窗：" + ("開著（login 開的）" if _cdp.running_port(profile()) else "沒有開著"))
    return 0 if exe else 1


def main() -> int:
    if "--doctor" in sys.argv:
        return cmd_doctor()
    ap = argparse.ArgumentParser(description="網站重建", usage=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    x = sub.add_parser("add"); x.add_argument("site"); x.add_argument("url"); x.add_argument("--region", required=True)
    x.add_argument("--name"); x.add_argument("--login", action="store_true"); x.add_argument("--limit", type=int)
    x.add_argument("--wave", type=int); x.add_argument("--exclude", nargs="*")
    x.add_argument("--compare", action="store_true", help="上線對照用：只讀來和既有規格比，不編號、不產生示意圖與規格")
    x.add_argument("--production-ok", action="store_true", help="網址看不出是測試站時：使用者已知風險，仍要讀")
    x.add_argument("--images", choices=IMAGE_MODES, help="圖片照實際畫面嵌入的範圍（預設：需登入的站台 small，其他 all）")
    x = sub.add_parser("crawl"); x.add_argument("site"); x.add_argument("--limit", type=int)
    x.add_argument("--update", action="store_true"); x.add_argument("--mobile", action="store_true")
    x.add_argument("--no-mobile", action="store_true")
    x.add_argument("--images", choices=IMAGE_MODES, help="改變圖片嵌入範圍並記在站台設定；已讀的頁面要 --update 重讀才生效")
    x.add_argument("--max-minutes", type=float, default=8, help="本次最多讀幾分鐘（預設 8；0＝不限，背景執行時用）")
    x.add_argument("--max-pages", type=int, help="本次最多讀幾頁")
    x.add_argument("--verbose", action="store_true", help="每讀一頁印一行（預設每 10 頁一行）")
    x = sub.add_parser("login"); x.add_argument("site"); x.add_argument("--url")
    x = sub.add_parser("snap"); x.add_argument("site"); x.add_argument("--name", required=True)
    x.add_argument("--state-of", help="當成這一頁（#序號、頁面 ID 或網址）操作後的狀態，build 畫到 screens/states/")
    x.add_argument("--todo", help="待補清單的編號（例如 T3），擷取後標成已補")
    x.add_argument("--tab-of", help="當成這一頁的頁籤（--name 是頁籤名稱）：工具點不出內容的頁籤，請使用者點到後擷取")
    x.add_argument("--as", dest="as_", choices=["頁面", "狀態"], help="--tab-of 的頁籤當獨立頁面或狀態圖（預設照 set --tab 或預設規則）")
    x = sub.add_parser("todo"); x.add_argument("site"); x.add_argument("--all", action="store_true", help="已補、不補的也列出")
    x.add_argument("--done", nargs="+", help="標成已補"); x.add_argument("--skip", nargs="+", help="標成不補")
    x.add_argument("--reopen", nargs="+", help="改回待補"); x.add_argument("--by", help="已補的方式（記錄用）")
    x = sub.add_parser("file"); x.add_argument("site"); x.add_argument("ref", help="待補清單的 T 編號、下載連結的 #序號，或要掛的頁面")
    x.add_argument("--file", required=True); x.add_argument("--label", help="頁面上的連結或按鈕文字")
    x = sub.add_parser("image"); x.add_argument("site"); x.add_argument("--file", required=True); x.add_argument("--name", required=True)
    x.add_argument("--state-of", help="當成這一頁操作後的狀態"); x.add_argument("--replace", help="替換這一頁的示意圖")
    x.add_argument("--todo", help="待補清單的編號，存檔後標成已補")
    x.add_argument("--force", action="store_true", help="--state-of 的名稱已有 snap 擷取的狀態時，仍改用截圖")
    x = sub.add_parser("status"); x.add_argument("site", nargs="?"); x.add_argument("--full", action="store_true")
    x = sub.add_parser("show"); x.add_argument("site"); x.add_argument("ref"); x.add_argument("--brief", action="store_true")
    x = sub.add_parser("summary"); x.add_argument("site"); x.add_argument("--links", action="store_true", help="逐條列出頁面之間的連結")
    x = sub.add_parser("plan"); x.add_argument("site"); x.add_argument("--full", action="store_true")
    x = sub.add_parser("set"); x.add_argument("site"); x.add_argument("ref"); x.add_argument("--id"); x.add_argument("--name")
    x.add_argument("--desc"); x.add_argument("--skip", action="store_true"); x.add_argument("--include", action="store_true")
    x.add_argument("--tab", action="append", default=[], help="頁籤名稱=頁面|狀態|略過")
    x.add_argument("--tab-name", action="append", default=[], help="頁籤名稱=新名稱")
    x = sub.add_parser("draft"); x.add_argument("site")
    x = sub.add_parser("build"); x.add_argument("site"); x.add_argument("--mobile", action="store_true"); x.add_argument("--dry-run", action="store_true")
    x.add_argument("--no-mobile", action="store_true")
    x.add_argument("--redraw", nargs="+", metavar="ID", help="手改過的頁面也照網站重畫（頁面 ID 或 all），舊檔先備份到 重建/<站台>/_備份/<日期>/")
    a = ap.parse_args()
    if not a.cmd:
        print(__doc__)
        return 2
    if a.cmd == "status":
        print_status(a.site, full=a.full)
        return 0
    return {"add": cmd_add, "crawl": cmd_crawl, "login": cmd_login, "snap": cmd_snap, "show": cmd_show, "plan": cmd_plan,
            "set": cmd_set, "draft": cmd_draft, "build": cmd_build, "summary": cmd_summary,
            "todo": cmd_todo, "file": cmd_file, "image": cmd_image}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
