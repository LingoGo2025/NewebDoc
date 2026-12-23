// 設計者補充直接編輯：雙擊 index.html 就能用，不需要 Python。可以寫補充的地方：
//   燈箱「設計者補充」（含流程補充、選填類別與示意圖／手機版的位置）、首頁每一區的「本區設計者補充」、
//   App 的「全案補充」（整份文件與總覽），以及「文件工具」中的「決策清單」和「衝突檢查」。
// 存到專案的 assets/fill_pending.js（index.html 一開就會載入，看得到尚未處理的補充）；
// AI 執行 python3 scripts/fill_apply.py 併入規格「- 開發說明（設計者補充）：」並清空，再依補充修改內容。
// Chrome／Edge：第一次儲存選專案資料夾，之後記住（重新開啟時瀏覽器可能再問一次是否允許）。
// 其他瀏覽器：下載 fill_pending.js，放到專案的 assets/ 取代舊檔。尚未存進資料夾的內容先暫存在瀏覽器。
// 用「開啟設計文件」App（工具組 app/，window.SSK_APP）開啟時：直接寫入，不必選資料夾；並送心跳讓 App 知道網頁還開著。
(() => {
  const KEY = 'ssk-fill:' + location.pathname;
  const FILE = 'fill_pending.js';
  const PROPOSALS = 'ai_note_proposals.js';
  const AI_ORIGIN = '〔AI 代填〕';
  const HEAD = '// 由 index.html「設計者補充」編輯產生；AI 以 python3 scripts/fill_apply.py 併入規格後清空。請勿手動編輯。\n';
  const css = `
  .sskf-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:8px 0 0}
  .sskf-designer button:not(.ssk-record-action){font:inherit;font-size:13px;cursor:pointer;border:1px solid #bcd0c5;border-radius:8px;background:#fff;color:#22332d;padding:3px 10px}
  .sskf-designer button.primary:not(.ssk-record-action){background:#17694f;border-color:#17694f;color:#fff}
  .sskf-designer button.link{border:0;background:none;color:#17694f;padding:2px 4px;font-size:12px}
  .sskf-designer button.link.danger{color:#a33a2f}
  .sskf-badge{font-size:12px;padding:1px 8px;border-radius:999px;background:#fff1dc;color:#8a5a00;white-space:nowrap}
  .sskf-badge.warn{background:#fdeceb;color:#8d2b22}
  .sskf-badge.done{background:#e3f1e8;color:#17694f}
  .sskf-badge.skip{background:#eceff1;color:#56636a}
  .sskf-badge.ask{background:#fff1dc;color:#8a5a00}
  .sskf-badge.wait{background:#e8eef8;color:#2f4f86}
  .sskf-msg{font-size:12px;color:#5f7369}
  .sskf-msg.err{color:#8d2b22}
  ul.sskf-designer{list-style:none;margin:0;padding:0}
  .sskf-empty{color:#65776f;font-size:13px;line-height:1.7}
  .sskf-item{padding:8px 10px;border:1px solid #e1ebe5;border-radius:8px;background:#fff}
  .sskf-item+.sskf-item{margin-top:6px}
  .sskf-item.changed{border-color:#9db6e3;background:#f7f9fe}
  .sskf-item.deleted{background:#f6f6f6;color:#8a9590}
  .sskf-item.deleted .sskf-text{text-decoration:line-through}
  .sskf-row{display:flex;gap:8px;align-items:flex-start}
  .sskf-text{flex:1;min-width:0;white-space:pre-wrap;overflow-wrap:anywhere}
  .sskf-tools{display:flex;gap:2px;flex:none}
  .sskf-log{display:flex;flex-wrap:wrap;gap:6px;align-items:baseline;margin-top:4px;font-size:13px;color:#4c5f57;overflow-wrap:anywhere}
  .sskf-log span.date{font-size:12px;color:#8a9a93}
  .sskf-input{box-sizing:border-box;width:100%;min-height:56px;padding:6px 8px;border:1px solid #bcd0c5;border-radius:8px;font:14px/1.6 system-ui;color:#22332d;background:#fff;resize:vertical}
  .sskf-add{margin-top:10px}
  .sskf-category-field{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;margin:0 0 6px;font-size:13px;color:#4c5f57}
  .sskf-category-field select{max-width:100%;min-width:0;padding:4px 6px;border:1px solid #bcd0c5;border-radius:8px;background:#fff;color:#22332d;font:inherit}
  .sskf-badge.sskf-category{display:inline-block;margin-inline-end:6px;background:#e3f1e8;color:#17694f;white-space:normal;vertical-align:baseline}
  .sskf-pinbtn{border:1px solid #e8590c!important;color:#b8460a!important;background:#fff7f0!important;border-radius:8px;padding:4px 10px;font:inherit;font-size:13px;cursor:pointer}
  .sskf-pinbtn[aria-pressed=true]{background:#e8590c!important;color:#fff!important}
  .sskf-pinbar{display:flex;justify-content:flex-end;margin:0 0 6px}
  .sskf-pintag{border:0;border-radius:999px;background:#fff1e6;color:#b8460a;font-size:12px;font-weight:700;padding:1px 8px;margin-right:6px;cursor:pointer}
  .sskf-banner{position:fixed;left:50%;top:14px;transform:translateX(-50%);z-index:2147483000;background:#e8590c;color:#fff;border-radius:999px;padding:8px 18px;font:600 14px system-ui;box-shadow:0 6px 20px rgba(0,0,0,.25)}
  .sskf-pop{position:fixed;z-index:2147483001;width:320px;max-width:calc(100vw - 24px);background:#fff;border:1px solid #e8590c;border-radius:10px;padding:10px;box-shadow:0 10px 30px rgba(0,0,0,.3)}
  .sskf-pop .sskf-near{font-size:12px;color:#8a5a00;margin-bottom:6px}
  .sskf-picking, .sskf-picking *{cursor:crosshair!important}
  g[data-sskf-pin]{cursor:pointer}
  g[data-sskf-pin].flash circle{animation:sskf-flash .5s ease-in-out 4}
  @keyframes sskf-flash{50%{fill:#ffd43b}}
  .sskf-section{margin:4px 18px 16px;border:1px dashed #c9d8cf;border-radius:10px;background:#fbfdfc}
  .sskf-section>summary{cursor:pointer;padding:9px 14px;font-size:14px;font-weight:700;color:#2d4a3f}
  .sskf-section>div{padding:0 14px 12px}
  .sskf-sub{margin-top:10px;padding-top:10px;border-top:1px dashed #d6e2db}
  .sskf-sub h4{margin:0 0 6px;font-size:13px;color:#2d4a3f}
  .sskf-confirm{max-width:480px}
  .sskf-confirm p{white-space:pre-wrap;overflow-wrap:anywhere}
  .sskf-note-filters:not(.ssk-record-filters) button[aria-pressed=true]{font-weight:750;outline:2px solid var(--teal)}
  #lightbox-panel-decisions [hidden]{display:none!important}
  .sskf-pagedec{margin-top:12px;padding:10px 12px;border:1px solid #f0d9b5;border-radius:10px;background:#fffaf2}
  .sskf-pagedec h4{margin:0 0 6px;font-size:14px;color:#8a5a00}
  .sskf-pagedec li{display:flex;gap:8px;align-items:baseline;font-size:13px;margin:4px 0}
  .sskf-pagedec li span{flex:1}
  .sskf-overview{width:100%;border-collapse:collapse;font-size:14px;margin-top:8px}
  .sskf-overview td,.sskf-overview th{border-bottom:1px solid #e6ece8;padding:7px 8px;text-align:left;vertical-align:top}
  .sskf-overview button.link{font:inherit;font-size:14px;padding:0;border:0;background:none;color:#17694f;text-align:left;cursor:pointer;text-decoration:underline}
  .sskf-overview td:first-child{white-space:nowrap;color:#5f7369}
  .sskf-count{display:inline-flex;gap:4px;flex-wrap:wrap}
  .sskf-dlg-intro{margin:0 0 10px;color:#4c5f57;font-size:14px}
  .sskf-dec dl{display:grid;grid-template-columns:64px 1fr;gap:4px 10px;margin:6px 0 8px;font-size:14px}
  .sskf-dec dt{color:#6b7d75}
  .sskf-dec dd{margin:0}
  .sskf-dec.is-target{outline:3px solid #e8590c}`;
  const el = (tag, props = {}, kids = []) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
  document.head.appendChild(el('style', {textContent: css}));
  const now = () => new Date().toLocaleString('sv').slice(0, 16);
  const clean = t => String(t || '').split(/\s+/).join(' ').trim();
  const same = (a, b) => a.join('\n') === b.join('\n');

  // 目前的暫存：以專案資料夾的檔案為準；瀏覽器裡有較新、還沒寫進資料夾的內容時用瀏覽器的
  let data = Object.assign({updated: '', notes: {}}, window.FILL_PENDING || {});
  let proposals = window.AI_NOTE_PROPOSALS || {};
  let unsynced = false, storeOk = true;
  try {
    const local = JSON.parse(localStorage.getItem(KEY) || 'null');
    if (local && !local.synced && (local.data.updated || '') > (data.updated || '')) { data = local.data; unsynced = true; }
  } catch (e) { storeOk = false; }
  let handle = null, editing = null, message = ['', false, ''];

  const idb = mode => new Promise((resolve, reject) => {
    const req = indexedDB.open('ssk-fill', 1);
    req.onupgradeneeded = () => req.result.createObjectStore('handles');
    req.onsuccess = () => resolve(req.result.transaction('handles', mode).objectStore('handles'));
    req.onerror = () => reject(req.error);
  });
  if (window.showDirectoryPicker) idb('readonly').then(s => { const q = s.get(KEY); q.onsuccess = () => { handle = q.result || null; }; }).catch(() => {});

  function keepLocal() {
    if (!storeOk) return;
    try { localStorage.setItem(KEY, JSON.stringify({data, synced: !unsynced})); } catch (e) { storeOk = false; }
  }
  const body = () => HEAD + 'window.FILL_PENDING=' + JSON.stringify(data).replace(/</g, '\\u003c') + ';\n';
  async function pickFolder() {
    const dir = await showDirectoryPicker({id: 'ssk-fill', mode: 'readwrite'});
    try { await dir.getFileHandle('index.html'); await (await dir.getDirectoryHandle('assets')).getFileHandle('dev_notes.js'); }
    catch (e) { throw new Error('選錯資料夾了：請選這份文件的專案資料夾（裡面有 index.html 與 assets 的那一層）'); }
    handle = dir;
    idb('readwrite').then(s => s.put(dir, KEY)).catch(() => {});
  }
  const APP = window.SSK_APP;
  const itemSync = APP?.version >= 6;
  const sharedWarning = meta => meta?.external
    ? '這筆補充來自其他裝置（' + (meta.author || '協作者') + '）。下次上傳會將你的變更同步給其他成員。'
    : '';
  if (APP) {
    const ping = () => fetch('/__app/ping', {headers: {'X-SSK-Token': APP.token}}).catch(() => {});
    ping();
    setInterval(ping, 30000);
    addEventListener('pagehide', () => navigator.sendBeacon('/__app/bye?token=' + APP.token));
  }
  async function writeOut() {
    if (APP) {
      let r;
      const headers = {'X-SSK-Token': APP.token};
      if (itemSync) headers['X-SSK-Draft-Revision'] = 'draft:' + (data.collabRevision || '');
      try { r = await fetch('/__app/write?path=assets/' + FILE, {method: 'POST', headers, body: body()}); }
      catch (e) { throw new Error('連不到「開啟設計文件」：它可能已經結束，請重新雙擊開啟（內容已暫存在這個視窗，先不要關）'); }
      if (!r.ok) throw new Error(await r.text());
      unsynced = false;
      keepLocal();
      return '已存進專案資料夾。改完後跟 AI 說「處理設計者補充」。';
    }
    if (!window.showDirectoryPicker) {
      const a = el('a', {href: URL.createObjectURL(new Blob([body()], {type: 'text/javascript'})), download: FILE});
      document.body.append(a); a.click(); a.remove();
      return '已下載 ' + FILE + '：請把它放到專案的 assets 資料夾（取代舊檔），AI 才看得到。';
    }
    if (handle && (await handle.queryPermission({mode: 'readwrite'})) !== 'granted'
        && (await handle.requestPermission({mode: 'readwrite'})) !== 'granted') handle = null;
    if (!handle) await pickFolder();
    const w = await (await (await handle.getDirectoryHandle('assets')).getFileHandle(FILE, {create: true})).createWritable();
    await w.write(body());
    await w.close();
    unsynced = false;
    keepLocal();
    return '已存進專案資料夾。改完後跟 AI 說「處理設計者補充」。';
  }
  // ── 補充資料：頁面在 DEV_NOTES[頁面ID]，其他對象在 DEV_NOTES._designer[對象]（設計者補充.md，dev_notes.py 打包）
  const DN = () => window.DEV_NOTES || {};
  function source(key) {
    const d = DN();
    const s = (!key.startsWith('_') && d[key] && d[key].designer) ? d[key] : ((d._designer || {})[key] || {});
    return {designer: s.designer || [], designer_ai: s.designer_ai || [], title: s.title || ''};
  }
  const notesOf = key => (data.notes[key] ? data.notes[key].notes : source(key).designer).slice();
  // 位置（示意圖上的圖釘）寫在補充開頭：〔位置：電腦版 42.1%,63.0%｜靠近「立即申請」〕
  const PIN_RE = /^〔位置：(\S+) (\d+(?:\.\d+)?)%,(\d+(?:\.\d+)?)%(?:｜([^〕]*))?〕\s*/;
  const CATEGORY_RE = /^〔類別：([^〕]+)〕\s*/;
  const categoryPrefix = category => category ? '〔類別：' + clean(category).replaceAll('〕', '］') + '〕 ' : '';
  function noteParts(text) {
    const ai = text.startsWith(AI_ORIGIN);
    const content = ai ? text.slice(AI_ORIGIN.length).trimStart() : text;
    const m = PIN_RE.exec(content);
    const pin = m ? {view: m[1], x: +m[2], y: +m[3], near: m[4] || ''} : null;
    const afterPin = content.slice(m ? m[0].length : 0);
    const category = CATEGORY_RE.exec(afterPin);
    const body = afterPin.slice(category ? category[0].length : 0);
    return {pin, category: category ? category[1] : '', prefix: text.slice(0, text.length - body.length), body, ai};
  }
  const STATE_CLASS = {'已處理': 'done', '不處理': 'skip', '待確認': 'ask'};
  function noteEntries(key) {
    const src = source(key);
    const original = src.designer;
    const current = notesOf(key);
    const pend = data.notes[key];
    // 保留原序號才能辨認同文補充。舊暫存依原文逐條配對。
    const available = new Set(original.keys());
    const fromText = pend?.from?.length === current.length ? pend.from : current;
    const indexed = pend?.fromIndex?.length === current.length && same(pend.before || [], original);
    const from = fromText.map((text, index) => {
      const origin = indexed ? pend.fromIndex[index] : original.findIndex((t, i) => t === text && available.has(i));
      return available.delete(origin) ? origin : null;
    });
    let pinNo = 0;
    const items = current.map((text, index) => {
      const known = from[index] !== null && original[from[index]] === text;
      const part = noteParts(text);
      const log = known ? src.designer_ai[from[index]] || null : null;
      const meta = pend?.collab?.length === current.length ? pend.collab[index] : null;
      return {text, index, part, pinNo: part.pin ? ++pinNo : 0, known, log, meta, state: log && STATE_CLASS[log[0]] || 'wait'};
    });
    const removed = [...available].map(origin => ({text: original[origin], origin}));
    return {src, original, current, from, items, removed};
  }
  function status(key) {
    const {items, removed} = noteEntries(key);
    const out = {wait: 0, ask: 0, done: 0, skip: 0, removed: removed.length, total: items.length};
    items.forEach(item => out[item.state]++);
    out.wait += out.removed;
    return out;
  }

  // ── 存檔：寫進 assets/fill_pending.js；存完重畫所有補充區塊
  const widgets = new Map();   // ul → {key, opts}
  const hooks = new Set();     // 其他要跟著更新的畫面（徽章、圖釘、總覽）
  const includesTarget = (widget, id) => widget && (widget.key === id || widget.opts.flowTargets?.has(id));
  function refresh() {
    widgets.forEach((w, list) => { if (list.isConnected) render(w.key, list, w.opts); else widgets.delete(list); });
    hooks.forEach(f => { try { f(); } catch (e) { console.error(e); } });
    if (APP) document.dispatchEvent(new Event('ssk-review-update'));
  }
  let saveRevision = 0;
  let reloadRevision = 0;
  async function reloadReview() {
    const request = ++reloadRevision;
    const saved = saveRevision;
    const canReloadPending = !unsynced;
    async function read(file, name) {
      try {
        const response = await fetch('assets/' + file, {cache: 'no-store'});
        if (!response.ok) return null;
        const contents = await response.text();
        const assignment = new RegExp('^window\\.' + name + '=(.*);\\s*$', 'ms').exec(contents);
        return assignment ? JSON.parse(assignment[1]) : null;
      } catch {
        return null;
      }
    }
    const [notes, conflicts, pending, inventory, incomingProposals] = await Promise.all([
      read('dev_notes.js', 'DEV_NOTES'),
      read('conflicts.js', 'DOC_CONFLICTS'),
      read(FILE, 'FILL_PENDING'),
      read('inventory.js', 'DOC_INVENTORY'),
      read(PROPOSALS, 'AI_NOTE_PROPOSALS')
    ]);
    if (request !== reloadRevision) return;
    const notesChanged = notes && JSON.stringify(notes) !== JSON.stringify(window.DEV_NOTES);
    if (notesChanged) window.DEV_NOTES = notes;
    if (conflicts) window.DOC_CONFLICTS = conflicts;
    if (inventory) window.DOC_INVENTORY = inventory;
    const pendingChanged = pending?.notes && canReloadPending && !unsynced &&
      saved === saveRevision && JSON.stringify(pending) !== JSON.stringify(data);
    if (pendingChanged) {
      data = pending;
      window.FILL_PENDING = pending;
    }
    const proposalsChanged = incomingProposals && JSON.stringify(incomingProposals) !== JSON.stringify(proposals);
    if (proposalsChanged) proposals = incomingProposals;
    if (notesChanged || pendingChanged || proposalsChanged) {
      widgets.forEach(({key, opts}, list) => {
        if (!list.isConnected) widgets.delete(list);
        else if (!editing || !includesTarget({key, opts}, editing.id)) {
          const block = list.parentElement;
          const draft = block.querySelector('.sskf-add textarea');
          const select = block.querySelector('.sskf-add select');
          const selected = select?.value;
          const focused = document.activeElement;
          render(key, list, opts);
          const input = block.querySelector('.sskf-add textarea');
          const nextSelect = block.querySelector('.sskf-add select');
          if (nextSelect && selected) nextSelect.value = selected;
          if (select && select === focused) nextSelect?.focus({preventScroll: true});
          if (input && draft) {
            input.value = draft.value;
            if (draft === focused) {
              input.focus({preventScroll: true});
              input.setSelectionRange(draft.selectionStart, draft.selectionEnd);
            }
          }
        }
      });
    }
    document.dispatchEvent(new Event('ssk-review-update'));
  }
  async function persist(id, text) {
    saveRevision++;
    data.updated = now();
    unsynced = true;
    keepLocal();
    try { const done = await writeOut(); message = [(text ? text + '。' : '') + done, false, id]; }
    catch (e) { message = [e.name === 'AbortError' ? '還沒存進專案資料夾（已暫存在這個瀏覽器），之後按「存進專案資料夾」。' : '存檔失敗：' + e.message, true, id]; }
    refresh();
    if (APP) document.dispatchEvent(new CustomEvent('ssk-review-save', {
      detail: {text: message[1] ? message[0] : data.notes[id] ? '已儲存，待 AI 處理' : '已儲存', error: message[1]}
    }));
  }
  const stop = n => { ['keydown', 'keyup', 'pointerdown', 'wheel'].forEach(t => n.addEventListener(t, e => e.stopPropagation())); return n; };
  const button = (text, action, cls = '') => {
    const b = el('button', {type: 'button', textContent: text, className: cls});
    b.addEventListener('click', e => { e.stopPropagation(); e.preventDefault(); action(); });
    return b;
  };
  const input = (value, placeholder) => stop(el('textarea', {className: 'sskf-input', value, placeholder}));

  function confirmChange(text, action) {
    const message = el('p', {textContent: text});
    const cancel = button('取消', () => dialog.close());
    const accept = button('確認', () => { dialog.close(); action(); }, 'primary');
    const dialog = el('dialog', {className: 'ssk-record-dialog sskf-confirm sskf-designer'});
    dialog.setAttribute('aria-label', '確認修改補充');
    dialog.append(el('div', {className: 'ssk-record-dialog-body'}, [message, el('div', {className: 'sskf-bar'}, [cancel, accept])]));
    document.body.append(dialog);
    dialog.addEventListener('close', () => dialog.remove(), {once: true});
    dialog.showModal();
    cancel.focus();
  }

  function noteDialog(title, fields, submitLabel, submit) {
    const heading = el('h3', {id: 'ssk-note-dialog-title', textContent: title});
    const d = el('dialog', {className: 'ssk-record-dialog'});
    d.setAttribute('aria-labelledby', heading.id);
    const form = el('form', {className: 'ssk-record-dialog-body sskf-designer'}, [...fields,
      el('div', {className: 'ssk-record-dialog-footer'}, [
        button('取消', () => d.close(), 'ssk-record-action'),
        el('button', {type: 'submit', className: 'ssk-record-action primary', textContent: submitLabel})
      ])]);
    form.addEventListener('submit', event => {
      event.preventDefault();
      const body = form.querySelector('textarea');
      if (!clean(body.value)) return body.focus();
      d.close();
      submit(clean(body.value));
    });
    d.append(heading, form);
    document.body.append(d);
    d.addEventListener('close', () => d.remove(), {once: true});
    d.showModal();
    form.querySelector('textarea').focus();
  }

  function noteTableRow(item, record, reply) {
    const row = el('tr', {className: item.className});
    Object.assign(row.dataset, item.dataset);
    const cell = (name, node = '—') => el('td', {className: name}, [node]);
    row.append(cell('ssk-note-content', item.querySelector('.sskf-text')), cell('ssk-note-status', item.querySelector('.sskf-log')),
      cell('ssk-note-id', record), cell('ssk-note-response', reply), cell('ssk-note-actions', item.querySelector('.sskf-tools')));
    return row;
  }

  function filterNotes(list, replies) {
    const items = [...list.querySelectorAll('[data-sskf-note],[data-sskf-proposal]')];
    items.forEach(item => {
      item.hidden = replies ? item.dataset.reply !== 'true' : item.dataset.pending !== 'true';
    });
    const showReplies = replies || items.some(item => !item.hidden && item.dataset.reply === 'true');
    list.querySelectorAll('.ssk-note-id,.ssk-note-response').forEach(cell => { cell.hidden = !showReplies; });
    const tabs = list.previousElementSibling;
    const replied = items.filter(item => item.dataset.reply === 'true').length;
    const pending = items.filter(item => item.dataset.pending === 'true').length;
    tabs.querySelectorAll('button').forEach((b, i) => {
      b.textContent = i ? 'AI 已回覆 ' + replied : '處理中 ' + pending;
      b.setAttribute('aria-pressed', String(Boolean(i) === replies));
    });
    list.dataset.replies = String(replies);
    const empty = list.querySelector('.sskf-filter-empty');
    empty.hidden = items.some(item => !item.hidden);
    empty.firstElementChild.colSpan = showReplies ? 5 : 3;
    empty.firstElementChild.textContent = replies ? '目前沒有 AI 回覆。' : '目前沒有處理中的補充。';
  }

  function saveNotes(id, next, nextFrom, title, text, nextMeta = data.notes[id]?.collab || []) {
    const {designer: original, title: originalTitle} = source(id);
    const keep = next.map((t, i) => [clean(t), nextFrom[i], nextMeta[i] ||
      (itemSync && original[nextFrom[i]] !== clean(t) ? {id: crypto.randomUUID().replaceAll('-', '')} : null)])
      .filter(([t]) => t);
    const notes = keep.map(([t]) => t);
    if (same(notes, original) && !keep.some(([, , meta]) => meta?.id)) delete data.notes[id];
    else data.notes[id] = {
      before: original, notes, from: keep.map(([, origin]) => original[origin] ?? null),
      fromIndex: keep.map(([, origin]) => origin), collab: keep.map(([, , meta]) => meta),
      at: now(), revision: `${Date.now()}-${saveRevision}`, title: title || originalTitle
    };
    editing = null;
    return persist(id, text);
  }

  function addNote(id, value, title, message) {
    const {current, from} = noteEntries(id);
    saveNotes(id, [...current, value], [...from, null], title, message);
  }

  const flowCategory = title => '流程說明｜' + title;
  const categoryBadge = category => category ? [el('span', {className: 'sskf-badge sskf-category', textContent: category})] : [];
  const pendingProposals = key => (proposals[key] || []).filter(p => !data.proposalReviews?.[p.id]);

  async function reviewProposal(key, proposal, text) {
    if (APP) await reloadReview();
    data.proposalReviews ||= {};
    if (data.proposalReviews[proposal.id]) return;
    if (text == null) {
      data.proposalReviews[proposal.id] = '略過';
      await persist(key, '已略過這筆 AI 代填提案');
      return;
    }
    const {current, from} = noteEntries(key);
    data.proposalReviews[proposal.id] = '採用為補充';
    await saveNotes(key, [...current, AI_ORIGIN + ' ' + text], [...from, null], '', '已採用為設計者補充，待 AI 處理');
  }

  function proposalRow(key, proposal) {
    const review = () => noteDialog('審閱 AI 代填補充', [el('label', {className: 'sskf-category-field'},
      ['補充內容', input(proposal.text, '')])], '採用為補充', value => reviewProposal(key, proposal, value));
    const skip = () => confirmChange('略過這筆 AI 代填提案？', () => reviewProposal(key, proposal));
    const item = el('li', {className: 'sskf-item'}, [
      el('span', {className: 'sskf-text'}, [...categoryBadge('AI 代填'), proposal.text]),
      el('div', {className: 'sskf-log'}, [el('span', {className: 'sskf-badge ask', textContent: '待審閱'})]),
      el('div', {className: 'sskf-tools ssk-record-actions'}, [button('審閱', review, 'ssk-record-action'), button('略過', skip, 'ssk-record-action')])
    ]);
    item.dataset.sskfProposal = proposal.id;
    item.dataset.pending = 'true';
    return noteTableRow(item);
  }

  function renderEntries(id, flowTitle, title, rerender, table) {
    const {original, current, from, items: entries, removed: removedEntries} = noteEntries(id);
    const save = (next, nextFrom, text, meta) => saveNotes(id, next, nextFrom, title, text, meta);
    const fallbackCategory = flowTitle ? flowCategory(flowTitle) : '';
    const noteAction = (label, handler, style = '') => button(label, handler,
      (table ? 'ssk-record-action' : 'link') + ' ' + style);
    const items = entries.map(({text, index: i, part, pinNo, known, log, meta}) => {
      const li = el('li', {className: 'sskf-item'});
      li.dataset.sskfKey = id;
      li.dataset.sskfNote = String(i);
      li.dataset.reply = String(Boolean(log));
      li.dataset.pending = String(!log || log[0] === '待確認');
      if (!table && editing && editing.id === id && editing.index === i) {
        const answer = editing.answer;
        const box = input(answer ? '' : part.body, answer ? '寫下你的回答' : '');
        li.append(...(answer ? [el('div', {className: 'sskf-msg', textContent: '回答 AI 的問題：' + answer})] : []), box, el('div', {className: 'sskf-bar'}, [
          button(answer ? '送出回答' : '儲存', () => {
            if (!clean(box.value)) return box.focus();
            const next = current.slice();
            next[i] = answer ? text + '（回答：' + clean(box.value) + '）' : part.prefix + clean(box.value);
            save(next, from, answer ? '已送出回答' : '已修改');
          }, 'primary'),
          button('取消', () => { editing = null; rerender(); })]));
        setTimeout(() => box.focus(), 0);
        return li;
      }
      if (!known) li.classList.add('changed');
      const textNode = el('span', {className: 'sskf-text'}, [
        ...(part.ai ? categoryBadge('AI 代填') : []), ...categoryBadge(part.category || fallbackCategory),
        ...(meta?.external ? categoryBadge('來自 ' + (meta.author || '其他裝置')) : [])
      ]);
      if (part.pin) {
        textNode.append(button('📍' + pinNo + ' ' + part.pin.view.replace(/_/g, ' '), () => showPin(id, pinNo), 'sskf-pintag'));
        li.dataset.pin = String(pinNo);
      }
      textNode.append(part.body);
      const edit = (answer, confirmed = false) => {
        if (meta?.external && !confirmed) return confirmChange(sharedWarning(meta), () => edit(answer, true));
        if (!table) {
          editing = {id, index: i, answer};
          rerender();
          return;
        }
        const textarea = input(answer ? '' : part.body, answer ? '寫下你的回答' : '');
        noteDialog(answer ? '回答 AI' : '編輯補充', [
          ...(answer ? [el('p', {textContent: answer})] : []),
          el('label', {className: 'sskf-category-field'}, [answer ? '回答' : '補充內容', textarea])
        ], answer ? '送出回答' : '儲存變更', value => {
          const next = current.slice();
          next[i] = answer ? text + '（回答：' + value + '）' : part.prefix + value;
          save(next, from, answer ? '已送出回答' : '已修改');
        });
      };
      const tools = [noteAction('編輯', () => edit()),
        noteAction('刪除', () => {
          const warning = sharedWarning(meta);
          confirmChange(['刪除這條補充？', warning, part.body].filter(Boolean).join('\n\n'), () => {
            const next = current.slice(), nf = from.slice(), metadata = entries.map(entry => entry.meta);
            next.splice(i, 1);
            nf.splice(i, 1);
            metadata.splice(i, 1);
            if (meta?.id) (data.collabDeleted ||= {})['note:' + id + ':' + meta.id] = true;
            save(next, nf, '已刪除一條', metadata);
          });
        }, 'danger')];
      if (log && log[0] === '待確認') tools.unshift(noteAction('回答', () => edit(log[2]), 'sskf-answer'));
      li.append(el('div', {className: 'sskf-row'}, [textNode, el('span', {className: table ? 'sskf-tools ssk-record-actions' : 'sskf-tools'}, tools)]));
      const line = el('div', {className: 'sskf-log'});
      let record, reply;
      if (log) {
        line.append(el('span', {className: 'sskf-badge ' + (STATE_CLASS[log[0]] || ''), textContent: 'AI ' + log[0]}),
          el('span', {className: 'date', textContent: log[1]}));
        if (log[3] && APP) {
          record = button(log[3], () => document.dispatchEvent(new CustomEvent('ssk-ai-history', {detail: log[3]})), 'link');
          record.setAttribute('aria-label', '查看 AI 處理紀錄 ' + log[3]);
        } else if (log[3]) {
          record = el('span', {textContent: log[3]});
        }
        reply = el('span', {textContent: log[2]});
        if (!table) line.append(...(record ? [record, reply] : [reply]));
      }
      else if (known) line.append(el('span', {className: 'sskf-badge wait', textContent: '待 AI 處理'}));
      else if (from[i] !== null) line.append(el('span', {className: 'sskf-badge wait', textContent: '已修改，待 AI 處理'}), el('span', {className: 'date', textContent: '原：' + original[from[i]]}));
      else line.append(el('span', {className: 'sskf-badge wait', textContent: '新增，待 AI 處理'}));
      li.append(line);
      return table ? noteTableRow(li, record, reply) : li;
    });
    const removed = removedEntries.map(({text, origin}, i) => {
      const part = noteParts(text);
      const li = el('li', {className: 'sskf-item deleted'}, [
        el('div', {className: 'sskf-row'}, [el('span', {className: 'sskf-text'}, [
          ...(part.ai ? categoryBadge('AI 代填') : []), ...categoryBadge(part.category || fallbackCategory), part.body]),
          el('span', {className: table ? 'sskf-tools ssk-record-actions' : 'sskf-tools'}, [noteAction('復原', () => save([...current, text], [...from, origin], '已復原'))])]),
        el('div', {className: 'sskf-log'}, [el('span', {className: 'sskf-badge wait', textContent: '已刪除，待 AI 處理'})])]);
      li.dataset.sskfKey = id;
      li.dataset.sskfNote = String(current.length + i);
      li.dataset.pending = 'true';
      return table ? noteTableRow(li) : li;
    });
    return [...items, ...removed];
  }

  function lightboxCategoryField(flowTargets, {pinned = false} = {}) {
    const select = stop(el('select'));
    const fillOptions = () => {
      const selected = select.value;
      const options = [new Option('不分類', '')];
      document.querySelectorAll('#lightbox .lightbox-tab-button:not([hidden])').forEach(tab => {
        if (tab.id === 'lightbox-tab-designer') return;
        if (tab.id === 'lightbox-tab-flow' && flowTargets?.size && !pinned) {
          flowTargets.forEach((title, id) => options.push(new Option(flowCategory(title), id)));
        } else options.push(new Option(tab.textContent.trim(), tab.id));
      });
      select.replaceChildren(...options);
      if (options.some(option => option.value === selected)) select.value = selected;
    };
    fillOptions();
    queueMicrotask(fillOptions); // App 於燈箱狀態更新時顯示或隱藏「設計稿」。
    return el('label', {className: 'sskf-category-field'}, ['類別（選填）', select]);
  }

  // ── 一個補充清單：逐條新增、修改、刪除、回答 AI 的待確認
  function render(id, list, opts = {}) {
    const block = list.parentElement;
    [...block.children].filter(n => n.matches('.sskf-bar,.sskf-add,.sskf-note-filters,.ssk-record-header')).forEach(n => n.remove());
    list.classList.add('sskf-designer');
    const targets = [...new Set([id, ...(opts.flowTargets?.keys() || [])])];
    const flowTitle = key => opts.flowTargets?.get(key) || '';
    const items = targets.flatMap(key => renderEntries(key, flowTitle(key), flowTitle(key) || opts.title, () => render(id, list, opts), opts.table));
    if (opts.table) {
      const draftRows = pendingProposals(id).map(proposal => proposalRow(id, proposal));
      const columns = [['補充內容', 'ssk-note-content'], ['處理狀態', 'ssk-note-status'], ['AI 處理編號', 'ssk-note-id'],
        ['AI 回覆', 'ssk-note-response'], ['操作', 'ssk-note-actions']];
      const header = el('tr', {}, columns.map(([textContent, className]) => el('th', {textContent, className, scope: 'col'})));
      const empty = el('tr', {className: 'sskf-filter-empty'}, [el('td', {className: 'ssk-record-empty'})]);
      const table = el('table', {className: 'ssk-record-table ssk-note-table'}, [el('thead', {}, [header]), el('tbody', {}, [...draftRows, ...items, empty])]);
      table.setAttribute('aria-label', '設計者補充');
      list.replaceChildren(table);
      const actions = [button('新增補充', () => list.sskCompose(), 'ssk-record-action primary')];
      if (opts.pins && !APP) actions.unshift(button('在圖上標位置', startPin, 'ssk-record-action'));
      const section = el('div', {className: 'ssk-record-header'}, [
        el('h3', {textContent: '設計者補充'}), el('div', {className: 'ssk-record-actions'}, actions)]);
      const tabs = el('div', {className: 'sskf-note-filters ssk-record-actions ssk-record-filters'}, [
        button('處理中', () => filterNotes(list, false), 'ssk-record-action'),
        button('AI 已回覆', () => filterNotes(list, true), 'ssk-record-action')]);
      tabs.setAttribute('role', 'group');
      tabs.setAttribute('aria-label', '設計者補充狀態');
      list.before(section, tabs);
      filterNotes(list, list.dataset.replies === 'true');
    } else {
      list.replaceChildren(...items);
      if (!items.length) list.append(el('li', {className: 'sskf-empty', textContent: opts.empty || '尚無設計者補充：看著畫面把要改的地方寫下來，AI 處理後會在每條下面回報結果。'}));
    }
    let addWrap = null;
    if (opts.table) {
      list.sskCompose = (preferred = '') => {
        const field = lightboxCategoryField(opts.flowTargets);
        const select = field.querySelector('select');
        if (preferred) select.value = preferred;
        const body = input('', '寫下要補充的內容');
        noteDialog('新增補充', [field, el('label', {className: 'sskf-category-field'}, ['補充內容', body])], '儲存補充', value => {
          const key = flowTitle(select.value) ? select.value : id;
          const category = select.value ? select.selectedOptions[0].text : '';
          filterNotes(list, false);
          addNote(key, categoryPrefix(category) + value, flowTitle(key) || opts.title, '已新增一條');
        });
      };
    } else {
    const field = opts.flowTargets ? lightboxCategoryField(opts.flowTargets) : null;
    const select = field?.querySelector('select');
    const add = input('', opts.placeholder || '新增一條補充，例如：這裡的按鈕改成「下一步」；欄位順序改成先姓名再電話');
    const addBar = [button(opts.addLabel || '新增', () => {
      if (!clean(add.value)) return add.focus();
      const key = flowTitle(select?.value) ? select.value : id;
      const category = select?.value ? select.selectedOptions[0].text : '';
      addNote(key, categoryPrefix(category) + clean(add.value), flowTitle(key) || opts.title, opts.addDone || '已新增一條');
    }, 'primary')];
    if (opts.pins) addBar.push(button('📍 在圖上標位置再寫', () => startPin(), 'sskf-pinbtn'));
    const first = !APP && window.showDirectoryPicker && !handle ? '（第一次儲存會請你選這份文件的專案資料夾，之後會記住）' : '';
    addBar.push(el('span', {className: 'sskf-msg', textContent: first}));
    addWrap = el('div', {className: 'sskf-add sskf-designer'}, [...(field ? [field] : []), add, el('div', {className: 'sskf-bar'}, addBar)]);
    }
    const bar = el('div', {className: 'sskf-bar sskf-designer'});
    const pending = targets.filter(key => data.notes[key]);
    if (pending.length) bar.append(el('span', {className: 'sskf-badge', textContent: '有修改，跟 AI 說「處理設計者補充」'}));
    pending.forEach(key => {
      const target = flowTitle(key) ? '「' + flowTitle(key) + '」' : '這裡';
      bar.append(button('還原' + target + '的修改', () => {
        const metadata = data.notes[key]?.collab || [];
        const warning = metadata.some(meta => meta?.external)
          ? '\n這也會移除從其他裝置下載的補充，下次上傳將同步這些刪除。' : '';
        confirmChange('放棄' + target + '所有還沒交給 AI 的修改？' + warning, () => {
          for (const meta of metadata) {
            if (meta?.id) (data.collabDeleted ||= {})['note:' + key + ':' + meta.id] = true;
          }
          delete data.notes[key];
          persist(key, '已還原');
        });
      }));
    });
    if (unsynced) bar.append(el('span', {className: 'sskf-badge warn', textContent: '還沒存進專案資料夾'}),
      button('存進專案資料夾', () => { message = ['', false, id]; persist(id, ''); }));
    if (message[0] && targets.includes(message[2])) bar.append(el('span', {className: 'sskf-msg' + (message[1] ? ' err' : ''), textContent: message[0]}));
    if (addWrap) list.after(addWrap);
    if (bar.childNodes.length) (addWrap || list).after(bar);
  }
  // 在任一容器放一個補充清單（首頁各區、整份文件、決策回答、衝突回覆）
  function mount(key, host, opts = {}) {
    const list = el('ul');
    host.replaceChildren(...(opts.heading ? [el('h4', {textContent: opts.heading})] : []), list);
    widgets.set(list, {key, opts});
    render(key, list, opts);
    return list;
  }

  // ── 燈箱頁面：設計者補充、示意圖圖釘、本頁待確認決策
  let page = '';
  const $ = id => document.getElementById(id);
  function designer(id, list, flows) {
    stopPin();
    closePop();
    page = id && !/^API\d/.test(id) ? id : '';
    widgets.delete(list);
    pageDecisions(id);
    [...list.parentElement.children].filter(n => n.matches('.sskf-bar,.sskf-add,.sskf-note-filters,.ssk-record-header')).forEach(n => n.remove());
    list.classList.remove('sskf-designer');
    delete list.sskCompose;
    const flowTargets = new Map(flows.map(flow => ['流程:' + flow.key, flow.title]));
    const key = id || flowTargets.keys().next().value;
    if (!key) return;
    const opts = {pins: Boolean(page), flowTargets, table: true};
    if (list.dataset.page !== key) list.dataset.replies = 'false';
    list.dataset.page = key;
    widgets.set(list, {key, opts});
    render(key, list, opts);
    if (APP) reloadReview();
    setTimeout(drawPins, 0);
  }
  let refreshPageDecisions = null;
  function pageDecisions(id) {
    const panel = $('lightbox-panel-decisions');
    if (!panel) return;
    if (refreshPageDecisions) hooks.delete(refreshPageDecisions);
    panel.replaceChildren();
    const rows = id ? decisions().filter(r => decisionPages(r).includes(id)) : [];
    $('lightbox-tab-decisions').hidden = !rows.length;
    if (!rows.length) return;

    const labels = ['未決策', '已決策', 'AI 已處理'];
    let selected = 0;
    const filters = labels.map((label, index) => button(label, () => {
      selected = index;
      refreshPageDecisions();
    }));
    const tabs = el('div', {className: 'ssk-review-filters sskf-note-filters'}, filters);
    tabs.setAttribute('role', 'group');
    tabs.setAttribute('aria-label', '決策狀態');
    const cards = rows.map(row => decisionCard(row, true));
    const empty = el('p', {className: 'conflict-empty'});
    panel.append(tabs, el('ol', {className: 'conflict-list'}, cards), empty);
    refreshPageDecisions = () => {
      const counts = [0, 0, 0];
      rows.forEach((row, index) => {
        const st = status(row[0]);
        const group = st.done || st.skip ? 2 : row[5] === '待確認' && !st.total ? 0 : 1;
        counts[group]++;
        cards[index].hidden = selected !== group;
      });
      filters.forEach((filter, index) => {
        filter.textContent = labels[index] + ' ' + counts[index];
        filter.setAttribute('aria-pressed', String(selected === index));
      });
      empty.hidden = counts[selected] > 0;
      empty.textContent = '目前沒有「' + labels[selected] + '」的項目。';
    };
    hooks.add(refreshPageDecisions);
    refreshPageDecisions();
  }

  // 圖釘：在示意圖（或手機版、頁籤狀態）上點位置 → 寫補充；位置記在補充開頭，畫在 SVG 上
  let picking = null, banner = null, pop = null;
  function viewOf(stage) {
    if (stage.id === 'lightbox-mobile-stage') return '手機版';
    const btns = [...document.querySelectorAll('#lightbox-state-bar button')];
    const on = btns.findIndex(b => b.getAttribute('aria-pressed') === 'true');
    return on > 0 ? '電腦版・頁籤：' + btns[on].textContent.replace(/\s+/g, '_') : '電腦版';
  }
  function activeStage() {
    const mobile = $('lightbox-panel-mobile');
    return mobile && !mobile.hidden ? $('lightbox-mobile-stage') : $('lightbox-svg-stage');
  }
  function startPin() {
    const mobile = $('lightbox-panel-mobile');
    if (!(mobile && !mobile.hidden)) $('lightbox-tab-illustration').click();
    const stage = activeStage();
    if (!stage.querySelector('svg')) { alert('這一頁沒有可以標位置的示意圖。'); return; }
    stopPin();
    picking = {stage};
    stage.classList.add('sskf-picking');
    banner = el('div', {className: 'sskf-banner', textContent: '點圖上要補充的位置（按 Esc 取消）'});
    (APP ? $('lightbox').parentElement : document.body).append(banner);
    document.querySelectorAll('.sskf-pinbtn, [data-sskf-pin-control]').forEach(b => b.setAttribute('aria-pressed', 'true'));
  }
  function stopPin() {
    if (picking) picking.stage.classList.remove('sskf-picking');
    picking = null;
    if (banner) banner.remove();
    banner = null;
    document.querySelectorAll('.sskf-pinbtn, [data-sskf-pin-control]').forEach(b => b.setAttribute('aria-pressed', 'false'));
  }
  function closePop() { if (pop) pop.remove(); pop = null; }
  let downAt = null;
  document.addEventListener('pointerdown', e => { if (picking) downAt = [e.clientX, e.clientY]; }, true);
  document.addEventListener('click', e => {
    if (!picking) return;
    const svg = picking.stage.querySelector('svg');
    const r = picking.stage.getBoundingClientRect();
    if (!svg || e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) return;
    e.preventDefault();
    e.stopPropagation();
    if (downAt && Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]) > 6) return;   // 拖曳平移，不算點位置
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM().inverse());
    const vb = svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width ? svg.viewBox.baseVal : {x: 0, y: 0, width: svg.getBBox().width || 1, height: svg.getBBox().height || 1};
    const x = Math.min(100, Math.max(0, (p.x - vb.x) / vb.width * 100)).toFixed(1);
    const y = Math.min(100, Math.max(0, (p.y - vb.y) / vb.height * 100)).toFixed(1);
    let near = '', best = 70 / svg.getScreenCTM().a;   // 畫面上 70px 以內
    textBoxes(svg).forEach(box => {
      const d = distance(box, p.x, p.y);
      if (d < best) { best = d; near = box.text; }
    });
    const view = viewOf(picking.stage);
    stopPin();
    const prefix = '〔位置：' + view + ' ' + x + '%,' + y + '%' + (near ? '｜靠近「' + near + '」' : '') + '〕';
    closePop();
    const box = input('', '這個位置要怎麼改？');
    const field = lightboxCategoryField(null, {pinned: true});
    const select = field.querySelector('select');
    pop = stop(el('div', {className: 'sskf-pop'}, [el('div', {className: 'sskf-near', textContent: '📍 ' + view.replace(/_/g, ' ') + (near ? '｜靠近「' + near + '」' : '')}), field, box,
      el('div', {className: 'sskf-bar'}, [button('儲存', () => {
        if (!clean(box.value)) return box.focus();
        const category = select.value ? select.selectedOptions[0].text : '';
        closePop();
        addNote(page, prefix + ' ' + categoryPrefix(category) + clean(box.value), '', '已新增一條（含位置）');
      }, 'primary'), button('取消', closePop), button('重新選位置', () => { closePop(); startPin(); })])]));
    pop.style.left = Math.min(e.clientX + 12, innerWidth - 336) + 'px';
    pop.style.top = Math.max(8, Math.min(e.clientY + 12, innerHeight - 232)) + 'px';
    (APP ? $('lightbox').parentElement : document.body).append(pop);
    box.focus();
  }, true);
  window.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || !(picking || pop)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    stopPin();
    closePop();
  }, true);
  const NS = 'http://www.w3.org/2000/svg';
  // 示意圖本身的文字與範圍（SVG 座標），不含燈箱疊上去的標示。圖還沒顯示時量不到，回傳空陣列
  function textBoxes(svg) {
    const m = svg.getScreenCTM();
    if (!m || !m.a) return [];
    return [...svg.querySelectorAll('text')].filter(t => !t.closest('[data-sskf-pin],[data-note-overlay],[data-link-overlay]')).map(t => {
      const b = t.getBoundingClientRect();
      return {text: clean(t.textContent).slice(0, 24).replace(/[〕「」]/g, ''), width: b.width,
        left: (b.left - m.e) / m.a, right: (b.right - m.e) / m.a, top: (b.top - m.f) / m.d, bottom: (b.bottom - m.f) / m.d};
    }).filter(box => box.width && box.text);
  }
  const distance = (box, x, y) => Math.hypot(Math.max(box.left - x, 0, x - box.right), Math.max(box.top - y, 0, y - box.bottom));
  // 畫面改版後，圖釘旁邊已經不是當初靠近的文字。沒有記靠近文字，或只記到數字（可能是旁邊圖釘的編號）時無法判斷，照常顯示
  function pinMoved(boxes, near, x, y, slack) {
    const text = (/^靠近「(.*)」$/.exec(near) || [])[1];
    if (!text || /^\d{1,2}$/.test(text) || !boxes.length) return false;
    const limit = Math.min(...boxes.map(box => distance(box, x, y))) + slack;   // 不同電腦的字型寬度略有差異
    return !boxes.some(box => box.text === text && distance(box, x, y) <= limit);
  }
  function drawPins() {
    [$('lightbox-svg-stage'), $('lightbox-mobile-stage')].forEach(stage => {
      const svg = stage && stage.querySelector('svg');
      if (!svg) return;
      svg.querySelectorAll('[data-sskf-pin]').forEach(n => n.remove());
      if (!page) return;
      const view = viewOf(stage);
      const vb = svg.viewBox && svg.viewBox.baseVal && svg.viewBox.baseVal.width ? svg.viewBox.baseVal : null;
      if (!vb) return;
      const r = Math.max(vb.width / 80, 9);
      const pins = noteEntries(page).items.filter(item => item.pinNo && item.part.pin.view === view);
      const finished = item => item.state === 'done' || item.state === 'skip';
      const boxes = pins.some(finished) ? textBoxes(svg) : [];
      svg.sskfMoved = new Set();
      svg.sskfUnmeasured = pins.some(finished) && !boxes.length;
      pins.forEach(item => {
        const {part, pinNo: n} = item;
        const cx = vb.x + part.pin.x / 100 * vb.width, cy = vb.y + part.pin.y / 100 * vb.height;
        // 處理完的補充，原本的位置改版後不在了就不畫，避免指到別的元件；還沒處理完的一律保留
        if (finished(item) && pinMoved(boxes, part.pin.near, cx, cy, r)) { svg.sskfMoved.add(n); return; }
        const g = document.createElementNS(NS, 'g');
        g.setAttribute('data-sskf-pin', String(n));
        const c = document.createElementNS(NS, 'circle');
        Object.entries({cx, cy, r, fill: '#e8590c', stroke: '#fff', 'stroke-width': r / 5}).forEach(([k, v]) => c.setAttribute(k, v));
        const tx = document.createElementNS(NS, 'text');
        Object.entries({x: cx, y: cy + r * 0.38, 'text-anchor': 'middle', 'font-size': r * 1.1, 'font-weight': 700, fill: '#fff'}).forEach(([k, v]) => tx.setAttribute(k, v));
        tx.textContent = String(n);
        const title = document.createElementNS(NS, 'title');
        title.textContent = '補充 ' + n + '：' + part.body;
        g.append(title, c, tx);
        const num = n;
        g.addEventListener('pointerdown', e => e.stopPropagation());
        g.addEventListener('click', e => {
          if (picking) return;
          e.stopPropagation();
          $('lightbox-tab-designer').click();
          const list = $('lightbox-devnotes-designer');
          const row = list.querySelector('[data-pin="' + num + '"]');
          if (row) {
            if (row.hidden) filterNotes(list, row.dataset.reply === 'true');
            row.scrollIntoView({block: 'center', behavior: 'smooth'});
            row.animate([{background: '#fff1e6'}, {background: '#fff'}], {duration: 1600});
          }
        });
        svg.append(g);
      });
    });
  }
  let noticeBar = null;   // 和標位置的提示分開：切換頁籤會收掉標位置的提示
  function notice(text) {
    if (noticeBar) noticeBar.remove();
    const bar = noticeBar = el('div', {className: 'sskf-banner', textContent: text});
    bar.setAttribute('role', 'status');
    (APP ? $('lightbox').parentElement : document.body).append(bar);
    setTimeout(() => bar.remove(), 5000);
  }
  function showPin(id, n) {
    const t = notesOf(id).filter(x => noteParts(x).pin)[n - 1];
    if (!t) return;
    const view = noteParts(t).pin.view;
    if (view === '手機版') $('lightbox-tab-mobile').click();
    else {
      $('lightbox-tab-illustration').click();
      const label = view.startsWith('電腦版・頁籤：') ? view.slice(7) : '';
      const btns = [...document.querySelectorAll('#lightbox-state-bar button')];
      const want = label ? btns.find(b => b.textContent.replace(/\s+/g, '_') === label) : btns[0];
      if (want && want.getAttribute('aria-pressed') !== 'true') want.click();
    }
    let tries = 0;
    const find = () => {
      if (page !== id || $('lightbox').getAttribute('aria-hidden') === 'true') return;
      const g = document.querySelector('#lightbox-svg-stage [data-sskf-pin="' + n + '"], #lightbox-mobile-stage [data-sskf-pin="' + n + '"]');
      if (!g) {
        const svg = $(view === '手機版' ? 'lightbox-mobile-stage' : 'lightbox-svg-stage').querySelector('svg');
        if (svg?.sskfMoved?.has(n)) return notice('這條補充已處理完，畫面改版後原本的位置不在了，圖上不再標示');
        if (++tries < 20) setTimeout(find, 150);
        return;
      }
      g.scrollIntoView({block: 'center', inline: 'center', behavior: 'smooth'});
      g.classList.remove('flash'); void g.getBoundingClientRect(); g.classList.add('flash');
    };
    find();
  }
  hooks.add(drawPins);
  function setupLightbox() {
    [$('lightbox-svg-stage'), $('lightbox-mobile-stage')].forEach(stage => {
      if (!stage) return;
      new MutationObserver(() => setTimeout(drawPins, 0)).observe(stage, {childList: true});
      // 圖還沒顯示時量不到文字位置（例如手機版頁籤），顯示出來後再畫一次
      new ResizeObserver(() => { if (stage.querySelector('svg')?.sskfUnmeasured) drawPins(); }).observe(stage);
    });
    const tb = $('lightbox-toolbar-illustration');
    if (tb) tb.append(button('📍 標位置寫補充', startPin, 'sskf-pinbtn'));
    const mp = $('lightbox-panel-mobile');
    if (mp) mp.prepend(el('div', {className: 'sskf-pinbar'}, [button('📍 標位置寫補充', startPin, 'sskf-pinbtn')]));
  }

  // ── 決策清單（規格 D 表，dev_notes.js 的 _decisions：編號、事項、類別、選項、影響、狀態、決定）
  const decisions = () => DN()._decisions || [];
  let decDialog = null, allDialog = null;
  const sectionDialogs = new Map();
  function dialog(title, headingId) {
    const d = el('dialog', {className: 'inventory-dialog'});
    const meta = el('p');
    const body = el('div', {className: 'inventory-body'});
    const heading = el('h2', {id: headingId, textContent: title});
    d.setAttribute('aria-labelledby', heading.id);
    const close = button('×', () => d.close(), 'lightbox-close');
    close.setAttribute('aria-label', '關閉');
    d.append(el('div', {className: 'inventory-head'}, [el('div', {}, [heading, meta]), close]), body);
    d.addEventListener('click', e => { if (e.target === d) d.close(); });
    d.addEventListener('close', () => {
      if (!document.querySelector('dialog[open]')) document.documentElement.classList.remove('inventory-lock');
    });
    document.body.append(d);
    return {d, meta, body, show() { document.documentElement.classList.add('inventory-lock'); if (!d.open) d.showModal(); }};
  }
  function decisionCard(r, inline = false) {
      const li = el('li', {className: 'conflict-item sskf-dec'});
      li.dataset.dec = r[0];
      const dl = el('dl');
      [['類別', r[2]], ['選項', r[3]], ['影響', r[4]], ['決定', r[5] !== '待確認' ? r[5] + '：' + (r[6] || '') : '']].forEach(([k, v]) => { if (v) dl.append(el('dt', {textContent: k}), el('dd', {textContent: v})); });
      li.append(el('h4', {}, [el('span', {className: 'cid', textContent: r[0]}), r[1]]), dl);
      if (inline || r[5] === '待確認' || source(r[0]).designer.length || data.notes[r[0]]) {
        const host = el('div', {className: 'sskf-sub'});
        li.append(host);
        mount(r[0], host, {heading: '你的回答', title: r[1].slice(0, 40), addLabel: '送出回答', addDone: '已送出回答', empty: '還沒回答。',
          placeholder: '寫下你的決定，例如：選 A，每月 5 日扣款；或「先不做，下一期再說」'});
      }
      return li;
  }
  function renderDecisions(target) {
    const {meta, body} = decDialog;
    const rows = decisions();
    const open = rows.filter(r => r[5] === '待確認');
    meta.textContent = `待確認 ${open.length} 項｜共 ${rows.length} 項（規格「尚待確認的產品／介接事項」）`;
    body.replaceChildren(el('p', {className: 'sskf-dlg-intro', textContent: '直接在每一題下面寫你的決定（可以只寫方向，AI 會整理）。存好後跟 AI 說「處理設計者補充」：AI 會回填決策清單、依決定修改相關頁面，並在你的回答下面回報結果。'}));
    if (!rows.length) { body.append(el('p', {className: 'conflict-empty', textContent: '規格還沒有決策清單。'})); return; }
    body.append(el('ol', {className: 'conflict-list'}, open.map(row => decisionCard(row))));
    const closed = rows.filter(r => r[5] !== '待確認');
    if (closed.length) body.append(el('details', {className: 'conflict-closed'}, [el('summary', {textContent: `已決定 ${closed.length} 項`}), el('ol', {className: 'conflict-list'}, closed.map(row => decisionCard(row)))]));
    if (target) {
      const li = body.querySelector('[data-dec="' + target + '"]');
      if (li) {
        const det = li.closest('details');
        if (det) det.open = true;
        li.classList.add('is-target');
        return li;
      }
    }
  }
  function openDecisions(target) {
    if (!decDialog) decDialog = dialog(APP ? '決策清單' : '待確認決策', 'sskf-decisions');
    const li = renderDecisions(target);
    decDialog.show();
    if (li) li.scrollIntoView({block: 'nearest'});
    return li;
  }

  // ── 整份文件的補充與全部補充總覽
  const sectionName = id => { const s = document.querySelector('details.mapfold#' + CSS.escape(id) + ' > summary'); return s ? s.textContent.replace(/^\d+/, '').split('｜')[0].trim() : id; };
  function flows() { try { return JSON.parse(($('sequence-flow-data') || {}).textContent || '[]'); } catch (e) { return []; } }
  function label(key) {
    if (key === '全站') return ['整份文件', '全站'];
    if (key.startsWith('流程:')) { const f = flows().find(x => x.key === key.slice(3)); return [f ? f.title : key.slice(3), '流程']; }
    if (key.startsWith('區塊:')) return [sectionName(key.slice(3)), '首頁區塊'];
    if (key.startsWith('衝突:')) { const c = ((window.DOC_CONFLICTS || {}).items || []).find(x => x.id === key.slice(3)); return [key.slice(3) + ' ' + (c ? c.title : ''), '衝突回覆']; }
    if (/^D-\d+$/.test(key)) { const r = decisions().find(x => x[0] === key); return [key + ' ' + (r ? r[1] : ''), '決策回答']; }
    const a = pageLink(key);
    return [(a && a.dataset.title) || key, '頁面'];
  }
  function openTarget(key, {index, pinNo, answer, compose, trigger, siteComposer, categoryTab} = {}) {
    let host;
    if (key === '全站') {
      if (!siteComposer) openAll();
      host = siteComposer || allDialog.body.querySelector('.sskf-all-compose');
    } else if (/^D-\d+$/.test(key)) {
      host = openDecisions(key);
    } else if (key.startsWith('衝突:')) {
      host = window.sskOpenConflict(key.slice(3));
    } else if (key.startsWith('區塊:')) {
      const det = $(key.slice(3));
      if (!det) return;
      if (det.id === 'sitemap' || det.hasAttribute('data-ssk-home-hidden')) {
        if (!sectionDialogs.has(key)) {
          const title = sectionName(det.id);
          const sectionDialog = dialog(title + '的補充', 'sskf-section-' + det.id);
          mount(key, sectionDialog.body, {title});
          sectionDialogs.set(key, sectionDialog);
        }
        const sectionDialog = sectionDialogs.get(key);
        sectionDialog.show();
        host = sectionDialog.body;
      } else {
        if (window.sskLightbox.context()) window.sskLightbox.dismiss();
        det.open = true;
        host = det.querySelector(':scope > .sskf-section');
        if (host) {
          host.open = true;
          mountSection(host);
        }
      }
    } else {
      const lightbox = window.sskLightbox;
      const ctx = lightbox.context();
      const list = $('lightbox-devnotes-designer');
      const options = {tab: 'lightbox-panel-designer', trigger};
      if (ctx && includesTarget(widgets.get(list), key)) {
        if (!pinNo) $('lightbox-tab-designer').click();
      } else if (key.startsWith('流程:')) {
        if (!lightbox.openFlow(key.slice(3), options)) return;
      } else if (!lightbox.openPage(key, options)) return;
      if (pinNo) return showPin(key, pinNo);
      if (compose && list.sskCompose) {
        const category = key.startsWith('流程:') ? key : categoryTab?.replace(/^lightbox-panel-/, 'lightbox-tab-');
        return list.sskCompose(category);
      }
      host = list.parentElement;
      const category = compose && host.querySelector('.sskf-add select');
      if (category && key.startsWith('流程:')) category.value = key;
    }
    if (!host) return;
    const item = index == null ? null : host.querySelector(`[data-sskf-key="${CSS.escape(key)}"][data-sskf-note="${index}"]`);
    if (item?.hidden) {
      const filterable = item.closest('#lightbox-devnotes-designer');
      if (filterable) filterNotes(filterable, item.dataset.reply === 'true');
    }
    if (item && answer) {
      const reply = item.querySelector('.sskf-answer');
      if (reply) return reply.click();
    }
    const focus = (compose || answer) && host.querySelector('.sskf-add textarea');
    const target = focus || item || host;
    if (!focus) target.tabIndex = -1;
    target.focus({preventScroll: true});
    target.scrollIntoView({block: 'nearest'});
  }
  const pageLink = id => document.querySelector('[data-screen-id="' + CSS.escape(id) + '"][data-image]');
  function go(key) {
    allDialog.d.close();
    openTarget(key);
  }
  function allKeys() {
    const d = DN();
    const keys = new Set(Object.keys(data.notes));
    Object.keys(d).forEach(k => { if (!k.startsWith('_') && d[k] && (d[k].designer || []).length) keys.add(k); });
    Object.keys(d._designer || {}).forEach(k => keys.add(k));
    return [...keys];
  }
  function decisionPages(row) {
    const pages = [];
    for (const [, prefix, start, end = start] of (row[4] || '').matchAll(/\b([A-Z]+)(\d+)(?:\s*[-–～~]\s*(?:\1)?(\d+))?/g)) {
      for (let number = Number(start); number <= Number(end); number++) {
        pages.push(prefix + String(number).padStart(start.length, '0'));
      }
    }
    return pages;
  }
  function reviewPages(item) {
    switch (item.kind) {
      case '頁面': return [item.key];
      case '流程': return flows().find(flow => flow.key === item.key.slice(3))?.pages || [];
      case '決策':
      case '決策回答': {
        const row = decisions().find(row => row[0] === item.key);
        return row ? decisionPages(row) : [];
      }
      case '衝突回覆':
        return ((window.DOC_CONFLICTS || {}).items || []).find(conflict => conflict.id === item.key.slice(3))?.pages || [];
      default: return [];
    }
  }
  function reviewItems() {
    const rows = [];
    allKeys().forEach(key => {
      const [title, kind] = label(key);
      const fallbackCategory = kind === '流程' ? flowCategory(title) : '';
      const {items, removed} = noteEntries(key);
      items.forEach(({index, part, pinNo, log, state}) => rows.push({
        key, title, kind, index, pinNo, state, text: part.body, category: part.category || fallbackCategory,
        detail: log ? 'AI ' + log[0] + '：' + log[2] : '', record: log?.[3]
      }));
      removed.forEach(({text}, index) => {
        const part = noteParts(text);
        rows.push({key, title, kind, index: items.length + index, state: 'wait', text: part.body,
          category: part.category || fallbackCategory, detail: '已刪除'});
      });
    });
    decisions().filter(r => r[5] === '待確認' && !status(r[0]).total).forEach(r => {
      rows.push({key: r[0], title: r[0] + ' ' + r[1], kind: '決策', state: 'ask'});
    });
    ((window.DOC_CONFLICTS || {}).items || []).filter(c => c.status === '待確認' && !status('衝突:' + c.id).total).forEach(c => {
      rows.push({key: '衝突:' + c.id, title: c.id + ' ' + c.title, kind: '衝突', state: 'ask'});
    });
    return rows;
  }
  function totals() {
    const t = {wait: 0, ask: 0, done: 0, skip: 0};
    allKeys().forEach(k => { const s = status(k); ['wait', 'ask', 'done', 'skip'].forEach(x => { t[x] += s[x]; }); });
    return t;
  }
  function renderAll() {
    const {meta, body} = allDialog;
    const t = totals();
    meta.textContent = `待 AI 處理 ${t.wait}｜AI 待確認（等你回答）${t.ask}｜已處理 ${t.done}｜不處理 ${t.skip}`;
    const host = el('div', {className: 'sskf-all-compose'});
    body.replaceChildren(el('p', {className: 'sskf-dlg-intro', textContent: '整份文件的補充寫在這裡（例如全站用語統一、整體風格）。頁面與流程的補充寫在燈箱「設計者補充」，首頁每一區底下也可以寫。寫完跟 AI 說「處理設計者補充」。'}), host);
    mount('全站', host, {heading: '整份文件的補充', title: '整份文件', placeholder: '例如：全站按鈕用語統一成「下一步／上一步」；名詞說明少了「定期定額」'});
    const keys = allKeys().filter(k => k !== '全站').map(k => [k, status(k)]).filter(([, s]) => s.total || s.removed);
    body.append(el('h3', {className: 'inventory-group', textContent: '全部補充（' + keys.length + ' 處）'}));
    if (!keys.length) { body.append(el('p', {className: 'inventory-foot', textContent: '其他地方還沒有補充。'})); return; }
    keys.sort((a, b) => (b[1].ask * 100 + b[1].wait) - (a[1].ask * 100 + a[1].wait));
    const tb = el('tbody');
    keys.forEach(([k, s]) => {
      const [name, kind] = label(k);
      const chips = el('span', {className: 'sskf-count'});
      [['wait', '待 AI 處理'], ['ask', 'AI 待確認'], ['done', '已處理'], ['skip', '不處理']].forEach(([x, txt]) => {
        if (s[x]) chips.append(el('span', {className: 'sskf-badge ' + x, textContent: txt + ' ' + s[x]}));
      });
      tb.append(el('tr', {}, [el('td', {textContent: kind}), el('td', {}, [button(name, () => go(k), 'link')]), el('td', {}, [chips])]));
    });
    body.append(el('table', {className: 'sskf-overview'}, [el('thead', {}, [el('tr', {}, ['類型', '位置', '狀態'].map(x => el('th', {textContent: x})))]), tb]));
  }
  function openAll() {
    if (!allDialog) allDialog = dialog(APP ? '補充總覽' : '設計者補充', 'sskf-all');
    renderAll();
    allDialog.show();
  }
  hooks.add(() => {
    if (allDialog && allDialog.d.open) allDialog.meta.textContent = (() => { const t = totals(); return `待 AI 處理 ${t.wait}｜AI 待確認（等你回答）${t.ask}｜已處理 ${t.done}｜不處理 ${t.skip}`; })();
  });
  function mountSection(fold) {
    const det = fold.parentElement;
    const host = fold.lastElementChild;
    if (!host.firstChild) mount('區塊:' + det.id, host, {title: sectionName(det.id), placeholder: '這一區要補充或修改什麼？'});
  }
  function setupHome() {
    // 首頁每一區最後放「本區設計者補充」（有補充時展開）
    document.querySelectorAll('details.mapfold[id]:not(#sitemap)').forEach(det => {
      const key = '區塊:' + det.id;
      const fold = el('details', {className: 'sskf-section'});
      const sum = el('summary');
      const host = el('div');
      fold.append(sum, host);
      det.append(fold);
      const update = () => {
        const s = status(key);
        sum.textContent = '本區設計者補充' + (s.total ? '（' + s.total + ' 條' + (s.wait + s.ask ? '，' + (s.wait + s.ask) + ' 條待處理' : '') + '）' : '');
      };
      const ensure = () => { if (fold.open) mountSection(fold); };
      fold.addEventListener('toggle', ensure);
      if (status(key).total || data.notes[key]) { fold.open = true; ensure(); }
      update();
      hooks.add(update);
    });
  }
  // 衝突檢查每一項（index.html 衝突檢查燈箱呼叫）
  function conflictNotes(item, host) {
    host.className = 'sskf-sub';
    mount('衝突:' + item.id, host, {heading: '你的回覆', title: item.title || '', addLabel: '送出回覆', addDone: '已送出回覆', empty: '還沒回覆。',
      placeholder: '例如：照建議改／不是衝突，因為…／改成…'});
  }
  setupLightbox();
  setupHome();
  if (APP) $('lightbox-tab-designer').addEventListener('click', reloadReview);
  window.sskFill = {designer, mount, conflictNotes, reviewItems, reviewPages, reloadReview, openTarget, openAll, openDecisions, startPin,
    cancelPin() { stopPin(); closePop(); },
    hasNotes: key => Boolean(data.notes[key] || source(key).designer.length)};
  window.addEventListener('beforeunload', e => { if (editing || (unsynced && !storeOk)) e.preventDefault(); });
})();
