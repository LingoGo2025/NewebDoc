# spec-studio（plugin 名稱 screen-spec-kit）

畫面規格與示意圖工具組。資料夾與 GitHub 路徑叫 `spec-studio`，Claude Code plugin 與安裝指令裡的名稱是 `screen-spec-kit`，兩者是同一套工具。以 Markdown 規格為基準，維護頁面 SVG、網站地圖、跨頁流程（PlantUML）、系統架構圖與 index.html 燈箱。

**不綁定 AI**：設計規範是一般 Markdown（`規範/`），每個專案各有一份複本；專案的 `AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md` 是內容相同的入口檔，只指向 `規範/`、`專案規則.md` 與 `project.json`，不寫規範。同一個專案可以換用不同的 AI 接續。Claude Code 另有 plugin 形式的 skill 入口（`skills/`）。

## 快速開始（給同事）

打開入門頁 https://lingogo2025.github.io/NewebDoc/spec-studio/，照著做兩步：

1. **安裝環境**（使用者自己執行，一次即可）：Windows 在 PowerShell、macOS 在「終端機」貼上一行指令（入門頁可複製；指令也列在 `SETUP.md`），執行 `setup-windows.ps1`／`setup-mac.sh`。下載免安裝版 Python 與 PlantUML 到 `~/NewebDoc/env`、工具組到 `~/NewebDoc/spec-studio`，不需要系統管理員、winget、Homebrew 或 Git。
2. **建立專案**：在空資料夾開啟 Claude Code 或 Codex，貼上這段提示詞：

```text
請幫我導入 screen-spec-kit 並建立新專案。第一步先和 GitHub 比對版本：執行本機工具組的 update_kit.py（Mac：python3 ~/NewebDoc/spec-studio/tools/update_kit.py；Windows：%USERPROFILE%\NewebDoc\env\python\python.exe %USERPROFILE%\NewebDoc\spec-studio\tools\update_kit.py），它會直接連 GitHub 讀最新版號，本機較舊就自動更新。這個指令需要連網：被沙盒擋住時，請用允許連網（提升權限）的方式重新執行，不要改用網頁搜尋或快取判斷版本。最後一行顯示最新版後，讀本機工具組的 SETUP.md（同一個 spec-studio 資料夾），照裡面的步驟一步一步做；本機沒有工具組時，改讀 https://lingogo2025.github.io/NewebDoc/spec-studio/SETUP.md。
```

AI 會依 `SETUP.md`：用 `tools/doctor.py` 確認環境（缺少時請使用者執行安裝腳本，AI 不自己安裝軟體）、建立專案，再讓使用者選**全自動**（AI 一輪最多問 10 題、每題附建議，之後直接產生 12 個階段的第一輪資料，再視需要審閱）或**階段式**（12 個階段逐題訪談）。

為什麼環境不交給 AI 裝：以 Codex 免費帳號在 Windows 實測，AI 在沙盒裡無法執行 Python 安裝程式（Windows Installer 錯誤 2203），那台電腦也沒有 winget。安裝腳本由使用者自己執行、只用免安裝版，結果穩定。

## 內容

| 路徑 | 用途 |
|---|---|
| `index.html` | 入門頁（GitHub Pages 首頁）：安裝環境的一行指令、選 AI 工具、複製提示詞；頁內一律相對路徑 |
| `setup-windows.ps1`、`setup-mac.sh` | 安裝腳本：免安裝版 Python（python-build-standalone）與 PlantUML（Windows x64、Apple 晶片用官方 native 版，不需 Java、Graphviz；ARM64 Windows、Intel Mac 用官方 jar＋免安裝版 Java）放 `~/NewebDoc/env`，下載工具組，設定 PATH，最後執行 `doctor.py` |
| `SETUP.md` | 給 AI 照著做的引導：確認環境、建立專案、開始訪談 |
| `FILES.txt` | 工具組檔案清單（安裝腳本與 `update_kit.py` 依它下載；`release_kit.py` 自動產生） |
| `使用手冊.html` | 詳細使用手冊 |
| `VERSION` | 工具組版本號（`release_kit.py` 升版時與 `.claude-plugin/plugin.json` 一起更新） |
| `規範/` | 共用設計規範（唯一來源，建立與升級專案時複製過去）：`README.md` 總覽、`修改專案.md`、`新專案.md`、`workflow.md`、`questioning.md`、`stages.md`、`spec-writing.md`、`flows.md`、`architecture.md`、`index-page.md`、`mockup.md` |
| `skills/spec-change/SKILL.md` | Claude 入口：修改既有專案 → 讀專案的 `規範/` |
| `skills/spec-new/SKILL.md` | Claude 入口：從零建立新專案 → 讀 `規範/新專案.md` |
| `skills/sd-gen/SKILL.md` | Claude 入口：依 SA 產生系統設計（SD）→ 讀專案的 `規範/sd.md` |
| `evals/` | 回歸評測：`fixture_*.json` 固定題材、`README.md`（工具評測與 AI 人工評測流程、紀錄表） |
| `tools/eval_kit.py` | 工具回歸評測：在暫存資料夾從建立專案一路跑到 SD 骨架，共 20 步；發版前執行 |
| `engine/scripts/` | 引擎：同步與檢查工具、SVG 元件庫 `mockup.py`、全自動起稿 `draft_apply.py`、補 SA 素材 `sa_context.py`、補系統層規格素材 `system_context.py`、問卷網頁 `ask.py`（選用，安裝引導不使用）、入口檔產生 `ai_entry.py`（建立或升級專案時複製到專案 `scripts/`） |
| `engine/index.template.html` | 引擎：index.html 範本（樣式、燈箱、流程位置、完整度；內容區為通用骨架） |
| `template/` | 空白專案骨架：`project.json`、`專案規則.md`、規格、網站地圖、架構圖骨架 |
| `tools/doctor.py` | 環境檢查：必要為 Python 與 PlantUML（Windows 另需 `PYTHONUTF8=1`），缺少時印出安裝腳本指令；也找 `~/NewebDoc/env` |
| `tools/update_kit.py` | 下載或更新工具組（不需要 Git）：依 `FILES.txt` 從 GitHub raw 逐檔下載，全部成功才覆蓋；本機版本較新時不覆蓋 |
| `tools/init_project.py` | 建立空白專案 |
| `tools/upgrade_project.py` | 把專案的引擎與 `規範/` 升級到目前 plugin 版本 |
| `tools/release_kit.py` | 維護者：發版檢查（語法、空白專案自我測試、回歸評測、既有專案升級測試）全部通過後升版並重產 `FILES.txt` |
| `tools/set_location.py` | 維護者：改工具組在 GitHub 上的位置（帳號、repo、分支、資料夾），一次改完所有網址與安裝路徑；目前位置記在 `tools/location.json` |

專案的 `scripts/` 另有：`sync.py`（一鍵同步）、`next.py`（下一步指引、只讀規範某一節）、`decisions.py`（決策清單）、`sa_draft.py`（SA 批次起稿與摘要審閱）、`uat.py`（情境驗收劇本）、`export_sa.py`（匯出 sa.json）、`sd_init.py`（SD 骨架），用法見各檔開頭。

專案端：
- **入口檔**：`AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md`，由 `scripts/ai_entry.py` 產生，內容相同。
- **規範與規則**：`規範/`（共用規範複本）、`專案規則.md`（專案專屬規則）。
- **設定與引擎**：`project.json`（專案設定，含 `engine_version`、`kit`）、`scripts/`（引擎複本）、`index.html`（引擎＋內容區）。

## 取得與更新

工具組公開放在 GitHub repo `lingogo2025/NewebDoc` 的 `spec-studio/` 資料夾（入門頁 https://lingogo2025.github.io/NewebDoc/spec-studio/），放在家目錄 `~/NewebDoc/spec-studio`（Windows 為 `%USERPROFILE%\NewebDoc\spec-studio`），所有專案共用；專案的 `project.json › kit.path` 會記成 `~/NewebDoc/spec-studio`，換到同事電腦也找得到。

- **一般做法**：執行安裝腳本（見「快速開始」），它會下載或更新工具組。
- **只更新工具組**：`python3 ~/NewebDoc/spec-studio/tools/update_kit.py`（Windows 用 `python` 或 `%USERPROFILE%\NewebDoc\env\python\python.exe`），再以「升級既有專案」的指令更新各專案。
- **用 Git 的人**：也可以部分下載（`NewebDoc` 還有其他大型資料夾）；不過 `update_kit.py` 一律逐檔下載覆蓋，不用 `git pull`：

```bash
git clone --filter=blob:none --sparse https://github.com/lingogo2025/NewebDoc.git ~/NewebDoc
```

```bash
git -C ~/NewebDoc sparse-checkout set spec-studio
```

下載來源：GitHub Pages 會略過 `_` 開頭的檔案（如 `tools/_kit.py`），所以 `update_kit.py` 與安裝腳本從 `raw.githubusercontent.com` 下載；入門頁、`SETUP.md`、安裝腳本本身則由 GitHub Pages 提供。

