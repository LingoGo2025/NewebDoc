// 「開啟設計文件」的審閱工具列。直接使用燈箱和 fill.js 的編輯入口。
(() => {
  if (!window.SSK_APP) return;
  const lightbox = window.sskLightbox;
  const fill = window.sskFill;
  const byId = id => document.getElementById(id);
  const el = (tag, props = {}, ...children) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children);
    return node;
  };
  const button = (text, action, className = '') => {
    const node = el('button', {type: 'button', className, textContent: text});
    node.addEventListener('click', action);
    return node;
  };
  const promptGroups = [
    ['專案進度', [
      ['查看進度與下一步', '請用白話告訴我這個專案目前做到哪裡、文件還缺什麼、有哪些待確認事項，以及接下來可以做什麼。'],
      ['審閱初稿', '請把全自動起稿的內容，從第一個還沒審閱的階段開始，整理成表格給我確認。'],
      ['補參考資料', '我在參考資料放了新檔案〈檔名，或「全部新檔案」〉，請讀完後告訴我和現有內容有哪些不同，我確認後再改。']
    ]],
    ['修改與審閱', [
      ['先存成設計提案', '請為〈頁面 ID〉準備〈設計稿或文字補充〉，用共用規範的 AI 代填工具儲存為待審閱提案。'],
      ['唯讀分析頁面', '請唯讀分析〈頁面 ID〉的〈版面、欄位或流程〉，回報發現與建議。'],
      ['處理設計者補充', '請處理〈頁面 ID／流程／全案設計者補充〉。依共用規範先預覽交辦對象，列出跨頁影響並確認。鎖定輪次範圍後，再用相同範圍併入、回填與收尾對帳，回報輪次編號與剩餘事項。'],
      ['正式修改規格與示意圖', '請正式調整〈頁面編號、功能或流程名稱〉，需求是〈寫下想改的內容〉。請先列出會影響的規格、示意圖和流程，等我確認後鎖定輪次再修改。'],
      ['整理待確認決策', '請把決策清單裡還沒決定的事一次列出來問我。我回答後，請回填決策清單，並告訴我會影響哪些頁面或流程。'],
      ['衝突檢查', '請檢查〈全案、頁面編號或流程名稱〉的邏輯、欄位和文字描述有沒有互相矛盾。請將發現的項目登錄到「衝突檢查」，等我逐項確認後再修改規格。']
    ]],
    ['規格、驗收與開發', [
      ['補 SA 規格', '請幫我補〈模組名稱或頁面編號〉的 SA 規格。系統層規格還沒補的話，先逐節和我確認。完成後請給我摘要審閱表和待確認清單。'],
      ['產生驗收劇本', '請產生情境驗收劇本，告訴我怎麼在「開啟設計文件」裡照著示意圖走一遍，以及要檢查哪些結果。'],
      ['產生系統設計（SD）', '請依現有 SA 規格產生系統設計（SD）。先和我確認技術選型，再列出第一批可開發的範圍和仍需確認的事項。']
    ]],
    ['網站重建與上線對照', [
      ['追加重建站台', '我要新增一個網站重建站台，網址是〈測試站網址〉，屬於〈區域，例如會員中心〉，〈需要／不需要〉登入。需要時請開工具的瀏覽器讓我登入，讀完先回報頁面摘要。'],
      ['重新擷取已重建站台', '網站改版了，請重新擷取〈站台名稱或網址〉，列出有變動和讀不到的頁面，等我確認後再更新設計文件。'],
      ['比對上線的系統', '請比對這個網址：〈系統網址，建議用測試站〉']
    ]]
  ];
  const css = `
    html:has(body.ssk-review-app){scrollbar-gutter:stable}
    .ssk-review-app{padding-block-start:var(--ssk-review-height,0px)}
    .ssk-review-home{
      position:fixed;inset:0 0 auto;z-index:1100;
      background:linear-gradient(180deg,rgba(250,251,253,.96),rgba(220,224,231,.96));
      -webkit-backdrop-filter:blur(18px) saturate(80%);backdrop-filter:blur(18px) saturate(80%);
      border-bottom:1px solid #939ba7;
      box-shadow:inset 0 1px 0 #fff,0 1px 2px #27314130,0 5px 12px #27314124
    }
    .ssk-review-home [hidden]{display:none!important}
    .ssk-review-bar{
      display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:8px clamp(10px,1.25vw,20px);
      --ssk-review-control-height:34px;color:#29303a;font:600 13px/1.4 system-ui
    }
    .ssk-review-bar :is(button,select),.ssk-review-tools summary,.ssk-viewer-bar :is(button,select,.toolbar-action,summary){
      min-height:34px;padding:6px 10px;border:1px solid #aeb5bf;border-radius:7px;
      background:linear-gradient(#fcfcfd,#e8ebef);box-shadow:inset 0 1px 0 #fff,0 1px 1px #2e394226;
      color:inherit;font:inherit;cursor:pointer;white-space:nowrap
    }
    .ssk-review-bar :is(button,select),.ssk-review-tools summary{
      box-sizing:border-box;block-size:var(--ssk-review-control-height);min-height:0
    }
    .ssk-review-bar #ssk-sitemap-marker{
      -webkit-appearance:none;appearance:none;padding-inline-end:26px;
      background:
        linear-gradient(45deg,transparent 50%,currentColor 50%) right 14px center/4px 4px no-repeat,
        linear-gradient(135deg,currentColor 50%,transparent 50%) right 10px center/4px 4px no-repeat,
        linear-gradient(#fcfcfd,#e8ebef)
    }
    .ssk-review-bar button:hover,.ssk-review-tools summary:hover,.ssk-viewer-bar :is(button,.toolbar-action,summary):hover{background:linear-gradient(#fff,#f1f3f7)}
    .ssk-review-bar button:active,.ssk-review-tools[open] summary{
      background:#dbe1e9;box-shadow:inset 0 1px 3px #34405233
    }
    .ssk-review-home :is(button,summary,select,a):focus-visible{position:relative;z-index:1;outline:2px solid #285795;outline-offset:2px}
    .ssk-review-bar .ssk-review-map{display:inline-flex;align-items:center;gap:6px}
    .ssk-review-map::before{
      content:"";width:13px;height:11px;border:1.5px solid #485460;border-radius:2px;
      background:linear-gradient(90deg,transparent 32%,#485460 32% 43%,transparent 43% 67%,#485460 67% 78%,transparent 78%)
    }
    .ssk-review-bar .ssk-review-search-button{position:relative;padding-inline-start:29px}
    .ssk-review-bar .ssk-review-pending{border-color:#a0afc2;background:linear-gradient(#f7faff,#e1e9f5)}
    .ssk-review-search-button::before,.ssk-review-search-button::after{content:"";position:absolute;background:#515d6a}
    .ssk-review-search-button::before{
      inset:calc(50% - 6px) auto auto 10px;width:10px;height:10px;
      border:1.5px solid #515d6a;border-radius:50%;background:transparent
    }
    .ssk-review-search-button::after{
      top:calc(50% + 3px);left:18px;width:5px;height:1.5px;border-radius:1px;transform:rotate(45deg);transform-origin:left center
    }
    .ssk-viewer-bar .ssk-review-primary{background:linear-gradient(#f4f8ff,#dde9f9);border-color:#9eaec6;color:#223c60}
    .ssk-viewer-bar .ssk-review-primary:hover{background:linear-gradient(#fff,#e8f1ff)}
    .ssk-review-bar .ssk-review-count{
      display:inline-block;margin-inline-start:6px;padding:1px 5px;border-radius:5px;
      background:#dbe0e8;color:#364457;font-size:11px;font-weight:700;font-variant-numeric:tabular-nums
    }
    .ssk-review-right{display:flex;align-items:center;flex-wrap:wrap;gap:6px;margin-inline-start:auto}
    .ssk-review-tools{position:relative}
    body.ssk-review-app :is(#ssk-review-notes,#ssk-review-progress,#ssk-ai-history,#conflict-dialog,#inventory-dialog,dialog[aria-labelledby="sskf-decisions"],dialog[aria-labelledby="sskf-all"])[open]{
      box-sizing:border-box;width:85vw;height:85vh;height:85dvh;max-width:none;max-height:none;
      display:grid;grid-template-rows:auto minmax(0,1fr);overflow:hidden
    }
    body.ssk-review-app :is(#ssk-review-notes,#ssk-review-progress,#ssk-ai-history,#conflict-dialog,#inventory-dialog,dialog[aria-labelledby="sskf-decisions"],dialog[aria-labelledby="sskf-all"]) > .inventory-body{
      min-height:0;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable
    }
    .ssk-review-tools summary{display:none;list-style:none}
    .ssk-review-tools summary::-webkit-details-marker{display:none}
    .ssk-review-tools.ssk-review-compact summary{display:flex;align-items:center;gap:7px}
    .ssk-review-tools summary::after{content:'';width:6px;height:6px;margin-inline:2px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:rotate(45deg) translateY(-2px)}
    .ssk-review-tools[open] summary::after{transform:rotate(225deg) translate(-1px,-1px)}
    .ssk-review-tool-list{display:flex}
    .ssk-review-tools:not(.ssk-review-compact) .ssk-review-tool-list{
      border:1px solid #aeb5bf;border-radius:7px;box-shadow:0 1px 1px #2e394226
    }
    .ssk-review-tools:not(.ssk-review-compact) .ssk-review-tool-list button{
      block-size:calc(var(--ssk-review-control-height) - 2px);border:0;border-radius:0;box-shadow:inset 0 1px 0 #fff
    }
    .ssk-review-tools:not(.ssk-review-compact) .ssk-review-tool-list button:first-child{border-radius:6px 0 0 6px}
    .ssk-review-tools:not(.ssk-review-compact) .ssk-review-tool-list button:last-child{border-radius:0 6px 6px 0}
    .ssk-review-tools:not(.ssk-review-compact) .ssk-review-tool-list button + button{border-inline-start:1px solid #bcc3cd}
    .ssk-review-tools:not(.ssk-review-compact) .ssk-review-tool-list button:active{box-shadow:inset 0 1px 3px #34405233}
    .ssk-review-tools.ssk-review-compact .ssk-review-tool-list{
      position:absolute;z-index:3;inset:calc(100% + 7px) 0 auto auto;
      display:grid;min-width:180px;padding:5px;border:1px solid #a4acb8;border-radius:9px;
      background:#fafbfcf5;box-shadow:inset 0 1px 0 #fff,0 6px 20px #25314130;
      -webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px)
    }
    .ssk-review-compact .ssk-review-tool-list button{
      border:0;border-radius:5px;background:transparent;box-shadow:none;text-align:left
    }
    .ssk-review-compact .ssk-review-tool-list button:hover,.ssk-review-compact .ssk-review-tool-list button:active{background:#e6edf7}
    @media(max-width:520px){
      .ssk-review-bar{padding:6px 8px;gap:5px}
      .ssk-review-bar button,.ssk-review-tools summary{padding-inline:7px}
    }
    .ssk-review-bar:has(+ .ssk-viewer-bar:not([hidden])){box-shadow:0 1px 0 #a4aebb}
    .lightbox-topbar.ssk-viewer-bar{
      position:relative;inset:auto;display:flex;flex-wrap:wrap;gap:7px 12px;
      margin:6px clamp(8px,1.25vw,20px);
      padding:5px clamp(7px,1vw,14px);border:1px solid #aab3c0;border-radius:9px;
      background:linear-gradient(180deg,#fafbfc,#eaedf1);
      box-shadow:inset 0 1px 0 #fff,0 2px 4px #27314129;
      color:#29303a;font:600 13px/1.4 system-ui
    }
    .ssk-viewer-bar :is(button,select,.toolbar-action,summary){min-height:30px;height:auto;padding:4px 7px}
    .ssk-viewer-group{display:flex;align-items:center;gap:6px;min-width:0}
    .ssk-viewer-group-label{color:#535d6c;font-size:11px;font-weight:700;white-space:nowrap}
    .ssk-viewer-bar :is(.mode-button,.notes-toggle,.lightbox-state-bar button)[aria-pressed=true]{
      background:#dbe6f7;color:#203c60;box-shadow:inset 0 1px 3px #34405226
    }
    .ssk-viewer-bar .lightbox-state-bar{
      position:static;max-width:min(25vw,300px);min-width:0;padding:0;
      flex-wrap:nowrap;overflow-x:auto;border:0;border-radius:0;box-shadow:none;background:transparent
    }
    .ssk-viewer-bar .lightbox-state-bar button{cursor:pointer}
    .ssk-viewer-bar .ssk-viewer-group{flex-wrap:wrap}
    .ssk-viewer-bar .ssk-viewer-group{
      flex:0 0 auto;display:grid;grid-template-rows:42px;grid-auto-flow:column;
      grid-auto-columns:max-content;gap:3px 4px;padding-inline:10px;border-inline-end:1px solid #bdc5ce
    }
    .ssk-viewer-bar .ssk-viewer-group:last-child{border:0}
    .ssk-viewer-bar .ssk-viewer-group-label{display:none}
    .ssk-viewer-bar .ssk-viewer-group button{
      display:grid;justify-items:center;align-content:center;gap:2px;min-width:44px;height:42px;
      font-size:11px;line-height:1.2;border-color:transparent;background:transparent;box-shadow:none
    }
    .ssk-viewer-bar .ssk-viewer-group button:hover:not(:disabled){border-color:#b8c1cd;background:#f6f8fb}
    .ssk-viewer-bar .ssk-viewer-group button[aria-pressed=true]{border-color:#95a9c2;background:#dbe6f7}
    .ssk-viewer-bar .ssk-viewer-group > :not(.ssk-viewer-group-label){grid-row:1}
    .ssk-viewer-icon{font:600 17px/1 system-ui}
    .ssk-viewer-tooltip{
      position:fixed;z-index:1125;pointer-events:none;box-sizing:border-box;
      max-width:calc(100vw - 16px);padding:5px 8px;border-radius:6px;
      background:#26364a;color:#fff;box-shadow:0 2px 6px #16253b33;font:600 12px/1.4 system-ui
    }
    .ssk-viewer-tooltip[hidden]{display:none}
    .ssk-viewer-zoom-status{align-self:center;min-width:54px;padding:4px 6px;text-align:center;border:1px solid #c4ccd7;border-radius:6px;background:#f8fafc;font:600 13px/1.25 system-ui;font-variant-numeric:tabular-nums}
    .ssk-viewer-bar button:disabled{opacity:.45;cursor:default;box-shadow:none}
    .ssk-viewer-bar button[aria-pressed=true]{background:#dbe6f7;color:#203c60}
    .ssk-viewer-bar .ssk-viewer-utilities{display:flex;margin-inline-start:auto}
    .ssk-page-options{display:flex;align-items:center;gap:8px;margin-bottom:8px}
    .ssk-page-options:empty,.ssk-page-options [hidden],.ssk-page-options .ssk-viewer-state-inactive,.ssk-page-options .zoom-controls{display:none!important}
    .ssk-page-options .lightbox-state-bar{position:static;overflow-x:auto;flex-wrap:nowrap}
    .ssk-page-options:not(:has(.toolbar-group:not([hidden]) .flow-select,.lightbox-state-bar:not([hidden]):not(.ssk-viewer-state-inactive))){display:none}
    .ssk-review-app #lightbox{inset-block-start:var(--ssk-viewer-top,0px);padding-block:8px!important}
    .ssk-review-app #lightbox .lightbox-dialog{height:100%;max-height:100%;padding-block-start:clamp(10px,1.5vw,18px)}
    .lightbox-tabbar.ssk-page-tabbar{
      flex-wrap:nowrap;gap:8px;margin-bottom:12px;border-bottom:1px solid var(--line)
    }
    .ssk-page-tabbar [hidden]{display:none!important}
    .ssk-page-tabbar .lightbox-tabs{
      display:flex;flex:1 1 auto;flex-wrap:nowrap;gap:3px;min-width:0;
      overflow-x:auto;scrollbar-width:thin
    }
    .ssk-page-tabbar .lightbox-tab-button{
      flex:none;white-space:nowrap;padding:7px 11px;border:0;border-bottom:2px solid transparent;
      border-radius:7px 7px 0 0;background:transparent;color:#405e57;font-size:13px;font-weight:650
    }
    .ssk-page-tabbar .lightbox-tab-button:hover{background:#eaf2ed}
    .ssk-page-tabbar .lightbox-tab-button[aria-selected=true]{
      border-bottom-color:var(--teal);background:#e5f1ed;color:var(--teal-dark);font-weight:750
    }
    .ssk-page-tabbar :is(button,a):focus-visible{outline:2px solid #285795;outline-offset:-2px}
    .ssk-page-tabbar .lightbox-back{flex:none;max-width:none}
    .ssk-page-tabbar .lightbox-close{inset:auto;flex:0 0 auto;margin-inline-start:auto}
    @media(max-width:760px){
      .lightbox-tabbar.ssk-page-tabbar{gap:5px;margin-bottom:8px}
      .ssk-page-tabbar .lightbox-tab-button{padding-inline:7px;font-size:12px}
    }
    .ssk-review-app .lightbox-details > .lightbox-caption{
      margin:0 0 12px;padding-bottom:10px;border-bottom:1px solid var(--line);
      font-size:clamp(19px,1.55vw,24px);font-weight:750;line-height:1.3;
      white-space:normal;overflow-wrap:anywhere
    }
    .ssk-review-app .sskf-banner{top:calc(var(--ssk-viewer-top,0px) + 10px)}
    .ssk-review-app .ssk-review-return{flex:0 0 auto;width:auto;padding:0 10px;border-radius:8px;font:600 13px system-ui}
    .ssk-review-app #lightbox-toolbar-illustration .sskf-pinbtn,.ssk-review-app .sskf-pinbar{display:none}
    #sitemap .screen-ref[data-ssk-marker]{position:relative;padding-inline-end:19px}
    #sitemap .screen-ref[data-ssk-marker]::after{
      content:"";position:absolute;inset-inline-end:7px;inset-block-start:50%;transform:translateY(-50%);
      width:6px;height:6px;border-radius:50%;background:var(--ssk-marker-color);pointer-events:none
    }
    #sitemap [data-ssk-marker="decision"]{--ssk-marker-color:#996a32}
    #sitemap [data-ssk-marker="confirmation"]{--ssk-marker-color:#637ea8}
    #sitemap [data-ssk-marker="conflict"]{--ssk-marker-color:#ac6262}
    .ssk-review-app #sitemap,.ssk-review-app .sskf-section{scroll-margin-top:calc(var(--ssk-review-height,0px) + 12px)}
    .ssk-review-dialog{width:min(660px,calc(100vw - 24px));max-height:min(72vh,660px)}
    .ssk-review-note-compose{padding:12px 14px;margin-bottom:16px;border:1px solid var(--line);border-radius:10px;background:#f7fbf8}
    .ssk-review-note-compose h4{margin:0 0 6px}
    .ssk-review-note-compose:not(.show-notes) > ul{display:none}
    .ssk-review-note-compose textarea{min-height:90px}
    .ssk-review-dialog .inventory-head{padding:14px 18px}
    .ssk-review-dialog .inventory-body{padding:14px 18px 18px}
    #ssk-review-prompts[open]{display:flex;flex-direction:column;max-height:min(720px,calc(100vh - 32px));max-height:min(720px,calc(100dvh - 32px));overflow:hidden}
    #ssk-review-prompts .inventory-body{min-height:0;overflow-y:auto;overscroll-behavior:contain}
    .ssk-prompt-group + .ssk-prompt-group{margin-top:18px}
    .ssk-prompt-group h3{margin:0 0 8px;color:var(--teal-dark);font-size:15px}
    .ssk-prompt-list{display:grid;gap:8px;list-style:none;margin:0;padding:0}
    .ssk-prompt-item{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:6px 12px;padding:10px 12px;border:1px solid var(--line);border-radius:9px;background:#f7fbf8}
    .ssk-prompt-item h4{margin:0;font-size:14px}
    .ssk-prompt-item p{grid-column:1 / -1;margin:0;overflow-wrap:anywhere;white-space:pre-wrap;font-size:14px}
    .ssk-prompt-item button{min-height:32px;padding:4px 10px;border:1px solid var(--line);border-radius:7px;background:#fff;color:var(--teal-dark);font:inherit;font-size:13px;font-weight:700;cursor:pointer}
    .ssk-prompt-item button:hover{background:#eaf2ed}
    .ssk-prompt-item button:focus-visible{outline:2px solid var(--teal);outline-offset:2px}
    .ssk-prompt-feedback{flex:none;margin:0;padding:10px 18px;border-top:1px solid var(--line);color:var(--teal-dark);font-size:13px}
    .ssk-review-filter-label{display:block;margin-bottom:5px;font-size:14px;font-weight:700}
    .ssk-review-query{box-sizing:border-box;width:100%;min-height:40px;border:1px solid #bcd0c5;border-radius:8px;padding:7px 10px;color:var(--ink);font:inherit}
    .ssk-review-summary{margin:8px 0 0;font-size:13px;color:var(--muted)}
    #ssk-review-search[open]{display:flex;flex-direction:column;height:min(520px,calc(100vh - 32px));height:min(520px,calc(100dvh - 32px));max-height:none;overflow:hidden}
    #ssk-review-search .inventory-head{flex:none}
    #ssk-review-search .inventory-body{display:flex;flex:1;flex-direction:column;min-height:0}
    #ssk-review-search .inventory-body > :not(.ssk-review-list){flex:none}
    #ssk-review-search .ssk-review-summary{min-height:1.5em}
    #ssk-review-search .ssk-review-list{flex:1;min-height:0;overflow-y:auto;align-content:start;overscroll-behavior:contain;scrollbar-gutter:stable;padding:3px}
    .ssk-review-filters{display:flex;flex-wrap:wrap;gap:6px;font-size:13px}
    .ssk-review-filters button{min-height:34px;padding:6px 10px;border:1px solid #cddfd3;border-radius:8px;background:#fff;color:var(--ink);font:inherit;cursor:pointer}
    .ssk-review-filters button:hover{background:#edf5ef}
    .ssk-review-filters [aria-pressed=true],.ssk-review-filters [aria-pressed=true]:hover{background:var(--teal-dark);border-color:var(--teal-dark);color:#fff}
    .ssk-review-filters button:focus-visible,.ssk-review-entry button:focus-visible{outline:2px solid var(--teal);outline-offset:1px}
    .ssk-review-list{display:grid;gap:6px;list-style:none;margin:10px 0 0;padding:0}
    .ssk-review-entry{display:flex;align-items:center;gap:4px;border:1px solid #dce8df;border-radius:9px;padding:3px 8px}
    .ssk-review-entry button{border:0;border-radius:6px;background:transparent;color:var(--teal-dark);text-align:left;cursor:pointer;font:inherit;padding:6px 5px}
    .ssk-review-entry .ssk-review-item{flex:1;min-width:0;overflow-wrap:anywhere}
    .ssk-review-entry button:hover{background:#f2f7f3}
    .ssk-review-entry strong,.ssk-review-entry small{display:block}
    .ssk-review-entry strong{font-size:14px}
    .ssk-review-entry small{font-size:13px;color:var(--muted);margin-top:2px}
    .ssk-review-entry .ssk-review-item + button{flex:none;font-size:13px;text-decoration:underline}
    .ssk-history-round{display:grid;gap:8px;margin-bottom:14px}
    .ssk-history-round h3,.ssk-history-round p{margin:0}
    .ssk-history-round h3{font-size:17px;overflow-wrap:anywhere}
    .ssk-history-round p,.ssk-history-item p{white-space:pre-wrap;overflow-wrap:anywhere}
    .ssk-history-actions{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
    .ssk-history-item{display:block;padding:10px 12px}
    .ssk-history-item p{margin:5px 0}
    .ssk-history-item.is-selected{border-color:var(--teal);background:#f2f7f3}
    .ssk-history-item:focus-visible{outline:2px solid var(--teal);outline-offset:1px}
    .ssk-history-link{flex:none;font:inherit;color:var(--teal-dark);text-decoration:underline}
    .ssk-review-toast{position:fixed;z-index:1100;inset:auto 16px 16px auto;max-width:calc(100vw - 32px);margin:0;padding:9px 13px;border-radius:8px;background:#173e32;color:#fff;font:14px/1.45 system-ui}
    .ssk-review-toast:empty{display:none}
    .ssk-review-toast.error{background:#8d2b22}`;
  document.head.append(el('style', {textContent: css}));
  document.body.classList.add('ssk-review-app');

  function makeDialog(id, title) {
    const dialog = el('dialog', {className: 'inventory-dialog ssk-review-dialog', id});
    const heading = el('h2', {id: id + '-title', textContent: title});
    const close = button('×', () => dialog.close(), 'lightbox-close');
    close.setAttribute('aria-label', '關閉');
    const body = el('div', {className: 'inventory-body'});
    dialog.setAttribute('aria-labelledby', heading.id);
    dialog.append(el('div', {className: 'inventory-head'}, heading, close), body);
    document.body.append(dialog);
    dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
    dialog.addEventListener('close', () => {
      if (!document.querySelector('dialog[open]')) document.documentElement.classList.remove('inventory-lock');
    });
    return {dialog, body, show() {
      document.documentElement.classList.add('inventory-lock');
      if (!dialog.open) dialog.showModal();
    }};
  }
  function entry(title, details, action, secondary) {
    const main = button('', action, 'ssk-review-item');
    main.append(el('strong', {textContent: title}));
    details.filter(Boolean).forEach(text => main.append(el('small', {textContent: text})));
    const li = el('li', {className: 'ssk-review-entry'}, main);
    if (secondary) li.append(secondary);
    return li;
  }
  function viewerGroup(label, ...children) {
    const heading = el('span', {className: 'ssk-viewer-group-label', textContent: label});
    const group = el('div', {className: 'ssk-viewer-group'}, heading, ...children);
    heading.setAttribute('aria-hidden', 'true');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', label);
    return group;
  }
  const main = document.querySelector('main.shell');
  const box = byId('lightbox');
  const frame = box.querySelector('.lightbox-dialog');
  const viewer = frame.querySelector('.lightbox-topbar');
  const closeViewer = viewer.querySelector('.lightbox-close');
  const back = byId('lightbox-back');
  const caption = byId('lightbox-caption');
  caption.setAttribute('role', 'heading');
  caption.setAttribute('aria-level', '2');
  frame.querySelector('.lightbox-details').prepend(caption);
  const tabbar = frame.querySelector('.lightbox-tabbar');
  const tabs = tabbar.querySelector('.lightbox-tabs');
  const figureTools = tabbar.querySelector('.lightbox-toolbar');
  const statePicker = byId('lightbox-state-bar');
  const pageOptions = el('div', {className: 'ssk-page-options'}, statePicker);
  tabbar.after(pageOptions);
  const viewerUtilities = el('div', {className: 'ssk-viewer-utilities'});
  tabbar.classList.add('ssk-page-tabbar');
  tabbar.prepend(back);
  tabbar.append(closeViewer);
  frame.prepend(tabbar);
  pageOptions.append(figureTools);
  viewer.classList.add('ssk-viewer-bar');
  viewer.setAttribute('role', 'group');
  viewer.setAttribute('aria-label', '圖面工具列');
  viewer.replaceChildren(viewerUtilities);
  viewer.hidden = true;
  const layer = el('div');
  const home = el('div', {className: 'ssk-review-home'});
  const bar = el('nav', {className: 'ssk-review-bar'});
  bar.setAttribute('aria-label', '審閱工具列');
  home.append(bar, viewer);
  // 工具列和燈箱共用可操作的區域，章節內容在開啟燈箱時暫停互動。
  frame.removeAttribute('role');
  frame.removeAttribute('aria-modal');
  frame.removeAttribute('aria-labelledby');
  layer.append(home, box);
  document.body.prepend(layer);
  document.body.append(...main.querySelectorAll(':scope > dialog'));
  const map = button('網站地圖', () => {
    if (lightbox.context()) lightbox.dismiss();
    const sitemap = byId('sitemap');
    sitemap.open = true;
    sitemap.querySelector('summary').focus({preventScroll: true});
    sitemap.scrollIntoView({block: 'start'});
  }, 'ssk-review-map');
  const searchButton = button('搜尋頁面與流程', () => showSearch(), 'ssk-review-search-button');
  searchButton.setAttribute('aria-haspopup', 'dialog');
  const pendingButton = button('待我確認', () => { showProgress('ask'); }, 'ssk-review-pending');
  pendingButton.setAttribute('aria-haspopup', 'dialog');
  const badge = el('span', {className: 'ssk-review-count', hidden: true});
  pendingButton.append(badge);
  const write = button('寫補充', () => {
    const context = lightbox.context();
    const key = context?.flowKey ? '流程:' + context.flowKey : context?.screenId || '全站';
    fill.openTarget(key, {compose: true, trigger: write, categoryTab: context?.tab});
  }, 'ssk-review-primary');
  const pin = button('在圖上標位置', () => fill.startPin());
  pin.setAttribute('aria-pressed', 'false');
  pin.dataset.sskfPinControl = '';

  const writeTools = el('div', {className: 'ssk-viewer-write'}, write);
  viewerUtilities.prepend(writeTools);
  const tools = el('details', {className: 'ssk-review-tools'});
  const toolsLabel = el('summary', {textContent: '文件工具'});
  const toolList = el('div', {className: 'ssk-review-tool-list'});
  const narrow = window.matchMedia('(max-width: 1060px)');
  const toolButton = (label, action, counted = false) => {
    const trigger = button(label, () => {
      if (tools.classList.contains('ssk-review-compact')) {
        tools.open = false;
        toolsLabel.focus({preventScroll: true});
      }
      action();
    });
    trigger.setAttribute('aria-haspopup', 'dialog');
    const count = counted ? el('span', {className: 'ssk-review-count', hidden: true}) : null;
    if (count) trigger.append(count);
    toolList.append(trigger);
    return count;
  };
  const decisionBadge = toolButton('決策清單', () => fill.openDecisions(), true);
  const conflictBadge = toolButton('衝突檢查', () => window.sskOpenConflict(), true);
  toolButton('文件內容與完整度', () => window.sskOpenInventory());
  toolButton('AI 處理紀錄', () => showHistory());
  tools.append(toolsLabel, toolList);
  const noteButton = button('寫補充', () => {
    composer.classList.remove('show-notes');
    notes.show();
    composer.querySelector('.sskf-add textarea')?.focus();
    updateNotes();
  });
  noteButton.setAttribute('aria-haspopup', 'dialog');
  const promptButton = button('提示詞', () => {
    promptFeedback.textContent = promptInstructions;
    prompts.show();
    prompts.body.scrollTop = 0;
  });
  promptButton.setAttribute('aria-haspopup', 'dialog');
  const markerOptions = [
    ['none', '無標示'], ['decision', '待決策項目'], ['confirmation', '待確認項目'], ['conflict', '有衝突']
  ];
  const marker = el('select', {id: 'ssk-sitemap-marker', title: '網站地圖標示'},
    ...markerOptions.map(([value, label]) => el('option', {value, textContent: label})));
  marker.setAttribute('aria-label', '網站地圖標示');
  marker.addEventListener('change', updateProgress);
  bar.append(map, searchButton, noteButton, promptButton, marker, el('div', {className: 'ssk-review-right'}, pendingButton, tools));

  function updateToolLayout() {
    const compact = narrow.matches;
    const wasCompact = tools.classList.contains('ssk-review-compact');
    tools.classList.toggle('ssk-review-compact', compact);
    if (!compact || wasCompact !== compact) tools.open = !compact;
  }
  narrow.addEventListener('change', updateToolLayout);
  const menus = [tools];
  document.addEventListener('click', event => {
    menus.forEach(menu => {
      if (menu.open && (menu !== tools || narrow.matches) && !menu.contains(event.target)) menu.open = false;
    });
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || document.querySelector('dialog[open]')) return;
    const open = menus.find(menu => menu.open && (menu !== tools || narrow.matches));
    if (!open) return;
    event.preventDefault();
    open.open = false;
    open.querySelector('summary').focus();
  }, true);

  function syncToolbarHeight() {
    const root = document.documentElement.style;
    root.setProperty('--ssk-review-height', bar.getBoundingClientRect().height + 1 + 'px');
    root.setProperty('--ssk-viewer-top', home.getBoundingClientRect().height + 'px');
    root.setProperty('--ssk-viewer-bottom', viewer.getBoundingClientRect().height + 'px');
  }
  const toolbarObserver = new ResizeObserver(syncToolbarHeight);
  toolbarObserver.observe(home);
  let activeZoom;
  function decorateControl(control, icon, name) {
    const glyph = el('span', {className: 'ssk-viewer-icon', textContent: icon});
    glyph.setAttribute('aria-hidden', 'true');
    const label = el('span', {className: 'ssk-viewer-label', textContent: name});
    control.setAttribute('aria-label', name);
    control.replaceChildren(glyph, label);
    return label;
  }
  const viewerTooltip = el('div', {className: 'ssk-viewer-tooltip', hidden: true});
  viewerTooltip.setAttribute('aria-hidden', 'true'); // 按鈕已有相同的無障礙名稱。
  layer.append(viewerTooltip);

  function hideViewerTooltip() {
    viewerTooltip.hidden = true;
  }

  function showViewerTooltip(event) {
    const control = event.target.closest('button[aria-label]');
    if (!control || control.contains(event.relatedTarget) || event.pointerType === 'touch') return;
    if (event.type === 'focusin' && !control.matches(':focus-visible')) return;
    if (control.querySelector('.ssk-viewer-label')?.getClientRects().length) return;
    viewerTooltip.textContent = control.getAttribute('aria-label');
    viewerTooltip.hidden = false;
    const {left, right, top, bottom, width, height} = control.getBoundingClientRect();
    const w = viewerTooltip.offsetWidth;
    const h = viewerTooltip.offsetHeight;
    const edge = viewer.dataset.dock;
    let x = left + (width - w) / 2;
    let y = edge === 'bottom' ? top - h - 7 : bottom + 7;
    if (edge === 'left' || edge === 'right') {
      const rail = viewer.getBoundingClientRect();
      x = edge === 'left' ? rail.right + 7 : rail.left - w - 7;
      y = top + (height - h) / 2;
    }
    viewerTooltip.style.left = Math.max(8, Math.min(x, document.documentElement.clientWidth - w - 8)) + 'px';
    viewerTooltip.style.top = Math.max(8, Math.min(y, innerHeight - h - 8)) + 'px';
  }

  viewer.addEventListener('pointerover', showViewerTooltip);
  viewer.addEventListener('focusin', showViewerTooltip);
  viewer.addEventListener('pointerout', event => {
    const control = event.target.closest('button');
    if (control && !control.contains(event.relatedTarget)) hideViewerTooltip();
  });
  for (const event of ['focusout', 'pointerdown', 'scroll']) {
    viewer.addEventListener(event, hideViewerTooltip);
  }
  for (const event of ['blur', 'resize']) window.addEventListener(event, hideViewerTooltip);
  box.addEventListener('ssk-view-change', hideViewerTooltip);
  const controls = [
    ['檢視', [
      ['拖曳', '✥', '#lightbox-mode-drag,.flow-mode-drag'], ['選取文字', 'I', '#lightbox-mode-edit,.flow-mode-edit']
    ]],
    ['縮放', [['縮小', '−', '#zoom-out,.flow-zoom-out'], ['放大', '+', '#zoom-in,.flow-zoom-in'], ['重設', '↺', '.zoom-reset']
    ]],
    ['審閱', [
      ['圖上說明', 'ⓘ', '#lightbox-notes-toggle'], ['點按鈕換頁', '↗', '#lightbox-links-toggle']
    ]],
    ['匯出', [['下載 SVG', '⤓', 'a.toolbar-action'], ['複製語法', '⧉', '#lightbox-copy-source,.flow-copy']]]
  ];
  const proxies = [];
  const zoomStatus = el('span', {className: 'ssk-viewer-zoom-status', textContent: '—'});
  zoomStatus.setAttribute('role', 'status');
  decorateControl(pin, '⚲', '在圖上標位置');
  decorateControl(write, '✎', '寫補充');
  const groups = controls.map(([label, items]) => {
    const buttons = items.map(([name, icon, selector]) => {
      const control = button(name, () => activeZoom?.querySelector(selector)?.click());
      const caption = decorateControl(control, icon, name);
      proxies.push({control, caption, selector, name});
      return control;
    });
    if (label === '縮放') buttons.splice(1, 0, zoomStatus);
    if (label === '審閱') buttons.push(write, pin);
    return viewerGroup(label, ...buttons);
  });
  viewer.replaceChildren(...groups);
  window.sskAnnotations?.(box, viewer, viewerGroup, decorateControl);
  window.sskViewerDock?.({box, home, viewer, el, button, makeDialog});
  toolbarObserver.observe(viewer);
  function syncControls() {
    proxies.forEach(({control, caption, selector, name}) => {
      const source = activeZoom?.querySelector(selector);
      control.disabled = !source || source.hidden || source.disabled;
      const pressed = source?.getAttribute('aria-pressed');
      if (pressed != null) control.setAttribute('aria-pressed', pressed);
      else control.removeAttribute('aria-pressed');
      const label = name === '複製語法' && source ? source.textContent : name;
      caption.textContent = label;
      control.setAttribute('aria-label', label);
    });
    zoomStatus.textContent = activeZoom?.querySelector('.zoom-level')?.textContent || '—';
  }
  new MutationObserver(syncControls).observe(figureTools, {
    subtree: true, childList: true, characterData: true, attributes: true,
    attributeFilter: ['hidden', 'disabled', 'aria-pressed']
  });
  function updateViewer(context) {
    viewer.hidden = !context;
    activeZoom = context && figureTools.querySelector('.toolbar-group:not([hidden]) .zoom-controls:not([hidden])');
    syncControls();
    if (!context) return;
    const activeTab = tabs.querySelector('[aria-selected="true"]');
    if (activeTab) {
      const area = tabs.getBoundingClientRect();
      const tab = activeTab.getBoundingClientRect();
      if (tab.left < area.left) tabs.scrollLeft += tab.left - area.left;
      else if (tab.right > area.right) tabs.scrollLeft += tab.right - area.right;
    }
    if (!back.hidden) {
      back.setAttribute('aria-label', back.title);
      back.textContent = '←';
    }
  }
  function refreshReview() {
    updateProgress();
    fill.reloadReview();
  }
  let pinTab;
  let viewerOpen = false;
  function updateToolbar() {
    const context = lightbox.context();
    const closed = viewerOpen && !context;
    viewerOpen = Boolean(context);
    main.inert = viewerOpen;
    if (context) {
      layer.setAttribute('role', 'dialog');
      layer.setAttribute('aria-modal', 'true');
      layer.setAttribute('aria-labelledby', 'lightbox-caption');
    } else {
      layer.removeAttribute('role');
      layer.removeAttribute('aria-modal');
      layer.removeAttribute('aria-labelledby');
    }
    const mobile = context && context.tab === 'lightbox-panel-mobile';
    const illustration = context && context.tab === 'lightbox-panel-illustration';
    write.disabled = !context;
    write.setAttribute('aria-label', context?.flowKey ? '寫流程補充' : context?.screenId ? '寫頁面補充' : '寫整份文件補充');
    pin.disabled = !(context && context.screenId && !/^API\d/.test(context.screenId) &&
      (illustration || (mobile && ((window.DEV_NOTES || {})[context.screenId] || {}).mobile?.svg)));
    if (pin.disabled || pinTab !== context?.tab) {
      fill.cancelPin();
    }
    pinTab = context && context.tab;
    // 保留狀態列原本的 hidden，按鈕在其它檢視由 App 工具列隱藏。
    statePicker.classList.toggle('ssk-viewer-state-inactive', !illustration);
    updateViewer(context);
    updateToolLayout();
    syncToolbarHeight();
    if (closed) refreshReview();
  }
  box.addEventListener('ssk-view-change', updateToolbar);
  document.addEventListener('close', event => {
    if (event.target instanceof HTMLDialogElement) refreshReview();
  }, true);

  const search = makeDialog('ssk-review-search', '搜尋頁面與流程');
  const input = el('input', {type: 'search', id: 'ssk-review-query', className: 'ssk-review-query', autofocus: true});
  const summary = el('p', {className: 'ssk-review-summary', role: 'status'});
  const results = el('ul', {className: 'ssk-review-list'});
  let resultScroll = 0;
  results.addEventListener('scroll', () => {
    if (search.dialog.open) resultScroll = results.scrollTop;
  });
  search.body.append(el('label', {className: 'ssk-review-filter-label', htmlFor: input.id, textContent: '頁面名稱、編號或流程名稱'}), input, summary, results);
  const pages = new Map();
  document.querySelectorAll('[data-screen-id][data-image]').forEach(node => {
    const {screenId: id, title} = node.dataset;
    if (!pages.has(id)) pages.set(id, {id, title: title || id, kind: '頁面'});
  });
  const flows = JSON.parse(byId('sequence-flow-data').textContent || '[]');
  const targets = [...pages.values(), ...flows.map(flow => ({title: flow.title, kind: '流程', flowKey: flow.key}))];
  const normalize = text => text.normalize('NFKC').toLowerCase().trim();
  function renderSearch() {
    const query = normalize(input.value);
    const terms = query.split(/\s+/);
    const hits = query ? targets.filter(target => {
      const text = normalize(target.title + ' ' + (target.flowKey || target.id));
      return terms.every(term => text.includes(term));
    }) : [];
    const exact = hits.findIndex(target => !target.flowKey && normalize(target.id) === query);
    if (exact > 0) hits.unshift(...hits.splice(exact, 1));
    summary.textContent = query ? (hits.length ? `${hits.length} 筆結果` : '找不到符合的頁面或流程。') : '';
    resultScroll = 0;
    results.scrollTop = 0;
    results.replaceChildren(...hits.map(target => entry(target.title, [target.kind], event => {
      const selected = event.currentTarget;
      resultScroll = results.scrollTop;
      search.dialog.close();
      const options = {onReturn: () => showSearch(selected)};
      if (target.flowKey) lightbox.openFlow(target.flowKey, options);
      else lightbox.openPage(target.id, options);
    })));
  }
  input.addEventListener('input', renderSearch);
  input.addEventListener('keydown', event => {
    if (event.isComposing || event.key !== 'Enter') return;
    const first = results.querySelector('button');
    if (first) { event.preventDefault(); first.click(); }
  });
  function showSearch(selected) {
    search.show();
    const focus = selected && results.contains(selected) ? selected : input;
    focus.focus({preventScroll: true});
    results.scrollTop = resultScroll;
  }

  const prompts = makeDialog('ssk-review-prompts', '常用提示詞');
  const promptInstructions = '複製後貼到這個專案的 Claude Code 或 Codex，並替換〈 〉內的內容。';
  const promptFeedback = el('p', {className: 'ssk-prompt-feedback', role: 'status'});
  promptGroups.forEach(([category, items]) => {
    const list = el('ul', {className: 'ssk-prompt-list'});
    items.forEach(([title, text]) => {
      const copy = button('複製', async () => {
        try {
          await lightbox.copyToClipboard(text, prompts.dialog);
          promptFeedback.textContent = `已複製「${title}」，可貼到 Claude Code 或 Codex。`;
        } catch {
          promptFeedback.textContent = '無法複製，請選取提示詞文字後手動複製。';
        }
      });
      copy.setAttribute('aria-label', `複製「${title}」提示詞`);
      list.append(el('li', {className: 'ssk-prompt-item'},
        el('h4', {textContent: title}), copy, el('p', {textContent: text})));
    });
    prompts.body.append(el('section', {className: 'ssk-prompt-group'}, el('h3', {textContent: category}), list));
  });
  prompts.dialog.append(promptFeedback);

  const notes = makeDialog('ssk-review-notes', '寫補充');
  const composer = el('div', {className: 'ssk-review-note-compose'});
  const noteTabs = el('div', {className: 'ssk-review-filters'});
  noteTabs.setAttribute('role', 'group');
  noteTabs.setAttribute('aria-label', '補充處理狀態');
  const noteList = el('ul', {className: 'ssk-review-list'});
  const noteEmpty = el('p', {className: 'ssk-review-summary', role: 'status'});
  let showReplies = false;
  const processingTab = button('處理列表', () => { showReplies = false; updateNotes(); });
  const repliesTab = button('AI 已回覆', () => { showReplies = true; updateNotes(); });
  noteTabs.append(processingTab, repliesTab);
  notes.body.append(composer, noteTabs, noteEmpty, noteList);
  fill.mount('全站', composer, {
    heading: '整份文件補充', title: '整份文件', addLabel: '儲存補充',
    placeholder: '寫下想補充的需求、問題或修改建議'
  });
  function updateNotes() {
    if (!notes.dialog.open) return;
    processingTab.setAttribute('aria-pressed', String(!showReplies));
    repliesTab.setAttribute('aria-pressed', String(showReplies));
    const items = fill.reviewItems().filter(item => item.index != null &&
      (showReplies ? item.state !== 'wait' : item.state === 'wait' || item.state === 'ask'));
    noteEmpty.textContent = items.length ? '' : showReplies ? '目前沒有 AI 回覆。' : '目前沒有待處理的補充。';
    noteList.replaceChildren(...items.map(item => entry(item.title, [item.category, item.text, item.detail], () => {
      const options = {index: item.index, answer: item.state === 'ask', trigger: noteButton};
      if (item.key === '全站') {
        composer.classList.add('show-notes');
        fill.openTarget(item.key, {...options, siteComposer: composer});
      } else {
        notes.dialog.close();
        fill.openTarget(item.key, options);
      }
    }, historyLink(item.record))));
  }
  document.addEventListener('ssk-review-update', updateNotes);

  const history = makeDialog('ssk-ai-history', 'AI 處理紀錄');
  let historyRounds = [];
  let historyRequest = 0;
  const historyTime = value => value ? value.slice(0, 16).replace('T', ' ') : '';
  const historyLink = id => id ? button(id, () => showHistory(id), 'ssk-history-link') : null;
  function renderHistory(id) {
    const round = id && historyRounds.find(row => row.id === id || row.entries.some(item => item.id === id));
    if (!round) {
      const list = el('ul', {className: 'ssk-review-list'}, ...[...historyRounds].reverse().map(row => entry(
        `${row.id} · ${row.title}`,
        [historyTime(row.started), row.closed ? '已結束 · ' + row.entries.length + ' 筆' : '進行中', row.summary],
        () => renderHistory(row.id)
      )));
      const message = id ? '找不到這筆 AI 處理紀錄。' : !historyRounds.length ? '目前沒有 AI 處理紀錄。' : '';
      history.body.replaceChildren(el('p', {className: 'ssk-review-summary', role: 'status', textContent: message, hidden: !message}), list);
      history.body.scrollTop = 0;
      list.querySelector('button')?.focus({preventScroll: true});
      return;
    }
    const heading = el('h3', {tabIndex: -1, textContent: `${round.id} · ${round.title}`});
    const header = el('div', {className: 'ssk-history-round'},
      el('div', {className: 'ssk-history-actions'}, button('所有輪次', () => renderHistory(), 'ssk-history-link')),
      heading, el('p', {textContent: `${historyTime(round.started)} · ${round.closed ? '已結束 ' + historyTime(round.closed) : '進行中'}`}));
    if (round.targets?.length) header.append(el('p', {textContent: '鎖定範圍｜' + round.targets.join('、')}));
    if (round.summary) header.append(el('p', {textContent: round.summary}));
    const counts = Object.entries(round.counts || {}).filter(([, count]) => count);
    if (counts.length) header.append(el('p', {className: 'ssk-review-summary', textContent: '收尾對帳｜' + counts.map(([key, value]) => `${key} ${value}`).join('、')}));
    const list = el('ul', {className: 'ssk-review-list'});
    let selected;
    for (const item of round.entries) {
      const card = el('li', {className: 'ssk-review-entry ssk-history-item', tabIndex: -1},
        el('strong', {textContent: [item.id, item.kind, item.target, item.deleted, item.state].filter(Boolean).join(' · ')}));
      if (item.original) card.append(el('p', {textContent: '原意見｜' + item.original}));
      if (item.note) card.append(el('p', {textContent: item.note}));
      if (item.detail) card.append(el('p', {textContent: item.detail}));
      if (item.date) card.append(el('small', {textContent: item.date}));
      if (item.kind === '併入失敗') {
        const diff = el('details', {}, el('summary', {textContent: '查看併入內容'}));
        const sides = [['原始內容', item.before], ['規格目前', item.current], ['送出的內容', item.after]];
        if (item.local) sides.push(['本機暫存', item.local]);
        for (const [label, texts] of sides) {
          diff.append(el('p', {textContent: `${label}\n${texts?.join('\n') || '（空）'}`}));
        }
        card.append(diff);
      }
      if (item.previous) card.append(button('前次紀錄 ' + item.previous, () => renderHistory(item.previous), 'ssk-history-link'));
      if (item.id === id) {
        card.classList.add('is-selected');
        selected = card;
      }
      list.append(card);
    }
    history.body.replaceChildren(header, round.entries.length ? list : el('p', {textContent: '這一輪尚無逐條紀錄。'}));
    history.body.scrollTop = 0;
    (selected || heading).focus({preventScroll: true});
    selected?.scrollIntoView({block: 'nearest'});
  }
  async function showHistory(id) {
    const request = ++historyRequest;
    history.body.replaceChildren(el('p', {role: 'status', textContent: '載入 AI 處理紀錄中…'}));
    history.show();
    try {
      const response = await fetch(encodeURI('AI處理紀錄.json'), {cache: 'no-store'});
      if (!response.ok && response.status !== 404) throw new Error(response.statusText);
      const data = response.ok ? await response.json() : {rounds: []};
      if (!Array.isArray(data.rounds)) throw new Error('輪次清單格式錯誤');
      if (request !== historyRequest || !history.dialog.open) return;
      historyRounds = data.rounds;
      renderHistory(id);
    } catch {
      if (request === historyRequest && history.dialog.open) {
        history.body.replaceChildren(el('p', {role: 'alert', textContent: '無法讀取 AI 處理紀錄。'}));
      }
    }
  }
  document.addEventListener('ssk-ai-history', event => showHistory(event.detail));

  const progress = makeDialog('ssk-review-progress', '審閱進度');
  const filters = [
    {key: 'ask', label: '待我確認', empty: '目前沒有需要你回答的事項。'},
    {key: 'wait', label: '等 AI 處理', empty: '目前沒有等 AI 處理的補充。'},
    {key: 'results', label: '處理結果', empty: '目前沒有 AI 處理結果。'}
  ];
  const filterBar = el('div', {className: 'ssk-review-filters'});
  filterBar.setAttribute('role', 'group');
  filterBar.setAttribute('aria-label', '處理狀態');
  const progressList = el('ul', {className: 'ssk-review-list'});
  const empty = el('p', {className: 'ssk-review-summary', role: 'status'});
  let selectedFilter = 'ask';
  filters.forEach(filter => {
    filter.button = button(filter.label, () => showProgress(filter.key));
    filterBar.append(filter.button);
  });
  progress.body.append(filterBar, empty, progressList);
  function showProgress(filter) {
    selectedFilter = filter;
    progress.show();
    updateProgress();
    filters.find(item => item.key === filter).button.focus();
  }
  function updateProgress() {
    const groups = {ask: [], wait: [], results: []};
    fill.reviewItems().forEach(item => (groups[item.state] || groups.results).push(item));
    const count = groups.ask.length;
    const openDecisions = groups.ask.filter(item => item.kind === '決策');
    const openConflicts = ((window.DOC_CONFLICTS || {}).items || []).filter(item => item.status === '待確認');
    const decisionCount = openDecisions.length;
    const conflictCount = openConflicts.length;
    const mode = marker.value;
    const marked = new Set(
      mode === 'decision' ? openDecisions.flatMap(fill.reviewPages) :
      mode === 'confirmation' ? [
        ...(window.DOC_INVENTORY?.pendingPages || []),
        ...groups.ask.filter(item => item.index != null).flatMap(fill.reviewPages)
      ] :
      mode === 'conflict' ? openConflicts.flatMap(item => item.pages || []) : []
    );
    const label = marker.selectedOptions[0].textContent;
    document.querySelectorAll('#sitemap .screen-ref[data-screen-id]').forEach(link => {
      if (marked.has(link.dataset.screenId)) {
        link.dataset.sskMarker = mode;
        link.setAttribute('aria-description', label);
      } else if (link.hasAttribute('data-ssk-marker')) {
        link.removeAttribute('data-ssk-marker');
        link.removeAttribute('aria-description');
      }
    });
    [[badge, count], [decisionBadge, decisionCount], [conflictBadge, conflictCount]].forEach(([node, total]) => {
      node.hidden = total === 0;
      node.textContent = String(total);
    });
    pendingButton.setAttribute('aria-label', count ? '待我確認 ' + count + ' 項' : '待我確認');
    if (!progress.dialog.open) return;
    filters.forEach(filter => {
      filter.button.textContent = filter.label + ' ' + groups[filter.key].length;
      filter.button.setAttribute('aria-pressed', String(filter.key === selectedFilter));
    });
    const items = groups[selectedFilter];
    empty.textContent = items.length ? '' : filters.find(filter => filter.key === selectedFilter).empty;
    progressList.replaceChildren(...items.map(item => {
      const open = (pinNo, answer) => {
        progress.dialog.close();
        const options = {index: item.index, pinNo, answer, trigger: pendingButton};
        if (item.key === '全站') {
          showReplies = selectedFilter === 'results';
          notes.show();
          updateNotes();
          composer.classList.add('show-notes');
          fill.openTarget(item.key, {...options, siteComposer: composer});
        } else {
          fill.openTarget(item.key, options);
        }
      };
      const title = item.title + ' · ' + item.kind;
      const canJumpToPin = item.pinNo && item.state !== 'ask';
      const actions = [historyLink(item.record), canJumpToPin ? button('查看補充', () => open(0, false)) : null].filter(Boolean);
      return entry(title, [item.category, item.text, item.detail], () => open(canJumpToPin && item.pinNo, item.state === 'ask'),
        actions.length ? el('div', {className: 'ssk-history-actions'}, ...actions) : null);
    }));
  }
  document.addEventListener('ssk-review-update', updateProgress);
  const toast = el('p', {className: 'ssk-review-toast', role: 'status'});
  document.body.append(toast);
  let toastTimer;
  document.addEventListener('ssk-review-save', ({detail}) => {
    clearTimeout(toastTimer);
    const target = document.querySelector('dialog[open]') || layer;
    target.append(toast);
    toast.textContent = detail.text;
    toast.classList.toggle('error', detail.error);
    if (!detail.error) toastTimer = setTimeout(() => { toast.textContent = ''; }, 4500);
  });
  updateToolbar();
  updateProgress();
})();
