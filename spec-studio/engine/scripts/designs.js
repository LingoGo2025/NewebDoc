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
  const imageUrl = (page, item) => '/__app/design-image/' + encodeURIComponent(page) + '/' + item.id + '.svg';
  const svgImage = (url, alt) => el('img', {src: url, alt, decoding: 'async'});
  const lastReplacement = (items, target) => [...items].reverse().find(item => item.target === target);
  window.sskDesigns = {
    replacement(page, target) {
      const item = lastReplacement(cache.get(page) || [], target);
      return item ? imageUrl(page, item) : '';
    }
  };

  document.head.append(el('style', {textContent: `
    .ssk-design-form [hidden]{display:none!important}
    .ssk-design-form,.ssk-design-list{display:grid;gap:12px;min-width:0}
    .ssk-design-form{padding:14px;border:1px solid #cddfd3;border-radius:10px;background:#fff}
    .ssk-design-form label{display:grid;gap:4px;min-width:0;font-weight:600}
    .ssk-design-fields{display:flex;flex-wrap:wrap;gap:10px;align-items:end}
    .ssk-design-form :is(select,input,button){font:inherit;max-width:100%}
    .ssk-design-form :is(select,input:not([type=file]),button){padding:6px 9px;border:1px solid #b4cac1;border-radius:6px;background:#fff;color:var(--ink)}
    .ssk-design-form button:disabled{opacity:.55}
    .ssk-design-drop{padding:12px;border:1px dashed #91b1a4;border-radius:8px;background:#f6faf8}
    .ssk-design-preview img,.ssk-design-list img{display:block;max-width:100%;max-height:55vh;height:auto;margin-block:8px}
    .ssk-design-list details{padding:8px 12px;border:1px solid #d6e4dc;border-radius:8px;background:white;overflow-wrap:anywhere}
    .ssk-design-list summary{cursor:pointer}
    .ssk-design-list a{margin-inline-end:14px}
    .ssk-design-form [role=status]{margin:0;color:var(--muted)}
  `}));

  const file = el('input', {type: 'file', accept: '.svg,.png,.jpg,.jpeg,image/svg+xml,image/png,image/jpeg'});
  const drop = el('label', {className: 'ssk-design-drop', textContent: '選擇或拖入 SVG、PNG、JPEG，也可以直接貼上圖片'}, file);
  const preview = el('div', {className: 'ssk-design-preview', hidden: true});
  const title = el('input', {type: 'text', required: true, maxLength: 80});
  const mode = el('select', {required: true},
    ...[['', '選擇儲存方式'], ['add', '新增畫面'], ['replace', '取代現有畫面']].map(([value, textContent]) => el('option', {value, textContent})));
  const target = el('select');
  const targetField = el('label', {textContent: '取代哪一張畫面', hidden: true}, target);
  const save = el('button', {type: 'submit', textContent: '確認儲存', disabled: true});
  const status = el('p', {role: 'status'});
  const list = el('div', {className: 'ssk-design-list'});
  const fields = el('div', {className: 'ssk-design-fields'}, el('label', {textContent: '畫面名稱'}, title),
    el('label', {textContent: '儲存方式'}, mode), targetField, save);
  const form = el('form', {className: 'ssk-design-form'}, drop, preview, fields, status);
  panel.append(form, el('h3', {textContent: '已匯入的設計稿'}), list);

  let page = '';
  let draft = null;
  let previewURL = '';
  let reading = 0;
  let saving = false;
  let loadRevision = 0;
  let cancelVectorization = null;

  function clearDraft() {
    reading++;
    cancelVectorization?.();
    draft = null;
    file.value = title.value = mode.value = '';
    preview.hidden = true;
    preview.replaceChildren();
    if (previewURL) URL.revokeObjectURL(previewURL);
    previewURL = '';
    refreshForm();
  }

  function refreshForm() {
    const replacing = mode.value === 'replace';
    targetField.hidden = !replacing;
    target.disabled = !replacing;
    target.required = replacing;
    save.disabled = saving || !draft || !title.value.trim() || !mode.value || (replacing && !target.value);
  }

  function renderList(items) {
    const destinations = new Map(lightbox.designTargets().map(item => [item.key, item]));
    list.replaceChildren();
    if (!items.length) {
      list.append(el('p', {textContent: '這一頁還沒有匯入的設計稿。'}));
      return;
    }
    [...items].reverse().forEach(item => {
      const destination = destinations.get(item.target);
      const state = item.target ? (lastReplacement(items, item.target)?.id === item.id ? '目前使用' : '舊版') : '新增畫面';
      const label = item.title + ' · ' + state + (destination ? '／' + destination.label : '');
      const url = imageUrl(page, item);
      const detail = el('details', {}, el('summary', {textContent: label}),
        el('a', {href: url, download: item.title + '.svg', textContent: '下載 SVG'}));
      if (destination) detail.append(el('a', {href: destination.original, download: '', textContent: '下載專案原始 SVG'}));
      detail.addEventListener('toggle', () => {
        if (detail.open && !detail.querySelector('img')) detail.append(svgImage(url, item.title));
      });
      list.append(detail);
    });
  }

  async function request(pageId, options = {}) {
    const params = new URLSearchParams({page: pageId, ...options.params});
    const response = await fetch('/__app/designs?' + params, {
      method: options.body ? 'POST' : 'GET', body: options.body,
      headers: {'X-SSK-Token': app.token}, cache: 'no-store'
    });
    if (!response.ok) throw new Error((await response.text()).trim() || '無法連線到 App');
    return response.json();
  }

  async function syncPage() {
    const id = lightbox.context()?.screenId || '';
    const next = /^[A-Z][A-Z0-9_-]{0,31}$/.test(id) && !/^API\d/.test(id) ? id : '';
    tab.hidden = !next;
    if (next === page) return;
    page = next;
    const revision = ++loadRevision;
    clearDraft();
    status.textContent = '';
    if (!page) return;
    const selected = page;
    target.replaceChildren(el('option', {value: '', textContent: '選擇畫面'}),
      ...lightbox.designTargets().map(({key, label}) => el('option', {value: key, textContent: label})));
    mode.options[2].disabled = target.options.length < 2;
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
    if (!page || saving) return;
    const currentPage = page;
    const seq = ++reading;
    const isCurrent = () => seq === reading && page === currentPage;
    cancelVectorization?.();
    draft = null;
    mode.value = target.value = '';
    preview.hidden = true;
    preview.replaceChildren();
    status.textContent = '正在讀取圖片…';
    refreshForm();
    try {
      if (blob.size > maxBytes) throw new Error('匯入檔案上限為 10 MB。');
      const type = await imageType(blob);
      if (!isCurrent()) return;
      if (type) status.textContent = '正在把圖片轉成 SVG 向量路徑…';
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
      status.textContent = '正在產生預覽…';
      await image.decode();
      if (seq !== reading || page !== currentPage) return;
      draft = result;
      title.value = name ? name.replace(/\.(svg|png|jpe?g)$/i, '').slice(0, 80) : '';
      status.textContent = type ? '向量化完成。請檢查文字、細線與顏色，再選擇新增或取代。' :
        '請選擇新增或取代，再確認儲存。';
    } catch (error) {
      if (seq !== reading || page !== currentPage) return;
      preview.hidden = true;
      preview.replaceChildren();
      status.textContent = error.message || 'SVG 預覽失敗。';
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
  box.addEventListener('paste', event => {
    if (panel.hidden || !page) return;
    const clipboard = event.clipboardData;
    const image = [...clipboard.files].find(item => /^image\/(svg\+xml|png|jpeg)$/.test(item.type) || /\.(svg|png|jpe?g)$/i.test(item.name)) ||
      [...(clipboard.items || [])].find(item => item.kind === 'file' && /^image\/(svg\+xml|png|jpeg)$/.test(item.type))?.getAsFile();
    if (!image && event.target.matches?.('input[type=text]')) return;
    const svgText = clipboard.getData('image/svg+xml') || clipboard.getData('text/plain');
    if (!image && !/^\s*(?:<\?xml|<svg\b)/i.test(svgText)) {
      if (clipboard.files.length) status.textContent = '請貼上 SVG、PNG 或 JPEG。';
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
    saving = true;
    refreshForm();
    status.textContent = '儲存中…';
    try {
      const items = await request(savedPage, {body: draft, params: {
        mode: mode.value, title: title.value.trim(), target: mode.value === 'replace' ? target.value : ''
      }});
      if (page === savedPage) loadRevision++;
      cache.set(savedPage, items);
      if (page !== savedPage) return;
      lightbox.refreshDesigns(savedPage);
      renderList(items);
      if (draft === savedDraft) clearDraft();
      status.textContent = '設計稿已儲存。';
    } catch (error) {
      if (page === savedPage) status.textContent = '儲存失敗。' + error.message;
    } finally {
      saving = false;
      refreshForm();
    }
  });
  box.addEventListener('ssk-view-change', syncPage);
})();
