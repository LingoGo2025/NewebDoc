# spec-studio（plugin 名稱 screen-spec-kit）

畫面規格與示意圖工具組。資料夾與 GitHub 路徑叫 `spec-studio`，Claude Code plugin 與安裝指令裡的名稱是 `screen-spec-kit`，兩者是同一套工具。以 Markdown 規格為基準，維護頁面 SVG、網站地圖、跨頁流程（PlantUML）、系統架構圖與 index.html 燈箱。

**不綁定 AI**：設計規範是一般 Markdown（`規範/`），每個專案各有一份複本；專案的 `AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md` 是內容相同的入口檔，只指向 `規範/`、`專案規則.md` 與 `project.json`，不寫規範。同一個專案可以換用不同的 AI 接續。Claude Code 另有 plugin 形式的 skill 入口（`skills/`）。

維護者若要把既有 Claude Code 對話或規則整理成 Claude Code 與 Codex 共用的工作脈絡，依 [`維護協作.md`](維護協作.md) 分流；入口檔保持精簡，詳細內容留在共用規範、工具文件與版本紀錄。專案入口產生器會限制輸出在 16 KiB 內，並於 8 KiB 起提醒，避免 Codex 指示被設定容量截斷。

## 快速開始（給同事）

打開入門頁 https://lingogo2025.github.io/NewebDoc/spec-studio/，照著做兩步：

1. **安裝環境**（使用者自己執行，一次即可）：Windows 在 PowerShell、macOS 在「終端機」貼上一行指令（入門頁可複製；指令也列在 `SETUP.md`），執行 `setup-windows.ps1`／`setup-mac.sh`。下載免安裝版 Python 與 PlantUML 到 `~/NewebDoc/env`、工具組到 `~/NewebDoc/spec-studio`，不需要系統管理員、winget、Homebrew 或 Git。
2. **建立專案**：在空資料夾開啟 Claude Code 或 Codex，貼上這段提示詞：

```text
請幫我導入 screen-spec-kit 並建立新專案。第一步先和 GitHub 比對版本：執行本機工具組的 update_kit.py（Mac：python3 ~/NewebDoc/spec-studio/tools/update_kit.py；Windows：%USERPROFILE%\NewebDoc\env\python\python.exe %USERPROFILE%\NewebDoc\spec-studio\tools\update_kit.py），它會直接連 GitHub 讀最新版號，本機較舊就自動更新。這個指令需要連網：被沙盒擋住時，請用允許連網（提升權限）的方式重新執行，不要改用網頁搜尋或快取判斷版本。最後一行顯示最新版後，讀本機工具組的 SETUP.md（同一個 spec-studio 資料夾），照裡面的步驟一步一步做；本機沒有工具組時，改讀 https://lingogo2025.github.io/NewebDoc/spec-studio/SETUP.md。
```