## 建立新專案

```bash
python3 tools/init_project.py "<新資料夾>" --name "<專案名稱>"
```

建立後 `check.py` 應為 0 錯誤；接著依 `規範/新專案.md` 逐階段訪談填入內容（任何 AI 從專案入口檔開始即可；Claude 也可用 `spec-new` skill）（`python3 scripts/interview_status.py` 看進度，中斷後可接續）。

## 升級既有專案

```bash
python3 tools/upgrade_project.py "<專案資料夾>" --dry-run
```

```bash
python3 tools/upgrade_project.py "<專案資料夾>"
```

升級前自動備份到 `<專案>/.engine_backup/`；只換 `scripts/`、`規範/` 與 index.html 的引擎部分，並重產入口檔（舊版專案的 `AGENTS.md` 會改名為 `專案規則.md`），保留內容區（`<!-- [slot:…] -->`）與產生區（網站地圖、專案設定、流程資料），Markdown、SVG、流程、架構圖都不動。

## 維護（改工具組與發版）

工具組是工具、共用規範與範本的**唯一來源**，直接在本資料夾修改；各專案裡的 `scripts/`、`規範/`、index.html 引擎部分都是複本，升級時整份替換。

| 要改的東西 | 改哪裡 |
|---|---|
| 專案工具 | `engine/scripts/` |
| 文件網站（index.html）的樣式、燈箱、版型 | `engine/index.template.html`（內容區骨架用 `{{name}}` 等佔位，內容區清單在 `tools/slots.py`） |
| 共用設計規範 | `規範/` |
| 空白專案骨架、新的規格章節或設定鍵 | `template/` |
| 建立、升級、發版工具 | `tools/` |
| 內建法規庫 | `法規庫/`（見該資料夾 `README.md`） |

改完執行發版檢查，全部通過才升版：

```bash
python3 tools/release_kit.py --project "../捐款平台_全頁面示意圖"
```

- 依序做語法檢查、空白專案自我測試、回歸評測（`tools/eval_kit.py`，見 `evals/README.md`），`--project` 另把既有專案複製到暫存資料夾、用新工具組升級後跑檢查（原專案不動；手改過的大型專案是自動題材測不到的情況）。
- 只檢查不升版加 `--check`；新功能加 `--minor` 升次版號；`--quick` 略過回歸評測。
- 升版後在下方「更新紀錄」寫一行，然後把本資料夾的內容手動上傳到 GitHub 的 `NewebDoc/spec-studio/`（不要上傳 `.DS_Store`、`.bin/`、`__pycache__/`），同事 `git pull` 就拿到新版。工具只依賴看得見的 `VERSION` 讀版本號；以「.」開頭的 `.claude-plugin/` 只有安裝 Claude Code plugin 時才需要，網頁上傳常會略過它，要用 plugin 時記得另外上傳。各專案的 `check.py` 會提醒有新版，以 `upgrade_project.py` 升級。
- 要先在真實專案試新工具時：改完工具組後對該專案執行 `upgrade_project.py`（會先備份到 `.engine_backup/`），不要在專案裡直接改 `scripts/` 或 `規範/`。
- 入門頁 `index.html` 由 `NewebDoc` 的 GitHub Pages 發布。頁面內一律用相對路徑（`SETUP.md`、`使用手冊.html`）；提示詞裡的 `SETUP.md` 網址由頁面依所在位置自動換成完整網址，搬移位置不用改頁面。`SETUP.md`、README、使用手冊裡的 GitHub 下載指令（`lingogo2025/NewebDoc`）則要一起改（`tools/set_location.py`）。

index.html 的內容區有 9 個：`title`、`project-css`、`hero`、`architecture`、`cards`、`external-intro`、`migration`、`regulations`、`footer`（定義在 `tools/slots.py`）。

## Claude Code 安裝（選用）

不安裝也能用：任何 AI 從專案的入口檔開始，就會讀到專案內的 `規範/`。安裝後 Claude Code 會多兩個 skill 入口（`spec-change`、`spec-new`）。

先依「取得與更新」下載工具組，再從本機資料夾安裝：

```bash
claude plugin marketplace add ~/NewebDoc/spec-studio
```

```bash
claude plugin install screen-spec-kit@screen-spec-kit
```

工具組 `git pull` 後，以 `claude plugin marketplace update screen-spec-kit` 更新 plugin。

使用手冊（給同事看的 HTML）：`使用手冊.html`。

## 規劃

目標：之後的案子性質各不相同，但產出的網頁功能（網站地圖、燈箱、流程位置、完整度等）與設計規範一致。分三層：

- **引擎**（每案相同，放 plugin）：`scripts/`、index.html 外殼（樣式、燈箱、流程位置、完整度）。
- **規範**（共用＋每案填空）：`spec-change` skill（通用）＋每案 `AGENTS.md` 骨架與 `project.json`（訪談填入）。
- **內容**（每案不同）：規格、網站地圖、SVG、流程、架構圖。

已定案（2026-11-21）：

| 項目 | 決定 |
|---|---|
| 引擎放法 | 初始化時複製進案子並標版本號，另有升級指令；未安裝 plugin 也能用 |
| 網站地圖 | index.html 網站地圖區塊由 `網站地圖.md`＋`project.json` 自動產生 |
| 首頁結構 | 固定區塊（系統架構、網站地圖、外部系統串接、舊系統移轉、相關法規、完整度）＋選用說明卡位置 |
| 視覺 | 版型、字型、元件形狀共用；主色與 Logo 由 `project.json` 主題設定，訪談第 1 階段詢問 |
| 捐款平台 | 搬到新引擎當第一個驗證案（改前備份，重產結果與現版逐字一致） |
| SVG | 從捐款平台現有畫面抽元件範本，AI 依規格組合 |
| 試跑 | 第 5 步以假的預約／報名系統從頭試跑，放暫存目錄 |

步驟：

1. ✅ 專案設定抽到 `project.json`
2. ✅ 通用規範與專案規則拆開，`spec-change` skill
3. 範本與初始化
   - 3a ✅ index.html 拆成引擎與內容：`index_build.py` 由網站地圖產生網站地圖區塊與 `#project-config`，區域判斷改讀 `project.json`，以捐款平台驗證
   - 3b ✅ `template/` 空白專案骨架、`engine/`（工具＋index.html 範本）、`tools/` 初始化／升級／匯出引擎；index.html 加內容區標記；訪談補第 3 階段「業務規則與用語限制」
4. ✅ SVG 元件庫 `scripts/mockup.py`（頁面描述 JSON → SVG 初稿）＋`project.json › theme`／`mockup`／`brand`；主題色同時套用到頂部導覽與 index.html 主色
5. ✅ `spec-new` 訪談 skill（`references/stages.md`）、`interview_status.py`（訪談進度）、`page_stub.py`（頁面規格骨架）；以假的活動報名平台從頭跑完 12 階段，`check.py` 0 錯誤

## 更新紀錄

