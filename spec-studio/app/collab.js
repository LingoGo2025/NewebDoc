(() => {
  if (!window.SSK_COLLAB) return;
  const create = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const setupJoinPackage = name => {
    screen('加入 ' + name);
    body.append(create('p', '填寫姓名後，App 會連線並取得專案的最新內容。'));
    const author = field('顯示姓名');
    const submit = button('加入並同步', async () => {
      if (!author.value.trim()) throw new Error('請填寫顯示姓名');
      const result = await transfer('加入並同步', 'join-package', {author:author.value.trim()});
      if (result.downloaded || result.items?.applied) messageDocument('ssk:refresh-document');
      await home();
      if (result.conflicts?.length || result.items?.conflicts?.length) showConflicts(result.conflicts, result.items?.conflicts);
      return ['已加入專案。', result.downloaded ? '更新了 ' + result.downloaded + ' 個檔案。' : '',
        result.items?.applied ? '收到 ' + result.items.applied + ' 筆補充或設計稿。' : '',
        result.itemsError ? '補充與設計稿還沒下載完，請再按一次「同步」。' : '',
        result.cleanup ? '' : '加入設定檔仍在本機，請移除 .ssk-collab/join-package.json。'].filter(Boolean).join('');
    }, true);
    author.onkeydown = event => {
      if (event.key === 'Enter' && !event.isComposing) submit.click();
    };
    nav.append(submit);
    author.focus();
  };
  const phase = {};
  const projectFrame = document.querySelector('.ssk-workspace-document');
  const projectOrigin = new URL(window.SSK_COLLAB.projectURL).origin;
  const messageDocument = message => projectFrame?.contentWindow?.postMessage(message, projectOrigin);
  const closeCollaboration = () => {
    if (phase.busy) return;
    if (!projectFrame) {
      location.assign(window.SSK_COLLAB.projectURL);
      return;
    }
    dialog.close();
    messageDocument('ssk:focus-collaboration-button');
  };
  const dialog = create('dialog', '', 'ssk-collab-dialog');
  dialog.setAttribute('aria-labelledby', 'ssk-collab-title');
  const heading = create('h2', '專案協作');
  heading.id = 'ssk-collab-title';
  const projectInfo = create('p', '', 'ssk-collab-project-info');
  const pageTitle = create('h3', '', 'ssk-collab-page-title');
  const status = create('p', '', 'ssk-collab-status');
  status.setAttribute('role', 'status');
  const body = create('div', '', 'ssk-collab-body');
  const nav = create('div', '', 'ssk-collab-nav');
  const close = create('button', '×', 'ssk-collab-close');
  close.type = 'button';
  close.setAttribute('aria-label', '關閉專案協作');
  close.onclick = closeCollaboration;
  const header = create('header');
  const titleBlock = create('div');
  titleBlock.append(heading, projectInfo);
  header.append(titleBlock, close);
  const tabList = create('div', '', 'ssk-collab-tabs');
  tabList.hidden = true;
  tabList.setAttribute('role', 'tablist');
  tabList.setAttribute('aria-label', '協作功能');
  const viewport = create('div', '', 'ssk-collab-viewport');
  const generalPanel = create('section');
  const content = create('div', '', 'ssk-collab-panel-content');
  content.append(pageTitle, status, body, nav);
  generalPanel.append(content);
  viewport.append(generalPanel);
  dialog.append(header, tabList, viewport);
  let activeTab = '';
  let tabRevision = 0;
  const tabs = [
    ['sync', '同步', () => syncTab()],
    ['history', '同步紀錄', () => syncLog().catch(error => tell(error.message, true))],
    ['export', '匯出', () => exportPackage()],
    ['settings', '設定', () => settings()]
  ].map(([id, label, render]) => {
    const tab = create('button', label);
    tab.type = 'button';
    tab.id = 'ssk-collab-tab-' + id;
    tab.setAttribute('role', 'tab');
    const panel = create('section');
    panel.id = 'ssk-collab-panel-' + id;
    panel.setAttribute('role', 'tabpanel');
    panel.setAttribute('aria-labelledby', tab.id);
    panel.hidden = true;
    tab.setAttribute('aria-controls', panel.id);
    tab.onclick = () => { if (!phase.busy) selectTab(id, true); };
    tabList.append(tab);
    viewport.append(panel);
    return {id, label, render, tab, panel};
  });
  tabList.addEventListener('keydown', event => {
    const index = tabs.findIndex(tab => tab.tab === event.target);
    if (index < 0 || phase.busy) return;
    const keys = {ArrowLeft: (index + tabs.length - 1) % tabs.length,
      ArrowRight: (index + 1) % tabs.length, Home: 0, End: tabs.length - 1};
    if (!(event.key in keys)) return;
    event.preventDefault();
    selectTab(tabs[keys[event.key]].id, true);
  });
  document.body.append(dialog);
  dialog.addEventListener('cancel', event => {
    event.preventDefault();
    closeCollaboration();
  });
  let state;
  const request = async (action, values = {}) => {
    const response = await fetch('/__app/collaboration', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-SSK-Token': window.SSK_COLLAB.token},
      body: JSON.stringify({action, ...values})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '協作操作失敗');
    return result;
  };
  const tell = (message, error = false) => {
    status.textContent = message;
    status.classList.toggle('error', error);
  };
  const perform = async operation => {
    if (phase.busy) return;
    phase.busy = true;
    dialog.setAttribute('aria-busy', 'true');
    close.disabled = true;
    for (const item of tabs) item.tab.disabled = true;
    tell('處理中，請稍候…');
    try {
      const message = await operation();
      tell(message || '');
    } catch (error) {
      tell(error.message, true);
    } finally {
      phase.busy = false;
      dialog.removeAttribute('aria-busy');
      close.disabled = false;
      for (const item of tabs) item.tab.disabled = false;
    }
  };
  const button = (label, action, primary = false) => {
    const node = create('button', label, primary ? 'ssk-collab-primary' : '');
    node.type = 'button';
    node.onclick = () => perform(action);
    return node;
  };
  const screen = title => {
    pageTitle.textContent = title;
    pageTitle.hidden = !title || tabs.some(item => item.id === activeTab && item.label === title);
    body.replaceChildren();
    nav.replaceChildren();
    viewport.scrollTop = 0;
  };
  const homeAction = () => nav.append(button('返回', home));
  function selectTab(id, focus = false) {
    activeTab = id;
    tabRevision++;
    const selected = tabs.find(item => item.id === id);
    tabList.hidden = !selected;
    generalPanel.hidden = !!selected;
    for (const item of tabs) {
      const current = item === selected;
      item.tab.setAttribute('aria-selected', String(current));
      item.tab.tabIndex = current ? 0 : -1;
      item.panel.hidden = !current;
    }
    (selected?.panel || generalPanel).append(content);
    if (!selected) return;
    tell('');
    selected.render();
    if (focus) selected.tab.focus({preventScroll:true});
  }
  async function transfer(title, action, values) {
    screen(title);
    tell('');
    const bar = create('progress', '', 'ssk-collab-progress');
    bar.setAttribute('aria-label', title + '進度');
    const stage = create('p', '準備中…', 'ssk-collab-stage');
    body.append(stage, bar);
    let active = true;
    let timer;
    const refresh = async () => {
      try {
        const response = await fetch('/__app/collab-progress', {method:'POST', headers:{'X-SSK-Token':window.SSK_COLLAB.token}});
        const progress = response.ok ? await response.json() : null;
        if (active && progress) {
          stage.textContent = progress.stage;
          if (progress.total > 0) {
            bar.max = progress.total;
            bar.value = progress.done;
          } else bar.removeAttribute('value');
        }
      } catch { /* An interrupted progress poll does not interrupt the transfer. */ }
      if (active) timer = setTimeout(refresh, 450);
    };
    const operation = request(action, values);
    refresh();
    try {
      return await operation;
    } catch (error) {
      bar.hidden = true;
      stage.hidden = true;
      homeAction();
      throw error;
    } finally {
      active = false;
      clearTimeout(timer);
    }
  }
  function syncTab() {
    screen('同步');
    const options = create('div', '', 'ssk-collab-upload-options');
    const choice = (label, description, action, primary) => {
      const control = button(label, action, primary);
      const detail = create('span', description);
      detail.id = 'ssk-sync-' + options.children.length;
      control.setAttribute('aria-label', label);
      control.setAttribute('aria-describedby', detail.id);
      control.append(detail);
      options.append(control);
    };
    if (state.openRound) {
      body.append(create('p', 'AI 處理輪次 ' + state.openRound + ' 還沒收尾。現在同步只會交換補充與設計稿，專案內容等 AI 收尾後再同步。'));
    }
    if (state.newProject && !state.version) {
      choice('建立第一版', '把目前的專案內容提供給成員。', firstVersion, true);
    } else {
      choice('同步', '取得其他成員的最新內容，並把你和 AI 改好的內容提供給所有人。', () => runSync(), true);
      choice('只取得更新', '更新這台電腦的內容，你的修改先不送出。', () => runSync({receive:true}));
    }
    body.append(options);
  }
  async function firstVersion() {
    const plan = await request('first-version');
    screen('建立第一版');
    const rows = plan.changes.filter(row => row.kind !== 'same');
    body.append(create('p', rows.length + ' 個檔案，共 ' + bytes(rows.reduce((size, row) => size + row.size, 0)) + '。內容會先加密再上傳。'));
    const list = create('ul', '', 'ssk-collab-list');
    for (const row of rows) {
      const item = create('li');
      item.append(create('span', row.path, 'ssk-collab-path'));
      list.append(item);
    }
    const files = create('details', '', 'ssk-collab-batch');
    files.append(create('summary', '查看檔案清單'), list);
    body.append(files);
    nav.append(button('加密並上傳', () => runSync(), true), connectionButton(), button('返回', home));
  }
  // 選過的處理方式留到全部同步完成，中途返回或重新整理清單時不必重選。
  const picks = new Map();
  async function runSync(values = {}) {
    const result = await transfer('同步', 'sync', values);
    const {download, items} = result;
    if (download.count || download.merged) messageDocument('ssk:refresh-document');
    else if (items.applied || items.settled) messageDocument('ssk:refresh-shared-items');
    await home();
    const waiting = download.conflicts.length + items.conflicts.length;
    const message = [
      result.stopped,
      waiting && !download.conflicts.length ? '有 ' + items.conflicts.length + ' 筆補充或設計稿兩邊都改過，請確認要保留的內容。' : '',
      download.count ? '更新了 ' + download.count + ' 個檔案。' : '',
      download.merged ? '自動合併了 ' + download.merged + ' 個檔案。' : '',
      items.applied ? '收到 ' + items.applied + ' 筆補充或設計稿變更。' : '',
      items.settled ? items.settled + ' 筆補充已由其他成員處理完。' : '',
      result.published ? '已把 ' + result.uploaded + ' 個檔案的修改提供給所有人。' : '',
      result.uploadedItems ? '已上傳 ' + result.uploadedItems + ' 筆補充或設計稿變更。' : '',
      download.warning,
      result.historyError ? '同步紀錄會在下次同步時補上。' : ''
    ].filter(Boolean).join('');
    if (waiting) {
      showConflicts(download.conflicts, items.conflicts);
      return message;
    }
    picks.clear();
    if (result.stopped) throw new Error(message);
    return message || (values.receive ? '已經是最新內容。' : '同步完成，沒有新的變更。');
  }
  const imagePreview = (title, action, values) => {
    const preview = button('預覽' + title, async () => {
      const result = await request(action, values);
      if (!/^image\/(png|svg\+xml|jpeg|webp|gif)$/.test(result.mime)) throw new Error('不支援的圖片格式');
      const image = create('img', '', 'ssk-collab-item-image');
      image.alt = title;
      image.src = 'data:' + result.mime + ';base64,' + result.data;
      preview.replaceWith(image);
    });
    return preview;
  };
  function showConflicts(files = [], items = []) {
    screen('確認兩邊都改過的內容');
    body.append(create('p', '下面的內容，你和其他成員都改過。請選擇要保留哪一邊；還沒選的會保留在這台電腦，之後同步時再確認。'));
    const selects = [];
    const conflict = (title, note, panes, key, options) => {
      const item = create('section', '', 'ssk-collab-batch');
      item.append(create('h4', title));
      if (note) item.append(create('p', note));
      if (panes.length) {
        const compare = create('div', '', 'ssk-collab-diff');
        for (const [name, text, extra] of panes) {
          const panel = create('section');
          panel.append(create('h4', name));
          if (text) panel.append(create('pre', text));
          if (extra) panel.append(extra);
          compare.append(panel);
        }
        item.append(compare);
      }
      const select = create('select');
      select.setAttribute('aria-label', title + ' 的處理方式');
      for (const [value, label] of [['', '稍後決定'], ...options]) {
        const option = create('option', label);
        option.value = value;
        select.append(option);
      }
      select.value = picks.get(key) || '';
      select.onchange = () => picks.set(key, select.value);
      item.append(select);
      body.append(item);
      selects.push([select, key]);
    };
    const decisions = new Map(), merges = new Map();
    for (const file of files) {
      const id = pageOf(file.path);
      const category = detailCategory(file);
      const title = id ? pageName(id) + ' · ' + category : category === '專案資料' ? file.path : category;
      for (const chunk of file.chunks) {
        merges.set(chunk.id, file.path);
        if (file.kind === 'text') {
          conflict([title, chunk.label].filter(Boolean).join(' · '), '',
            [['本機', chunk.here || '（已刪除）'], ['線上', chunk.there || '（已刪除）']], chunk.id,
            [['local', '用本機的'], ['cloud', '用線上的'], ...(chunk.both ? [['both', '兩段都保留']] : [])]);
        } else if (file.kind === 'deleted-here') {
          conflict(title, '你刪除了這個檔案，其他成員修改了它。', [], chunk.id, [['local', '維持刪除'], ['cloud', '保留線上的檔案']]);
        } else if (file.kind === 'deleted-there') {
          conflict(title, '其他成員刪除了這個檔案，你修改了它。', [], chunk.id, [['local', '保留本機的檔案'], ['cloud', '同意刪除']]);
        } else if (/\.(svg|png|jpe?g|webp|gif)$/i.test(file.path)) {
          conflict(title, '圖檔要整張選擇。', [
            ['本機', '', imagePreview('本機圖檔', 'preview-file', {path:file.path, kind:'local'})],
            ['線上', '', imagePreview('線上圖檔', 'preview-file', {path:file.path, kind:'remote'})]
          ], chunk.id, [['local', '用本機的'], ['cloud', '用線上的']]);
        } else {
          conflict(title, '這個檔案沒有可比對的共同版本，要整份選擇。', [['線上', '', button('另存線上版供比對', async () =>
            '已另存：' + (await request('remote-copy', {path:file.path})).path)]], chunk.id, [['local', '用本機的'], ['cloud', '用線上的']]);
        }
      }
    }
    for (const row of items) {
      const key = row.key + '\n' + row.revision + '\n' + row.local;
      decisions.set(key, row);
      const image = (side, stamp) => imagePreview(side === 'local' ? '本機設計稿' : '線上設計稿', 'preview-item-image', {id:row.key, stamp, kind:side});
      conflict(pageName(row.page) + ' · ' + (row.kind === 'design' ? '設計稿' : '設計者補充') + (row.author ? ' · ' + row.author : ''), '', [
        ['本機', row.here || '（已刪除）', row.localImage && image('local', row.local)],
        ['線上', row.remove ? '（已刪除）' : row.there, row.remoteImage && image('remote', row.revision)]
      ], key, [['local', '用本機的'], ['cloud', row.remove ? '同意刪除' : '用線上的']]);
    }
    const all = (label, value) => {
      const control = create('button', label);
      control.type = 'button';
      control.onclick = () => { for (const [select, key] of selects) { select.value = value; picks.set(key, value); } };
      return control;
    };
    nav.append(button('套用並同步', () => {
      const chosen = selects.map(([, key]) => [key, picks.get(key)]).filter(([, use]) => use);
      if (!chosen.length) throw new Error('請先選擇至少一項要保留的內容。');
      return runSync({
        merges: chosen.filter(([key]) => merges.has(key)).map(([key, use]) => ({path:merges.get(key), id:key, use})),
        decisions: chosen.filter(([key]) => decisions.has(key)).map(([key, use]) => {
          const row = decisions.get(key);
          return {key:row.key, revision:row.revision, local:row.local, apply:use === 'cloud'};
        })
      });
    }, true));
    if (selects.length > 1) nav.append(all('全部用本機的', 'local'), all('全部用線上的', 'cloud'));
    nav.append(button('稍後處理', syncTab));
  }
  function exportPackage() {
    screen('匯出');
    if (!state.version) {
      body.append(create('p', '請先同步第一版。'));
      return;
    }
    body.append(create('p', '匯出會先同步一次，再把最新的專案內容、本機工具、Skill 及 Mac／Windows App 打包。'));
    body.append(create('p', '加入包內含共用憑證，請只交給有權存取的專案成員。'));
    nav.append(button('同步後匯出', async () => {
      const result = await transfer('匯出加入包', 'export-package');
      screen('加入包已匯出');
      body.append(create('p', '已存到「下載項目」。'));
      copyable(result.path);
      homeAction();
    }, true));
  }
  const bytes = size => size >= 1048576 ? (size / 1048576).toFixed(1) + ' MiB' : Math.ceil(size / 1024) + ' KiB';
  const field = (label, type = 'text', value = '') => {
    const wrap = create('label', label, 'ssk-collab-field');
    const control = create(type === 'textarea' ? 'textarea' : 'input');
    if (type !== 'textarea') control.type = type;
    control.autocomplete = 'off';
    control.value = value;
    wrap.append(control);
    body.append(wrap);
    return control;
  };
  const copyable = value => {
    const output = field('可複製的內容', 'textarea', value);
    output.readOnly = true;
    nav.append(button('複製', async () => {
      output.focus();
      output.select();
      if (navigator.clipboard?.writeText) {
        try {
          await navigator.clipboard.writeText(value);
          return '已複製';
        } catch { /* 由桌面 WebView 提供傳統複製操作。 */ }
      }
      return document.execCommand('copy') ? '已複製' : '內容已選取，請使用系統複製快捷鍵';
    }));
  };
  const connectionButton = (credentials = () => ({})) => button('測試 GitHub 連線', async () => {
    await request('test-connection', credentials());
    return 'GitHub 連線測試通過。已讀回測試檔，並確認預設分支可寫入。';
  });
  const setup = mode => {
    const initial = mode === 'create';
    screen(initial ? '發起協作' : '加入專案');
    if (!initial && state.hasLocal) body.append(create('p', '把目前開啟的本機專案連結到線上專案，並取得最新內容。'));
    if (!initial && !state.hasLocal) {
      body.append(create('p', '請從專案成員提供的協作加入包開啟 App，加入包包含專案資料與工具。'));
      return;
    }
    const destination = field(initial ? 'GitHub 私有儲存庫' : '專案加入碼');
    if (initial) destination.placeholder = 'owner/repo';
    const key = field('GitHub token', 'password');
    const author = field('你的顯示名稱');
    let refs;
    if (initial) {
      const option = create('label', '', 'ssk-collab-choice');
      refs = create('input');
      refs.type = 'checkbox';
      option.append(refs, '第一版包含「參考資料」');
      body.append(option);
    }
    nav.append(button(initial ? '檢查並預覽第一版' : '連結並取得更新', async () => {
      try {
        await request(mode, {
          [initial ? 'repo' : 'invite']: destination.value.trim(),
          credential: key.value.trim(), author: author.value.trim(), refs: refs?.checked
        });
      } finally { key.value = ''; }
      state = await request('status');
      return initial ? firstVersion() : (selectTab('sync'), runSync({receive:true}));
    }, true));
    if (initial) nav.append(connectionButton(() => ({repo:destination.value.trim(), credential:key.value.trim()})));
    homeAction();
  };
  const activityTitles = {sync:'同步', upload:'上傳提案（舊版）', 'upload-items':'上傳補充與設計稿', 'download-items':'下載補充與設計稿',
    download:'下載專案更新', publish:'上傳專案修改', export:'匯出加入包', refresh:'更新紀錄'};
  const pageOf = path => /(?:^|\/)([A-Z]+\d+)(?=[_.\/-]|$)/.exec(path || '')?.[1] || '';
  let projectPages = null;
  const pageID = detail => /^[A-Z]+\d+$/.test(detail.page || '') ? detail.page : pageOf(detail.path);
  const pageName = id => {
    const title = projectPages?.get(id) || '';
    return title.startsWith(id) ? title : [id, title].filter(Boolean).join(' ');
  };
  const detailCategory = detail => {
    const path = detail.path || '';
    if (path === '設計者補充' || path === 'assets/fill_pending.js') return '設計者補充';
    if (path === '設計稿' || path.startsWith('assets/.designs/')) return '設計稿';
    if (path.startsWith('screens/')) return '示意圖';
    if (path.startsWith('flows/')) return '跨頁流程';
    if (path.startsWith('architecture/')) return '系統架構';
    if (path === 'index.html' || path === '網站地圖.md') return '網站地圖與文件首頁';
    if (path === 'project.json') return '專案設定';
    if (path.includes('規格')) return 'SA 規格';
    if (path.includes('決策')) return '決策清單';
    return '專案資料';
  };
  const operationKind = change => !change.after?.object ? '刪除' : !change.before?.object ? '新增' : '更新';
  const knownDetails = (entry, batch) => entry.details || (batch?.changes || []).map(change => ({
    path:change.path, kind:operationKind(change)
  }));
  const pathIsTool = path => /^(scripts\/|規範\/|\.claude\/|\.github\/)/.test(path || '') ||
    ['AGENTS.md','CLAUDE.md','GEMINI.md'].includes(path);
  const friendlyKind = kind => kind === '待確認' || kind === '保留本機' ? '保留本機內容' : kind;

  async function showHistoryPages(entry, batch) {
    screen('這次變更的頁面');
    body.append(create('p', [activityTitles[entry.kind], entry.author, new Date(entry.at).toLocaleString('zh-TW')]
      .filter(Boolean).join(' · ')));
    if (entry.error) body.append(create('p', '這次同步未完成。' + entry.error));
    if (batch) body.append(create('p', '這是舊版協作上傳的提案，可開啟頁面查看目前內容。'));
    nav.append(button('返回同步紀錄', () => syncLog()));

    let details = knownDetails(entry, batch);
    if (batch) {
      try { details = await request('proposal-activity-details', {id:batch.id}); }
      catch { body.append(create('p', '目前只能顯示已記錄的頁面。')); }
    }
    const pages = new Map(), projectChanges = new Set();
    for (const detail of details) {
      if (pathIsTool(detail.path)) continue;
      const id = pageID(detail);
      const category = detailCategory(detail);
      const description = [category, friendlyKind(detail.kind)].filter(Boolean).join(' · ');
      if (!id) { projectChanges.add(description); continue; }
      if (!pages.has(id)) pages.set(id, { descriptions:new Set(), sections:new Set() });
      const page = pages.get(id);
      page.descriptions.add(description);
      const section = {'設計者補充':'notes','設計稿':'designs','SA 規格':'spec'}[category];
      if (section) page.sections.add(section);
    }
    if (pages.size) {
      const list = create('ul', '', 'ssk-collab-list ssk-collab-page-changes');
      for (const [id, page] of [...pages].sort(([a], [b]) => a.localeCompare(b, 'zh-TW', {numeric:true}))) {
        const row = create('li');
        const label = create('div');
        label.append(create('strong', pageName(id)), create('p', [...page.descriptions].join('、')));
        row.append(label);
        if (projectFrame && (!projectPages || projectPages.has(id))) {
          row.append(button('開啟頁面', () => messageDocument({
            type:'ssk:open-project-page', id, section:page.sections.size === 1 ? [...page.sections][0] : undefined
          })));
        } else if (projectPages && !projectPages.has(id)) label.append(create('small', '目前網站地圖中沒有此頁'));
        list.append(row);
      }
      body.append(list);
    } else body.append(create('p', '這筆紀錄沒有列出個別頁面。'));
    if (projectChanges.size) {
      body.append(create('h4', '全案資料'));
      const list = create('ul');
      for (const change of projectChanges) list.append(create('li', change));
      body.append(list);
    }
  }

  const historyPageSize = 20;
  let historyPage = 0;
  const pageCount = details => new Set(details.filter(detail => !pathIsTool(detail.path)).map(pageID).filter(Boolean)).size;
  async function syncLog() {
    const revision = tabRevision;
    const data = await request('sync-log');
    if (revision !== tabRevision) return;
    screen('同步紀錄');
    const batches = new Map((data.proposals || []).map(batch => [batch.id, batch]));
    const events = [...(data.activity || [])];
    const knownUploads = new Set(events.filter(entry => entry.kind === 'upload' && !entry.error).map(entry => entry.id));
    for (const batch of batches.values()) {
      if (!knownUploads.has(batch.id)) events.push({...batch, kind:'upload', count:(batch.changes || []).length});
    }
    events.sort((a, b) => new Date(b.at) - new Date(a.at));
    const totalPages = Math.max(1, Math.ceil(events.length / historyPageSize));
    historyPage = Math.min(historyPage, totalPages - 1);
    const start = historyPage * historyPageSize;
    const table = create('table', '', 'ssk-collab-history-table');
    const header = create('tr');
    for (const name of ['時間', '動作', '成員', '影響頁面', '結果', '細節']) {
      const heading = create('th', name);
      heading.scope = 'col';
      header.append(heading);
    }
    const head = create('thead');
    head.append(header);
    const list = create('tbody');
    table.append(head, list);
    for (const entry of events.slice(start, start + historyPageSize)) {
      const batch = entry.kind === 'upload' && !entry.error ? batches.get(entry.id) : null;
      const row = create('tr');
      row.dataset.direction = entry.kind.startsWith('download') ? 'download' :
        /^(upload|publish)/.test(entry.kind) ? 'upload' : '';
      const result = entry.error ? '未完成' : entry.pending ? '待確認 ' + entry.pending + ' 筆' : '完成';
      for (const value of [new Date(entry.at).toLocaleString('zh-TW'), activityTitles[entry.kind] || '同步',
        entry.author || '—']) row.append(create('td', value));
      const details = knownDetails(entry, batch);
      const pages = pageCount(details);
      const total = create('td', details.length || entry.count === 0 ? pages + ' 頁' : '—');
      row.append(total, create('td', result));
      if (batch && (!entry.details || entry.details.some(detail => !detail.page && /\.md$/i.test(detail.path || '')))) {
        request('proposal-activity-details', {id:batch.id}).then(localDetails => {
          total.textContent = pageCount(localDetails) + ' 頁';
        }).catch(() => { /* Keep the count available in the local history entry. */ });
      }
      const tools = create('td');
      tools.append(button('細節', () => showHistoryPages(entry, batch)));
      row.append(tools);
      list.append(row);
    }
    if (events.length) {
      const scroll = create('div', '', 'ssk-collab-history-scroll');
      scroll.append(table);
      body.append(scroll);
      const pager = create('div', '', 'ssk-collab-history-pager');
      const changePage = async change => {
        historyPage += change;
        await syncLog();
        (nav.querySelector(change > 0 ? 'button:last-child:not(:disabled)' : 'button:first-child:not(:disabled)') ||
          nav.querySelector('button:not(:disabled)'))?.focus();
      };
      const previous = button('上一頁', () => changePage(-1));
      previous.disabled = historyPage === 0;
      const next = button('下一頁', () => changePage(1));
      next.disabled = historyPage + 1 >= totalPages;
      pager.append(previous, create('span', '第 ' + (historyPage + 1) + '／' + totalPages + ' 頁 · 共 ' + events.length + ' 筆'), next);
      nav.append(pager);
    } else body.append(create('p', '沒有同步紀錄。'));
  }

  const credentials = () => {
    screen('更換 GitHub token');
    const key = field('新的 GitHub token', 'password');
    nav.append(button('驗證並儲存', async () => {
      try { await request('new-token',{credential:key.value.trim()}); }
      finally { key.value = ''; }
      await home();
      return '已更新 GitHub token';
    }, true));
    homeAction();
  };
  function resetCollaboration() {
    const owner = state.canResetRemote;
    const label = owner ? '重設專案協作' : '斷開連線';
    const project = state.project;
    screen(label);
    body.append(create('p', owner
      ? '這會從 GitHub 預設分支移除這個專案的協作資料，清除本機同步紀錄，並更換專案金鑰。本機專案文件會保留。重新建立第一版後，請將新的加入碼提供給成員。GitHub 的既有提交歷史會保留。'
      : '這會清除本機同步紀錄並斷開連線。本機專案文件與 GitHub 協作資料會保留。'));
    const confirmation = field('請輸入「' + label + '」以確認');
    const submit = button(label, async () => {
      await transfer(label, 'reset', {id:project, note:confirmation.value.trim()});
      historyPage = 0;
      picks.clear();
      if (owner) activeTab = 'sync';
      await home();
      return owner ? '已重設專案協作並更換專案金鑰。可以重新建立第一版。' : '已清除本機同步紀錄並斷開連線。';
    }, true);
    submit.disabled = true;
    confirmation.oninput = () => { submit.disabled = confirmation.value.trim() !== label; };
    nav.append(button('取消', settings), submit);
    confirmation.focus();
  }
  function settings() {
    screen('設定');
    const section = (title, ...actions) => {
      const group = create('section', '', 'ssk-collab-setting');
      const list = create('div', '', 'ssk-collab-setting-actions');
      list.append(...actions);
      group.append(create('h3', title), list);
      body.append(group);
      return list;
    };
    const access = section('連線與存取', connectionButton(), button('更換 token', credentials));
    if (state.version) {
      access.append(button('查看加入碼', async () => {
        const result = await request('invite');
        screen('專案加入碼');
        body.append(create('p', '加入碼含專案金鑰，請只交給本專案的成員。'));
        copyable(result.invite);
        homeAction();
      }), button('輸入新的加入碼', () => setup('join')), button('更換專案金鑰', () => {
        screen('更換專案金鑰');
        body.append(create('p', '線上的專案內容會用新金鑰重新加密。完成後請把新加入碼交給成員。已保存的歷史版本仍由原金鑰保護。'));
        nav.append(button('確認更換或接續上次更換', async () => {
          const result = await request('rotate-key');
          screen('新的專案加入碼');
          body.append(create('p', '請保存這份新加入碼並交給成員，接著按一次「同步」。'));
          copyable(result.invite);
          homeAction();
        }, true));
        homeAction();
      }));
    }
    section('專案協作重設', button(state.canResetRemote ? '重設專案協作' : '清除紀錄並斷開連線', resetCollaboration));
  }
  async function home() {
    state = await request('status');
    const name = state.name || state.repo || '';
    projectInfo.textContent = state.project ? name + ' · ' + state.author
      + (state.version ? ' · 版本 ' + state.version.slice(0, 8) : '') : '';
    if (state.joinPackage) {
      selectTab('');
      setupJoinPackage(state.joinPackage);
      return;
    }
    if (!state.project) {
      selectTab('');
      screen('');
      if (state.hasLocal) nav.append(button('發起協作', () => setup('create'), true));
      nav.append(button('加入專案', () => setup('join'), !state.hasLocal));
      return;
    }
    selectTab(activeTab || 'sync');
  }
  const lifecycle = endpoint => fetch('/__app/' + endpoint, {
    method:'POST', keepalive:true, headers:{'X-SSK-Token':window.SSK_COLLAB.token}
  }).catch(() => {});
  const ping = () => lifecycle('collab-ping');
  ping();
  setInterval(ping,30000);
  if (projectFrame) addEventListener('pagehide', () => lifecycle('collab-bye'));
  const openCollaboration = () => {
    if (dialog.open) return;
    screen('專案協作');
    dialog.showModal();
    perform(async () => {
      await home();
      const result = sessionStorage.getItem('ssk-collab-result');
      sessionStorage.removeItem('ssk-collab-result');
      return result;
    });
  };
  if (projectFrame) {
    window.addEventListener('message', event => {
      if (event.origin !== projectOrigin || event.source !== projectFrame.contentWindow) return;
      if (event.data === 'ssk:open-collaboration') openCollaboration();
      if (event.data?.type === 'ssk:project-pages' && Array.isArray(event.data.pages)) {
        projectPages = new Map(event.data.pages.map(({id, title}) => [id, title]));
      }
      if (event.data?.type === 'ssk:project-page-result') {
        if (event.data.opened) dialog.close();
        else tell('目前無法開啟此頁，請回網站地圖確認。', true);
      }
    });
    messageDocument('ssk:request-project-pages');
  }
  if (window.SSK_COLLAB.openOnLoad) openCollaboration();
})();