AI 會依 `SETUP.md`：用 `tools/doctor.py` 確認環境（缺少時請使用者執行安裝腳本，AI 不自己安裝軟體）、建立專案，再讓使用者選**全自動**（AI 一輪最多問 10 題、每題附建議，之後直接產生 12 個階段的第一輪資料，再視需要審閱）、**資料起稿**（使用者先把需求文件、簡報、試算表、截圖放進專案的 `參考資料/`，AI 讀完只問確認題，之後同全自動，內容標出處）、**階段式**（12 個階段逐題訪談）或**網站重建**（讀現有網站的測試站，依現況產生頁面清單、接近現況版面的示意圖與規格；登入由使用者自己操作，其他網址可陸續加入）。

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
| `CHANGELOG.md` | 更新紀錄：每次升版一行（從 README 分出，維護時不必整份讀） |
| `維護協作.md` | 維護者：Claude Code／Codex 共用的知識分層、紀錄轉入、入口容量與發版收尾方式 |
| `規範/` | 共用設計規範（唯一來源，建立與升級專案時複製過去）：`README.md` 總覽、`修改專案.md`、`新專案.md`（與 `新專案_全自動.md`、`新專案_階段式.md`）、`workflow.md`、`questioning.md`、`spec-writing.md`、`diagrams.md`、`index-page.md`、`mockup.md` 等 |
| `skills/spec-change/SKILL.md` | Claude Code plugin 入口：修改既有專案 → 讀專案的 `規範/`；Codex 直接依 `AGENTS.md` 與共用規範工作 |
| `skills/spec-new/SKILL.md` | Claude Code plugin 入口：從零建立新專案 → 讀 `規範/新專案.md` |
| `skills/sd-gen/SKILL.md` | Claude Code plugin 入口：依 SA 產生系統設計（SD）→ 讀專案的 `規範/sd.md` |
| `evals/` | 回歸評測：`fixture_*.json` 固定題材、`README.md`（工具評測與 AI 人工評測流程、紀錄表） |
| `tools/eval_kit.py` | 工具回歸評測：在暫存資料夾測試建立專案、SA、SD、AI 處理紀錄與資料起稿；發版前執行 |
| `engine/scripts/` | 引擎：同步與檢查工具、SVG 元件庫 `mockup.py`、全自動起稿 `draft_apply.py`、資料起稿的參考資料擷取 `refs.py`、網站重建 `rebuild.py`（搭配 `_cdp.py`、`trace_svg.py`、`rebuild_extract.js`、頁籤切換 `rebuild_tabs.js`，SVG 嵌入圖片集中放檔尾的 `svg_images.py`；用電腦上已有的 Chrome／Edge，不另裝套件）、補 SA 素材 `sa_context.py`、補系統層規格素材 `system_context.py`、問卷網頁 `ask.py`（選用，安裝引導不使用）、入口檔產生 `ai_entry.py`（建立或升級專案時複製到專案 `scripts/`） |
| `engine/index.template.html` | 引擎：index.html 範本（樣式、燈箱、流程位置、完整度；內容區為通用骨架） |
| `template/` | 空白專案骨架：`project.json`、`專案規則.md`、規格、網站地圖、架構圖骨架 |
| `tools/doctor.py` | 環境檢查：必要為 Python 與 PlantUML（Windows 另需 `PYTHONUTF8=1`），缺少時印出安裝腳本指令；也找 `~/NewebDoc/env` |
| `tools/check_ai_docs.py` | 發版檢查：維護工作區的 `AGENTS.md`、`CLAUDE.md`、`GEMINI.md` 是否一致並低於容量安全上限；一般安裝位置無入口檔時略過 |
| `tools/update_kit.py` | 下載或更新工具組（不需要 Git）：依 `FILES.txt` 從 GitHub raw 逐檔下載，全部成功才覆蓋；本機版本較新時不覆蓋 |
| `tools/init_project.py` | 建立空白專案（`--refs`：資料起稿，另建立 `參考資料/`；`--rebuild`：網站重建，另建立 `重建/`） |
| `tools/upgrade_project.py` | 把專案的引擎與 `規範/` 升級到目前 plugin 版本；工具組比專案舊時停止，不會降版 |
| `tools/release_kit.py` | 維護者：發版檢查（語法、空白專案自我測試、回歸評測、既有專案升級測試）全部通過後升版並重產 `FILES.txt` |
| `app/`、`tools/build_app.py` | 「開啟設計文件」執行檔的 Go／Swift 原始碼與產生工具（維護者）：產生 `engine/app/` 的 Mac `.app`（Apple 晶片＋Intel）與 Windows `.exe`，建立與升級專案時放到專案外層（分別使用 `_Mac.app`、`_Win.exe`）；雙擊後開本機服務與文件視窗（macOS 11.3 以上使用原生 WebKit，Windows 使用 Edge／Chrome），讓燈箱的設計者補充直接寫回專案。只做服務與開視窗，改 `fill.js` 不必重新產生；需要 Go（`~/NewebDoc/env/go`） |
| `tools/set_location.py` | 維護者：改工具組在 GitHub 上的位置（帳號、repo、分支、資料夾），一次改完所有網址與安裝路徑；目前位置記在 `tools/location.json` |

專案的 `scripts/` 另有：`sync.py`（一鍵同步）、`next.py`（下一步指引、只讀規範某一節）、`decisions.py`（決策清單）、`sa_draft.py`（SA 批次起稿與摘要審閱）、`uat.py`（情境驗收劇本）、`export_sa.py`（匯出 sa.json）、`versions.py`（每次修改自動存版、列出差異並產生給 RD 的修改設計文件）、`sd_init.py`（SD 骨架）、`fill_apply.py`（併入及對帳設計者補充，`--todo` 列待辦、`--reply` 逐條回填、`--check` 收尾對帳）。頁面以外的補充寫入 `設計者補充.md`，刪除項目追蹤在 `設計者補充刪除紀錄.json`，用 `--start-round` 與 `--finish-round` 管理的輪次及逐條歷史保存在 `AI處理紀錄.json`，供專案 App 查閱。用法見 `規範/修改專案.md`。

