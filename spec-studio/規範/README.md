# 共用設計規範（spec-studio 工具組，plugin 名稱 screen-spec-kit）

本資料夾是畫面規格／示意圖專案的共用設計規範，不綁定任何 AI 工具：Claude、Codex、Gemini、Copilot、Cursor 等都從專案的入口檔（`AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、`.github/copilot-instructions.md`）被導到這裡。版本見 `project.json › engine_version`。

## 先讀

| 要做的事 | 讀 |
|---|---|
| 修改既有專案（任何修改都從這裡開始） | `修改專案.md`，再依其中的對照表讀需要的檔案 |
| 從零建立新專案 | `新專案.md` |
| 依 SA 產生系統設計（SD）、準備寫程式 | `sd.md` |

**不確定從哪裡開始、或只想讀需要的那一節**：在專案根目錄執行 `python3 scripts/next.py`（現況與下一步）、`python3 scripts/next.py --task <任務>`（某個任務的步驟與要讀的規範段落，例如 補SA、決策、產SD）、`python3 scripts/next.py --read <檔名> <標題關鍵字>`（只印出規範的某一節）。改完任何東西後的同步與檢查用 `python3 scripts/sync.py` 一個指令完成。

接著讀專案根目錄的 `專案規則.md`（專案專屬規則）與 `project.json`（專案設定）；與本資料夾衝突時以專案為準。

## 檔案

| 檔案 | 內容 |
|---|---|
| `修改專案.md` | 修改既有專案的標準流程、收尾清單、規則歸屬、不可做 |
| `新專案.md` | 從零建立新專案的訪談流程 |
| `workflow.md` | 修改流程、工具注意事項、網站地圖寫法、內容維護 |
| `questioning.md` | 提問規則：通用原則、修改時的五種問題、新專案 12 個訪談階段 |
| `glossary.md` | 名詞對照：本案名詞表的寫法、共用的系統名詞白話說明與文件工具用語 |
| `regulations.md` | 法規研究：新專案的法規可行性初查、查證與寫法、可行性初判等級、涉及功能標籤、設計功能時的比對與補查、內建法規庫與比對工具 |
| `design-review.md` | 設計合理性提醒：使用者的需求偏離常見資訊系統做法時，如何判斷、提醒、給建議與記錄【設計決策】 |
| `stages.md` | 各訪談階段寫到哪裡、怎麼寫、跑什麼工具 |
| `spec-writing.md` | 開發說明、SA 規格、系統層規格（業務物件、狀態、權限、通知、排程、使用量；初版待補，要求補 SA 時先補）、API 規格寫法 |
| `flows.md` | 頁面與流程連動、流程圖設計規範 |
| `architecture.md` | 頁面與架構連動、架構圖設計規範 |
| `index-page.md` | 燈箱、首頁區塊、文件完整度、文件責任 |
| `mockup.md` | 新頁面 SVG 初稿：元件、頁面描述、品牌配色與各區版型 |
| `sd.md` | 系統設計（SD）：什麼時候做、技術選型、`SD/` 十份文件、待確認不擋開發、給寫程式的 AI |

## 維護

- 本資料夾由工具組（spec-studio）提供，工具組是唯一來源；專案裡的 `規範/` 是複本，以 `upgrade_project.py` 升級時整份替換，不要在專案裡改（見 `修改專案.md`「規則歸屬」）。
- 規範不寫進 AI 入口檔或 `專案規則.md`；入口檔由 `scripts/ai_entry.py` 產生。
