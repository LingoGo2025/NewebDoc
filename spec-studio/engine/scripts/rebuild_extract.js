// rebuild.py 注入頁面的擷取程式：只讀取，不點擊、不送出、不改頁面。
// 回傳版面元素（位置與樣式）、共用區域、語意（標題、欄位、按鈕、表格）與站內連結。
// els 每項第一欄是種類：b 方塊、t 文字、i 圖片、v 內嵌 SVG 圖示、o 字型圖示、f 輸入欄位
(() => {
  const doc = document.documentElement;
  const W = Math.max(doc.scrollWidth, innerWidth), H = Math.max(doc.scrollHeight, document.body ? document.body.scrollHeight : 0);
  const sx = scrollX, sy = scrollY;
  const hex = (c) => {
    const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number);
    if (p.length > 3 && p[3] < 0.05) return null;
    return '#' + p.slice(0, 3).map(v => Math.round(v).toString(16).padStart(2, '0')).join('');
  };
  const R = (r) => [Math.round(r.left + sx), Math.round(r.top + sy), Math.round(r.width), Math.round(r.height)];
  const shown = (cs) => cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0.05;
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const els = [], regions = [], seen = new Set();
  const sem = { title: document.title, h: [], fields: [], buttons: [], tables: [], password: false };
  const regionTags = ['header', 'nav', 'footer', 'aside'];
  const regionRoles = /^(banner|navigation|contentinfo|complementary)$/;
  for (const el of document.body.querySelectorAll('*')) {
    if (el.closest('svg') && el.tagName.toLowerCase() !== 'svg') continue;
    const cs = getComputedStyle(el);
    if (!shown(cs)) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    const tag = el.tagName.toLowerCase();
    const box = R(r);
    if (box[0] >= W || box[0] + box[2] <= 0) continue;
    if (regionTags.includes(tag) || regionRoles.test(el.getAttribute('role') || '')) {
      const links = [...el.querySelectorAll('a[href]')].map(a => [clean(a.textContent).slice(0, 40), a.href.split('#')[0],
        a.getClientRects().length > 0 && getComputedStyle(a).visibility !== 'hidden' ? 1 : 0]).filter(l => l[0]);
      regions.push([tag, ...box, clean(el.innerText).slice(0, 600), links.slice(0, 80)]);
    }
    const bg = hex(cs.backgroundColor);
    const bw = parseFloat(cs.borderTopWidth) || 0, bc = bw && cs.borderTopStyle !== 'none' ? hex(cs.borderTopColor) : null;
    const bb = parseFloat(cs.borderBottomWidth) || 0, bbc = !bc && bb && cs.borderBottomStyle !== 'none' ? hex(cs.borderBottomColor) : null;
    const bi = cs.backgroundImage && cs.backgroundImage !== 'none' ? cs.backgroundImage : '';
    if (bg || bc || bbc || bi) {
      const url = (bi.match(/url\("?([^")]+)"?\)/) || [])[1] || '';
      els.push(['b', ...box, bg, bc, Math.round(parseFloat(cs.borderTopLeftRadius) || 0),
        bi.startsWith('linear') ? 'grad' : (url ? 'img' : 0), bi.startsWith('linear') ? bi.slice(0, 160) : url.slice(0, 300), bbc]);
    }
    if (tag === 'svg') {
      if (r.width <= 300 && r.height <= 300) {
        let xml = '';
        try { xml = new XMLSerializer().serializeToString(el); } catch (e) { }
        if (!/xmlns=/.test(xml)) xml = xml.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"');
        if (xml.length <= 20000) { els.push(['v', ...box, xml, hex(cs.color)]); continue; }
      }
      els.push(['i', ...box, el.getAttribute('aria-label') || '', 'svg']);
      continue;
    }
    if (['img', 'video', 'canvas', 'picture', 'iframe'].includes(tag)) {
      if (tag === 'picture') continue;
      const key = box.join(',');
      if (!seen.has(key)) {
        seen.add(key);
        els.push(['i', ...box, el.getAttribute('alt') || el.getAttribute('title') || '', tag === 'img' ? (el.currentSrc || el.src || '').slice(0, 300) : tag]);
      }
      continue;
    }
    if (['input', 'select', 'textarea'].includes(tag)) {
      const type = tag === 'input' ? (el.type || 'text') : tag;
      if (type === 'hidden') continue;
      if (type === 'password') sem.password = true;
      let lab = el.labels && el.labels[0] ? clean(el.labels[0].innerText) : '';
      lab = lab || el.getAttribute('aria-label') || el.getAttribute('title') || '';
      const ph = el.getAttribute('placeholder') || (tag === 'select' && el.options[el.selectedIndex] ? el.options[el.selectedIndex].text : '')
        || (['submit', 'button', 'reset'].includes(type) ? el.value : '');
      els.push(['f', ...box, type, clean(ph).slice(0, 60), hex(cs.backgroundColor), hex(cs.borderTopColor),
        Math.round(parseFloat(cs.borderTopLeftRadius) || 0), hex(cs.color)]);
      if (['submit', 'button', 'reset', 'image'].includes(type)) { sem.buttons.push(clean(el.value || lab).slice(0, 40)); continue; }
      sem.fields.push({ type, label: clean(lab).slice(0, 60), name: el.name || '', placeholder: clean(ph).slice(0, 60), required: !!el.required,
        options: tag === 'select' ? [...el.options].slice(0, 30).map(o => clean(o.text)) : undefined });
      continue;
    }
    const before = getComputedStyle(el, '::before');
    if (!clean(el.textContent) && before.content && !/^(none|normal|""|'')$/.test(before.content)
        && r.width <= 48 && r.height <= 48 && (tag === 'i' || tag === 'span' || /icon|fa-|glyph/i.test(el.className))) {
      els.push(['o', ...box, hex(cs.color)]);
      continue;
    }
    for (const n of el.childNodes) {
      if (n.nodeType !== 3) continue;
      const s = clean(n.textContent);
      if (!s) continue;
      const rg = document.createRange(); rg.selectNodeContents(n);
      const rr = rg.getBoundingClientRect();
      if (rr.width < 1 || rr.height < 1) continue;
      const lines = [...rg.getClientRects()].reduce((acc, q) => (acc.length && Math.abs(acc[acc.length - 1] - q.top) < 2 ? acc : [...acc, q.top]), []).length;
      els.push(['t', ...R(rr), s, Math.round(parseFloat(cs.fontSize)), +cs.fontWeight >= 600 ? 1 : 0, hex(cs.color), lines || 1, tag,
        cs.textAlign === 'center' ? 'c' : (cs.textAlign === 'right' ? 'r' : ''), cs.textDecorationLine === 'underline' ? 1 : 0]);
    }
    if (/^h[1-6]$/.test(tag)) sem.h.push([tag, clean(el.innerText).slice(0, 80)]);
    if (tag === 'button' || el.getAttribute('role') === 'button' || (tag === 'a' && /btn|button/i.test(el.className)))
      sem.buttons.push(clean(el.innerText).slice(0, 40));
    if (tag === 'table') sem.tables.push({ caption: el.caption ? clean(el.caption.innerText) : '',
      columns: [...el.querySelectorAll('thead th, tr:first-child th')].map(t => clean(t.innerText)).filter(Boolean).slice(0, 20),
      rows: el.querySelectorAll('tbody tr').length });
  }
  sem.buttons = [...new Set(sem.buttons.filter(Boolean))];
  const links = [], linkSeen = new Set();
  for (const a of document.querySelectorAll('a[href]')) {
    const href = a.href.split('#')[0];
    if (!href.startsWith('http') || linkSeen.has(href)) continue;
    linkSeen.add(href);
    links.push([href, clean(a.textContent).slice(0, 40)]);
  }
  return { url: location.href, viewport: [innerWidth, innerHeight], size: [W, H], bodyBg: hex(getComputedStyle(document.body).backgroundColor)
      || hex(getComputedStyle(doc).backgroundColor) || '#ffffff', font: getComputedStyle(document.body).fontFamily, els, regions, sem, links };
})()
