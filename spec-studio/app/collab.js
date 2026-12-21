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
    body.append(create('p', '填寫姓名後，App 會連線確認專案版本並下載差異。'));
    const author = field('顯示姓名');
    const submit = button('加入並同步', async () => {
      if (!author.value.trim()) throw new Error('請填寫顯示姓名');
      const result = await transfer('加入並同步', 'join-package', {author:author.value.trim()});
      if (result.downloaded || result.removed || result.items?.applied) messageDocument('ssk:refresh-document');
      await home();
      if (result.items?.conflicts?.length) {
        selectTab('download');
        showItemConflicts(result.items.conflicts);
      }
      const changes = result.downloaded || result.removed
        ? '下載 ' + result.downloaded + ' 個檔案，移除 ' + result.removed + ' 個舊檔案'
        : '已比對線上版本，沿用加入包內的正式檔案';
      return '已加入版本 ' + result.version.slice(0, 8) + '。' + changes + '。'
        + (result.retained ? '已保留 ' + result.retained + ' 個本機變更，可在下載最新版時再確認。' : '')
        + (result.items?.applied ? '已同步 ' + result.items.applied + ' 筆補充或設計稿變更。' : '')
        + (result.itemsError ? '補充與設計稿可由「下載」重試。' : '')
        + (result.cleanup ? '' : '加入設定檔仍在本機，請移除 .ssk-collab/join-package.json。');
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
  const tabs = [
    ['upload', '上傳', () => uploadTab()],
    ['download', '下載', () => downloadTab()],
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
  async function upload() {
    const result = await transfer('上傳', 'upload-all');
    await home();
    return [result.items ? '已上傳 ' + result.items + ' 筆補充或設計稿變更。' : '',
      result.count ? '已上傳 ' + result.count + ' 筆其他檔案提案。' : ''].filter(Boolean).join(' ')
      || '目前沒有需要上傳的變更。';
  }
  function uploadMenu() {
    screen('上傳');
    const options = create('div', '', 'ssk-collab-upload-options');
    const choice = (label, description, action) => {
      const control = button(label, action);
      const detail = create('span', description);
      detail.id = 'ssk-upload-' + options.children.length;
      control.setAttribute('aria-label', label);
      control.setAttribute('aria-describedby', detail.id);
      control.append(detail);
      options.append(control);
    };
    choice('上傳提案', '分享補充與設計稿，其他檔案變更交由整理者審閱。', upload);
    choice('發布新版', '審閱並確認後，更新同事可下載的正式版。', () => publish(uploadMenu));
    body.append(options);
  }
  function uploadTab() {
    if (state.version) {
      uploadMenu();
      return;
    }
    screen('上傳');
    if (state.newProject) nav.append(button('發布第一版', () => publish(), true));
    else body.append(create('p', '請先到「下載」連結第一個正式版。'));
  }
  function downloadTab() {
    screen('下載');
    if (state.version) {
      body.append(create('p', '將同事的補充與設計稿同步到各頁，並下載最新正式版。'));
      nav.append(button('下載最新版', downloadLatest, true));
    } else if (state.newProject) {
      body.append(create('p', '第一版發布後，即可下載。'));
    } else {
      nav.append(button(state.hasLocal ? '比對線上正式版' : '下載完整專案', download, true));
    }
  }
  async function downloadLatest() {
    const result = await transfer('下載', 'download-safe');
    if (result.count) messageDocument('ssk:refresh-document');
    else if (result.items?.applied) messageDocument('ssk:refresh-shared-items');
    if (result.itemsError) {
      downloadTab();
      throw new Error('正式版已比對，補充與設計稿未完成下載。' + result.itemsError);
    }
    const text = (result.count ? '已下載正式版差異。' : '已比對正式版。')
      + (result.items?.applied ? '已同步 ' + result.items.applied + ' 筆補充或設計稿變更。' : '')
      + (result.pending ? '有 ' + result.pending + ' 個正式版檔案待確認，可到「設定」查看。' : '');
    if (result.items?.conflicts?.length) showItemConflicts(result.items.conflicts);
    else downloadTab();
    return text;
  }
  function showItemConflicts(conflicts) {
    screen('確認補充與設計稿差異');
    body.append(create('p', '請逐筆確認。未選擇的項目會保留在本機，下次下載時可以再確認。'));
    const options = [];
    for (const conflict of conflicts) {
      const item = create('section', '', 'ssk-collab-batch');
      item.append(create('h4', conflict.page + ' · ' + (conflict.kind === 'design' ? '設計稿' : '設計者補充')
        + (conflict.author ? ' · ' + conflict.author : '')));
      const compare = create('div', '', 'ssk-collab-diff');
      const versions = [
        ['本機', conflict.here || '本機已移除', conflict.localImage, 'local', conflict.local],
        ['線上', conflict.remove ? '已刪除' : conflict.there, conflict.remoteImage, 'remote', conflict.revision]
      ];
      for (const [title, value, hasImage, kind, stamp] of versions) {
        const panel = create('section');
        panel.append(create('h4', title), create('pre', value));
        if (hasImage) {
          const preview = button('預覽' + title + '設計稿', async () => {
            const result = await request('preview-item-image', {id:conflict.key, stamp, kind});
            if (!['image/png', 'image/svg+xml'].includes(result.mime)) throw new Error('不支援的設計稿格式');
            const image = create('img', '', 'ssk-collab-item-image');
            image.alt = title + '設計稿';
            image.src = 'data:' + result.mime + ';base64,' + result.data;
            preview.replaceWith(image);
          });
          panel.append(preview);
        }
        compare.append(panel);
      }
      const choice = create('select');
      choice.setAttribute('aria-label', conflict.page + ' 的處理方式');
      for (const [value, label] of [['', '稍後決定'], ['keep', '保留目前本機狀態'],
        ['apply', conflict.remove ? '同意刪除本機項目' : '採用線上內容']]) {
        const option = create('option', label);
        option.value = value;
        choice.append(option);
      }
      item.append(compare, choice);
      body.append(item);
      options.push([choice, conflict]);
    }
    nav.append(button('套用已選擇的處理方式', async () => {
      const decisions = options.filter(([choice]) => choice.value).map(([choice, conflict]) => ({
        key:conflict.key, revision:conflict.revision, local:conflict.local, apply:choice.value === 'apply'
      }));
      if (!decisions.length) return '已保留本機內容。';
      const result = await transfer('下載', 'download-items', {decisions});
      if (result.applied) messageDocument('ssk:refresh-shared-items');
      if (result.conflicts.length) showItemConflicts(result.conflicts);
      else downloadTab();
      return result.applied ? '已套用 ' + result.applied + ' 筆變更。' : '已保留所選的本機內容。';
    }, true), button('稍後處理', () => downloadTab()));
  }
  function exportPackage() {
    screen('匯出');
    if (!state.version) {
      body.append(create('p', '請先發布或下載第一個正式版。'));
      return;
    }
    body.append(create('p', '匯出會先把本機變更上傳為提案，再下載最新版差異，最後把正式版打包。'));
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
  const labels = {
    same: '相同', download: '下載', local: '本機變更', conflict: '版本衝突',
    'remote-delete': '線上已刪除', add: '新增', edit: '修改', delete: '刪除'
  };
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
    if (!initial && state.hasLocal) body.append(create('p', '將目前開啟的本機專案連結到線上版本，先比對再下載差異。'));
    if (!initial && !state.hasLocal) body.append(create('p', '將正式版下載到目前的空白工作區。'));
    const destination = field(initial ? 'GitHub 私有儲存庫' : '專案加入碼');
    if (initial) destination.placeholder = 'owner/repo';
    const key = field('GitHub token', 'password');
    const author = field('你的顯示名稱');
    let refs;
    if (initial) {
      const option = create('label', '', 'ssk-collab-choice');
      refs = create('input');
      refs.type = 'checkbox';
      option.append(refs, '首次發布納入「參考資料」');
      body.append(option);
    }
    nav.append(button(initial ? '檢查並預覽第一版' : '連結並比對', async () => {
      try {
        await request(mode, {
          [initial ? 'repo' : 'invite']: destination.value.trim(),
          credential: key.value.trim(), author: author.value.trim(), refs: refs?.checked
        });
      } finally { key.value = ''; }
      state = await request('status');
      return initial ? publish() : download();
    }, true));
    if (initial) nav.append(connectionButton(() => ({repo:destination.value.trim(), credential:key.value.trim()})));
    homeAction();
  };
  async function download() {
    const plan = await request('download');
    screen(state.hasLocal ? '確認下載差異' : '下載完整專案');
    const unresolved = plan.changes.filter(row => row.kind === 'conflict' || row.kind === 'remote-delete');
    if (!unresolved.length) body.append(create('p', '正式版 ' + plan.version.slice(0, 8) + '。目前沒有待確認的差異。'));
    const reviews = plan.review || [];
    if (reviews.length) {
      const details = create('details', '', 'ssk-collab-batch');
      details.append(create('summary', '本版提案處理結果'));
      for (const review of reviews) details.append(create('p', review.status + ' · ' + review.result));
      body.append(details);
    }
    const decisions = new Map();
    const list = create('ul', '', 'ssk-collab-list');
    for (const row of unresolved) {
      const item = create('li');
      item.append(create('span', row.path, 'ssk-collab-path'), create('span', labels[row.kind], 'ssk-collab-tag'));
      if (row.kind === 'conflict' || row.kind === 'remote-delete') {
        const select = create('select');
        select.setAttribute('aria-label', row.path + ' 處理方式');
        for (const [value, label] of [['pending', '保留現況、稍後確認'], ['keep', '接受比較結果並保留本機'], ['cloud', '採用線上版']]) {
          const option = create('option', label);
          option.value = value;
          select.append(option);
        }
        select.onchange = () => decisions.set(row.path, select.value);
        item.append(select);
        if (row.kind === 'conflict' && row.size > 0) {
          item.append(button('另存線上版供比對', async () => {
            const result = await request('remote-copy', {path:row.path});
            return '已另存：' + result.path;
          }));
        }
      }
      list.append(item);
    }
    if (unresolved.length) body.append(list);
    nav.append(button(state.hasLocal ? '套用下載差異' : '下載完整專案', async () => {
      const result = await transfer('下載', 'download', {
        stamp:plan.stamp,
        useCloud:[...decisions].filter(pair => pair[1] === 'cloud').map(pair => pair[0]),
        keepLocal:[...decisions].filter(pair => pair[1] === 'keep').map(pair => pair[0])
      });
      sessionStorage.setItem('ssk-collab-result', '已連結正式版 ' + result.version.slice(0, 8) + '，本機待確認內容仍可再次比對。');
      let items;
      try {
        items = await transfer('下載補充與設計稿', 'download-items');
      } catch (error) {
        if (projectFrame) messageDocument('ssk:refresh-document');
        await home();
        selectTab('download');
        throw new Error('正式版已下載，補充與設計稿可由「下載」重試。' + error.message);
      }
      if (items.conflicts.length) {
        if (projectFrame) messageDocument('ssk:refresh-document');
        await home();
        selectTab('download');
        showItemConflicts(items.conflicts);
        return;
      }
      if (projectFrame) {
        messageDocument('ssk:refresh-document');
        dialog.close();
      } else location.assign(window.SSK_COLLAB.projectURL);
    }, true));
    homeAction();
  }
  async function publish(back = home) {
    const plan = await request('publish');
    screen(plan.version ? '發布新版' : '發布第一版');
    const rows = plan.changes.filter(row => row.kind !== 'same');
    body.append(create('p', rows.length + ' 個變更 · ' + bytes(rows.reduce((size, row) => size + row.size, 0)) + ' · 正式版本由本輪整理者發布'));
    showRows(rows);
    const note = field('發布說明（選填）', 'textarea');
    nav.append(button('加密並發布', async () => {
      const result = await transfer('發布正式版', 'publish', {stamp:plan.stamp, note:note.value});
      await home();
      return '已發布正式版 ' + result.version.slice(0, 8);
    }, true));
    nav.append(connectionButton());
    nav.append(button('返回', back));
  }
  const showRows = rows => {
    const list = create('ul', '', 'ssk-collab-list');
    for (const row of rows) {
      const item = create('li');
      item.append(create('span', row.path, 'ssk-collab-path'), create('span', labels[row.kind], 'ssk-collab-tag'));
      list.append(item);
    }
    body.append(list);
  };
  async function proposal() {
    if (state.pending) {
      screen('重試上傳提案');
      body.append(create('p', '已保留上次尚未完成的批次，重試會使用原有交件內容。'));
      nav.append(button('重試上傳', send, true));
      homeAction();
      return;
    }
    const plan = await request('proposal-plan');
    screen('上傳提案');
    if (!plan.changes.length) {
      body.append(create('p', '目前沒有可交件的本機變更。'));
      homeAction();
      return;
    }
    const choices = [];
    const list = create('div', '', 'ssk-collab-list');
    for (const row of plan.changes) {
      const input = create('input');
      input.type = 'checkbox';
      const label = create('label', '', 'ssk-collab-choice');
      label.append(input, create('span', labels[row.kind] + ' · ' + row.path));
      choices.push([input, row.path]);
      list.append(label);
    }
    body.append(list);
    const note = field('交件說明（選填）', 'textarea');
    nav.append(button('加密並上傳所選提案', () => send({
      stamp:plan.stamp, note:note.value, selected:choices.filter(row => row[0].checked).map(row => row[1])
    }), true));
    homeAction();
  }
  async function send(values = {}) {
    const result = await transfer('上傳提案', 'upload-proposal', values);
    await home();
    return '已上傳 ' + result.changes.length + ' 筆變更 · ' + result.id.slice(0, 8);
  }
  const activityTitles = {upload:'上傳提案', 'upload-items':'上傳補充與設計稿', 'download-items':'下載補充與設計稿',
    download:'下載正式版', publish:'發布新版', export:'匯出加入包', refresh:'更新紀錄'};
  async function handoffProposals(selected) {
    const result = await request('round', {selected});
    showGuide(result);
    return '已固定本輪的提案與基準正式版。';
  }
  function proposalDetails(batch, pending, activeRound, choices, handled) {
    const details = create('div');
    if (handled?.result) details.append(create('p', handled.result));
    for (const change of batch.changes) {
      const row = create('div', '', 'ssk-collab-change');
      row.append(create('span', change.path, 'ssk-collab-path'), button('查看前後版本', async () => {
        const contents = await Promise.all(['before','after'].map(kind => request('preview-proposal', {id:batch.id, path:change.path, kind})));
        row.querySelector('.ssk-collab-diff')?.remove();
        const diff = create('div', '', 'ssk-collab-diff');
        for (const [index, title] of ['原版', '提案版'].entries()) {
          const panel = create('section');
          panel.append(create('h4', title), create('pre', contents[index].text));
          diff.append(panel);
        }
        row.append(diff);
      }));
      details.append(row);
    }
    if (pending && !activeRound) {
      const check = create('input');
      check.type = 'checkbox';
      const choice = create('label', '', 'ssk-collab-choice');
      choice.append(check, '納入本輪 AI 處理');
      choices.push([check, batch.id]);
      const actions = create('div', '', 'ssk-collab-setting-actions');
      actions.append(choice, button('送交 AI', () => handoffProposals([batch.id])));
      details.append(actions);
    }
    return details;
  }
  async function syncLog(refresh = false) {
    const data = refresh ? await transfer('同步紀錄', 'refresh-sync-log') : await request('sync-log');
    screen('同步紀錄');
    const batches = new Map(data.proposals.map(batch => [batch.id, batch]));
    const events = [...(data.activity || [])];
    const knownUploads = new Set(events.filter(entry => entry.kind === 'upload' && !entry.error).map(entry => entry.id));
    for (const batch of batches.values()) {
      if (!knownUploads.has(batch.id)) events.push({...batch, kind:'upload', count:batch.changes.length});
    }
    events.sort((a, b) => new Date(b.at) - new Date(a.at));
    const activeRound = data.round.id;
    const roundIDs = new Set(data.round.proposals || []);
    const choices = [];
    const list = create('div', '', 'ssk-collab-history');
    const empty = create('p', '沒有同步紀錄。按「更新紀錄」取得線上的提案與正式版。');
    const pendingOnly = create('input');
    pendingOnly.type = 'checkbox';
    const filter = create('label', '', 'ssk-collab-history-filter');
    filter.append(pendingOnly, '只看待審閱');
    body.append(filter, empty, list);

    for (const entry of events) {
      const batch = entry.kind === 'upload' && !entry.error ? batches.get(entry.id) : null;
      const handled = batch ? data.handled?.[batch.id] : null;
      const inRound = batch && roundIDs.has(batch.id);
      const pending = batch && !inRound && (!handled || handled.status === '待確認');
      const row = create(batch ? 'details' : 'article', '', 'ssk-collab-history-row');
      row.dataset.pending = String(!!pending);
      const summary = create(batch ? 'summary' : 'div', '', 'ssk-collab-history-summary');
      const heading = create('div', '', 'ssk-collab-history-heading');
      heading.append(create('strong', activityTitles[entry.kind] || '同步紀錄'));
      if (entry.error || batch) {
        const tag = create('span', entry.error ? '失敗' : inRound ? 'AI 處理中' : pending ? '待審閱' : handled.status, 'ssk-collab-tag');
        if (entry.error) tag.classList.add('ssk-collab-history-error');
        heading.append(tag);
      }
      const details = [entry.author, entry.version && (batch ? '基準 ' : '版本 ') + entry.version.slice(0, 8),
        entry.count >= 0 && (entry.kind === 'download' ? '套用 ' + entry.count + ' 個檔案' : entry.count + ' 筆變更'),
        entry.pending ? entry.pending + ' 個待確認' : '', new Date(entry.at).toLocaleString('zh-TW')];
      summary.append(heading, create('p', details.filter(Boolean).join(' · '), 'ssk-collab-history-meta'));
      row.append(summary);
      if (entry.note || entry.error) row.append(create('p', entry.error || entry.note));
      if (batch) row.append(proposalDetails(batch, pending, activeRound, choices, handled));
      list.append(row);
    }
    const applyFilter = () => {
      let count = 0;
      for (const row of list.children) {
        row.hidden = pendingOnly.checked && row.dataset.pending !== 'true';
        if (!row.hidden) count++;
      }
      empty.hidden = count !== 0;
      empty.textContent = pendingOnly.checked ? '沒有待審閱的提案。' : '沒有同步紀錄。按「更新紀錄」取得線上的提案與正式版。';
    };
    pendingOnly.onchange = applyFilter;
    applyFilter();
    nav.append(button('更新紀錄', () => syncLog(true), true));
    if (choices.length > 1) nav.append(button('送交所選提案', () => handoffProposals(choices.filter(row => row[0].checked).map(row => row[1]))));
    if (activeRound) nav.append(button('查看本輪 AI 交辦', async () => showGuide(await request('round-guide'))), button('取消本輪交辦', () => {
      screen('取消本輪交辦');
      body.append(create('p', '取消後可重新選提案。已下載的資料及本機 AI 改動會保留。'));
      nav.append(button('確認取消', async () => { await request('cancel-round'); await syncLog(); }, true), button('返回同步紀錄', () => syncLog()));
    }));
    homeAction();
  }
  const showGuide = result => {
    screen('AI 交辦');
    body.append(create('p', '在現有的 AI 工作區貼上下列指令。完成審閱後再回 App 發布正式版。'),
      create('p', result.path, 'ssk-collab-path'));
    copyable(result.prompt);
    nav.append(button('返回同步紀錄', () => syncLog()));
  };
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
    if (state.version) section('版本與提案', button('同步紀錄', () => syncLog()),
      button('選擇上傳內容', proposal), button('確認下載差異', download));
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
        body.append(create('p', '目前正式版和提案將用新金鑰重新加密。完成後請把新加入碼交給成員。已保存的歷史版本仍由原金鑰保護。'));
        nav.append(button('確認更換或接續上次更換', async () => {
          const result = await request('rotate-key');
          screen('新的專案加入碼');
          body.append(create('p', '請保存這份新加入碼，接著下載最新版以確認本機比對狀態。'));
          copyable(result.invite);
          homeAction();
        }, true));
        homeAction();
      }));
    }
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
    selectTab(activeTab || (state.version || state.newProject ? 'upload' : 'download'));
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
  if (projectFrame) window.addEventListener('message', event => {
    if (event.origin === projectOrigin && event.source === projectFrame.contentWindow && event.data === 'ssk:open-collaboration') {
      openCollaboration();
    }
  });
  if (window.SSK_COLLAB.openOnLoad) openCollaboration();
})();