- 0.31.0（2026-12-01）：AI 主動檢查新版。新增專案工具 `scripts/kit_version.py`：一天最多連 GitHub 一次（5 秒逾時，上次查詢時間記在工具組資料夾的 `.version_check.json`，每台電腦一份、所有專案共用），回報「有新版／可升級／最新／略過」。AI 入口檔與規範 `README.md` 要求 AI 處理使用者第一個請求前先執行它：有新版時照常完成原本的請求，回覆最後問一句要不要更新，同意才走升級流程；連不上就安靜略過、不為此要求提升權限。`check.py` 也用同一個檢查提醒（GitHub 有新版優先）。工具組內部執行專案工具時設 `SPEC_KIT_OFFLINE=1` 不連線。入門頁常見問題新增「工具組出新版時，我怎麼知道？」。
- 0.30.1（2026-12-01）：舊專案升級後的新功能補齊。`upgrade_project.py` 升級完會依 `check.py` 列出「升級後要處理」（規格補「系統層規格」待補骨架、「尚待確認」轉成決策清單、還沒做法規初查等）與對應指令；`SETUP.md`「升級既有專案」要求 AI 把這些整理成表格給使用者，同意哪幾項才做哪幾項；入門頁「更新工具組」提示詞加上「升級後把新功能需要補的項目列給我」；規範 `修改專案.md` 與使用手冊升級章節同步。以 0.17.4 的停車場試跑專案複本實測。
- 0.30.0（2026-12-01）：法規下載與功能變更重查。新增專案工具 `scripts/law_add.py`：AI 可從全國法規資料庫查詢（search）、下載全文（fetch，存到專案 `法規/條文/`）、只讀相關條文（find、article）、整理成卡片加入**本案法規庫** `法規/專案法規庫.json`（add；另有 list、remove、check 修法比對），變成案子內建的法規；`law_match.py` 把工具組法規庫與本案法規庫一起比對（同名以本案為準）。新增 `law_match.py --recheck <ID…>`：功能變更後只重查這些頁面，列出觸發的要求、符合狀態、沒涵蓋的標籤與建議；規範 `regulations.md` 第 10 節加「功能變更時：要不要重查」判斷表（AI 自行決定，結果寫進更新紀錄），`修改專案.md` 標準流程加第 5 步「法規判斷」，第 12 節說明本案法規庫。下載函式抽成共用的 `law_fetch.py`（維護工具 `tools/law_lib.py` 也用它），維護者可用 `law_lib.py promote` 把常用的本案法規收進工具組法規庫。修正：專案層級要求的符合跡象不再比對規格「相關法規」章本身（以前會被要求摘要自己滿足，捐款平台因此由 0 項變成 2 項可能未符合）。`check.py` 檢查本案法規庫格式與條文是否已下載。入門頁新增功能提示詞「增加案子需要的法規」並更新法規說明，使用手冊同步；回歸評測加入本案法規庫與重查兩步（44 步）。停車場試跑專案以「停車場法」實測下載與比對。
- 0.29.8（2026-12-01）：入門頁第 2 步預設改為 Codex：註明免費帳號就能使用、模型選 Luna 6 並將推理強度設為高，加上用量參考（完成第一版約用掉一個月額度的 10%）；Claude Code 與終端機版改放「其他方式」。常見問題同步。
- 0.29.7（2026-12-01）：入門頁「成果長這樣」與「整條路怎麼走」整合成一個流程圖區塊：五個方塊以箭頭相連（手機版改直排），標出每段對應的安裝步驟或功能提示詞組，並註明第 2～4 段可以來回多次；成果示意圖改放在「成果長這樣（範例示意圖）」按鈕開啟的寬版燈箱。
- 0.29.6（2026-12-01）：入門頁燈箱開著時鎖住外層頁面捲動（在燈箱內捲到底也不會帶動後面的頁面），依燈箱的開啟狀態自動鎖定與解除，按 ×、點背景或 Esc 關閉都會恢復。
- 0.29.5（2026-12-01）：入門頁再調整：新增「整條路怎麼走」五步路線圖（建立專案 → 審閱初稿 → 修改與檢查 → 補規格與確認 → 交給開發，點了跳到對應的步驟或功能提示詞組）；第 2 步改為「已有就直接用，都沒有建議 Claude Code 桌面 App」三個步驟，Codex 與終端機版收進「其他方式」；內建法規庫縮成一段說明加兩個按鈕（完整清單在燈箱），移到常見問題之後。
- 0.29.4（2026-12-01）：入門頁改得更好懂：功能提示詞與第 3 步提示詞改成白話，不再出現工具檔名與參數（規範 `README.md` 補上「使用者用白話下指令時，先用 `next.py --tasks` 找對應任務」）；新增「名詞小幫手」（SA、SD、決策清單、驗收劇本、模組）與 PowerShell／終端機的白話說明；開頭補上 SA、SD 的意思；新增「成果長這樣」區塊，放三張停車場試跑的示意圖（`assets/example-*.svg`：前台繳費、同頁手機版、後台營運總覽）。
- 0.29.3（2026-12-01）：工具組改為工具、共用規範與範本的唯一來源，捐款平台不再當「示範專案／引擎來源」。直接在工具組修改 `engine/scripts/`、`engine/index.template.html`、`規範/`、`template/`；新的發版工具 `tools/release_kit.py`（語法檢查、空白專案自我測試、回歸評測、`--project` 既有專案升級測試，全部通過才升版並重產 `FILES.txt`）取代 `sync_kit.py` 與 `build_engine.py`（已刪除）；`eval_kit.py --upgrade <專案>` 把專案複製到暫存資料夾試升級。`check.py` 拿掉引擎來源的同步提醒；規範 `修改專案.md` 的「示範專案與 plugin 同步」改為「規則歸屬」（共用規則與工具的改動屬於工具組，專案的 `規範/`、`scripts/` 是複本）；README「維護」、使用手冊第 10、11 節、AI 入口檔、`set_location.py`、法規庫說明同步改寫。原因：真實案子兼當開發來源會混入開發用提醒、改工具時容易動到案子，而回歸評測已能取代它的驗證角色；捐款平台改為升級測試對象。
- 0.29.2（2026-12-01）：以停車場主題從頭試跑整條路線（新專案 `停車場試跑_0.29`：35 頁全自動起稿 → 系統層 → 月租模組與申請月租情境的 SA → 決策 → 驗收劇本 → sa.json → SD 第一個切片），依試跑結果修正：
  - `draft_apply.py --screens A02,C04` 把頁面清單誤當成第二個檔案而無法重畫。
  - 起稿描述各頁的 `rules`、`writes`、`acceptance` 與按鈕導向原本沒有任何工具使用；現在 `system_context.py`（物件素材）、`sa_draft.py`（關鍵規則、資料寫入、驗收條件、按鈕動作）與燈箱「點按鈕換頁」都會讀 `_起稿描述.json`。
  - `sa_draft.py`：和決策清單同一件事的本頁待確認改寫成引用 D 編號、不再重複；去掉起稿時的通用問題；按鈕已寫導向時不再多出「下一步按鈕」列；資料寫入帶入業務物件的主要資料；「使用者」只列會用到該區域的角色；新增 `--journey <情境>` 依使用情境補成可開發的切片，`--module` 補完後提醒同一情境還有哪些頁面待補。
  - `check.py`：「可轉到」欄括號內的說明不再被當成狀態；關鍵規則編號只檢查本頁關鍵規則表（引用別頁 BR 是合法的追溯）。
  - `decisions.py`：回填後本頁待確認重新從 Q01 編號；`--ask` 有選項的題目與影響頁面多的排前面。
  - `sd_init.py`：API 設計只列讀取端點與會動到後端的按鈕（換頁按鈕不是 API）；測試計畫依操作預填層級（E2E／API，標預設）。
  - 回歸評測新增題材 `evals/fixture_停車場.json`，兩個題材共 40 步全部通過。
  - 入門頁 `index.html` 版面寬度改為視窗的 85%（原本 80% 且最寬 1040px）；900px 以下仍為全寬。
  - 入門頁「功能提示詞」依使用階段分成四組：1 起稿之後、2 修改與檢查、3 補規格與確認、4 交給開發與維護；寬螢幕每組三欄、窄螢幕單欄；每組是一張有底色的卡片（綠、藍、橘、紫）。
  - 入門頁固定使用淺色模式（移除深色模式配色）。
- 0.29.0（2026-12-01）：依評估建議補齊「業務人員快速產出 SA → AI 產 SD → 寫程式」的整條路線（SA 與系統層初版仍一律待補，使用者要求才補）：
  - 一鍵同步 `sync.py`（依序只重產過期的產生檔，含本機 plantuml，最後跑 check）；下一步指引 `next.py`（現況、任務步驟、`--read` 只印規範某一節，減少 AI 一次讀完整份規範）；README 標題說明資料夾 spec-studio 與 plugin 名稱 screen-spec-kit 是同一套。
  - 決策清單：「尚待確認」章改為 D 編號表（`決策事項｜類別｜選項｜影響｜狀態｜決定`），`decisions.py` 整理散在各頁的待確認（--collect）、排成一次問完的題目（--ask，敏感類別不給建議）、回填答案並更新已補 SA 頁面的本頁待確認與已定案（--apply）、舊專案轉換（--migrate）；全自動起稿的 pending 直接寫成 D 表；check.py 第 19 項。
  - 頁面描述保存：`mockup.py` 產生 SVG 時把描述存到 `screens/desc/<ID>.json`（附 SVG 指紋判斷是否手改），`draft_apply.py` 存整份起稿描述 `_起稿描述.json`。
  - SA 批次起稿 `sa_draft.py`：依模組一次起稿（頁面目的、權限、欄位、按鈕、狀態、資料寫入、驗收條件骨架由工具填，判斷處留「〔AI 補〕」），`--review` 產生只有摘要與決策的審閱表給使用者；系統層待補時停止。
  - 情境驗收劇本 `uat.py`（驗收劇本.md，依使用情境走查與流程，給業務人員照著走並填結果）；燈箱新增「點按鈕換頁」可點擊原型（`_links` 來自 SA 按鈕與導向、開發說明「按鈕 → 頁面」、頁面描述的 to）。
  - 追溯編號（`A02-AC03`、`BR-A02-01`、`OBJ-01`、`D-004`…）與 `export_sa.py` 匯出 `export/sa.json`（給 AI 產 SD 與寫程式的交接檔）。
  - SD：規範 `sd.md`、skill `sd-gen`、`sd_init.py` 產生 `SD/` 十一份骨架（技術架構、資料庫、API、權限、狀態機與排程、外部介接、非功能與安全、設定與待確認、測試計畫、建置計畫），每列標依據編號；待確認決策做成設定值或模擬服務；check.py 第 21 項檢查 SD 引用與測試涵蓋。
  - 回歸評測：`tools/eval_kit.py`＋`evals/`（20 步自動評測全通過；AI 人工評測 5 個情境與紀錄表）。
  - 使用手冊新增第 7 節「補 SA、決策與驗收」、第 8 節「產生 SD 與開始開發」，補檔案說明、指令速查與常見問題（後面章節順延為 9–13）；入門頁「補 SA 規格」提示詞改為批次流程，新增「一次回答待確認」「情境驗收劇本」「產生系統設計（SD）」「不知道下一步」四個功能提示詞。
  - 示範專案：「尚待確認」15 條轉為 D-001～D-015，A02 跨頁待確認改引用 D 編號（新增 D-016～D-018），產生 驗收劇本.md。
