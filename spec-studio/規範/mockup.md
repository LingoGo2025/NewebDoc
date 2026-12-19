# 新頁面 SVG 初稿：元件組合（通用）

新增頁面時，以 `scripts/mockup.py` 依頁面描述（JSON）組合元件產生 SVG 初稿；之後的修改一律局部編輯 SVG，不重跑工具覆蓋。

依現有網站描摹的示意圖（網站重建，`rebuild.py build`）不走元件組合，規則見 `網站重建.md` 第 5 節；兩種示意圖可以並存。

## 流程

1. 規格與網站地圖已確定該頁 ID、名稱、所屬區域（訪談第 4、5 階段完成）。
2. 寫頁面描述 JSON（草稿放暫存目錄）；`python3 scripts/mockup.py --example backend`（或 `public`）可印範例。
3. `python3 scripts/mockup.py <描述.json>` 產生 `screens/<ID>_<名稱>.svg`；檔案已存在時不覆蓋（確定是沒調整過的初稿才加 `--force`）。工具同時把描述保存到 `screens/desc/<ID>.json`（附 SVG 指紋）：它是結構化的畫面描述（欄位、選項、必填、按鈕、表格欄位），之後 `sa_draft.py` 起稿 SA、SD 產生前端骨架都會讀它；SVG 手改後指紋不符，工具會改以 SVG 與規格為準。不要手改或刪除 `screens/desc/`（頁面刪除或改 ID 時一併刪除或改名）。全自動起稿另把整份起稿描述存成 `screens/desc/_起稿描述.json`。
4. 依提示完成：規格加該頁段落（含「**畫面文字（依 SVG 順序）**」）→ `sync_screen_text.py <ID>` → 網站地圖加按鈕 → `index_build.py` → `svg_bundle.py` → `check.py`。
5. 產生後執行 `python3 scripts/preview.py --lint <ID…>` 檢查語法與畫面文字，不做目視檢查。使用者明確要求看圖時，才用 `python3 scripts/preview.py <ID…>` 產生縮圖總覽（只放暫存目錄）。

## 逐頁補連結

1. 在專案根目錄執行 `python3 scripts/mockup_links.py`。依網站地圖列出每個頁面，檢查已有的桌面、手機與頁籤狀態圖。盤點會找出缺少目標圖、文字找不到或重複、手機版缺少熱區，以及 SA 有導向線索但沒有產生連結的按鈕。
2. 逐頁對照規格與示意圖，包含盤點標成「未記錄按鈕導向」或「已盤點」的頁面。工具只能核對已記錄的資料與 SVG 文字，圖片按鈕、未寫入規格的導向、SVG 中的實際座標與點擊效果仍需核對。有明確目標的跨頁操作，將目標頁 ID 補入 SA「明細｜按鈕與導向」或 `screens/desc/<ID>.json` 的按鈕 `to`；手機、圖片按鈕或同名按鈕需定位時，在同一份頁面描述的 `hotspots` 依 SVG 路徑加上 `[x, y, 寬, 高, 目標頁 ID, 按鈕文字]`，座標使用該 SVG 的座標系。保留原有熱區。去向不明就記下頁面 ID 與按鈕，交給使用者確認。
3. 執行 `python3 scripts/sync.py`，再跑一次盤點確認待查項目。在燈箱檢查這次補上的連結，確認能點往目標頁。回報盤點頁數、實際補上的連結數與待確認項目。

## 手機版

- `python3 scripts/mockup.py <描述.json> --mobile` 用同一份描述產生 390 寬手機版到 `screens/mobile/<ID>_<名稱>.svg`：區塊自動改成單欄、表格變卡片、按鈕滿版，頁首下方是頁籤列（取同一份共用選單或 `nav_items`，反白項目會捲到看得見）。
- 描述可加 `mobile_rows`（手機版專用的區塊列，取代 `rows`）、`nav_items`（手機版頁籤列項目，`[]` 表示不顯示）、`brand_text`（頁首改寫文字品牌，例如合作商家自己的網站）。
- 規格該頁寫 `- 手機版示意圖：` 一行（見 `workflow.md`）。**只有系統管理頁（`project.json › regions` 的 `column` 為 `admin`，例如 MGR）不需要手機版，寫「無相關設計（系統管理頁，以桌機操作為主）」；其他區域的每一頁（前台、會員中心、API 開啟的頁面等）都要有手機版**。

## 像真實網站的原則

- 示意圖是「真實上線的樣子」，不是線框圖：用這個產品特有的元素（地圖、車牌辨識畫面、收據、證件、狀態格、金額明細、付款方式），不用灰色方塊或山形圖片框。
- 文字用真實感的內容（名稱、地址、編號、時間、單筆金額）；畫面上不寫「示意」「待確認」「選項一」，工具會在右下角標「AI 起稿示意」。費率表、收費標準與政策期限不推測（見 `新專案_全自動.md`）。
- 多步驟流程每頁加 `stepper`；送出後有結果頁（`result`），成功與失敗各一。
- 圖示與插圖都由 `scripts/mockup_art.py` 繪製（本工具自繪的線條圖示，不引用外部圖片）；`python3 scripts/mockup_art.py` 列出可用名稱。

