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
      ['產生修改設計文件', '請把〈版本編號，或「最近一次修改」〉整理成給 RD 的修改設計文件，標題是〈填寫標題〉。先列出 SA 待補和待確認的地方，再補上給 RD 的說明。'],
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
    .ssk-review-bar button,.ssk-review-tools summary,.ssk-viewer-bar :is(button,select,.toolbar-action,summary){
      min-height:34px;padding:6px 10px;border:1px solid #aeb5bf;border-radius:7px;
      background:linear-gradient(#fcfcfd,#e8ebef);box-shadow:inset 0 1px 0 #fff,0 1px 1px #2e394226;
      color:inherit;font:inherit;cursor:pointer;white-space:nowrap
    }
    .ssk-review-bar button,.ssk-review-tools summary{
      box-sizing:border-box;block-size:var(--ssk-review-control-height);min-height:0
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
    body.ssk-review-app :is(#ssk-review-notes,#ssk-review-progress,#ssk-ai-history,#conflict-dialog,#version-dialog,#inventory-dialog,dialog[aria-labelledby="sskf-decisions"],dialog[aria-labelledby="sskf-all"])[open]{
      box-sizing:border-box;width:85vw;height:85vh;height:85dvh;max-width:none;max-height:none;
      display:grid;grid-template-rows:auto minmax(0,1fr);overflow:hidden
    }
    body.ssk-review-app :is(#ssk-review-notes,#ssk-review-progress,#ssk-ai-history,#conflict-dialog,#version-dialog,#inventory-dialog,dialog[aria-labelledby="sskf-decisions"],dialog[aria-labelledby="sskf-all"]) > .inventory-body{
      min-height:0;overflow:auto;overscroll-behavior:contain;scrollbar-gutter:stable
    }
    .ssk-review-tools summary{display:flex;align-items:center;gap:7px;list-style:none}
    .ssk-review-tools summary::-webkit-details-marker{display:none}
    .ssk-review-tools summary::after{content:'';width:6px;height:6px;margin-inline:2px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:rotate(45deg) translateY(-2px)}
    .ssk-review-tools[open] summary::after{transform:rotate(225deg) translate(-1px,-1px)}
    .ssk-review-tool-list{
      position:absolute;z-index:3;inset:calc(100% + 7px) 0 auto auto;
      display:grid;min-width:192px;max-height:60vh;overflow:auto;padding:5px;
      border:1px solid #a4acb8;border-radius:9px;
      background:#fafbfcf5;box-shadow:inset 0 1px 0 #fff,0 6px 20px #25314130;
      -webkit-backdrop-filter:blur(18px);backdrop-filter:blur(18px)
    }
    .ssk-review-tools:not([open]) .ssk-review-tool-list{display:none}
    .ssk-review-tool-group{display:grid;gap:2px;padding:4px 0}
    .ssk-review-tool-group + .ssk-review-tool-group{border-block-start:1px solid #dce2eb}
    .ssk-review-tool-group p{margin:0;padding:2px 10px;color:#53647a;font-size:11px}
    .ssk-review-tool-list button{
      display:flex;align-items:center;justify-content:space-between;gap:8px;
      border:0;border-radius:5px;background:transparent;box-shadow:none;text-align:left
    }
    .ssk-review-bar .ssk-review-tool-list button:is(:hover,:active){background:#e6edf7}
    .ssk-review-tool-list button:focus-visible{outline-offset:-2px}
    .ssk-sitemap-marker .ssk-review-tool-list{inset-inline:0 auto}
    .ssk-sitemap-marker label{
      display:flex;align-items:center;gap:8px;min-height:var(--ssk-review-control-height);
      padding-inline:10px;border-radius:5px;cursor:pointer
    }
    .ssk-sitemap-marker label:is(:hover,:focus-within){background:#e6edf7}
    .ssk-sitemap-marker input{margin:0;width:15px;height:15px;accent-color:#3f638a;cursor:pointer}
    main.shell > details.mapfold[data-ssk-home-hidden]{display:none!important}
    .ssk-home-options{width:100%;margin:12px 0;border-collapse:collapse;font:500 13px/1.4 system-ui}
    .ssk-home-options :is(th,td){padding:6px 8px;border-bottom:1px solid var(--line)}
    .ssk-home-options thead th{background:#edf4f1;white-space:nowrap}
    .ssk-home-options th:first-child{text-align:start}
    .ssk-home-options td{text-align:center}
    .ssk-home-options input{accent-color:var(--teal);inline-size:16px;block-size:16px;margin:3px;vertical-align:middle;cursor:pointer}
    .ssk-home-options input:disabled{cursor:default}
    .ssk-appearance{margin:0 0 12px;padding:8px 12px;border:1px solid var(--line);border-radius:8px}
    .ssk-appearance legend{padding-inline:4px;font-weight:700}
    .ssk-appearance label{display:inline-flex;align-items:center;gap:6px;margin-inline-end:16px;cursor:pointer}
    .ssk-appearance input{margin:0;accent-color:var(--teal)}
    .ssk-home-settings-actions{justify-content:flex-end}
    .ssk-home-settings-actions .ssk-home-save{background:var(--teal-dark);color:#fff;border-color:var(--teal-dark)}
    .ssk-home-settings-actions .ssk-home-save:hover{background:var(--teal);color:#fff}
    .ssk-home-settings-actions button:disabled{opacity:.65;cursor:wait}
    .ssk-review-settings{display:inline-flex;align-items:center;gap:5px}
    .ssk-review-settings-icon{font-size:16px;line-height:1}
    @media(max-width:520px){
      .ssk-review-bar{padding:6px 8px;gap:5px}
      .ssk-review-bar button,.ssk-review-tools summary{padding-inline:7px}
    }
    @media(max-width:430px){
      .ssk-review-bar{font-size:12px;padding-inline:5px;gap:4px}
      .ssk-review-bar button,.ssk-review-tools summary{padding-inline:5px}
      .ssk-review-tools summary{gap:5px}
      .ssk-review-map::before,.ssk-review-search-label,.ssk-review-settings-label{display:none}
      .ssk-review-bar .ssk-review-search-button{width:32px;padding:0}
      .ssk-review-bar .ssk-review-count{margin-inline-start:4px;padding-inline:4px}
      .ssk-review-right{gap:4px}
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
    .ssk-viewer-group .ssk-manual-marker[hidden]{display:none}
    .ssk-manual-marker[aria-pressed=true] .ssk-viewer-icon{color:#8a5800}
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
    #sitemap .screen-ref[data-ssk-marker]{
      border-color:#3f638a;box-shadow:inset 0 0 0 1px #3f638a
    }
    .ssk-review-app #sitemap,.ssk-review-app .sskf-section{scroll-margin-top:calc(var(--ssk-review-height,0px) + 12px)}
    .ssk-review-dialog{width:min(660px,calc(100vw - 24px));max-height:min(72vh,660px)}
    #ssk-home-settings[open]{width:80vw;height:80vh;max-width:none;max-height:none;display:grid;grid-template-rows:auto minmax(0,1fr);overflow:hidden}
    #ssk-home-settings > .inventory-body{min-height:0;overflow:auto;overscroll-behavior:contain}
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
    .ssk-review-toast.error{background:#8d2b22}

    html[data-ssk-theme=dark]{
      color-scheme:dark;--bg:#151b21;--ink:#e3ebef;--muted:#aabac5;--line:#3b4853;
      --teal:#82cec2;--teal-dark:#a1dfd2;--mint:#263a3d;--orange:#dea978;
      --ssk-surface:#202a32;--ssk-raised:#283540;--ssk-hover:#334653;--ssk-active:#284c50;
      --ssk-link:#a6c8f0;--ssk-focus:#8bb4e2;background:var(--bg);scrollbar-color:#657889 var(--ssk-surface)
    }
    [data-ssk-theme=dark] :is(.ssk-review-home,.lightbox-dialog,.mapfold,.inventory-dialog,.ssk-record-dialog,
      .lightbox-sa-panel,.ssk-annotation-style,.ssk-annotation-menu,.sskf-pop){background:var(--ssk-surface);border-color:var(--line);color:var(--ink);box-shadow:none}
    [data-ssk-theme=dark] :is(.lightbox-details,.ssk-viewer-bar,.ssk-viewer-grip,.inventory-head,.ssk-review-tool-list,
      .overview,.flow,.arch-card,.logo-card,.devnotes-block,.ssk-review-note-compose,.ssk-prompt-item,
      .ssk-record-frame,.ssk-design-drop,.sskf-item,.sskf-section,.sskf-pagedec,.conflict-item,.conflict-ask,.sa-note,.sa-detail,.flow-card,.mobile-none){
      background:var(--ssk-raised);border-color:var(--line);color:var(--ink);box-shadow:none
    }
    [data-ssk-theme=dark] :is(.mapcolumn.public-map,.mapcolumn.org-map,.mapcolumn.recipient-map,.mapcolumn.admin-map,.mapcolumn.api-map){
      background:var(--ssk-surface)!important;border-color:var(--line)!important
    }
    [data-ssk-theme=dark] :is(.mapcolumn-head,.ssk-home-options thead th,.inventory-table th,.sa-table th,.ssk-record-table th,
      .sa-table tbody tr:nth-child(even),.ssk-record-table tbody tr:not(:has(.ssk-record-empty)):hover){
      background:var(--ssk-raised);color:var(--ink);border-color:var(--line)
    }
    [data-ssk-theme=dark] :is(.mapcolumn h3,.lightbox-details h3,.lightbox-details h4,.inventory-head h2,.mapfold > summary){color:var(--ink)!important}
    [data-ssk-theme=dark] :is(.mapnode,.mapcolumn h3,.ssk-viewer-group,.lightbox-tabbar,.lightbox-caption,.ssk-review-tool-group,
      .inventory-table :is(td,th),.sa-table :is(td,th),.ext-body table :is(td,th),.ssk-record-table :is(td,th)){
      border-color:var(--line)!important
    }
    [data-ssk-theme=dark] :is(.ssk-review-bar,.ssk-viewer-bar,.ssk-review-tool-group p,.ssk-viewer-zoom-status,
      .ssk-review-summary,.ssk-review-entry small,.ssk-review-item small,.ssk-mark-property,
      .ssk-sitemap-marker label,.arch-meta p,.ssk-record-meta,.ssk-record-empty,.sskf-log,.sskf-log .date,.sskf-msg,
      .sskf-empty,.sskf-category-field,.sskf-dlg-intro,.sskf-dec dt,.sskf-overview td:first-child){color:var(--muted)}
    [data-ssk-theme=dark] :is(.version-row,.version-merge,.version-main iframe){border-color:var(--line)}
    [data-ssk-theme=dark] .version-pick:hover{background:var(--ssk-hover)}
    [data-ssk-theme=dark] .version-pick[aria-current=true]{background:var(--ssk-active)}
    [data-ssk-theme=dark] :is(.sskf-section > summary,.sskf-sub h4,.sskf-pagedec h4){color:var(--ink)}
    [data-ssk-theme=dark] :is(.sskf-msg.err,.ssk-dock-notice){color:#f2aaa1}
    [data-ssk-theme=dark] :is(.ssk-review-bar button,.ssk-review-tools summary,.ssk-viewer-bar button,.ssk-viewer-zoom-status,
      .ssk-review-filters button,.ssk-review-entry button,.ssk-prompt-item button,.ssk-dock-buttons button,.ssk-record-action,
      .lightbox-close,.lightbox-back,.lightbox-tab-button,.screen-ref,.section-jump a,.related-link,.flow-pos-chip,
      .arch-ref,.arch-id,.sskf-designer button,.ssk-design-form button,.ssk-annotation-menu button,.sa-toolbar button){
      background:var(--ssk-raised);border-color:var(--line);color:var(--ink);box-shadow:none
    }
    [data-ssk-theme=dark] :is(.ssk-review-bar button,.ssk-review-tools summary,.ssk-viewer-bar button,.ssk-review-filters button,
      .ssk-review-entry button,.ssk-record-action,.lightbox-close,.lightbox-back,.lightbox-tab-button,.screen-ref,.related-link,
      .ssk-sitemap-marker label,.arch-id,.sa-toolbar button):is(:hover,:focus-visible,:focus-within){background:var(--ssk-hover);color:var(--ink)}
    [data-ssk-theme=dark] :is(.ssk-review-bar,.ssk-viewer-bar,.lightbox,.inventory-dialog,.ssk-record-dialog)
      :is(button[aria-pressed=true],button[aria-selected=true],.ssk-review-tools[open] > summary,.ssk-home-save,.ssk-review-primary,.ssk-record-action.primary){
      background:var(--ssk-active);border-color:#618e91;color:var(--ink)
    }
    [data-ssk-theme=dark] :is(.ssk-review-settings-icon,.ssk-viewer-icon,.ssk-review-bar button,.ssk-review-tools summary){color:var(--ink)}
    [data-ssk-theme=dark] .ssk-manual-marker[aria-pressed=true] .ssk-viewer-icon{color:#e9b765}
    [data-ssk-theme=dark] .ssk-review-map::before{border-color:currentColor;background:linear-gradient(90deg,transparent 32%,currentColor 32% 43%,transparent 43% 67%,currentColor 67% 78%,transparent 78%)}
    [data-ssk-theme=dark] .ssk-review-search-button::before{border-color:currentColor}
    [data-ssk-theme=dark] .ssk-review-search-button::after{background:currentColor}
    [data-ssk-theme=dark] :is(.ssk-review-count,.fold-num,.ext-badge,.arch-id,.inv-complete,.inv-partial,.inv-todo,
      .inv-optional,.inv-tracking,.sskf-badge,.conflict-tag,.conflict-chip,.sa-empty-tag){background:var(--ssk-active);color:var(--ink);border-color:var(--line)}
    [data-ssk-theme=dark] :is(.page-ref,.lightbox-link,.ssk-history-link,.gloss-term,.sskf-designer button.link){color:var(--ssk-link)}
    [data-ssk-theme=dark] #sitemap .screen-ref[data-ssk-marker]{border-color:var(--ssk-focus);box-shadow:inset 0 0 0 1px var(--ssk-focus)}
    [data-ssk-theme=dark] :is(input:not([type=radio],[type=checkbox],[type=file],[type=color]),select,textarea:not(.ssk-annotation-editor)){
      background:var(--bg);border-color:var(--line);color:var(--ink)
    }
    [data-ssk-theme=dark] .ssk-design-form :is(select,input:not([type=file]),textarea){
      background:var(--bg);border-color:var(--line);color:var(--ink)
    }
    [data-ssk-theme=dark] :is(.lightbox-image-viewport,.lightbox-mobile-panel,.ssk-design-viewport){background:#172027}
    [data-ssk-theme=dark] :is(.lightbox,.ssk-record-dialog,.ssk-viewer-bar){scrollbar-color:#657889 var(--ssk-surface)}
    [data-ssk-theme=dark] :is(button,summary,input,select,a):focus-visible{outline-color:var(--ssk-focus)}
    `;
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
  function homeSettings(main, sitemap) {
    const path = 'assets/fill_home_visibility.json';
    const settings = makeDialog('ssk-home-settings', '設定');
    const sections = [...main.querySelectorAll(':scope > details.mapfold[id]')].map(section => {
      const summary = section.querySelector(':scope > summary');
      const badge = summary?.querySelector('.fold-num');
      const title = summary?.cloneNode(true);
      title?.querySelector('.fold-num')?.remove();
      const name = section === sitemap ? '網站地圖' : title?.textContent.split('｜', 1)[0].trim() || section.id;
      const analysis = el('input', {type: 'checkbox'});
      analysis.setAttribute('aria-label', `${name} 需要分析`);
      const display = el('input', {type: 'checkbox', disabled: section === sitemap});
      display.setAttribute('aria-label', `${name} 顯示${display.disabled ? '（固定）' : ''}`);
      const heading = el('th', {scope: 'row', textContent: name});
      return {section, badge, analysis, display, row: el('tr', {}, heading, el('td', {}, analysis), el('td', {}, display))};
    });
    let prefs = {hiddenSections: [], analysisExcludedSections: []};
    const fields = [['hiddenSections', 'display'], ['analysisExcludedSections', 'analysis']];
    let loadError = '';
    function applyVisibility() {
      document.documentElement.dataset.sskTheme = prefs.theme === 'dark' ? 'dark' : 'light';
      let number = 0;
      const hidden = new Set(prefs.hiddenSections);
      for (const {section, badge} of sections) {
        const hide = section !== sitemap && hidden.has(section.id);
        section.toggleAttribute('data-ssk-home-hidden', hide);
        if (!hide && !section.hidden && badge) badge.textContent = String(++number);
      }
    }
    applyVisibility();

    async function readSettings() {
      const response = await fetch('/' + path, {cache: 'no-store'});
      if (response.status === 404) return {hiddenSections: [], analysisExcludedSections: []};
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error();
      for (const [key] of fields) {
        if (!Object.prototype.hasOwnProperty.call(data, key)) data[key] = [];
        if (!Array.isArray(data[key]) || !data[key].every(id => typeof id === 'string')) throw new Error();
      }
      return data;
    }
    async function loadSettings() {
      try {
        prefs = await readSettings();
        loadError = '';
        applyVisibility();
      } catch {
        loadError = '無法讀取首頁區塊設定。請重新開啟設定後再試一次。';
      }
    }
    const loaded = loadSettings();

    const themes = [['light', '淺色模式'], ['dark', '深色模式']].map(([value, label]) => ({
      label, input: el('input', {type: 'radio', name: 'appearance', value})
    }));
    const appearance = el('fieldset', {className: 'ssk-appearance'}, el('legend', {textContent: '外觀'}),
      ...themes.map(({label, input}) => el('label', {}, input, label)));
    const description = el('p', {className: 'ssk-review-summary', textContent: '「需要分析」控制 AI 主動分析的範圍。「顯示」控制首頁呈現，網站地圖固定顯示。'});
    const columns = ['首頁區塊', '需要分析', '顯示'].map(textContent => el('th', {scope: 'col', textContent}));
    const choices = el('table', {className: 'ssk-home-options'}, el('thead', {}, el('tr', {}, ...columns)),
      el('tbody', {}, ...sections.map(({row}) => row)));
    const feedback = el('p', {className: 'ssk-review-summary', role: 'status', hidden: true});
    const cancel = button('取消', () => settings.dialog.close());
    const save = button('儲存', async () => {
      const theme = themes.find(({input}) => input.checked)?.input.value || 'light';
      const themeChanged = theme !== (prefs.theme === 'dark' ? 'dark' : 'light');
      const changes = sections.flatMap(item => fields.flatMap(([key, control]) => {
        const id = item.section.id;
        const excluded = !item[control].checked;
        return item[control].disabled || excluded === prefs[key].includes(id) ? [] : [{key, id, excluded}];
      }));
      save.disabled = cancel.disabled = true;
      feedback.hidden = true;
      const write = async () => {
        const next = await readSettings();
        if (themeChanged) next.theme = theme;
        for (const {key, id, excluded} of changes) {
          if (excluded) {
            if (!next[key].includes(id)) next[key].push(id);
          } else next[key] = next[key].filter(savedId => savedId !== id);
        }
        if (!changes.length && !themeChanged) return next;
        const response = await fetch('/__app/write?path=' + path, {
          method: 'POST', headers: {'X-SSK-Token': window.SSK_APP.token},
          body: JSON.stringify(next)
        });
        if (!response.ok) throw new Error();
        return next;
      };
      try {
        prefs = await (navigator.locks ? navigator.locks.request(path, write) : write());
        applyVisibility();
        settings.dialog.close();
      } catch {
        feedback.textContent = '無法儲存首頁區塊設定。請再試一次。';
        feedback.hidden = false;
      } finally {
        save.disabled = cancel.disabled = false;
      }
    }, 'ssk-home-save');
    settings.body.append(appearance, description, choices, feedback,
      el('div', {className: 'ssk-review-filters ssk-home-settings-actions'}, cancel, save));

    const trigger = button('', async () => {
      await loaded;
      await loadSettings();
      for (const {input} of themes) input.checked = input.value === (prefs.theme === 'dark' ? 'dark' : 'light');
      for (const item of sections) {
        for (const [key, control] of fields) item[control].checked = item[control].disabled || !prefs[key].includes(item.section.id);
      }
      feedback.textContent = loadError;
      feedback.hidden = !loadError;
      save.disabled = Boolean(loadError);
      settings.show();
    }, 'ssk-review-settings');
    const icon = el('span', {className: 'ssk-review-settings-icon', textContent: '⚙'});
    icon.setAttribute('aria-hidden', 'true');
    trigger.append(icon, el('span', {className: 'ssk-review-settings-label', textContent: '設定'}));
    trigger.setAttribute('aria-label', '設定');
    trigger.title = '設定';
    trigger.setAttribute('aria-haspopup', 'dialog');
    return trigger;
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
  const sitemap = byId('sitemap');
  const sitemapSummary = sitemap.querySelector('summary');
  const pageLinks = [...sitemap.querySelectorAll('.screen-ref[data-screen-id]')];
  const pageIds = new Set(pageLinks.map(link => link.dataset.screenId));
  const manualMarksFile = 'assets/fill_manual_marks.json';
  let manualMarks = new Set();
  let manualMarksBusy = true;
  const map = button('網站地圖', () => {
    if (lightbox.context()) lightbox.dismiss();
    sitemap.open = true;
    sitemapSummary.focus({preventScroll: true});
    sitemap.scrollIntoView({block: 'start'});
  }, 'ssk-review-map');
  const searchButton = button('', () => showSearch(), 'ssk-review-search-button');
  searchButton.append(el('span', {className: 'ssk-review-search-label', textContent: '搜尋'}));
  searchButton.setAttribute('aria-label', '搜尋頁面與流程');
  searchButton.title = '搜尋頁面與流程';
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
  const toolGroup = label => {
    const group = el('div', {className: 'ssk-review-tool-group'}, el('p', {textContent: label}));
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', label);
    return group;
  };
  const reviewTools = toolGroup('審閱');
  const aiTools = toolGroup('AI');
  const toolButton = (group, label, action, counted = false) => {
    const trigger = button(label, () => {
      tools.open = false;
      toolsLabel.focus({preventScroll: true});
      action();
    });
    trigger.setAttribute('aria-haspopup', 'dialog');
    const count = counted ? el('span', {className: 'ssk-review-count', hidden: true}) : null;
    if (count) trigger.append(count);
    group.append(trigger);
    return count;
  };
  const decisionBadge = toolButton(reviewTools, '決策清單', () => fill.openDecisions(), true);
  const conflictBadge = toolButton(reviewTools, '衝突檢查', () => window.sskOpenConflict(), true);
  toolButton(reviewTools, '版本差異', () => window.sskOpenVersions());
  toolButton(reviewTools, '文件內容與完整度', () => window.sskOpenInventory());
  toolButton(aiTools, '提示詞', () => {
    promptFeedback.textContent = promptInstructions;
    prompts.show();
    prompts.body.scrollTop = 0;
  });
  toolButton(aiTools, 'AI 處理紀錄', () => showHistory());
  toolList.append(reviewTools, aiTools);
  tools.append(toolsLabel, toolList);
  const noteButton = button('全案補充', () => {
    composer.classList.remove('show-notes');
    notes.show();
    composer.querySelector('.sskf-add textarea')?.focus();
    updateNotes();
  });
  noteButton.setAttribute('aria-haspopup', 'dialog');
  const markerOptions = [
    ['decision', '待決策項目'], ['confirmation', '待確認項目'], ['conflict', '有衝突'], ['manual', '手動標記']
  ].map(([kind, label]) => ({kind, label, input: el('input', {type: 'checkbox'})}));
  const markerMenu = el('details', {className: 'ssk-review-tools ssk-sitemap-marker'});
  const markerList = el('div', {className: 'ssk-review-tool-list'},
    ...markerOptions.map(({input, label}) => el('label', {}, input, label)));
  markerList.addEventListener('change', updateProgress);
  markerMenu.append(el('summary', {textContent: '標示'}), markerList);
  bar.append(map, markerMenu, searchButton, noteButton,
    el('div', {className: 'ssk-review-right'}, pendingButton, tools, homeSettings(main, sitemap)));

  const toolbarMenus = [markerMenu, tools];
  document.addEventListener('click', event => {
    for (const menu of toolbarMenus) {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || document.querySelector('dialog[open]')) return;
    const menu = toolbarMenus.find(menu => menu.open);
    if (!menu) return;
    event.preventDefault();
    menu.open = false;
    menu.querySelector('summary').focus();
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
  const manualMarker = button('手動標記', toggleManualMark, 'ssk-manual-marker');
  decorateControl(manualMarker, '☆', '手動標記');
  const groups = controls.map(([label, items]) => {
    const buttons = items.map(([name, icon, selector]) => {
      const control = button(name, () => activeZoom?.querySelector(selector)?.click());
      const caption = decorateControl(control, icon, name);
      proxies.push({control, caption, selector, name});
      return control;
    });
    if (label === '縮放') buttons.splice(1, 0, zoomStatus);
    if (label === '審閱') buttons.push(write, pin, manualMarker);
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
  function syncManualMarker(context = lightbox.context()) {
    const id = context?.screenId;
    const marked = manualMarks.has(id);
    manualMarker.hidden = !pageIds.has(id);
    manualMarker.disabled = manualMarksBusy || manualMarker.hidden;
    manualMarker.setAttribute('aria-pressed', String(marked));
    manualMarker.querySelector('.ssk-viewer-icon').textContent = marked ? '★' : '☆';
  }
  async function readManualMarks() {
    const response = await fetch('/' + manualMarksFile, {cache: 'no-store'});
    if (response.status === 404) return new Set();
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (!Array.isArray(data?.pages) || !data.pages.every(id => typeof id === 'string')) throw new Error();
    return new Set(data.pages);
  }
  async function toggleManualMark() {
    const id = lightbox.context()?.screenId;
    if (!pageIds.has(id) || manualMarksBusy) return;
    const mark = !manualMarks.has(id);
    manualMarksBusy = true;
    syncManualMarker();
    const save = async () => {
      const next = await readManualMarks();
      if (mark) next.add(id);
      else next.delete(id);
      const response = await fetch('/__app/write?path=' + manualMarksFile, {
        method: 'POST', headers: {'X-SSK-Token': window.SSK_APP.token}, body: JSON.stringify({pages: [...next]})
      });
      if (!response.ok) throw new Error();
      return next;
    };
    try {
      manualMarks = await (navigator.locks ? navigator.locks.request(manualMarksFile, save) : save());
      updateProgress();
      document.dispatchEvent(new CustomEvent('ssk-review-save', {
        detail: {text: mark ? `已標記 ${id} ★` : `已取消 ${id} 的手動標記。`}
      }));
    } catch {
      document.dispatchEvent(new CustomEvent('ssk-review-save', {
        detail: {text: '無法儲存手動標記。請再試一次。', error: true}
      }));
    } finally {
      manualMarksBusy = false;
      syncManualMarker();
    }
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
    syncManualMarker(context);
    // 保留狀態列原本的 hidden，按鈕在其它檢視由 App 工具列隱藏。
    statePicker.classList.toggle('ssk-viewer-state-inactive', !illustration);
    updateViewer(context);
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

  const notes = makeDialog('ssk-review-notes', '全案補充');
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
    const markerPages = {
      decision: () => openDecisions.flatMap(fill.reviewPages),
      confirmation: () => [
        ...(window.DOC_INVENTORY?.pendingPages || []),
        ...groups.ask.filter(item => item.index != null).flatMap(fill.reviewPages)
      ],
      conflict: () => openConflicts.flatMap(item => item.pages || []),
      manual: () => manualMarks
    };
    const activeMarkers = markerOptions.filter(({input}) => input.checked)
      .map(({kind, label}) => ({kind, label, pages: new Set(markerPages[kind]())}));
    pageLinks.forEach(link => {
      const matches = activeMarkers.filter(({pages}) => pages.has(link.dataset.screenId));
      if (matches.length) {
        link.dataset.sskMarker = matches.map(({kind}) => kind).join(' ');
        link.setAttribute('aria-description', matches.map(({label}) => label).join('、'));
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
  readManualMarks().then(marks => {
    manualMarks = marks;
    updateProgress();
  }).catch(() => {
    document.dispatchEvent(new CustomEvent('ssk-review-save', {
      detail: {text: '無法讀取手動標記。', error: true}
    }));
  }).finally(() => {
    manualMarksBusy = false;
    syncManualMarker();
  });
})();
