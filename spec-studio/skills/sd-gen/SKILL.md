---
name: sd-gen
description: 依畫面規格專案的 SA 產生系統設計（SD）並準備寫程式：使用者要求「產生 SD」「系統設計」「資料庫設計」「API 設計」「測試計畫」「建置計畫」，或要依規格開始開發系統時使用（專案根目錄有 project.json 與 scripts/check.py）。以 export_sa.py 匯出的 sa.json 為依據，用 sd_init.py 產生 SD/ 十份文件骨架（技術架構、資料庫、API、權限、狀態機與排程、外部介接、非功能與安全、設定與待確認、測試計畫、建置計畫），每列標 SA 追溯編號；待確認的決策做成設定值或模擬服務，不替使用者決定；SA 還是待補的頁面不寫 SD。
---

# 產生系統設計（sd-gen）

本 skill 只是 Claude 的入口。規範是不綁定 AI 的 Markdown，放在每個專案的 `規範/`：

1. 找到專案根目錄（有 `project.json`、`scripts/check.py`）。
2. 讀專案的 `規範/sd.md`（或執行 `python3 scripts/next.py --task 產SD`），再讀 `專案規則.md` 與 `project.json`。之後完全依這些檔案工作。
3. 專案還沒有 `規範/sd.md` 或 `scripts/sd_init.py`（舊版專案）：建議使用者執行 `python3 <plugin>/tools/upgrade_project.py <專案> --dry-run` 升級。
