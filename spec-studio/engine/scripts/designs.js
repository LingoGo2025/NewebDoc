// 由 App 匯入獨立製作的 SVG。所有匯入稿都以圖片元素顯示，避免把 SVG 插進文件 DOM。
(() => {
  const app = window.SSK_APP;
  if (!(app?.version >= 2)) return;
  const lightbox = window.sskLightbox;
  const box = document.getElementById('lightbox');
  const tab = document.getElementById('lightbox-tab-designs');
  const panel = document.getElementById('lightbox-panel-designs');
  const cache = new Map();
  const maxBytes = 10 * 1024 * 1024;

  const el = (tag, props = {}, ...children) => {
    const element = Object.assign(document.createElement(tag), props);
    element.append(...children);
    return element;
  };
  const imageUrl = (page, item) => '/__app/design-image/' + encodeURIComponent(page) + '/' + (item.imageId || item.id) + (item.format === 'png' ? '.png' : '.svg');
  const svgImage = (url, alt) => el('img', {src: url, alt, decoding: 'async'});
  const lastReplacement = (items, target) => [...items].reverse().find(item => item.target === target);
  window.sskDesigns = {
    replacement(page, target) {
      const item = lastReplacement(cache.get(page) || [], target);
      return item ? imageUrl(page, item) : '';
    },
    stageAnnotation(pageId, blob, name) {
      if (app.version < 3 || page !== pageId || saving) throw new Error('目前無法新增設計稿。');
      clearDraft();
      draft = blob;
      annotationDraft = true;
      title.value = name.slice(0, 80);
      mode.value = 'add';
      previewURL = URL.createObjectURL(blob);
      preview.hidden = false;
      preview.append(svgImage(previewURL, '設計稿預覽'));
      formStatus.textContent = '';
      refreshForm();
      tab.click();
      newHeading.textContent = '儲存新設計稿';
      newDialog.showModal();
      description.focus();
    }
  };

  document.head.append(el('style', {textContent: `
    #lightbox-panel-designs [hidden]{display:none!important}
    .ssk-design-form,.ssk-design-list{display:grid;gap:12px;min-width:0}
    .ssk-design-fields label{flex:1 1 160px}
    .ssk-design-form label{display:grid;gap:4px;min-width:0;font-weight:600}
    .ssk-design-fields{display:flex;flex-wrap:wrap;gap:10px;align-items:end}
    .ssk-design-form :is(select,input,textarea,button){font:inherit;max-width:100%}
    .ssk-design-form :is(select,input:not([type=file]),textarea,button){padding:6px 9px;border:1px solid #b4cac1;border-radius:6px;background:#fff;color:var(--ink)}
    .ssk-design-form button:disabled{opacity:.55}
    .ssk-design-drop{padding:12px;border:1px dashed #91b1a4;border-radius:8px;background:#f6faf8}
    .ssk-design-preview img,.ssk-design-thumb{display:block;max-width:100%;max-height:55vh;height:auto;margin-block:8px}
    .ssk-design-thumb{width:76px;height:46px;object-fit:contain;background:#eef4f0;border-radius:5px;margin:0}
    .ssk-design-title{display:block;margin-top:5px;font-weight:700;overflow-wrap:anywhere}
    .ssk-design-use .sskf-badge{margin-inline-start:6px}
    .ssk-design-list td:nth-child(2){width:42%;overflow-wrap:anywhere}
    .ssk-record-dialog.ssk-design-viewer{width:min(1080px,calc(100vw - 28px))}
    .ssk-design-zoom{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
    .ssk-design-zoom button:disabled{opacity:.5;cursor:default}
    .ssk-design-viewport{height:min(56vh,640px);overflow:auto;overscroll-behavior:contain;border:1px solid #d6e4dc;border-radius:8px;background:#edf3ef}
    .ssk-design-viewport img{width:100%;height:auto;max-width:none;max-height:none;display:block}
    .ssk-design-status:empty{display:none}
    .ssk-design-description{white-space:pre-wrap}
    .ssk-design-form [role=status]{margin:0;color:var(--muted)}
  `}));

  const file = el('input', {type: 'file', accept: '.svg,.png,.jpg,.jpeg,image/svg+xml,image/png,image/jpeg'});
  const drop = el('label', {className: 'ssk-design-drop', textContent: '選擇或拖入 SVG、PNG、JPEG，也可以直接貼上圖片'}, file);
  const preview = el('div', {className: 'ssk-design-preview', hidden: true});
  const title = el('input', {type: 'text', required: true, maxLength: 80});
  const description = el('textarea', {maxLength: 2000, rows: 3});
  const descriptionField = el('label', {textContent: '說明（選填）', hidden: app.version < 3}, description);
  const mode = el('select', {required: true},
    ...[['', '選擇儲存方式'], ['add', '新增畫面'], ['replace', '取代現有畫面']].map(([value, textContent]) => el('option', {value, textContent})));
  const target = el('select');
  const targetField = el('label', {textContent: '取代哪一張畫面', hidden: true}, target);
  const save = el('button', {type: 'submit', textContent: '確認儲存', disabled: true});
  const status = el('p', {role: 'status', className: 'ssk-design-status'});
  const list = el('div', {className: 'ssk-design-list'});
  const modeField = el('label', {textContent: '儲存方式'}, mode);
  const fields = el('div', {className: 'ssk-design-fields'}, el('label', {textContent: '設計稿名稱'}, title),
    modeField, targetField);
  const newHeading = el('h3', {textContent: '新增設計稿', id: 'ssk-design-new-title'});
  const newDialog = el('dialog', {className: 'ssk-record-dialog'});
  newDialog.setAttribute('aria-labelledby', newHeading.id);
  const cancelNew = action('取消', () => newDialog.close());
  save.className = 'ssk-record-action primary';
  const formStatus = el('p');
  formStatus.setAttribute('role', 'status');
  const form = el('form', {className: 'ssk-design-form ssk-record-dialog-body'}, drop, preview, fields,
    descriptionField, formStatus, el('div', {className: 'ssk-record-dialog-footer'}, cancelNew, save));
  newDialog.append(newHeading, form);
  newDialog.addEventListener('close', () => clearDraft());
  newDialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
  document.body.append(newDialog);
  panel.classList.add('ssk-records');
  panel.append(el('div', {className: 'ssk-record-header'}, el('h3', {textContent: '設計稿'}),
    action('新增設計稿', () => {
      clearDraft();
      newHeading.textContent = '新增設計稿';
      newDialog.showModal();
      file.focus();
    }, 'primary')), status, list);

  function action(textContent, handler, style = '') {
    const button = el('button', {type: 'button', textContent, className: 'ssk-record-action ' + style});
    button.addEventListener('click', handler);
    return button;
  }

  function showDialog(label, content, footer) {
    const heading = el('h3', {textContent: label, id: 'ssk-design-action-title'});
    const dialog = el('dialog', {className: 'ssk-record-dialog'}, heading,
      el('div', {className: 'ssk-record-dialog-body'}, ...content, footer));
    dialog.setAttribute('aria-labelledby', heading.id);
    dialog.addEventListener('close', () => dialog.remove(), {once: true});
    dialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
  }

  let page = '';
  let showingReplies = false;
  const filters = el('div', {className: 'ssk-record-actions ssk-record-filters'});
  const filterButtons = ['處理中', 'AI 已回覆'].map((label, index) => action(label, () => {
    showingReplies = Boolean(index);
    renderList(cache.get(page) || []);
  }));
  filters.setAttribute('role', 'group');
  filters.setAttribute('aria-label', '設計稿狀態');
  filters.append(...filterButtons);
  status.before(filters);
  let draft = null, annotationDraft = false;
  let previewURL = '';
  let reading = 0;
  let saving = false;
  let loadRevision = 0;
  let cancelVectorization = null;

  function clearDraft() {
    formStatus.textContent = '';
    reading++;
    cancelVectorization?.();
    draft = null;
    annotationDraft = false;
    file.value = title.value = mode.value = description.value = '';
    preview.hidden = true;
    preview.replaceChildren();
    if (previewURL) URL.revokeObjectURL(previewURL);
    previewURL = '';
    refreshForm();
  }

  function refreshForm() {
    drop.hidden = modeField.hidden = annotationDraft;
    const replacing = mode.value === 'replace';
    targetField.hidden = !replacing;
    target.disabled = !replacing;
    target.required = replacing;
    cancelNew.disabled = saving;
    save.disabled = saving || !draft || !title.value.trim() || !mode.value || (replacing && !target.value);
  }

  function renderList(items) {
    const destinations = new Map(lightbox.designTargets().map(item => [item.key, item]));
    filterButtons.forEach((button, index) => {
      const replied = Boolean(index);
      button.textContent = (replied ? 'AI 已回覆' : '處理中') + ' ' + items.filter(item => Boolean(item.reply) === replied).length;
      button.setAttribute('aria-pressed', String(replied === showingReplies));
    });
    const visible = items.filter(item => Boolean(item.reply) === showingReplies);
    const columns = ['設計稿', '說明', '用途', ...(showingReplies ? ['AI 回覆'] : []), '操作'];
    const headers = el('tr', {}, ...columns.map(name => el('th', {textContent: name, scope: 'col'})));
    const rows = [...visible].reverse().map(item => {
      const destination = destinations.get(item.target);
      const state = item.target ? (lastReplacement(items, item.target)?.id === item.id ? '目前使用' : '舊版') : '新增畫面';
      const thumb = svgImage(imageUrl(page, item), '');
      thumb.className = 'ssk-design-thumb';
      thumb.loading = 'lazy';
      const actions = el('div', {className: 'ssk-record-actions'}, action('預覽', () => previewDesign(item, destination)));
      if (app.version >= 3) actions.append(action('編輯', () => changeDesign(item)), action('刪除', () => changeDesign(item, true), 'danger'));
      if (app.version >= 4) actions.append(action(item.reply ? '編輯回覆' : '登錄 AI 回覆', () => replyToDesign(item)));
      const ai = item.origin === 'ai';
      if (ai && !item.reviewed && app.version >= 5) actions.prepend(action('標為已審閱', () => reviewDesign(item)));
      return el('tr', {}, el('td', {}, thumb, el('span', {className: 'ssk-design-title', textContent: item.title}),
        ...(item.shared?.external ? [el('span', {className: 'sskf-badge sskf-category', textContent: '來自 ' + (item.shared.author || '其他裝置')})] : []),
        ...(ai ? [el('span', {className: 'sskf-badge sskf-category', textContent: 'AI 代填'})] : [])),
        el('td', {className: 'ssk-design-description', textContent: item.description || '—'}),
        el('td', {className: 'ssk-design-use', textContent: state + (destination ? '／' + destination.label : '')},
          ...(ai ? [el('span', {className: 'sskf-badge ' + (item.reviewed ? 'done' : 'ask'), textContent: item.reviewed ? '已審閱' : '待審閱'})] : [])),
        ...(showingReplies ? [el('td', {className: 'ssk-design-description', textContent: item.reply})] : []), el('td', {}, actions));
    });
    if (!rows.length) rows.push(el('tr', {}, el('td', {className: 'ssk-record-empty', colSpan: columns.length,
      textContent: showingReplies ? '目前沒有 AI 回覆。' : '目前沒有處理中的設計稿。'})));
    list.replaceChildren(el('div', {className: 'ssk-record-frame'},
      el('table', {className: 'ssk-record-table'}, el('thead', {}, headers), el('tbody', {}, ...rows))));
  }

  function previewDesign(item, destination) {
    const url = imageUrl(page, item);
    const footer = el('div', {className: 'ssk-record-dialog-footer'}, action('關閉', () => dialog.close()));
    if (item.format !== 'png') footer.prepend(el('a', {href: url, download: item.title + '.svg', textContent: '下載 SVG'}));
    if (destination) footer.prepend(el('a', {href: destination.original, download: '', textContent: '下載專案原始 SVG'}));
    const image = svgImage(url, item.title);
    const viewport = el('div', {className: 'ssk-design-viewport', tabIndex: 0}, image);
    viewport.setAttribute('role', 'region');
    viewport.setAttribute('aria-label', '設計稿圖片');
    let zoom = 100;
    const level = el('span', {textContent: '100%'});
    level.setAttribute('role', 'status');
    const smaller = action('縮小', () => setZoom(zoom - 25));
    const larger = action('放大', () => setZoom(zoom + 25));
    const reset = action('重設', () => setZoom(100, true));
    function setZoom(value, resetPosition = false) {
      const ratio = value / zoom;
      const {scrollLeft, scrollTop, clientWidth, clientHeight} = viewport;
      zoom = value;
      image.style.width = zoom + '%';
      level.textContent = zoom + '%';
      smaller.disabled = zoom <= 50;
      larger.disabled = zoom >= 400;
      viewport.scrollLeft = resetPosition ? 0 : (scrollLeft + clientWidth / 2) * ratio - clientWidth / 2;
      viewport.scrollTop = resetPosition ? 0 : (scrollTop + clientHeight / 2) * ratio - clientHeight / 2;
    }
    const tools = el('div', {className: 'ssk-design-zoom'}, smaller, level, larger, reset);
    const content = [tools, viewport];
    if (item.description) content.push(el('p', {className: 'ssk-design-description', textContent: item.description}));
    const dialog = showDialog(item.title, content, footer);
    dialog.classList.add('ssk-design-viewer');
  }

  function changeDesign(item, deleting = false) {
    const pageId = page;
    const notice = el('p');
    notice.setAttribute('role', 'status');
    const name = el('input', {type: 'text', required: true, maxLength: 80, value: item.title});
    const note = el('textarea', {rows: 3, maxLength: 2000, value: item.description || ''});
    const replacement = el('input', {type: 'file', accept: item.target ? '.svg,image/svg+xml' : '.svg,.png,image/svg+xml,image/png'});
    const editForm = el('form', {className: 'ssk-design-form'},
      el('label', {textContent: '設計稿名稱'}, name), el('label', {textContent: '說明（選填）'}, note),
      el('label', {textContent: '更換圖片（選填）'}, replacement));
    const cancel = action('取消', () => dialog.close());
    const submit = action(deleting ? '確認刪除' : '儲存變更', () => deleting ? persist() : editForm.requestSubmit(),
      deleting ? 'primary danger' : 'primary');
    const warning = item.shared?.external ? el('p', {
      textContent: '這份設計稿來自其他裝置（' + (item.shared.author || '協作者') + '）。下次上傳會將你的變更同步給其他成員。'
    }) : null;
    const dialog = showDialog(deleting ? '刪除設計稿' : '編輯設計稿',
      [...(warning ? [warning] : []), deleting ? el('p', {textContent: '確定刪除「' + item.title + '」？'}) : editForm, notice],
      el('div', {className: 'ssk-record-dialog-footer'}, cancel, submit));
    (deleting ? cancel : name).focus();
    editForm.addEventListener('submit', event => { event.preventDefault(); persist(); });

    async function persist() {
      if (saving || page !== pageId) return;
      const body = !deleting && replacement.files[0] || undefined;
      const format = body ? (/\.png$/i.test(body.name) ? 'png' : 'svg') : '';
      if (item.target && format === 'png') {
        notice.textContent = '取代示意圖的設計稿請使用 SVG。';
        return;
      }
      saving = submit.disabled = cancel.disabled = true;
      refreshForm();
      notice.textContent = '處理中…';
      try {
        const params = deleting ? {mode: 'delete'} : {mode: 'edit', title: name.value.trim(), description: note.value, format};
        const items = await request(pageId, {params: {id: item.id, confirmShared: item.shared?.id || '', ...params}, body});
        dialog.close();
        if (!deleting && page === pageId && !items.find(record => record.id === item.id)?.reply) showingReplies = false;
        updateItems(pageId, items, item.target && (deleting || Boolean(body)));
        if (page === pageId) status.textContent = deleting ? '已刪除設計稿。' : '已儲存變更。';
      } catch (error) {
        notice.textContent = error.message;
      } finally {
        saving = submit.disabled = cancel.disabled = false;
        refreshForm();
      }
    }
  }

  function replyToDesign(item) {
    const pageId = page;
    const reply = el('textarea', {required: true, maxLength: 2000, rows: 4, value: item.reply || ''});
    const notice = el('p');
    notice.setAttribute('role', 'status');
    const form = el('form', {className: 'ssk-design-form'}, el('label', {textContent: 'AI 回覆'}, reply));
    const cancel = action('取消', () => dialog.close());
    const saveReply = action('儲存回覆', () => form.requestSubmit(), 'primary');
    const warning = item.shared?.external ? el('p', {textContent: '這是其他裝置上傳的設計稿，儲存的 AI 回覆會在下次上傳時分享。'}) : null;
    const dialog = showDialog(item.title, [...(warning ? [warning] : []), form, notice], el('div', {className: 'ssk-record-dialog-footer'}, cancel, saveReply));
    reply.focus();
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!reply.value.trim() || saving) return reply.focus();
      saving = cancel.disabled = saveReply.disabled = true;
      try {
        const items = await request(pageId, {params: {mode: 'reply', id: item.id, reply: reply.value.trim(), confirmShared: item.shared?.id || ''}});
        dialog.close();
        if (page === pageId) showingReplies = true;
        updateItems(pageId, items, false);
      } catch (error) {
        notice.textContent = error.message;
      } finally {
        saving = cancel.disabled = saveReply.disabled = false;
        refreshForm();
      }
    });
  }

  function updateItems(pageId, items, refreshImage) {
    cache.set(pageId, items);
    if (page !== pageId) return;
    loadRevision++;
    if (refreshImage) lightbox.refreshDesigns(pageId);
    renderList(items);
  }

  async function reviewDesign(item) {
    if (saving) return;
    if (item.shared?.external && !window.confirm('這是其他裝置上傳的設計稿。要標為已審閱並在下次上傳時同步嗎？')) return;
    const pageId = page;
    saving = true;
    try {
      updateItems(pageId, await request(pageId, {params: {mode: 'review', id: item.id, confirmShared: item.shared?.id || ''}}), false);
      if (page === pageId) status.textContent = '設計稿已標記為已審閱。';
    } catch (error) {
      if (page === pageId) status.textContent = error.message;
    } finally {
      saving = false;
      refreshForm();
    }
  }

  async function request(pageId, options = {}) {
    const params = new URLSearchParams({page: pageId, ...options.params});
    const response = await fetch('/__app/designs?' + params, {
      method: options.params?.mode ? 'POST' : 'GET', body: options.body,
      headers: {'X-SSK-Token': app.token}, cache: 'no-store'
    });
    if (!response.ok) throw new Error((await response.text()).trim() || '無法連線到 App');
    return response.json();
  }

  async function syncPage(force = false) {
    const context = lightbox.context();
    const id = context?.screenId || '';
    const next = /^[A-Z][A-Z0-9_-]{0,31}$/.test(id) && !/^API\d/.test(id) ? id : '';
    tab.hidden = !next;
    if (next !== page) {
      page = next;
      showingReplies = false;
      loadRevision++;
      clearDraft();
      status.textContent = '';
      target.replaceChildren(el('option', {value: '', textContent: '選擇畫面'}),
        ...lightbox.designTargets().map(({key, label}) => el('option', {value: key, textContent: label})));
      mode.options[2].disabled = target.options.length < 2;
    } else if ((!force && context?.tab !== 'lightbox-panel-designs') || saving) return;
    if (!page) return;
    const revision = ++loadRevision;
    const selected = page;
    if (cache.has(selected)) renderList(cache.get(selected));
    else list.replaceChildren(el('p', {textContent: '正在讀取設計稿…'}));
    try {
      const items = await request(selected);
      if (revision !== loadRevision) return;
      const before = cache.get(selected) || [];
      cache.set(selected, items);
      if (page !== selected) return;
      if (JSON.stringify(before) !== JSON.stringify(items)) lightbox.refreshDesigns(selected);
      renderList(items);
    } catch (error) {
      if (page === selected && revision === loadRevision) list.replaceChildren(el('p', {textContent: '無法讀取設計稿。' + error.message}));
    }
  }
  document.addEventListener('ssk-shared-items-update', () => syncPage(true));
  async function vectorize(blob, isCurrent) {
    const source = URL.createObjectURL(blob);
    let pixels, width, height, originalWidth, originalHeight;
    try {
      const image = svgImage(source, '');
      await image.decode();
      if (!isCurrent()) return '';
      originalWidth = image.naturalWidth;
      originalHeight = image.naturalHeight;
      const scale = Math.min(1, 1600 / Math.max(originalWidth, originalHeight));
      width = Math.max(1, Math.round(originalWidth * scale));
      height = Math.max(1, Math.round(originalHeight * scale));
      const canvas = el('canvas', {width, height});
      const context = canvas.getContext('2d');
      context.drawImage(image, 0, 0, width, height);
      pixels = context.getImageData(0, 0, width, height).data;
    } finally {
      URL.revokeObjectURL(source);
    }
    return new Promise((resolve, reject) => {
      const worker = new Worker('scripts/vectorize.js');
      const finish = (error, svg) => {
        worker.terminate();
        cancelVectorization = null;
        if (error) reject(new Error(error));
        else resolve(svg);
      };
      cancelVectorization = () => finish('已取消轉換。');
      worker.onmessage = ({data}) => finish(data.error, data.svg);
      worker.onerror = () => finish('無法執行圖片向量化。');
      worker.postMessage({pixels, width, height, originalWidth, originalHeight}, [pixels.buffer]);
    });
  }

  async function imageType(blob) {
    const bytes = new Uint8Array(await blob.slice(0, 8).arrayBuffer());
    if ([137, 80, 78, 71, 13, 10, 26, 10].every((value, i) => bytes[i] === value)) return 'image/png';
    if (bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255) return 'image/jpeg';
    return '';
  }

  async function stage(blob, name) {
    if (!page || saving || annotationDraft) return;
    const currentPage = page;
    const seq = ++reading;
    const isCurrent = () => seq === reading && page === currentPage;
    cancelVectorization?.();
    draft = null;
    mode.value = target.value = '';
    preview.hidden = true;
    preview.replaceChildren();
    formStatus.textContent = '正在讀取圖片…';
    refreshForm();
    try {
      if (blob.size > maxBytes) throw new Error('匯入檔案上限為 10 MB。');
      const type = await imageType(blob);
      if (!isCurrent()) return;
      if (type) formStatus.textContent = '正在把圖片轉成 SVG 向量路徑…';
      const contents = type ? await vectorize(blob.slice(0, blob.size, type), isCurrent) : await blob.text();
      if (!isCurrent()) return;
      const result = new Blob([contents], {type: 'image/svg+xml'});
      if (result.size > maxBytes) throw new Error('向量化結果超過 10 MB。請縮小圖片或裁切後再匯入。');
      const svg = new DOMParser().parseFromString(contents, 'image/svg+xml');
      if (svg.documentElement.localName !== 'svg' || svg.documentElement.namespaceURI !== 'http://www.w3.org/2000/svg' ||
          svg.doctype || svg.querySelector('parsererror')) throw new Error('請使用有效的 SVG、PNG 或 JPEG 檔案。');
      if (seq !== reading || page !== currentPage) return;
      if (previewURL) URL.revokeObjectURL(previewURL);
      previewURL = URL.createObjectURL(result);
      const image = svgImage(previewURL, '匯入的 SVG 預覽');
      preview.replaceChildren(image);
      preview.hidden = false;
      formStatus.textContent = '正在產生預覽…';
      await image.decode();
      if (seq !== reading || page !== currentPage) return;
      draft = result;
      title.value = name ? name.replace(/\.(svg|png|jpe?g)$/i, '').slice(0, 80) : '';
      formStatus.textContent = type ? '向量化完成。請檢查文字、細線與顏色，再選擇新增或取代。' :
        '請選擇新增或取代，再確認儲存。';
    } catch (error) {
      if (seq !== reading || page !== currentPage) return;
      preview.hidden = true;
      preview.replaceChildren();
      formStatus.textContent = error.message || 'SVG 預覽失敗。';
    }
    refreshForm();
  }

  file.addEventListener('change', () => { if (file.files[0]) stage(file.files[0], file.files[0].name); });
  drop.addEventListener('dragover', event => event.preventDefault());
  drop.addEventListener('drop', event => {
    event.preventDefault();
    const dropped = event.dataTransfer.files[0];
    if (dropped) stage(dropped, dropped.name);
  });
  newDialog.addEventListener('paste', event => {
    if (!newDialog.open || !page) return;
    const clipboard = event.clipboardData;
    const image = [...clipboard.files].find(item => /^image\/(svg\+xml|png|jpeg)$/.test(item.type) || /\.(svg|png|jpe?g)$/i.test(item.name)) ||
      [...(clipboard.items || [])].find(item => item.kind === 'file' && /^image\/(svg\+xml|png|jpeg)$/.test(item.type))?.getAsFile();
    if (!image && event.target.matches?.('input[type=text], textarea')) return;
    const svgText = clipboard.getData('image/svg+xml') || clipboard.getData('text/plain');
    if (!image && !/^\s*(?:<\?xml|<svg\b)/i.test(svgText)) {
      if (clipboard.files.length) formStatus.textContent = '請貼上 SVG、PNG 或 JPEG。';
      return;
    }
    event.preventDefault();
    stage(image || new Blob([svgText]), image?.name);
  });
  form.addEventListener('input', refreshForm);
  form.addEventListener('change', refreshForm);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (save.disabled || !form.reportValidity()) return;
    const savedPage = page;
    const savedDraft = draft;
    const replacing = mode.value === 'replace';
    saving = true;
    refreshForm();
    formStatus.textContent = '儲存中…';
    try {
      const items = await request(savedPage, {body: draft, params: {
        mode: mode.value, title: title.value.trim(), description: description.value,
        format: annotationDraft ? 'png' : '', target: replacing ? target.value : ''
      }});
      if (page === savedPage) showingReplies = false;
      updateItems(savedPage, items, replacing);
      if (page !== savedPage) return;
      if (draft === savedDraft) newDialog.close();
      status.textContent = '設計稿已儲存。';
    } catch (error) {
      if (page === savedPage) formStatus.textContent = '儲存失敗。' + error.message;
    } finally {
      saving = false;
      refreshForm();
    }
  });
  box.addEventListener('ssk-view-change', () => syncPage());
})();