## 官網精緻版（style: site）

官網（public 版型）要做得接近正式網站時，在 `project.json › mockup › <column>` 加 `"style": "site"`，桌機版與 `--mobile` 手機版都會改畫：

- 白色頁首＋共用選單：桌機用 `sitebar`、手機用 `sitetabs`（頁首右側按鈕＋可滑動文字頁籤）；按鈕取共用選單表的「- 右側按鈕：」。`nav` 有設定時登記為 `<g data-nav>` 由 `nav.py` 維護，表格寫「- 手機版樣式：sitetabs」時手機版也一起維護。沒有共用選單時改用 `nav_items`／`buttons`（只畫不登記）。
- 頁首橫幅：漸層底、麵包屑、英文小標、標題、說明，右側為漸層圖示；有 `hero` 時改畫大主視覺（小標膠囊、大標題、說明、雙按鈕、右側插圖）。
- 內容區：寬 1200 置中，卡片改成白底大圓角陰影，主要按鈕為漸層、次要按鈕為外框；頁尾為多欄（標誌、`footer` 第 2 項連結、分隔線、`footer` 第 1 項版權）。
- 同一個網站的所有頁面頁首、頁尾一致；選單只改共用選單表再跑 `nav.py`，不逐張手改。
- 精緻版只換外框與卡片樣式；插圖、封面圖、步驟連線這類特殊版面仍在產生後局部補畫。

## 版型與配色來源（project.json）

| 設定 | 用途 |
|---|---|
| `theme` | 品牌配色：`primary`（強調、數字、主要按鈕）、`primary_dark`、`primary_soft`（標籤底、步驟圓點）、`sidebar`、`page_bg`、`surface`、`ink`、`heading`、`text`、`muted`、`border`、`nav_text`、`nav_active`、`font`；`theme › regions › <column>` 覆寫某區（例如後台改橘色） |
| `mockup › <column>` | 各區版型：`style`（`site` 為官網精緻版，見下方「官網精緻版」）、`crumb_home`（精緻版麵包屑第一層，預設「首頁」）、`layout`（`backend` 1600×1080 左側欄／`public` 1440×1000 頂部導覽；主要畫面一律是桌機版，手機版另以 `--mobile` 產生）、`mobile`（`true` 表示這一區新頁面也要畫手機版）、`nav`（共用選單 key）、側欄 `label`／`sublabel`／`identity`、頁首 `account`、`badge`、前台 `brand`／`nav_items`／`buttons`／`header_note`、`footer` |
| `brand` | 正式標誌 `logo`（`assets/` 內 SVG，內嵌為 `data-logo`）與文字名稱 `name` |

同一個 `theme` 也用在 `nav.py` 頂部導覽與 index.html 主色（`index_build.py` 產生 `#project-theme`）。

## 頁面描述

| 欄位 | 說明 |
|---|---|
| `id`、`name`、`desc` | 必填：頁面 ID、名稱（檔名與標題）、一句說明 |
| `region` | 選填：`regions › column`；預設依 `project.json › regions` 判斷 |
| `subtitle`、`badge`、`active`、`avatar` | 選填：標題下說明、右上區域標籤、選單反白項目、頭像字 |
| `layout` | 選填：覆寫該區版型（`backend`、`public`） |
| `mobile_rows`、`nav_items`、`brand_text` | 選填（手機版）：見上方「手機版」 |
| `bare` | 選填：`true` 時不畫側欄與選單，內容置中（登入、註冊、忘記密碼） |
| `back` | 選填（mobile）：頁首改成「‹ 返回＋頁名」 |
| `hero` | 選填（public）：`eyebrow`、`title`、`lead`（字串陣列） |
| `crumbs`、`eyebrow`、`icon` | 選填（官網精緻版）：麵包屑（預設 `[crumb_home, 頁名]`）、標題上方英文小標、頁首橫幅右側圖示名稱（預設依頁名推測） |
| `stats` | 選填：`[[標籤, 數值, 註記], …]`，頁首下一排統計卡 |
| `rows` | 區塊列：`[[區塊, 區塊], [區塊]]`，同列等寬並排、等高，最多 3 個 |

## 區塊（`type`）