- 0.28.0（2026-12-01）：新增「系統層規格」（SA 的系統層）：規格在「全站共用規則」之後新增「## 系統層規格」章（錨點 `system-spec`），六個小節為業務物件（OBJ）、狀態與生命週期、角色權限（業務模組 × 角色）、通知（NT）、排程與批次作業（JOB）、使用量與服務水準（選擇題級距）。和頁面 SA 一樣**初版保留待補**（全自動與階段式都不寫內容），使用者要求補 SA 時先補本章再逐頁補。新工具 `scripts/system_context.py` 整理素材（各頁資料寫入與畫面狀態、畫面上的狀態詞、流程的資料往來與分支、通知與排程句子、權限表骨架），`--skeleton` 為舊專案加入待補骨架；`check.py` 第 18 項交叉核對（狀態表物件與「可轉到」、權限表角色與模組涵蓋、編號、頁面 ID、頁面 SA 資料寫入的物件與初始狀態）；`dev_notes.py` 打包 `_system`，首頁新增「系統層規格」區塊、燈箱 SA 頁籤底部顯示「系統層規格（本頁相關）」；`inventory.py`、`impact.py`、`interview_status.py` 一併接上；規範 `spec-writing.md` 新增「系統層規格」一節，`stages.md`、`questioning.md`（第 11 階段）、`新專案.md`、`index-page.md`、`workflow.md`、`修改專案.md`、`glossary.md` 同步。原因：頁面 SA 只寫單頁，跨頁的資料、狀態、權限、通知與排程是系統設計（SD）最需要、業務人員也最答得出來的部分。既有專案以 `upgrade_project.py` 升級後執行 `python3 scripts/system_context.py --skeleton`。
- 0.27.0（2026-11-30）：`mockup.py` 新增官網精緻版：`project.json › mockup › <column>` 加 `"style": "site"`（public 版型）時，桌機版與 `--mobile` 都改畫接近正式網站的樣式——白色頁首＋共用選單（`sitebar`／`sitetabs`，按鈕取共用選單表「- 右側按鈕：」，由 `nav.py` 維護）、漸層頁首橫幅（麵包屑、英文小標、標題、說明、右側漸層圖示）或大主視覺（hero：小標膠囊、大標題、雙按鈕、右側插圖）、1200 寬置中內容、白底大圓角陰影卡片、漸層主要按鈕／外框次要按鈕、多欄頁尾。頁面描述新增 `crumbs`、`eyebrow`、`icon`，版型設定新增 `style`、`crumb_home`；沒設 `style` 的版型（後台、受捐單位官網等）畫法不變。規範 `mockup.md` 加「官網精緻版」一節。原因：示範專案官網改成精緻版後，新頁面起稿也要一致。
- 0.26.0（2026-11-30）：共用選單支援官網精緻版頁首與手機版。`nav.py` 新增樣式 `sitebar`（1440 寬官網頂部導覽：項目靠右、目前頁加底線，右側按鈕畫在選單區塊內）與 `sitetabs`（390 寬手機版：頁首右側按鈕＋可左右滑動的文字頁籤，反白項目捲到看得見）；共用選單表可加 `- 右側按鈕：`（例如「會員登入」）與 `- 手機版樣式：`，填了手機版樣式時 `nav.py` 也更新 `screens/mobile/` 同 ID 頁面的 `<g data-nav>`，`check.py` 一併核對（`_common.Menu` 新增 `buttons`、`mobile_style`）。規範 `stages.md`、`workflow.md` 補上寫法。原因：示範專案把平台官網 12 頁（桌機＋手機）改成接近正式網站的精緻版，頁首要全站一致並由表格統一管理。既有 sidebar／topbar／tabbar 與 `mockup.py` 行為不變。
- 0.25.0 補充（2026-11-30）：入門頁「內建法規庫」重新排版：四組各一張等高卡片（標題＋部數），組內一行一部法規、右側標類別（法律／命令／規則／規範），依法規層級排序；名稱過長以「…」截斷（滑過顯示全名），清單固定高度可捲動；手機寬度單欄。由 `tools/law_lib.py page` 產生。
- 0.25.0 補充（2026-11-30）：入門頁「之後常用的說法」改為「功能提示詞」：8 張等高卡片（審閱初稿、接續進度、修改內容、補 SA 規格、法規比對、看示意圖縮圖、文件完整度、更新工具組），每張有標題、一行說明與固定高度可捲動的提示詞框，複製按鈕移到卡片標題列；手機寬度改為單欄。
- 0.25.0（2026-11-30）：使用者要求的五項調整。(1) 不做目視檢查：起稿與修改後只跑 `preview.py --lint`（新增 SVG 語法檢查），使用者明確要求才產生縮圖（`新專案.md` 第 6 步、`workflow.md`、`mockup.md`、`修改專案.md`）。(2)(3) 法規初查加速、內建法規強制用法規庫：每張卡片加預設可行性初判 `feasibility`；`law_match.py` 新增 `--summary`（每部法規一行）與 `--apply`（直接寫入，已有清單時只補新的）；起稿描述 `"regulations": "auto"` 由 `draft_apply.py` 依頁面比對；法規庫沒有的法規只列名稱（`other_laws`／`--others`），使用者要求才上網查；`law_apply.py` 發現內建法規的來源或查詢日期和法規庫不同時擋下；`regulations.md` 第 2、3、8–11 節改寫。旅行業作業規範門檻改為旅行業特有用詞（捐款的「電子收據」不再誤判）。(4) 手機版：只有系統管理區（`column: admin`）不做，其他頁一律產生；`check.py` 對非系統管理頁寫「無相關設計」提醒；示範專案 A13 補上手機版。(5) 入門頁改版：步驟與指令放一起，成功畫面、出錯處理、模式說明等改成點按鈕開燈箱；新增「內建法規庫」區塊與完整清單燈箱（`tools/law_lib.py page` 由法規庫.json 產生，`sort` 會一併更新）。
- 0.24.4（2026-11-30）：法規庫新增電子發票實施作業要點（財政部行政規則，2026-04-22 修正，來源為財政部主管法規共用系統），共 32 部。法規庫改為單一檔案 `法規庫/法規庫.json`（原本一部一檔，工具組檔案數會超過 GitHub 網頁上傳上限）；`law_lib.py` 新增 `sort`，`check` 也能比對財政部主管法規共用系統的修正日期；`law_match.py` 改讀單一檔案（舊版一部一檔仍讀得到）。
- 0.24.3（2026-11-30）：法規庫新增 9 部（共 31 部）：詐欺犯罪危害防制條例、電子支付機構身分確認機制及交易限額管理辦法、金融消費者保護法、信用卡業務機構管理辦法（金流支付）；發展觀光條例、旅行業管理規則（發票收據組，旅行業）；資通安全管理法、消費者保護法施行細則（通用）；公益勸募條例施行細則（捐款）。`law_match.py` 支援「【法規比對】<要求編號>：原因」標記（確認不適用後不再列出）。規範 `regulations.md` 第 6 節刪掉已廢止的電子票證發行管理條例。電子發票實施作業要點待使用者提供檔案。
- 0.24.2（2026-11-30）：法規庫比對降低誤判（示範專案可能未符合由 11 項降為 2 項真問題）：比對略過每頁格式行（「手機版示意圖」不再被當成手機號碼）、否定說法（同一子句有「不、無、未、禁止…」，例如「不得出現購物車、小物結帳」）；門檻也排除否定說法；要求可加 `near`（分組 trigger 要在同一行）。個人資料保護法卡片新增 PDPA-07 第 9 條（非由當事人提供的個資要告知來源）。
- 0.24.1（2026-11-30，含 0.24.0）：法規庫（第三階段）。新增 `法規庫/`：22 部常用法規卡片（通用 8、金流支付 6、發票收據 5、捐款 3），依公司業務範圍（第三方金流支付、電子支付、電子發票、旅行業電子收據、捐款）與通用的個資、消保收錄；旅行業代收轉付電子收據作業規範依使用者提供的檔案整理。卡片含查證來源、修正日期、設計要求與比對關鍵字（gate、分組 trigger、evidence，格式見 `法規庫/README.md`）。新增 `scripts/law_match.py`（不上網、不花 AI token）：`--draft [--from]` 從法規庫產生初查草稿、`--gaps` 列可能未符合、`--law` 看卡片；`impact.py` 每頁列法規庫比對的可能未符合、`check.py` 第 17 項加一行摘要。新增 `tools/law_lib.py`（維護者）：`search`、`fetch`、`article` 直接讀全國法規資料庫，`check` 比對修正日期、`validate` 檢查卡片。`law_apply.py` 允許使用者提供文件寫條號（標「使用者提供」）。規範：`regulations.md` 初查改為先比對法規庫、新增第 11 節；`新專案.md` 第 2 步、`stages.md` 第 3 階段改用 `law_match.py --draft --from`。工具組檔案增為 87 個（GitHub 網頁上傳一次上限 100）。
- 0.23.2（2026-11-30，含 0.23.0–0.23.1）：法規比對（第二階段）。設計或修改功能時預設比對法規清單：`impact.py` 列出直接影響該頁的法規設計要求、涉及同標籤的其他法規，以及頁面或關鍵字命中、但法規清單沒有涵蓋的涉及功能標籤（`law_apply.TAG_KEYWORDS`）。`law_apply.py` 新增 `--export`（規格法規章轉回 JSON）、`--merge`（補查：依法規名稱、可行性項目新增或取代，保留審閱標記）、`--tags`（各標籤命中頁面與涵蓋狀況）與 `exempt_tags`（不需補查的標籤，寫在法規章）。`check.py` 第 17 項：設計要求的法規未查證或不在清單（錯誤）、影響頁面不存在、查詢日期超過 6 個月、頁面涉及的標籤沒有涵蓋、已有頁面但沒有法規清單（提醒；清單只有未查證領域時不比對涵蓋）。`draft_apply.py` 品質提醒加頁面標籤涵蓋。規範：`regulations.md` 第 10 節（篩選、衝突比對、補查三選項、定期重查），`design-review.md`（法規衝突與未涵蓋標籤一律「需確認」）、`修改專案.md`、`questioning.md` 原則 11、`workflow.md`、`stages.md` 第 5、11 階段。
- 0.22.0（2026-11-30）：法規可行性初查（第一階段）。新增 `規範/regulations.md`（界線、時機、初查步驟、四個初判等級、涉及功能標籤、常見對照、寫法與子代理提示詞、不能上網時的做法、成本控制）與 `scripts/law_apply.py`（法規初查 JSON → 規格「相關法規（選填）」章三張表與首頁區塊；`--check`、`--review`、`--example`；沒有官方來源卻寫條號會擋下）。規則放寬：查證過、附來源與查詢日期的法規名稱、條號、要點與設計要求可以寫，標「AI 初步研究，須法務或主管機關確認」；法規是否適用、要不要申請許可、本案採用的數字仍不給建議（`questioning.md` 原則 6、`design-review.md`、`spec-writing.md`、`workflow.md`、`修改專案.md`、`index-page.md`）。`新專案.md` 全自動新增第 2 步「法規可行性初查」（後面步驟順延），階段式在第 3 階段後初查、第 12 階段審閱。`draft_apply.py` 的 `regulations` 改為法規物件（舊的領域名稱字串仍可用）並新增 `feasibility`。範本法規章用途與第 12 階段標記說明更新。示範專案相關法規章寫入試跑結果（7 部法規、初判有條件可行）。
- 0.21.2（2026-11-30，含 0.21.1）：規範範例改為不分主題的中性例子，避免其他案子照抄捐款平台的情境：`questioning.md`（原則 4、12，範圍確認、需求釐清、待確認定案，第 3 階段衝突例）、`glossary.md`（本案名詞、歧義、「別名不檢查」、元件名稱、頁面 ID、業務模組例）、`design-review.md`（業務規則、個資、法規例）、`mockup.md`，以及 `mockup.py`、`check.py` 註解。範例頁面用虛構的 D 開頭頁面（說明移到 `questioning.md` 第 2 節開頭）。規則與工具行為未變。
- 0.21.0（2026-11-30）：名詞對照第三階段。`check.py` 新增用詞檢查：名詞對照的別名與「不要用」的詞出現在規格、網站地圖（略過名詞對照與更新紀錄章）或頁面 SVG（含手機版）時提醒，每個詞一行列出數量與頁面；不計入較長的統一用詞（例如「藍新金流 MPG」裡的「藍新金流」），「不要用」的詞同一行有否定說法時略過。備註寫「別名不檢查：「…」」可豁免指定別名（`_common.glossary_exempt()`；流程參與者仍要用統一用詞）。燈箱的開發說明、SA 規格、API 與架構對照表中，本案名詞與別名加虛線、滑過顯示意思（每個頁籤只標第一次出現；`dev_notes.js` 的 `_glossary.project` 第 6 欄是要提示的別名）。示範專案「藍新金流 MPG」備註加「別名不檢查：「藍新金流」」；目前剩「藍新 MPG」（規格 3、網站地圖 1、畫面 A08／B21／C13）與「MPG 商店設定」（規格 1）兩個提醒待決定。
- 0.20.1（2026-11-30，含 0.20.0）：名詞對照第二階段。首頁新增「名詞說明」折疊區塊（`#glossary`，可搜尋名詞、別名與說明），分本案名詞（規格「名詞對照」章）、系統名詞白話說明與文件工具用語（`規範/glossary.md`）三組；`dev_notes.py` 打包為 `_glossary`（`_common.common_glossary()` 讀共用名詞），完整度新增「名詞對照」列（只計寫了意思且未標待確認的名詞）。訪談第 3 階段改為也建立名詞對照（範本規格加〔待訪談第 3 階段〕標記，`interview_status.py` 顯示名詞數）；全自動起稿描述新增 `glossary`（term、meaning、aliases、avoid、note），寫入名詞對照章並標 AI 起稿，`avoid` 寫進 `term_rules`；描述檢查擋下重複用詞與一個別名對應兩個詞，少於 5 個詞時品質提醒。規範：`index-page.md`、`questioning.md` 第 3 階段、`stages.md`、`新專案.md`（第 10 題、起稿描述、完整度清單）、`glossary.md` 同步。以空白專案跑範例起稿驗證：名詞 5 個、第 3 階段待審閱、check 0 錯誤。
- 0.19.1（2026-11-30）：`questioning.md` 原則 12 與 `glossary.md` 的範例改用「受捐單位」（示範專案已全面統一為受捐單位，收款單位改為別名）。規則與工具未變。
- 0.19.0（2026-11-30）：新增「名詞對照」第一階段，讓案子裡的人與 AI 用同一套詞溝通。規格新增「## 名詞對照」章（統一用詞｜意思｜也會被說成｜不要用｜備註），取代「系統架構 › 統一名稱」表（舊專案的統一名稱表仍會讀入）；新增 `規範/glossary.md`（本案名詞表寫法、共用的系統名詞白話說明與文件工具用語）；`questioning.md` 原則 12「用詞對齊」：別名只對應一個詞就直接改用統一用詞並括號帶出原詞、可能指多個詞才以需求釐清提問、看得懂的新詞只在範圍確認寫一行、確認過的說法加進別名欄避免重問；`修改專案.md` 開始前要讀名詞對照章。工具：`_common.glossary_spec()` 解析名詞對照，流程參與者別名檢查改讀名詞對照；`check.py` 新增名詞對照一致性檢查（統一用詞重複、同一別名對應兩個詞、別名是其他統一用詞）。範本規格加入空白名詞對照章。示範專案搬入原統一名稱 4 列並補 6 個業務名詞，`term_rules` 加入「回禮」。首頁呈現、訪談階段與全自動起稿產生對照表留到第二階段。
- 0.18.3（2026-11-30）：依盲測（新 session 只讀規範判斷 14 個需求，分類全對）的回饋修正。判斷邊界：原則 6 的「不給建議」限於具體金額、期限、欄位、法條與法規是否適用，一般系統做法（作廢、申請審核、遮罩）可以建議，使用者自己提供的政策內容照寫；「使用者定過的規則」限 `專案規則.md`、【設計決策】與本次對話答案，其他規格內容依情況②處理；明示修改補兩個例子（需求正好是規則禁止的事→①、使用者推翻自己剛定的答案→明示）；③用需求釐清寫法、不標建議；沒有建議答案時第一個選項放最符合現有規格的做法；指稱不明確時明顯較可能的解讀放範圍確認。精簡回覆：範圍確認的待確認最多 3 項並附預設；有其他提問時範圍只寫一行概略；「為什麼」最多兩點；多件事一次列完；使用者說「照我說的改」時，沒有①與需確認就列出範圍後直接改。範例改用虛構的 D 開頭頁面，避免和測試題重疊。
- 0.18.2（2026-11-30）：用示範專案 11 個修改需求測試設計提醒與規則衝突的判斷，補上四個邊界：「明示修改」只指使用者講到規則本身，只講頁面而頁面受專案規則約束時算真衝突；同一需求碰到多種提醒時合併成一題、只算一題額度；需求本身就決定了待確認或後續評估事項時不另問；配色、文案等不算衝突的差異，其他頁也有同樣元素時只在範圍確認問是否一起改。規範範例改用示範專案的真實頁面與規則（B10、C07、C14、A02／A08／A19 聯絡電話、A05 排序）。
- 0.18.1（2026-11-30）：`questioning.md` 新增「規則衝突的尺度」，避免修改時一直被提醒。原則是「使用者有意要改的不提醒，可能沒注意到的才提醒」，分三種：明示修改（講明要改掉舊做法）不提醒；隱含取代（新需求明顯取代舊規則、只牽涉這次的頁面）不單獨提問，只在範圍確認寫一行「這會取代…」；真衝突（碰到 `專案規則.md` 業務規則、【設計決策】或本次對話的答案，會造成其他頁面前後不一致，或需求互相矛盾）才寫入前提問。設計提醒與規則衝突合計一次最多單獨提問 3 題，其餘併入範圍確認；AI 起稿內容、待確認事項與文案排版差異不算衝突；同一件事只問一次；使用者說「不用一直確認」後只保留碰到業務規則的一行確認。決定後：取代就改原文不並存、例外記【設計決策】。階段式訪談也檢查和前面階段答案的衝突。
- 0.18.0（2026-11-30）：新增「設計合理性提醒」（`規範/design-review.md`）。使用者多半熟悉業務、不熟悉資訊系統，需求或決定偏離常見系統做法且有風險時（例如直接刪除交易紀錄、後台共用帳號、不用登入就能看個資、付款只有成功畫面），AI 不默默照做也不擅自改掉，而是白話說明一般做法與原因、給 AI 建議、請使用者再確認；分「需確認」（寫入前必問）與「建議」（照做、回報時附一句），並列出不提醒的範圍（業務規則本身、偏好）避免過度保守。使用者堅持原需求時記錄為【設計決策】（頁面開發說明或 `專案規則.md`「設計決策」章節），之後不再重複提醒。`questioning.md` 新增原則 10（用業務語言提問）、11（偏離常見做法要提醒）與第五種問題「設計提醒」；`修改專案.md`、`新專案.md`（全自動回答後最多 3 題的確認輪、階段式回放、審閱起稿刪除常見功能時）、`workflow.md` 與兩個 skill 入口描述同步更新。
- 0.17.4（2026-11-23，含 0.17.3）：燈箱示意圖工具列新增「說明」按鈕（說明對照）：開發說明每條的【標籤】對應 SVG 區塊上的 `data-note` 記號，按下後在對應區塊畫半透明底色、虛線框與編號標籤（標籤騎在上框線，不蓋住區塊標題，滑過看全文），右側說明欄列出「開發說明對照」，編號與畫面互相標亮；沒有對應的列為整頁說明。記號跟著區塊走，改字、搬位置不會失效；`dev_notes.py` 打包各頁對應並在區塊刪除或拆開後提醒哪條說明失去對應，`check.py` 檢查記號與標籤一致、不重複。`mockup.py` 區塊可寫 `devnote`，全自動起稿自動把【主要欄位】【操作】對到表單／表格與按鈕列。示範專案 77 頁補上 138 個記號（依說明內容與卡片文字比對產生建議、人工剔除 9 個不確定的）。
- 0.17.2（2026-11-23）：手機版統計卡修正：窄卡片的註記改放數值下方、數值太長或右上有圖示時自動縮小字級，避免重疊。示範專案（捐款平台）會員中心 B01–B31 也補上手機版（登入、啟用、忘記密碼與條款頁為獨立頁），MGR 維持無相關設計。
- 0.17.1（2026-11-23，含 0.17.0）：手機版改為「桌機版＋手機版並存」。正常網站有手機版也一定有桌面版，所以桌機版仍是每頁的主要示意圖，需要手機版的頁面另有一張 390 寬手機版 `screens/mobile/<ID>_<名稱>.svg`；燈箱在「示意圖」後新增「手機版」頁籤（等比例縮放、可捲動），沒有手機版的頁面顯示「無相關設計」與原因。規格每頁在「SVG 畫面原稿」下一行寫 `- 手機版示意圖：`（路徑或「無相關設計（原因）」），`check.py` 核對規格與檔案、`dev_notes.py` 打包給燈箱、`svg_bundle.py` 一併打包手機版、`page_stub.py` 新頁面預設「待補」。`mockup.py --mobile` 用同一份描述產生手機版（可加 `mobile_rows`、`nav_items`、`brand_text`；頁籤列會把反白項目捲到看得見）；起稿的 `device: "mobile"` 改為「這一區另外產生手機版」，頁面可用 `mobile`、`mobile_note`、`mobile_blocks` 調整；`preview.py` 另出手機版縮圖總覽。示範專案（捐款平台）A 系列 22 頁補上手機版，A13 與會員中心、MGR 寫無相關設計。
- 0.16.1（2026-11-23）：版本比對改為「線上優先」。入門頁提示詞第一步改成執行本機的 `tools/update_kit.py`：由工具直接連 GitHub（raw.githubusercontent.com）讀最新版號，本機較舊就自動更新，再讀本機 `SETUP.md`；不再讓 AI 用網頁搜尋或讀取工具判斷版本（常拿到快取的舊版）。`update_kit.py` 最後一行固定為「版本｜本機 …、GitHub …：…」；連不上時結束代碼 3，並告訴 AI 以允許連網（提升權限）的方式重跑——Codex 會跳出核准視窗，使用者按允許即可繞過沙盒的網路限制；仍不行才請使用者在自己的終端機執行安裝腳本。`SETUP.md` 步驟 2 同步改寫，並列出選用的 Codex 設定（`~/.codex/config.toml` 的 `[sandbox_workspace_write]` `network_access = true`），由使用者自行決定。
- 0.16.0（2026-11-23）：全自動起稿的品質升級，分三層。流程層：起稿描述新增 `benchmark`（功能範圍比對：同類成熟產品常見功能，逐項標第一版／之後／不做）與 `journeys`（情境走查：每個角色的主要任務從起點走到完成，附例外），寫入規格「規格範圍」章；品質提醒新增走查數量與角色覆蓋、交易表單要有結果頁、會員區要有註冊與忘記密碼、至少 2 條流程有失敗分支。元件層：新增 `scripts/mockup_art.py`（自繪線條圖示與插圖：地圖、車牌辨識畫面、證件、收據、QR、手機畫面、預覽卡），取代山形圖片框與抽象方塊；`mockup.py` 新增 stepper、result、price、choice、map、tiles、media、empty 元件，清單、卡片、統計卡自動配圖示，表單加開關與單一勾選；新增 390 寬手機版版型（`regions › device: "mobile"`，共用選單樣式 `tabbar`）與置中獨立頁（`bare`：登入、註冊）。檢查層：起稿前檢查畫面文字（佔位字、「待確認」進畫面、表格整列相同、欄名＋甲乙丙、單選沒有選項、走查頁面仍用預設內容）；新增 `scripts/preview.py`（全部頁面縮圖總覽＋文字檢查），規範要求起稿後做「視覺自檢」，問題以 `draft_apply.py --screens <ID>` 重畫；主要按鈕改為從後往前判斷，避免「重新查詢」被當主按鈕。示意資料改為可寫單筆交易金額，費率表、收費標準與政策期限仍不推測。
- 0.15.1（2026-11-22）：Windows 實測時 Codex 的沙盒不能連網，讀不到新網址的 `SETUP.md`，改用網頁工具讀到 GitHub 上已刪除的舊版（快取），又抓到本機舊資料夾的 0.13.1。入門頁提示詞改為先讀本機工具組的 `SETUP.md`（第 1 步安裝腳本剛下載，一定是最新），本機沒有才讀網址；`SETUP.md` 補上讀不到 GitHub 時的做法：不讀其他網址或快取，請使用者跑安裝腳本後以本機為準繼續，不再卡版本比對；只認 `~/NewebDoc/spec-studio`。
- 0.15.0（2026-11-22）：提問改為最穩定的方式：一律用文字提問，不用 AI 工具的選單、提問卡或問卷網頁（Codex 的選單不穩定）。同一輪的問題在同一則訊息裡全部列出（編號、A/B/C 選項、第一個選項附 AI 建議），使用者一次回答；建立專案的四題（名稱、主題、位置、模式）一次問完，全自動的最多 10 題一次列出，階段式每階段的問題也一次列出；漏答的題目照建議或標待確認，不再補問一輪。本機維護資料夾同步改名為 `spec-studio`（示範專案 `kit.path` 改為 `../spec-studio`）。
- 0.14.1（2026-11-22）：GitHub 上的資料夾改名為 `spec-studio`（入門頁 https://lingogo2025.github.io/NewebDoc/spec-studio/），同事電腦上的安裝位置同步改為 `~/NewebDoc/spec-studio`；工具名稱仍為 screen-spec-kit。新增 `tools/set_location.py` 與 `tools/location.json`：之後要改帳號、repo、分支或資料夾，一行指令改完所有寫死的網址與安裝路徑。
- 0.14.0（2026-11-22）：依全自動測試專案與捐款平台的比對結果補強。SA 寫法完整定義（`規範/spec-writing.md`）：11 個小節的固定格式、資料來源與編號規則（BR、F、E、Q、AC），以及「依示意圖與流程補 SA」的步驟與自查清單；新增 `scripts/sa_context.py`（一次列出某頁補 SA 的素材：畫面文字、示意圖區塊、相關流程步驟與分支、網站地圖關聯、待確認、共用規則）；`check.py` 檢查已補 SA 的頁面（小節沒內容、BR 編號用錯頁、驗收條件沒有 AC）。起稿結構：規範要求每區 2–5 個節點、每節點最多 6 頁、頁面寫 `manage`／`similar` 關聯、流程 6–12 步且主要流程有 `alt` 分支，品質提醒同步；流程備註（`note`）的參與者名稱改為正確代號。示意圖：側欄身分區與頁首帳號用該區角色、`short_name` 短品牌名、審核／紀錄／報表類列表不放「新增」、必填星號位置修正。開發說明（AI 補充）自動帶入主要欄位、操作與待確認；外部系統需求類別只用系統需求、營運需求；首頁新增「專案摘要」折疊卡（主題、規模與數量、起稿問答）。
- 0.13.1（2026-11-22）：示意圖更像真實產品、初版不寫 SA。`mockup.py` 新增元件：filters（查詢列）、tabs（頁籤）、chart（長條圖）、timeline（處理歷程）、cards（卡片牆）、summary（明細頁首＋狀態標籤）、caption；表格加狀態彩色標籤、標題列按鈕、每列操作、分頁；表單加欄位型態（下拉、日期、多行、上傳、單選、複選）、必填星號與說明；同列區塊可設 flex 寬度比例；前台主視覺加搜尋框、按鈕與插圖示意。`draft_apply.py` 依頁面類型組出完整版面（列表：頁籤＋查詢列＋表格；表單：表單＋右側說明；明細：頁首＋詳細資料＋歷程；總覽：統計＋趨勢圖＋待辦＋表格；首頁：主視覺＋卡片），沒有示意資料時依欄名產生像真的資料（費率一律待確認），主要按鈕自動放右側；初版 SA 只保留骨架並在「本頁待確認」列出待確認事項；品質提醒改為檢查列表頁有沒有示意資料、表單與明細欄位是否太少。`規範/新專案.md`、`mockup.md`、`spec-writing.md` 同步。
- 0.12.3（2026-11-22）：使用者不想另開網頁問卷，希望在 AI 工具裡點選。查證後得知 Codex 的點選選單（`request_user_input`）預設只在 Plan 模式可用，Default 模式會被拒絕，這是之前「選單出現又自動關閉」的原因。`SETUP.md` 與 `規範/新專案.md` 改為：名稱與主題用文字問，有固定選項的題目（位置、模式、全自動 10 題）優先用 AI 工具內建的點選選單（Claude Code 提問卡、Codex Plan 模式），不能用時改用文字 A／B 選項並提醒 Codex 使用者切到 Plan 模式；`ask.py` 問卷網頁改為使用者要求時才用。
- 0.12.2（2026-11-22）：Windows 實測 `ask.py` 失敗：Codex 沙盒不允許在目前資料夾以外建立資料夾（`NewebDoc\問卷`）。問卷改產生在目前資料夾的 `.ssk-ask/`（英文檔名），寫不進去時依序改試 `NewebDoc/ask/`、系統暫存資料夾；`init_project.py` 判斷「空資料夾」時忽略 `.ssk-ask` 與系統隱藏檔，建立後清除 `.ssk-ask`；全自動問卷的 JSON 也放 `.ssk-ask/`。
- 0.12.1（2026-11-22）：Windows 實測時 AI 仍用文字提問，沒有開問卷頁（要自己寫 JSON，旁邊又有現成文字範本，模型挑了省事的）。`ask.py` 新增內建問卷 `--start "<目前資料夾>"`（名稱、主題、位置、模式；依資料夾是否為空自動建議位置）與全自動 10 題骨架 `--example auto`；結尾印出一段要原封不動轉告使用者的話與檔案網址；瀏覽器打不開時改用系統指令（Windows start、macOS open）。`SETUP.md` 第一輪改為只執行一行 `ask.py --start`，文字提問只在指令失敗時使用；`規範/新專案.md` 同步。
- 0.12.0（2026-11-22）：點選式問卷。使用者希望用點選介面回答，而 Codex 內建的選項視窗會自動關閉，因此新增 `scripts/ask.py`：AI 寫問題 JSON（單選、複選、文字；AI 建議的選項預先選好並附理由，可加「其他」），工具產生問卷網頁並用瀏覽器打開，使用者填完按「完成並複製答案」貼回 AI；有必填檢查與「全部照 AI 建議」按鈕；不讀專案設定，建立專案前可直接用工具組的 `engine/scripts/ask.py`；問卷放家目錄 `NewebDoc/問卷/`。`SETUP.md`（建立專案的四件事）與 `規範/新專案.md`（全自動 10 題）改為優先用問卷頁，文字格式為備案。`update_kit.py` 改為一律逐檔下載，不再用 `git pull`（Windows 實測時早期用 Git 下載的工具組因「有未提交的變更」而更新失敗），下載逾時或中斷時自動重試 3 次。
- 0.11.4（2026-11-22）：Windows 實測時 AI 讀新版 `SETUP.md` 卻執行舊版 0.8.1 的環境檢查（舊版不比對版本），工具組沒有更新；AI 提問後也沒有停下來等回答（Codex 的選項視窗會自動關閉）。`SETUP.md` 改為先直接比對本機與 GitHub 的 `VERSION`，舊就執行 `update_kit.py`，不依賴環境檢查；新增「問完就停下來等」「用一般文字訊息提問、不用會自動關閉的提問視窗」，第一輪改為可照填的回覆格式（名稱、主題、位置、模式 A／B）；`規範/新專案.md` 同步。`init_project.py` 只有工具組在專案旁邊時才用相對路徑，其他一律 `~/NewebDoc/screen-spec-kit`（避免 `C:\新專案` 這種位置寫成 `../Users/…`）。
- 0.11.3（2026-11-22）：入門頁移除「開始使用」按鈕；內容寬度改為桌面版約佔視窗 80%（900px 以下改為滿版加左右留白）。
- 0.11.2（2026-11-22）：入門頁移除範例成果（「成果長這樣」區塊、「看範例成果」按鈕與常見問題中的範例連結），刪除 `examples/` 與 `tools/build_example.py`。GitHub 網頁上傳一次最多 100 個檔案，工具組目前約 54 個檔案，一次可傳完。
- 0.11.1（2026-11-22）：Windows 11（虛擬機）實測時，那台電腦的工具組停在 0.8.1，AI 只做環境檢查、沒有更新，就用舊版建立專案（舊版進度工具不認得 AI 起稿標記，顯示全部完成）。`doctor.py` 改為連 GitHub 比對版本，工具組比 GitHub 舊時列為「缺少」並印出 `update_kit.py` 指令（`--offline` 可略過比對）；`SETUP.md` 明訂建立專案前先更新工具組。
- 0.11.0（2026-11-22）：全自動起稿的品質把關。以 Codex＋Luna 6 實測，結果結構正確、沒有編造費率或法規，但過度保守（12 頁、0 支 API、一般功能也標待確認、缺登入與後台審核頁、流程只有頁面），且專案建在另一個專案裡面。`規範/新專案.md` 新增「要推測／只寫待確認」的界線與完整度清單，規模改為必問；`draft_apply.py` 新增品質提醒（規模不足、缺登入頁、前台表單沒有後台對應頁、API 區空白、待確認比例過高、欄位名夾待確認、流程只有頁面、外部系統寫成「是否需要」、未列法規領域、核心頁面沒寫規則與按鈕），有提醒時預設不寫入（`--accept-warnings` 例外）；起稿與 `init_project.py` 都拒絕建在另一個畫面規格專案裡面；`init_project.py` 只寫入確認指得回工具組的 `kit.path`；欄位名含場站、地區、分類等判斷為下拉選單。
- 0.10.3（2026-11-22）：實測時 AI 沒有問模式就直接開始第 1 階段（建立專案後 `interview_status.py` 寫「下一個階段：第 1 階段」，AI 順著做）。改為三處把關：`SETUP.md` 第一輪就「一次問完四件事」（名稱、主題、位置、模式），並附可直接貼給使用者的模式問法，明訂選定前不得開始訪談；`規範/新專案.md` 同步；`init_project.py` 結尾與 `interview_status.py`（剛建立的專案）都提示先確認模式。
- 0.10.2（2026-11-22）：減少上傳檔案數（GitHub 網頁上傳一次最多 100 個檔案）。範例專案 58 個檔案改為單一 `examples/parking.html`（內嵌 svg_sources、dev_notes、inventory 與架構圖縮圖，「下載 SVG」改由內嵌內容產生）；入門頁三張縮圖改為內嵌圖片；新增 `tools/build_example.py`。工具組由 121 個檔案降為約 60 個。
- 0.10.1（2026-11-22）：入門頁改版。新增「成果長這樣」範例區（三張縮圖＋完整範例 `examples/parking/`，`update_kit.py` 不下載 `examples/`）與「開始使用／看範例成果」按鈕；說明文字改為全自動優先；全自動與階段式改成兩張並排卡片（適合、要做什麼、時間、得到什麼）；第 1 步補「成功的樣子」與失敗時怎麼辦；安裝指令改等寬字型；常用說法新增「審閱全自動的初稿」、接續改為「待審閱或未完成」；常見問題新增公司電腦與 MIS、AI 工具安裝、全自動要多久、AI 起稿可信度；頁尾顯示 `VERSION` 版本；標題斷行調整；分頁支援方向鍵與無障礙標記。
- 0.10.0（2026-11-22）：全自動模式。問完主題後讓使用者選「階段式」或「全自動」；全自動由 AI 一輪最多問 10 題（每題第一個選項標 AI 建議並說明理由，可回「全部照建議」），之後不再提問直接跑完。`draft_apply.py` 補上第 11 階段（每頁 SA 規格（試做）：頁面目的與入口、關鍵規則、本頁待確認、欄位規格（依欄位名稱推測元件並引用 CF／CE；欄位名加 `*` 為必填）、按鈕與導向、畫面狀態、資料寫入、驗收條件；起稿描述可逐頁給 `rules`、`buttons`、`pending`、`writes`、`acceptance`）與第 12 階段（舊系統移轉、可能涉及的法規領域，只列名稱不寫條文；同步 index.html 兩個選填區塊），12 個階段都有第一輪資料並標「AI 起稿」。`規範/新專案.md` 改為「建立專案（含主題）→ 選模式 → 全自動／階段式 → 審閱起稿」。以「停車場月租與臨停繳費平台」試跑：27 頁、2 支 API、8 條流程，檢查 0 錯誤。
- 0.9.0（2026-11-22）：快速起稿。案子初期需求模糊時，逐題訪談很吃力，改成「先起稿、再審閱」：新增 `scripts/draft_apply.py`，AI 只寫一份起稿描述（JSON：角色、區域與節點、頁面 kind、業務模組、共用服務、外部系統、流程步驟、API、尚待確認），工具一次產生 project.json、網站地圖、專案規則、規格（含全站共用規則預設值與 API 待確認骨架）、兩張架構圖、流程原稿與圖檔、每頁 SVG 初稿，並跑完整檢查；結構正確性由工具保證，較弱的模型也能穩定起稿。AI 推測內容標「〔AI 起稿・第 n 階段：待審閱〕」，`interview_status.py` 列為「待審閱」並提示先審閱，`check.py` 提醒、`inventory.py` 列入待確認；`規範/新專案.md` 新增「選起點」「快速起稿」「審閱起稿」，`SETUP.md` 與入門頁同步。以「電子發票加值服務平台」試跑：30 頁、4 支 API、10 條流程、10 個業務模組，約 4 秒產生，檢查 0 錯誤。
- 0.8.1（2026-11-22）：Windows ARM64 實測（Windows 11 ARM64）時沒有 PlantUML 免安裝版可用：ARM64 Windows 與 Intel Mac 改用官方 PlantUML jar＋免安裝版 Java（Eclipse Temurin JRE，放 `env/java`），一樣不需要安裝、管理員權限或 Graphviz；`doctor.py` 的 Windows 提示不再出現 winget，並會找 `env/java`。
- 0.8.0（2026-11-22）：安裝腳本。Codex 免費帳號在 Windows 實測時，AI 在沙盒裡無法安裝 Python（Windows Installer 錯誤 2203），電腦也沒有 winget，因此環境改由使用者自己執行安裝腳本：新增 `setup-windows.ps1`、`setup-mac.sh`（免安裝版 Python 與官方 native 版 PlantUML，不需 Java、Graphviz、Homebrew、winget、Git 或管理員權限，放 `~/NewebDoc/env`）、`tools/update_kit.py`（依 `FILES.txt` 下載或更新工具組，`sync_kit.py` 自動產生清單）。`doctor.py` 必要項目只剩 Python 與 PlantUML，缺少時印出安裝腳本指令；`init_project.py`、`doctor.py` 會找 `~/NewebDoc/env`；`SETUP.md` 改成 AI 不自己安裝軟體；入門頁改成「安裝環境 → 準備 AI 工具 → 貼提示詞」。
- 0.7.0（2026-11-21）：一段提示詞導入。新增入門頁 `index.html`（GitHub Pages）、給 AI 照做的 `SETUP.md`、環境檢查 `tools/doctor.py`（macOS／Windows／Linux 安裝指令、`--install-plantuml`）；工具組固定放 `~/NewebDoc/screen-spec-kit`（GitHub `lingogo2025/NewebDoc` 的 `screen-spec-kit/`，部分下載），`init_project.py` 的 `kit.path` 改記 `~/…`，`check.py` 支援 `~`；Windows 相容：引擎與工具一律以 UTF-8 輸出、子程序設 `PYTHONUTF8`，`plantuml` 以完整路徑執行（支援 `plantuml.cmd`）；`sync_kit.py` 新增 `--minor`，升版後重產入口檔；版本號改存看得見的 `VERSION`（手動上傳 GitHub 常漏掉 `.claude-plugin/`，工具與 `check.py` 不再依賴它）。
- 0.6.1（2026-11-21）：準備發布到 GitHub。新增 `.gitignore`；marketplace 名稱由 `screen-spec-kit-local` 改為 `screen-spec-kit`（安裝指令改為 `screen-spec-kit@screen-spec-kit`）；README 與使用手冊補上 clone、pull 與從 GitHub 安裝 plugin 的方式，維護流程加上 commit／push。
- 0.6.0（2026-11-21）：規範不綁定 AI。共用規範從 `skills/*/references/` 移到中立的 `規範/`（示範專案為來源，複製進每個專案）；`skills/` 只剩入口；專案規則改放 `專案規則.md`；新增 `scripts/ai_entry.py` 產生內容相同的 `AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md`，`check.py` 第 16 項檢查；建立、升級、同步工具都處理 `規範/`，升級會把舊版 `AGENTS.md` 改名為 `專案規則.md`。
- 0.5.1（2026-11-21）：示範專案與 plugin 同步機制。新增 `tools/sync_kit.py`（檢查、匯出引擎、自動升版、空白專案自我測試；`--bump` 用於只改規則或範本時）；`project.json` 新增 `kit`（plugin 位置；示範專案標 `engine_source`）；`check.py` 第 15 項：示範專案引擎與 plugin 不同時提醒同步，其他專案在 plugin 有新版時提醒升級；spec-change `SKILL.md` 新增「示範專案與 plugin 同步」（修改歸屬表）。
- 0.5.0（2026-11-21）：路線 5。新增 `spec-new` skill 與 `references/stages.md`；引擎新增 `interview_status.py`、`page_stub.py`；範本 12 個階段的位置統一放「〔待訪談第 n 階段〕」標記。以假的活動報名平台試跑全部階段，修正 3 個問題：跨階段標記改歸最後一個階段；訪談第 6 階段前頁面未歸模組改為提醒；`flow_sync.py` 在 PUML 缺 `title` 行時依 `@title` 補上（否則單頁流程沒有圖例）。
- 0.4.0（2026-11-21）：路線 4。新增 `scripts/mockup.py` 元件庫（10 種區塊、後台與前台兩種版型、自動排版與加高、文字截斷提醒）與 `references/mockup.md`；`project.json` 新增 `theme`、`mockup`、`brand`；`nav.py` 頂部導覽與 index.html 主色（`#project-theme`）改讀 `theme`；表格區塊高度修正（舊產生器最後一列會超出卡片 7px）；訪談第 1、4 階段補問品牌主色與各區版型。
- 0.3.0（2026-11-21）：路線 3b。新增 `engine/`（自捐款平台匯出的 11 個工具與 index.html 範本）、`template/` 空白專案、`tools/`（`init_project.py`、`upgrade_project.py`、`build_engine.py`、`slots.py`）；index.html 分引擎、內容區、產生區，折疊區塊編號改由 `index_build.py` 自動產生；`questioning.md` 新增第 3 階段「業務規則與用語限制」（共 12 階段）；SKILL.md、`workflow.md`、`index-page.md` 補引擎與內容區規則。
- 0.2.0（2026-11-21）：路線 3a。`references/workflow.md` 新增「網站地圖寫法」與 `index_build.py` 工具說明；SKILL.md 收尾清單與不可做清單、`index-page.md` 燈箱區域判斷與文件責任同步更新；README 寫入三層架構與定案決定。
- 0.1.2（2026-11-21）：`questioning.md` 第 3 節訪談階段由 8 個擴為 11 個，補上業務模組（功能架構圖）、對外 API、全站共用規則三個缺口，並加「網頁呈現」欄對照首頁區塊與燈箱；`index-page.md` 新增首頁區塊時須同步確認有階段會問到。
- 0.1.1（2026-11-21）：新增 `references/questioning.md` 提問規則（通用原則 9 條、修改時的四種問題與提問順序、新專案訪談 8 階段）；SKILL.md 標準流程第 2 步與對照表、`workflow.md` 第 2 步改為引用它。
- 0.1.0（2026-11-21）：建立 plugin 與 `spec-change` skill，通用規則從捐款平台專案 AGENTS.md 拆出。