專案端（外層只有「開啟設計文件」與 `〈專案名稱〉_設計文件_AI工作區/`，以下都在 `〈專案名稱〉_設計文件_AI工作區/` 裡；舊結構的專案升級時自動搬移）：
- **開啟設計文件**：外層的 Mac `.app`、Windows `.exe`（`engine/app/`），雙擊開啟文件、在燈箱寫設計者補充。兩個版本都會顯示，請依平台選用 `開啟設計文件_Mac.app` 或 `開啟設計文件_Win.exe`。
- **入口檔**：`AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md`，由 `scripts/ai_entry.py` 產生，內容相同。
- **規範與規則**：`規範/`（共用規範複本）、`專案規則.md`（專案專屬規則）。建立和升級時會同步三個 Claude Code 專案 Skill 到 `.claude/skills/`。協作用「同步」交換專案資料，每位成員的 AI 改完後按一次同步就提供給所有人；匯出加入包附上 App、本機 `scripts/`、共用 `規範/`、AI 入口與三個專案 Skill。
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

升級前自動備份到 `<專案>/.engine_backup/`，更新 `scripts/`、`規範/`、index.html 引擎部分及 AI 入口檔，保留 index.html 內容區與產生區。重產開發說明時會為既有設計者補充回覆補上處理紀錄編號，並保留原文及日期。舊版專案的 `AGENTS.md` 會改名為 `專案規則.md`。

## 維護（改工具組與發版）

工具組是工具、共用規範與範本的**唯一來源**，直接在本資料夾修改；各專案裡的 `scripts/`、`規範/`、index.html 引擎部分都是複本，升級時整份替換。

| 要改的東西 | 改哪裡 |
|---|---|
| 專案工具 | `engine/scripts/` |
| 大程式的某一部分 | 指令檔只放指令與流程，實作在同名開頭的模組：`rebuild_core`（設定、網址）／`rebuild_summary`（狀態、摘要、連結）／`rebuild_crawl`（擷取）／`rebuild_build`（編號、起稿片段、產生）／`rebuild_extra`（使用者補的下載檔與截圖；待補清單在 `rebuild_summary`）；`compare_match`（配對）／`compare_diff`（差異、逐條決定）；`draft_core`（範例、描述檢查）／`draft_screens`（示意圖描述）／`draft_write`（寫入各檔）／`draft_quality`（品質提醒）；`mockup_blocks`（畫布與區塊元件）。指令名稱不變，先讀模組開頭的說明再找函式 |
| 文件網站（index.html）的樣式、燈箱、版型 | `engine/index.template.html`（內容區骨架用 `{{name}}` 等佔位，內容區清單在 `tools/_kit.py`） |
| 共用設計規範 | `規範/` |
| 空白專案骨架、新的規格章節或設定鍵 | `template/` |
| 建立、升級、發版工具 | `tools/` |
| 「開啟設計文件」執行檔 | `app/`，改完 `python3 tools/build_app.py` 重新產生 `engine/app/`（平常不需要） |
| 內建法規庫 | `法規庫/`（見該資料夾 `README.md`） |

改完執行發版檢查，全部通過才升版：

```bash
python3 tools/release_kit.py --project "<專案資料夾>"
```

- 依序做語法檢查、AI 入口容量與同步檢查、空白專案自我測試、回歸評測（`tools/eval_kit.py`，見 `evals/README.md`）；`--project` 另把既有專案複製到暫存資料夾、用新工具組升級後跑檢查（原專案不動；手改過的大型專案是自動題材測不到的情況）。
- 只檢查不升版加 `--check`；新功能加 `--minor` 升次版號；`--quick` 略過回歸評測。
- 升版後在 `CHANGELOG.md` 最上方寫一行，然後把分批資料手動上傳到 GitHub 的 `NewebDoc/spec-studio/`。`FILES.txt` 包含 `.claude-plugin/plugin.json` 與 `.claude-plugin/marketplace.json`，請確認 GitHub 上這兩個隱藏檔也已上傳，連同清單中的其他檔案一併提供下載。各專案的 `check.py` 會提醒有新版，以 `upgrade_project.py` 升級。
- 要先在真實專案試新工具時：改完工具組後對該專案執行 `upgrade_project.py`（會先備份到 `.engine_backup/`），不要在專案裡直接改 `scripts/` 或 `規範/`。
- 入門頁 `index.html` 由 `NewebDoc` 的 GitHub Pages 發布。頁面內一律用相對路徑（`SETUP.md`、`使用手冊.html`）；提示詞裡的 `SETUP.md` 網址由頁面依所在位置自動換成完整網址，搬移位置不用改頁面。`SETUP.md`、README、使用手冊裡的 GitHub 下載指令（`lingogo2025/NewebDoc`）則要一起改（`tools/set_location.py`）。

index.html 的內容區有 9 個：`title`、`project-css`、`hero`、`architecture`、`cards`、`external-intro`、`migration`、`regulations`、`footer`（定義在 `tools/_kit.py` 的 `SLOTS`）。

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

見 `CHANGELOG.md`（每次升版一行，最新的在最上方）。