| type | 欄位 | 用途 |
|---|---|---|
| `list` | `title`、`items`（字串或 `[主文, 副文]`） | 重點清單 |
| `steps` | `title`、`items` | 編號步驟 |
| `table` | `title`、`columns`、`rows` | 資料表 |
| `form` | `title`、`fields`（`[標籤, 提示]`）、`cols` | 表單欄位 |
| `kv` | `title`、`items`（`[標籤, 內容]`）、`cols` | 資訊卡（標籤＋內容） |
| `text` | `title`、`paragraphs` | 說明段落（自動換行） |
| `notice` | `text`、`tone`（`info`／`warn`） | 提醒框；待確認事項用 `warn` |
| `actions` | `buttons`（字串或 `{label, style: "primary"}`）、`align` | 按鈕列（預設靠右） |
| `section` | `text` | 區段大標（前台） |
| `stats` | `items` | 統計卡（後台小卡、前台大數字卡自動切換） |
| `filters` | `fields`、`submit` | 一列查詢條件＋查詢／重設按鈕（列表頁上方） |
| `tabs` | `items`（`[名稱, 數量]`）、`active` | 頁籤列 |
| `chart` | `title`、`labels`、`values`、`unit` | 長條圖（總覽頁趨勢） |
| `timeline` | `title`、`items`（`[時間, 標題, 說明]`） | 處理歷程（明細頁） |
| `cards` | `title`、`items`（`{title, meta, tag, button}`）、`cols` | 卡片牆，上方有圖片示意區（前台） |
| `summary` | `title`、`status`、`meta`（`[[欄位, 值]…]`）、`actions` | 明細頁首：標題、狀態標籤、重點欄位、按鈕 |
| `caption` | `text`、`align` | 小字註記（例如「AI 起稿示意」） |
| `stepper` | `items`（步驟名稱）、`current`（0 起算） | 多步驟流程上方進度 |
| `result` | `tone`（`ok`／`bad`／`warn`／`info`）、`title`、`text`、`items`（`[欄位, 值]`）、`buttons`（最後一個為主按鈕） | 成功／失敗結果頁主體 |
| `price` | `title`、`items`（`[項目, 金額]`）、`total`、`note` | 金額明細 |
| `choice` | `title`、`items`（`{title, meta, icon, right}`）、`selected`、`cols` | 選項卡（付款方式、方案、時段） |
| `map` | `title`、`pins`（`[標記文字, 名稱, 狀態]`；狀態含「滿」紅、「剩」橘）、`search`、`height`、`legend` | 地圖＋標記 |
| `tiles` | `title`、`items`（`[名稱, 狀態]`）、`cols`、`legend` | 狀態格（車位、座位、設備） |
| `media` | `title`、`art`（`plate`、`id_card`、`receipt`、`qr`、`document`、`car`、`map`、`phone`、`preview`）、`side`（`[欄位, 值]`）、`caption`、`height`；其餘欄位傳給插圖（如 `plate`、`stamp`、`camera`、`score`、`label`） | 產品特有的畫面元素 |
| `empty` | `icon`、`title`、`text`、`button` | 空狀態（查無資料） |

- `list` 的項目可寫 `{icon, title, sub, right}` 或 `[主文, 副文, 右側值]`，會畫成「圖示＋主副文＋右側時間或狀態」（通知、待辦）。
- `cards` 的項目可加 `icon`、`stat`（`[數字, 說明]`）、`art`（插圖種類）；沒寫 `icon` 時依文字自動挑圖示。統計卡（`stats`）後台版也會依標籤自動加圖示。
- `form` 欄位型態另有 `switch`（開關）；`checkbox` 沒有 `options` 時畫成單一勾選，標籤寫在方框旁。
- 區塊寬度小於 520 時（手機版或窄欄）自動改成手機排版：表格變小卡清單、查詢列變搜尋框＋篩選、按鈕滿版、明細欄位改為左標籤右內容。
- 前台 `hero` 的 `art`：`false`（不畫）、插圖種類字串，或 `{kind, …}`（例如 `{"kind": "phone", "screen": "map", "title": …, "items": […], "button": …}`）；沒寫時畫 `preview` 預覽卡（內容取 `hero › preview`）。
- `table` 另可加 `actions`（標題列右側按鈕，最後一個為主按鈕）、`row_actions`（每列操作連結）、`pager`（分頁列，可寫「共 128 筆」）；欄名含「狀態／結果／審核／進度」或值像狀態（已核准、待審核、異常…）時自動畫成彩色標籤。
- 任何區塊可加 `devnote`（開發說明的【標籤】），輸出為 `data-note`，燈箱「說明」按鈕依此把說明標在這個區塊上（見 `spec-writing.md`「說明對照」）。
- `form`／`filters` 欄位：`"名稱*"` 表示必填；也可寫 `[標籤, 提示, 型態]` 或 `{label, type, help, options}`，型態有 `text`、`select`、`date`、`textarea`、`upload`、`radio`、`checkbox`，沒寫時依欄位名稱推測（例如含「日期」→ 日期、含「狀態／類型／場站」→ 下拉、含「說明／備註」→ 多行、含「檔案／影本」→ 上傳）。
- 同一列的區塊可設 `flex` 調整寬度比例（例如表單 `2`、填寫說明 `1`）。
- 前台 `hero` 可加 `search`（搜尋框提示字）、`cta`（按鈕）、`art`（右側插圖，見上方說明）。

- 文字超出寬度會截斷並提醒；內容超過預設高度時畫布自動加高、頁尾下移。
- 每個區塊包在 `<g data-block="<type>">`，之後局部修改可用 grep 定位。
- 頁面描述沒有的東西（插圖、特殊版面）產生後再局部補畫；新增或加高區塊時依 `workflow.md`「文字優先」以座標推算，必要時渲染單張預覽確認。
