// rebuild.py 注入頁面的擷取程式：只讀取，不點擊、不送出、不改頁面。
// 回傳版面元素（位置與樣式）、共用區域（含選單樹）、語意（標題、欄位、按鈕、表格、隱藏內容）與站內連結。
// els 每項第一欄是種類：b 方塊、t 文字、i 圖片、v 內嵌 SVG 圖示、o 字型圖示、f 輸入欄位。
// z 與 els 等長：畫的上下層（一串數字，逐位比較，小的先畫；相同時照網頁順序）。同網域的 iframe／frame 一併讀進來。
(() => {
  const root = document.documentElement;
  const W = Math.max(root.scrollWidth, innerWidth), H = Math.max(root.scrollHeight, document.body ? document.body.scrollHeight : 0);
  const hex = (c) => {
    const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number);
    if (p.length > 3 && p[3] < 0.05) return null;
    return '#' + p.slice(0, 3).map(v => Math.round(v).toString(16).padStart(2, '0')).join('');
  };
  const alpha = (c) => {   // 背景色的透明度（半透明遮罩、深色字底）；不透明時回傳 1
    const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return 1;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean); if (p.length < 4) return 1;
    const a = p[3].endsWith('%') ? parseFloat(p[3]) / 100 : +p[3];
    return a >= 0.98 ? 1 : Math.round(a * 100) / 100;
  };
  const weight = (v) => { const n = parseInt(v, 10) || 400; return n >= 700 ? 1 : (n <= 400 ? 0 : n); };
  const shown = (cs) => cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0.05;
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  // 去掉一般錨點（#top），保留以 # 切換畫面的路由（#/member、#!/order）
  const page = (h) => { const i = h.indexOf('#'); return i < 0 || /^!?\//.test(h.slice(i + 1)) ? h : h.slice(0, i); };
  const gcs = (el, ps) => el.ownerDocument.defaultView.getComputedStyle(el, ps);
  const PUA = /[-]/;
  const textW = (s, fs) => [...s].reduce((a, ch) => a + (/[⺀-￯]/.test(ch) ? fs : fs * 0.58), 0);
  const els = [], z = [], ph = [], regions = [], seen = new Set(), tableDone = new Set();
  window.__sskCrop = {};
  const sem = { title: document.title, h: [], fields: [], buttons: [], tables: [], password: false, frames: [],
                hidden: { panels: [], modals: [], collapsed: [], menus: [], messages: [] } };
  const links = [], linkSeen = new Set();
  const regionTags = ['header', 'nav', 'footer', 'aside'];
  const regionRoles = /^(banner|navigation|contentinfo|complementary)$/;
  const push = (arr, v, max = 20) => { v = clean(v); if (v && arr.length < max && !arr.includes(v)) arr.push(v); };

  // 上下層（照 CSS 堆疊規則簡化）：每個元素記一串數字，逐位比較、小的先畫。
  // 有 z-index 的定位元素開一層新的堆疊；同一層裡：一般內容（-0.5）→ 沒設 z-index 的定位元素（0）→ z-index 大的。
  const memo = new Map(), frameBase = new Map();
  const layer = (el) => {   // 回傳 [本元素的順序, 子元素所屬的堆疊]
    const d = el && el.ownerDocument;
    if (!el || el === d.body || el === d.documentElement) { const b = frameBase.get(d) || []; return [b, b]; }
    if (memo.has(el)) return memo.get(el);
    const cs = gcs(el), [kp, cp] = layer(el.parentElement);
    let v;
    if (cs.position !== 'static' && cs.zIndex !== 'auto') { const k = [...cp, parseInt(cs.zIndex, 10) || 0]; v = [k, k]; }
    else if (cs.position === 'fixed' || cs.position === 'sticky') { const k = [...cp, 0]; v = [k, k]; }
    else if (cs.position !== 'static') v = [[...cp, 0], cp];
    else v = [kp.length > cp.length ? kp : [...cp, -0.5], cp];
    memo.set(el, v);
    return v;
  };

  // 文字（不含指定元素與表單控制項自己的文字）
  const textOf = (node, skip) => {
    if (!node) return '';
    const tw = node.ownerDocument.createTreeWalker(node, NodeFilter.SHOW_TEXT);
    let out = '', n;
    while ((n = tw.nextNode())) {
      const p = n.parentElement;
      if (!p || (skip && skip.contains(n)) || p.closest('select,option,textarea,button,script,style,noscript')) continue;
      out += ' ' + n.nodeValue;
      if (out.length > 200) break;
    }
    return clean(out);
  };
  // 樣式表產生的文字（::before／::after 的 content），例如必填的「*」、「NEW」標籤；字型圖示（私用區字元）不算
  const pseudoText = (el, ps) => {
    const pc = gcs(el, ps), c = pc.content;
    if (!c || c === 'none' || c === 'normal' || pc.display === 'none' || pc.visibility === 'hidden') return null;
    const m = c.match(/^"([\s\S]*)"$/) || c.match(/^'([\s\S]*)'$/);
    if (!m) return null;
    const t = clean(m[1].replace(/\\([0-9a-fA-F]{1,6}) ?/g, (_, h) => String.fromCodePoint(parseInt(h, 16))).replace(/\\(.)/g, '$1'));
    return t && t.length <= 30 && !PUA.test(t) ? { t, pc } : null;
  };
  const hasStar = (node) => {
    if (!node) return false;
    if (/[*＊]|必填/.test(node.textContent || '')) return true;
    for (const e of [node, ...node.querySelectorAll('*')].slice(0, 30))
      for (const ps of ['::before', '::after']) { const p = pseudoText(e, ps); if (p && /[*＊]/.test(p.t)) return true; }
    return false;
  };
  const tidy = (s) => clean((s || '').replace(/[*＊]|必填/g, '')).replace(/^[：:]+|[：:]+$/g, '').trim().slice(0, 60);

  // 欄位名稱：<label>、aria、表格排版的前一格、前面的文字；單選／核取另記群組名稱（fieldset 的 legend 或前一格）
  const prevCell = (el) => {
    const cell = el.closest('td,th');
    if (!cell) return null;
    let p = cell.previousElementSibling;
    while (p && !textOf(p)) p = p.previousElementSibling;
    return p;
  };
  const prevText = (el) => {
    let n = el;
    for (let hop = 0; n && hop < 3; hop++, n = n.parentElement) {
      let s = n.previousSibling;
      while (s) {
        if (s.nodeType === 3 && clean(s.nodeValue)) return { text: clean(s.nodeValue), src: s.parentElement };
        if (s.nodeType === 1 && s.getClientRects().length === 0) { s = s.previousSibling; continue; }   // 隱藏的彈窗、說明不算
        if (s.nodeType === 1) {
          if (s.matches('input,select,textarea,button,table,ul,ol,dl,form,fieldset,section,article,header,nav,footer,aside,h1,h2,h3,img,svg,iframe')
              || s.querySelector('input,select,textarea,table')) return null;   // 表格、清單、區塊標題不是欄位名稱
          const t = textOf(s);
          if (t) return t.length <= 30 ? { text: t, src: s } : null;
        }
        s = s.previousSibling;
      }
      if (n.parentElement && (n.parentElement.matches('form,td,th,li,fieldset,body') || n.parentElement.children.length > 4)) break;
    }
    return null;
  };
  // 一個 <label> 包了好幾個欄位（「會員類型： ○不限定 ○個人 ○企業」）：只取第一個欄位前面的文字當名稱
  const leadText = (box) => {
    const first = box.querySelector('input:not([type=hidden]),select,textarea');
    const tw = box.ownerDocument.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    let out = '', n;
    while ((n = tw.nextNode()) && !(first.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING)) out += ' ' + n.nodeValue;
    return clean(out);
  };
  const afterText = (el) => {   // 單選／核取鈕後面的選項文字
    const s = el.nextSibling;
    if (s && s.nodeType === 3 && clean(s.nodeValue)) return clean(s.nodeValue).slice(0, 30);
    const e = el.nextElementSibling;
    return e && !e.matches('input,select,textarea') ? textOf(e).slice(0, 30) : '';
  };
  const fieldInfo = (el, type) => {
    const doc = el.ownerDocument;
    let label = '', src = null;
    const lb = el.getAttribute('aria-labelledby');
    if (lb) label = lb.split(/\s+/).map(i => { const e = doc.getElementById(i); return e ? clean(e.textContent) : ''; }).join(' ');
    const choice = type === 'radio' || type === 'checkbox';
    let group = '', gsrc = null;
    const wrap = (el.labels && el.labels[0]) || el.closest('label');   // 包在 <label> 裡的第二個欄位不算 labels
    if (!label && wrap) {
      src = wrap;
      if (src.querySelectorAll('input:not([type=hidden]),select,textarea').length > 1) {
        const lead = leadText(src);
        if (choice) { label = afterText(el); if (lead) { group = lead; gsrc = src; } }
        else label = lead;
      } else label = textOf(src, el);
    }
    if (!label) label = el.getAttribute('aria-label') || el.getAttribute('title') || '';
    if (choice && !label) label = afterText(el);   // 選項文字常在後面：<input> 不限定
    if (!group && (choice || !label)) {
      const fs = el.closest('fieldset'), lg = fs && fs.querySelector('legend');
      if (lg) { gsrc = lg; group = textOf(lg); }
      if (!group) { const pc = prevCell(el); if (pc) { gsrc = pc; group = textOf(pc); } }
      if (!group && !choice) { const pt = prevText(el); if (pt) { gsrc = pt.src; group = pt.text; } }
    }
    if (!choice && !label) { label = group; src = gsrc; group = ''; }
    const req = el.required || el.getAttribute('aria-required') === 'true' || hasStar(src) || hasStar(gsrc);
    const rules = {};
    for (const a of ['maxlength', 'minlength', 'pattern', 'min', 'max', 'accept']) { const v = el.getAttribute(a); if (v && v !== '-1') rules[a] = v.slice(0, 60); }
    if (['email', 'tel', 'number', 'date', 'url', 'datetime-local', 'month', 'time'].includes(type)) rules.format = type;
    return { label: tidy(label), group: tidy(group), required: !!req, rules };
  };

  // 選單樹：區域裡最上層清單的每一項（名稱、連結、子選單連結，含滑鼠移上去才出現的）
  const menuTree = (el) => {
    const lists = [...el.querySelectorAll('ul,ol')].filter(u => { const up = u.parentElement && u.parentElement.closest('ul,ol'); return !up || !el.contains(up); });
    const items = [];
    for (const ul of lists) for (const li of ul.children) {
      if (li.tagName !== 'LI') continue;
      const sub = li.querySelector('ul,ol') || li.querySelector('[class*="submenu"],[class*="sub-menu"],[class*="dropdown-menu"],[class*="mega"]:not(a)');
      const name = textOf(li, sub && sub !== li ? sub : null).slice(0, 30);
      const a = li.querySelector('a[href]');
      const kids = sub ? [...sub.querySelectorAll('a[href]')].map(x => [clean(x.textContent).slice(0, 30), page(x.href)]).filter(k => k[0]).slice(0, 40) : [];
      if (name || kids.length) items.push([name, a && !(sub && sub.contains(a)) ? page(a.href) : '', kids]);
      if (items.length >= 40) return items;
    }
    return items;
  };

  // 繪製階段（同一層裡）：瀏覽器先畫所有區塊元素的底色與框線（0），再畫文字、圖片、行內元素（1）。
  // 在行內區塊（inline-block 等）裡的元素整組照行內內容畫。
  const inlineAnc = new Map();
  const inInline = (el) => {
    if (inlineAnc.has(el)) return inlineAnc.get(el);
    let v = 0;
    const p = el.parentElement;
    if (p && p !== p.ownerDocument.body && p !== p.ownerDocument.documentElement) {
      const pc = gcs(p);
      v = /^inline/.test(pc.display) ? 1 : (pc.position !== 'static' ? 0 : inInline(p));
    }
    inlineAnc.set(el, v);
    return v;
  };
  const phase = (item, el, pseudo) => {
    const k = item[0];
    if (k !== 'b' && !(k === 'i' && el.tagName === 'IMG')) return 1;
    const d = pseudo ? (gcs(el, pseudo === true ? '::after' : pseudo).display) : gcs(el).display;
    if (/^inline/.test(d)) return 1;
    return inInline(el);
  };
  // 方塊：['b', x, y, w, h, 底色, 一致的框線色, 圓角, 背景圖種類, 背景圖, 下框線色(舊), 底色透明度, 框線, 陰影]
  // 框線：四邊一致時 [寬, 虛線(0 實線、1 虛線、2 點線)]；不一致時 [[邊(t/r/b/l), 寬, 色, 虛線], …]
  const dashOf = (st) => st === 'dashed' ? 1 : (st === 'dotted' ? 2 : 0);
  const shadowOf = (v) => {   // 第一層外陰影：[dx, dy, 模糊, 色, 透明度]
    if (!v || v === 'none' || /inset/.test(v.split(/,(?![^(]*\))/)[0])) return null;
    const first = v.split(/,(?![^(]*\))/)[0], c = (first.match(/rgba?\([^)]+\)|#[0-9a-f]{3,8}/i) || [])[0];
    const n = first.replace(/rgba?\([^)]+\)|#[0-9a-f]{3,8}/ig, '').trim().split(/\s+/).map(parseFloat);
    if (!c || n.length < 2 || alpha(c) < 0.03) return null;
    return [n[0] || 0, n[1] || 0, n[2] || 0, hex(c.replace(/,\s*[\d.]+\)$/, ')').replace('rgba', 'rgb')) || '#000000', alpha(c)];
  };
  const boxItem = (cs, box) => {
    const bg = hex(cs.backgroundColor);
    const sides = [['t', 'Top'], ['r', 'Right'], ['b', 'Bottom'], ['l', 'Left']].map(([k, n]) => {
      const w = parseFloat(cs[`border${n}Width`]) || 0, st = cs[`border${n}Style`];
      return w > 0 && st !== 'none' && st !== 'hidden' && hex(cs[`border${n}Color`]) ? [k, Math.round(w * 10) / 10, hex(cs[`border${n}Color`]), dashOf(st)] : null;
    });
    const on = sides.filter(Boolean);
    const same = on.length === 4 && on.every(x => x[1] === on[0][1] && x[2] === on[0][2] && x[3] === on[0][3]);
    const bi = cs.backgroundImage && cs.backgroundImage !== 'none' ? cs.backgroundImage : '';
    const sh = shadowOf(cs.boxShadow);
    if (!bg && !on.length && !bi && !sh) return null;
    const url = (bi.match(/url\("?([^")]+)"?\)/) || [])[1] || '';
    const grad = /^(linear|radial|conic|repeating)/.test(bi);
    return ['b', ...box, bg, same ? on[0][2] : null, Math.round(parseFloat(cs.borderTopLeftRadius) || 0),
      grad ? 'grad' : (url ? 'img' : 0), grad ? bi.slice(0, 160) : url.slice(0, 300), null,
      bg ? alpha(cs.backgroundColor) : 1, same ? [on[0][1], on[0][3]] : (on.length ? on : null), sh];
  };
  // 裝飾用的 ::before／::after（標題下的短線、色塊）：位置依定位方式估算
  const pseudoBox = (el, ps, box, cs) => {
    const pc = gcs(el, ps);
    if (!/^("|')\1$/.test(pc.content || '') || pc.display === 'none') return null;
    const w = parseFloat(pc.width), h = parseFloat(pc.height);
    if (!(w >= 1 && h >= 1)) return null;
    const px = (v) => parseFloat(v) || 0;
    const m = (pc.transform || '').match(/matrix\(([^)]+)\)/), t = m ? m[1].split(',').map(parseFloat) : [1, 0, 0, 1, 0, 0];
    let x, y;
    if (pc.position === 'absolute' || pc.position === 'fixed') {
      const bx = box[0] + px(cs.borderLeftWidth), by = box[1] + px(cs.borderTopWidth);
      const iw = box[2] - px(cs.borderLeftWidth) - px(cs.borderRightWidth), ih = box[3] - px(cs.borderTopWidth) - px(cs.borderBottomWidth);
      x = pc.left !== 'auto' ? bx + px(pc.left) : (pc.right !== 'auto' ? bx + iw - px(pc.right) - w : box[0]);
      y = pc.top !== 'auto' ? by + px(pc.top) : (pc.bottom !== 'auto' ? by + ih - px(pc.bottom) - h : box[1]);
    } else if (pc.display === 'block' && cs.display !== 'flex' && cs.display !== 'grid') {
      x = box[0] + px(cs.borderLeftWidth) + px(cs.paddingLeft) + px(pc.marginLeft);
      y = ps === '::before' ? box[1] + px(cs.borderTopWidth) + px(cs.paddingTop) + px(pc.marginTop)
        : box[1] + box[3] - px(cs.borderBottomWidth) - px(cs.paddingBottom) - px(pc.marginBottom) - h;
      if (pc.position === 'relative') { x += px(pc.left); y += px(pc.top); }
    } else return null;
    const it = boxItem(pc, [Math.round(x + t[4]), Math.round(y + t[5]), Math.round(w * t[0]), Math.round(h * t[3])]);
    return it && it[3] >= 1 && it[4] >= 1 ? it : null;
  };

  // 熱區：畫面上每個連結（含點擊換頁）的位置與目的網址，給燈箱「點了換頁」用：[x, y, w, h, 網址, 文字, 來源]（來源 m 選單、a 內容）
  const hot = [], hotSeen = new Set();
  // 按鈕的去向（不按下去，只讀網頁的程式碼）：[x, y, w, h, 文字, 種類, 去向]。種類 nav 換頁（去向是網址，也記成熱區）、
  // post 送出表單（去向是送往的網址）、modal 開彈窗（去向是彈窗標題）、js 呼叫程式但看不出去向
  const acts = [], actSeen = new Set();
  const isBtn = (el) => { const t = el.tagName; return t === 'BUTTON' || el.getAttribute('role') === 'button' ||
    (t === 'INPUT' && /^(button|submit|image)$/i.test(el.type)) || (t === 'A' && /btn|button/i.test(el.className)); };
  const fnSrc = (code, win) => {   // onclick 裡呼叫的函式：取出它的原始碼（只看一層）
    let out = '';
    for (const m of (code || '').matchAll(/([A-Za-z_$][\w$.]*)\s*\(/g)) {
      try { const fn = m[1].split('.').reduce((o, k) => o && o[k], win); if (typeof fn === 'function') out += '\n' + Function.prototype.toString.call(fn).slice(0, 4000); } catch (e) {}
    }
    return out;
  };
  const jqSrc = (el, win) => {   // jQuery 綁的點擊（直接綁在按鈕上，或委派在上層、選擇器對得上）
    const jq = win.jQuery;
    if (!jq || !jq._data) return '';
    let out = '';
    for (let n = el; n; n = n.parentNode) {
      let ev;
      try { ev = jq._data(n, 'events'); } catch (e) { ev = null; }
      for (const h of (ev && (ev.click || []).concat(ev.mousedown || [], ev.mouseup || [])) || []) {
        if (n !== el && !(h.selector && el.matches && (() => { try { return el.matches(h.selector) || !!el.closest(h.selector); } catch (e) { return false; } })())) continue;
        try { out += '\n' + Function.prototype.toString.call(h.handler).slice(0, 4000); } catch (e) {}
      }
      if (n === el.ownerDocument) break;
    }
    return out;
  };
  const modalName = (sel, doc) => {
    let m;
    try { m = sel && doc.querySelector(sel); } catch (e) { m = null; }
    if (!m) return sel ? sel.replace(/^#/, '') : '';
    const t = m.querySelector('.modal-title,[class*="title"],h1,h2,h3,h4,h5');
    if (t && clean(t.textContent)) return clean(t.textContent).slice(0, 40);
    const first = [...m.querySelectorAll('*')].find(n => !n.closest('button,.close,script,style,select') && !n.children.length && clean(n.textContent));
    return first ? clean(first.textContent).replace(/[：:]$/, '').slice(0, 30) : sel.replace(/^#/, '');   // 沒有標題：用第一行文字
  };
  const btnAct = (el, box, doc) => {
    if (acts.length >= 300 || !isBtn(el)) return null;
    if (el.matches('[role="tab"],[data-toggle="tab"],[data-bs-toggle="tab"],[data-toggle="pill"],[data-bs-toggle="pill"]')) return null;   // 頁籤另外處理
    if (el.tagName === 'A') {   // 有網址的連結（樣式做成按鈕）：已經是連結熱區
      const h = (el.getAttribute('href') || '').trim();
      if (h && !h.startsWith('#') && !/^javascript:/i.test(h)) return null;
    }
    const label = clean(el.innerText || el.value || el.getAttribute('title') || el.getAttribute('aria-label') || '').slice(0, 40);
    if (!label) return null;
    const win = doc.defaultView || window;
    const push = (kind, dest) => {
      const k = box.join(',') + kind;
      if (actSeen.has(k)) return null;
      actSeen.add(k);
      acts.push([...box, label, kind, dest || '']);
      return [kind, dest];
    };
    const tg = el.getAttribute('data-toggle') || el.getAttribute('data-bs-toggle') || '';
    if (/modal/.test(tg)) return push('modal', modalName(el.getAttribute('data-target') || el.getAttribute('data-bs-target') || el.getAttribute('href'), doc));
    const code = (el.getAttribute('onclick') || '') + fnSrc(el.getAttribute('onclick'), win) + jqSrc(el, win);
    const nav = code.match(JS_NAV);
    if (nav && !/^\s*[#{]/.test(nav[1])) {
      try { return push('nav', page(new URL(nav[1].trim(), doc.baseURI).href)); } catch (e) {}
    }
    const aj = code.match(/\$\.(?:ajax|post|get)\s*\(\s*(?:\{[^}]*?url\s*:\s*)?['"]([^'"]+)['"]|url\s*:\s*['"]([^'"]+)['"]|fetch\(\s*['"]([^'"]+)['"]/);
    let ajUrl = aj && (aj[1] || aj[2] || aj[3]);
    if (!ajUrl && /ajax|\.post\(|fetch\(|XMLHttpRequest/i.test(code)) {   // 網站自己的送出函式（AjaxWork(send_url…)）：網址寫在 url = "…"
      const m2 = code.match(/\burl\s*[:=]\s*['"]([^'"]{3,})['"]/i);
      if (m2) ajUrl = /^(https?:)?\/|^\./.test(m2[1]) ? m2[1] : '/' + m2[1];   // 「main/…」這類接在網站根目錄後面
    }
    const md = code.match(/['"](#[\w-]+)['"]\s*\)\s*\.modal\(|\.modal\(\s*['"]show/);
    if (md) return push('modal', modalName(md[1], doc));
    const f = el.form || el.closest('form');
    const submit = (el.tagName === 'BUTTON' && (el.getAttribute('type') || 'submit').toLowerCase() === 'submit') || (el.tagName === 'INPUT' && /^(submit|image)$/i.test(el.type));
    if (f && (submit || /\.submit\(\)/.test(code))) {
      let u = '';
      try { u = page(new URL(f.getAttribute('action') || doc.location.href, doc.baseURI).href); } catch (e) {}
      if ((f.getAttribute('method') || 'get').toLowerCase() === 'get') return push('nav', u);
      return push('post', u);
    }
    if (ajUrl) {   // 背景送出（$.ajax、$.post、fetch）：不換頁
      try { return push('ajax', page(new URL(ajUrl.trim(), doc.baseURI).href)); } catch (e) {}
    }
    if (/查詢|搜尋|搜索|篩選|search/i.test(label)) return push('search', '');   // 查詢鈕：結果在本頁（查詢結果另列待補清單）
    return push('js', '');
  };
  const hotspot = (el, box, doc) => {
    const act = btnAct(el, box, doc);
    if (act && act[0] === 'nav' && act[1] && hot.length < 400) {
      const k = box.join(',') + act[1];   // 程式碼裡讀出的換頁（jQuery 綁定、onclick 呼叫的函式、GET 表單）：記成熱區與連結
      if (!hotSeen.has(k) && act[1].startsWith('http')) { hotSeen.add(k); hot.push([...box, act[1], clean(el.innerText || el.value || '').slice(0, 40), el.closest(MENU) ? 'm' : 'a']); }
    }
    if (act && act[0] === 'nav' && act[1] && act[1].split('#')[0] !== doc.location.href.split('#')[0]) addLink(act[1], el.innerText || el.value || '', el.closest(MENU) ? 'm' : 'j', doc.baseURI, el);
    if (hot.length >= 400 || !el.matches('a[href],[onclick],[data-href],[data-url],[data-link]')) return;
    let raw = el.tagName === 'A' ? el.getAttribute('href') : null;
    if (raw === null) {
      const m = (el.getAttribute('onclick') || '').match(JS_NAV);
      raw = m ? m[1] : (el.getAttribute('data-href') || el.getAttribute('data-url') || el.getAttribute('data-link'));
    }
    if (!raw || /^\s*(javascript|mailto|tel|data):|^\s*[#{]/i.test(raw)) return;
    let href;
    try { href = page(new URL(raw.trim(), doc.baseURI).href); } catch (e) { return; }
    const k = box.join(',') + href;
    if (!href.startsWith('http') || hotSeen.has(k)) return;
    hotSeen.add(k);
    hot.push([...box, href, clean(el.textContent || el.getAttribute('title') || el.getAttribute('aria-label') || '').slice(0, 40), el.closest(MENU) ? 'm' : 'a']);
  };
  const walk = (doc, ox, oy, clip, depth) => {
    if (!doc.body) return;
    const sx = depth ? 0 : scrollX, sy = depth ? 0 : scrollY;
    const R = (r) => [Math.round(r.left + sx + ox), Math.round(r.top + sy + oy), Math.round(r.width), Math.round(r.height)];
    const add = (item, el, pseudo) => {
      ph.push(phase(item, el, pseudo));
      // 之後要截圖裁切的元素記下來：裁切前重新量位置（擷取後版面若有位移，照現在的位置裁）
      if (!pseudo && el.ownerDocument === document && (item[0] === 'i' || item[0] === 'o' || (item[0] === 'b' && item[8]))) window.__sskCrop[els.length] = el;
      els.push(item); z.push(layer(el)[0]);
    };
    const fieldStart = sem.fields.length;
    for (const el of doc.body.querySelectorAll('*')) {
      if (el.closest('svg') && el.tagName.toLowerCase() !== 'svg') continue;
      const cs = gcs(el);
      if (!shown(cs)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      const tag = el.tagName.toLowerCase();
      const box = R(r);
      if (box[0] >= W || box[0] + box[2] <= 0) continue;
      if (clip && (box[0] >= clip[0] + clip[2] || box[0] + box[2] <= clip[0] || box[1] >= clip[1] + clip[3] || box[1] + box[3] <= clip[1])) continue;
      hotspot(el, box, doc);
      if (regionTags.includes(tag) || regionRoles.test(el.getAttribute('role') || '')) {
        const rl = [...el.querySelectorAll('a[href]')].map(a => [clean(a.textContent).slice(0, 40), page(a.href),
          a.getClientRects().length > 0 && gcs(a).visibility !== 'hidden' ? 1 : 0]).filter(l => l[0]);
        regions.push([tag, ...box, clean(el.innerText).slice(0, 600), rl.slice(0, 80), menuTree(el)]);
      }
      if (!tableDone.has(el)) { const it = boxItem(cs, box); if (it) add(it, el); }
      if (tag === 'table') {
        // 瀏覽器先畫完整張表的底色與框線、再畫格子裡的內容：表格各部分在這裡先畫，
        // 跨列的合併儲存格才不會被後面幾列的底色蓋掉。列的框線只畫在本列自己的格子範圍（不穿過上一列延伸下來的合併格）
        const own = (x) => x.closest('table') === el;
        for (const sel of ['thead,tbody,tfoot', 'tr', 'td,th']) {
          for (const part of el.querySelectorAll(sel)) {
            if (!own(part)) continue;
            tableDone.add(part);
            const pcs = gcs(part);
            if (!shown(pcs)) continue;
            const pr = part.getBoundingClientRect();
            if (pr.width < 2 || pr.height < 2) continue;
            const it = boxItem(pcs, R(pr));
            if (!it) continue;
            if (part.tagName === 'TR' && part.cells.length) {
              const cr = [...part.cells].map(c => c.getBoundingClientRect());
              const l = Math.min(...cr.map(q => q.left)), rr = Math.max(...cr.map(q => q.right));
              const lines = Array.isArray(it[12]) && Array.isArray(it[12][0]) ? it[12] : (it[6] ? ['t', 'r', 'b', 'l'].map(k => [k, it[12][0], it[6], it[12][1]]) : []);
              const ub = R({ left: l, top: pr.top, width: rr - l, height: pr.height });
              // 列的底色只畫在本列自己的格子裡（跨列合併格底下不畫下一列的底色）
              if (it[5] || it[8]) cr.forEach((q, j) => add(['b', ...R(q), it[5], null, 0, it[8], it[9], null, it[11], null, null], part.cells[j]));
              if (lines.length) add(['b', ...ub, null, null, 0, 0, '', null, 1, lines, null], part);
              continue;
            }
            add(it, part);
          }
        }
      }
      for (const ps of ['::before', '::after']) { const it = pseudoBox(el, ps, box, cs); if (it) add(it, el, ps); }
      if (tag === 'iframe' || tag === 'frame') {   // 同網域的內嵌頁面一併讀進來；跨網域的畫灰框（框線照原樣）
        let inner = null;
        try { inner = el.contentDocument; } catch (e) { inner = null; }
        const src = el.getAttribute('src') || '';
        if (inner && inner.body && depth < 3 && box[2] > 30 && box[3] > 30) {
          const fx = box[0] + el.clientLeft + (parseFloat(cs.paddingLeft) || 0), fy = box[1] + el.clientTop + (parseFloat(cs.paddingTop) || 0);
          frameBase.set(inner, [...layer(el)[0], 0]);
          sem.frames.push([src.slice(0, 200), 1]);
          walk(inner, fx, fy, [fx, fy, el.clientWidth || box[2], el.clientHeight || box[3]], depth + 1);
          continue;
        }
        sem.frames.push([src.slice(0, 200), 0]);
      }
      if (tag === 'svg') {
        if (r.width <= 300 && r.height <= 300) {
          let xml = '';
          try { xml = new XMLSerializer().serializeToString(el); } catch (e) { }
          if (!/xmlns=/.test(xml)) xml = xml.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"');
          if (xml.length <= 20000) { add(['v', ...box, xml, hex(cs.color)], el); continue; }
        }
        add(['i', ...box, el.getAttribute('aria-label') || '', 'svg'], el);
        continue;
      }
      if (['img', 'video', 'canvas', 'picture', 'iframe', 'frame'].includes(tag)) {
        if (tag === 'picture') continue;
        const key = box.join(',');
        if (!seen.has(key)) {
          seen.add(key);
          add(['i', ...box, el.getAttribute('alt') || el.getAttribute('title') || '', tag === 'img' ? (el.currentSrc || el.src || '').slice(0, 300) : tag], el);
        }
        continue;
      }
      if (['input', 'select', 'textarea'].includes(tag)) {
        const type = tag === 'input' ? (el.type || 'text') : tag;
        if (type === 'hidden') continue;
        if (type === 'password') sem.password = true;
        const ph = el.getAttribute('placeholder') || (tag === 'select' && el.options[el.selectedIndex] ? el.options[el.selectedIndex].text : '')
          || (['submit', 'button', 'reset'].includes(type) ? el.value : '');
        add(['f', ...box, type, clean(ph).slice(0, 60), hex(cs.backgroundColor), hex(cs.borderTopColor),
          Math.round(parseFloat(cs.borderTopLeftRadius) || 0), hex(cs.color)], el);
        if (['submit', 'button', 'reset', 'image'].includes(type)) { sem.buttons.push(clean(el.value || el.getAttribute('aria-label') || '').slice(0, 40)); continue; }
        const info = fieldInfo(el, type);
        const f = { type, label: info.label, name: el.name || '', placeholder: clean(ph).slice(0, 60), required: info.required };
        if (info.group) f.group = info.group;
        if (Object.keys(info.rules).length) f.rules = info.rules;
        if (tag === 'select') f.options = [...el.options].slice(0, 30).map(o => clean(o.text));
        sem.fields.push(f);
        continue;
      }
      // 樣式表產生的文字：畫成文字（位置依元素的文字前後估算）
      const pseudos = [];
      for (const ps of ['::before', '::after']) {
        const p = pseudoText(el, ps);
        if (!p) continue;
        const fs = parseFloat(p.pc.fontSize) || 14, w = Math.round(textW(p.t, fs)), h = Math.round(fs * 1.3);
        let x, y;
        if (p.pc.position === 'absolute' || p.pc.position === 'fixed') { x = ps === '::before' ? box[0] : box[0] + box[2] - w; y = box[1]; }
        else {
          const rg = doc.createRange(); rg.selectNodeContents(el);
          const rs = [...rg.getClientRects()].filter(q => q.width > 0);
          const q = ps === '::before' ? rs[0] : rs[rs.length - 1];
          x = q ? (ps === '::before' ? Math.round(q.left + sx + ox) - w : Math.round(q.right + sx + ox)) : (ps === '::before' ? box[0] : box[0] + box[2] - w);
          y = q ? Math.round(q.top + sy + oy) : box[1];
        }
        add(['t', x, y, w, h, p.t, Math.round(fs), weight(p.pc.fontWeight), hex(p.pc.color), 1, 'pseudo', '', 0], el);
        pseudos.push(p.t);
      }
      const before = gcs(el, '::before');
      if (!pseudos.length && !clean(el.textContent) && before.content && !/^(none|normal|""|'')$/.test(before.content)
          && r.width <= 48 && r.height <= 48 && (tag === 'i' || tag === 'span' || /icon|fa-|glyph/i.test(el.className))) {
        add(['o', ...box, hex(cs.color)], el);
        continue;
      }
      for (const n of el.childNodes) {
        if (n.nodeType !== 3) continue;
        const s = clean(n.textContent);
        if (!s) continue;
        const rg = doc.createRange(); rg.selectNodeContents(n);
        const rr = rg.getBoundingClientRect();
        if (rr.width < 1 || rr.height < 1) continue;
        if (/^[\uE000-\uF8FF\s]+$/.test(s)) { add(['o', ...R(rr), hex(cs.color)], el); continue; }   // 字型圖示寫在文字裡（私用區字元）：當圖示裁切
        const lines = [...rg.getClientRects()].reduce((acc, q) => (acc.length && Math.abs(acc[acc.length - 1] - q.top) < 2 ? acc : [...acc, q.top]), []).length;
        add(['t', ...R(rr), s, Math.round(parseFloat(cs.fontSize)), weight(cs.fontWeight), hex(cs.color), lines || 1, tag,
          cs.textAlign === 'center' ? 'c' : (cs.textAlign === 'right' ? 'r' : ''), cs.textDecorationLine === 'underline' ? 1 : 0], el);
      }
      if (/^h[1-6]$/.test(tag)) sem.h.push([tag, clean(el.innerText).slice(0, 80)]);
      if (tag === 'button' || el.getAttribute('role') === 'button' || (tag === 'a' && /btn|button/i.test(el.className)))
        sem.buttons.push(clean(el.innerText).slice(0, 40));
      if (tag === 'table') sem.tables.push(tableInfo(el));
    }
    // 單選鈕：同名的併成一個欄位；核取方塊：同一個群組名稱的併成一個欄位（名稱用群組名稱，選項是各個選項的文字）
    const merged = [], byName = {};
    for (const f of sem.fields.splice(fieldStart)) {
      // 名稱只有符號（電話拆成「區碼 - 號碼」時的「-」）：接續前一個欄位的名稱
      const last = merged[merged.length - 1];
      if (f.label && !/[\p{L}\p{N}]/u.test(f.label) && last && last.label && !['radio', 'checkbox'].includes(f.type)) {
        const base = last.label.replace(/（第 \d+ 段）$/, ''), n = (+(last.label.match(/（第 (\d+) 段）$/) || [0, 1])[1]) + 1;
        f.label = `${base}（第 ${n} 段）`;
      }
      const k = f.type === 'radio' ? f.name && 'r:' + f.name : f.type === 'checkbox' && f.group ? 'c:' + f.group : '';
      if (k && byName[k]) { const g = byName[k]; push(g.options, f.label, 30); g.required = g.required || f.required; continue; }
      if (f.type === 'radio' || k) { const g = Object.assign({}, f, { label: f.group || f.label, options: f.label ? [f.label] : [] }); delete g.group; if (k) byName[k] = g; merged.push(g); continue; }
      merged.push(f);
    }
    sem.fields.push(...merged);
    hiddenContent(doc);
    collectLinks(doc);
  };

  // 站內連結：[網址, 文字, 來源]。來源 m 選單與共用區塊、a 一般連結、j 點擊換頁（onclick、data-href）、f 框架頁、q 查詢表單（GET）。
  // 只記網址，不點擊、不送出；POST 表單不記。選單裡的連結同一網址以 m 為準。
  const MENU = 'header,nav,footer,aside,[role="banner"],[role="navigation"],[role="contentinfo"],[role="complementary"]';
  const JS_NAV = /(?:location(?:\.href)?\s*=|location\.(?:assign|replace)\(|window\.open\()\s*['"]([^'"]+)['"]/;
  // 連結的上下文：同一列的第一格、清單項目或卡片裡的其他文字（連結文字都叫「嵌入網址」時靠它分辨）
  const linkCtx = (el) => {
    if (!el || !el.closest) return '';
    const own = clean(el.textContent);
    const tr = el.closest('tr');
    if (tr) { const c = [...tr.cells].find(x => !x.contains(el) && clean(x.textContent)); return c ? clean(c.textContent).slice(0, 20) : ''; }
    const pane = el.closest('[role="tabpanel"],.tab-pane');   // 分頁籤裡的連結：用分頁籤名稱
    if (pane && pane.id) {
      const d = el.ownerDocument, id = CSS.escape(pane.id);
      const tab = d.querySelector(`[aria-controls="${id}"],[href="#${id}"],[data-target="#${id}"],[data-bs-target="#${id}"]`);
      if (tab && clean(tab.textContent)) return clean(tab.textContent).slice(0, 20);
    }
    const box = el.closest('li,dd,p,[class*="card"],[class*="item"]');   // 同一段、同一項裡的其他文字
    if (box && box !== el) { const t = clean(textOf(box)).replace(own, '').trim(); if (t && t.length <= 40) return t.slice(0, 20); }
    return '';
  };
  const addLink = (raw, text, kind, base, el) => {
    if (!raw || /^(javascript|mailto|tel|data):/i.test(raw.trim())) return;
    let href;
    try { href = page(new URL(raw.trim(), base).href); } catch (e) { return; }
    if (!href.startsWith('http')) return;
    const t = clean(text).slice(0, 40);
    if (linkSeen.has(href)) {   // 同一個網址：同樣文字只記一次（也在選單裡就算選單）；文字不同的另記（選單「店家清單」與內文按鈕「立即申請」），最多 3 筆
      const same = links.filter(x => x[0] === href);
      const l = same.find(x => x[1] === t || !x[1] || !t);
      if (l) { if (kind === 'm' && l[2] !== 'm') { l[2] = 'm'; if (!l[1]) l[1] = t; } return; }
      if (same.length >= 3) return;
    }
    linkSeen.add(href);
    const ctx = kind === 'm' ? '' : linkCtx(el);
    links.push(ctx ? [href, t, kind, ctx] : [href, t, kind]);
  };
  const collectLinks = (doc) => {
    const base = doc.baseURI;
    for (const a of doc.querySelectorAll('a[href],area[href]')) addLink(a.getAttribute('href'), a.textContent || a.getAttribute('alt') || '', a.closest(MENU) ? 'm' : 'a', base, a);
    for (const el of doc.querySelectorAll('[onclick],[data-href],[data-url],[data-link]')) {
      const m = (el.getAttribute('onclick') || '').match(JS_NAV);
      const raw = m ? m[1] : (el.getAttribute('data-href') || el.getAttribute('data-url') || el.getAttribute('data-link'));
      if (raw && !/^[#{]/.test(raw)) addLink(raw, el.textContent || el.value || el.getAttribute('title') || '', el.closest(MENU) ? 'm' : 'j', base, el);
    }
    for (const f of doc.querySelectorAll('frame[src]')) addLink(f.getAttribute('src'), f.getAttribute('title') || f.getAttribute('name') || '（框架）', 'f', base);
    for (const f of doc.querySelectorAll('form')) {
      if ((f.getAttribute('method') || 'get').toLowerCase() !== 'get' || !f.getAttribute('action')) continue;
      let u;
      try { u = new URL(f.getAttribute('action'), base); } catch (e) { continue; }
      if (u.pathname === doc.location.pathname) continue;   // 送回同一頁的查詢：結果就在本頁，不另外讀
      const b = f.querySelector('button,input[type=submit]');
      addLink(u.href, (b && (b.textContent || b.value)) || '查詢表單', 'q', base);
    }
  };

  // 表格：欄名（沒有 th 時，資料列欄數一致才用第一列當欄名）、前兩列範例、每列操作、分頁、上方的查詢條件
  const tableInfo = (el) => {
    const rows = [...el.querySelectorAll(':scope > tbody > tr, :scope > tr, :scope > thead > tr')];
    let cols = [...el.querySelectorAll(':scope > thead th, :scope > thead td, :scope > tbody > tr:first-child > th, :scope > tr:first-child > th')]
      .map(t => clean(t.innerText)).filter(Boolean).slice(0, 20);
    const inputs = el.querySelector('input:not([type=hidden]),select,textarea');
    let data = rows.filter(r => r.parentElement.tagName !== 'THEAD' && ![...r.cells].every(c => c.tagName === 'TH'));
    let guess = 0;
    if (!cols.length && !inputs && data.length >= 3 && data[0].cells.length >= 2 && data.slice(0, 4).every(r => r.cells.length === data[0].cells.length)) {
      cols = [...data[0].cells].map(c => clean(c.innerText)).slice(0, 20); data = data.slice(1); guess = 1;
    }
    const sample = data.slice(0, 2).map(r => [...r.cells].slice(0, 12).map(c => clean(c.innerText).slice(0, 30)));
    const lastCell = data[0] && data[0].cells[data[0].cells.length - 1];
    const acts = lastCell ? [...lastCell.querySelectorAll('a,button,input[type=button],input[type=submit]')].map(b => clean(b.innerText || b.value)).filter(Boolean).slice(0, 6) : [];
    let pager = '', total = '';
    for (let box = el.parentElement, i = 0; box && i < 3 && !(pager && total); box = box.parentElement, i++) {
      const pg = [...box.querySelectorAll('[class*="pag"],[class*="Pag"],[aria-label*="page" i]')].find(p => !el.contains(p));
      if (pg && !pager) pager = '有分頁';
      const m = !total && clean(box.innerText).match(/共\s*[\d,]+\s*筆|總(筆數|計)\D{0,4}[\d,]+|[\d,]+\s*筆資料|第\s*\d+\s*[\/／]\s*\d+\s*頁/);
      if (m) total = m[0];
    }
    const filters = [];
    const form = el.closest('form');
    let scope = form;
    for (let box = el.parentElement, i = 0; !scope && box && i < 4; box = box.parentElement, i++)
      if ([...box.querySelectorAll('input:not([type=hidden]),select')].some(x => !el.contains(x))) scope = box;
    if (scope) for (const x of scope.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]),select,textarea')) {
      if (el.contains(x) || !(x.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) continue;
      const t = x.tagName === 'INPUT' ? x.type : x.tagName.toLowerCase();
      const info = fieldInfo(x, t);
      push(filters, info.group || info.label || x.name, 12);
    }
    const t = { caption: el.caption ? clean(el.caption.innerText) : '', columns: cols, rows: data.length };
    if (guess) t.guess = 1;
    if (inputs && !cols.length) t.layout = 1;
    if (sample.length && cols.length) t.sample = sample;
    if (acts.length) t.actions = acts;
    if (pager || total) t.pager = [total, pager].filter(Boolean).join('｜');
    if (filters.length && cols.length) t.filters = filters;
    return t;
  };

  // 隱藏內容（不畫進示意圖，給確認題與規格用）：分頁籤內容、彈窗、摺疊區塊、下拉選單、驗證訊息
  const hiddenContent = (doc) => {
    const hid = sem.hidden;
    const isHidden = (el) => { const cs = gcs(el); return cs.display === 'none' || cs.visibility === 'hidden' || el.hidden || el.getClientRects().length === 0; };
    const snippet = (el) => {   // 標題或第一段文字；<style>、<script> 的內容不算（否則會抓到「.inline { display:…」）
      const h = el.querySelector('h1,h2,h3,h4,h5,h6,legend,[class*="title"]');
      const src = h || el;
      const text = [...src.querySelectorAll('style,script')].reduce((t, x) => t.replace(x.textContent, ' '), src.textContent || '');
      return clean(text).slice(0, 40);
    };
    const target = (t) => { const id = (t.getAttribute('aria-controls') || (t.getAttribute('data-target') || t.getAttribute('data-bs-target') || t.getAttribute('href') || '').replace(/^#/, '')); try { return id ? doc.getElementById(id) : null; } catch (e) { return null; } };
    for (const el of doc.querySelectorAll('[role="dialog"],[aria-modal="true"],dialog,.modal,[class*="popup"],[class*="lightbox"]')) {
      if (!isHidden(el) || (el.parentElement && el.parentElement.closest('[role="dialog"],dialog,.modal'))) continue;
      const btns = [...el.querySelectorAll('button,input[type=submit],input[type=button],a[class*="btn"]')].map(b => clean(b.textContent || b.value)).filter(t => t && !/^(×|✕|x)?\s*(close|關閉)?$/i.test(t)).slice(0, 5);
      const nf = el.querySelectorAll('input:not([type=hidden]),select,textarea').length;
      push(hid.modals, snippet(el) + (nf ? `（${nf} 個欄位）` : '') + (btns.length ? '：' + btns.join('／') : ''));
    }
    for (const el of doc.querySelectorAll('[role="tabpanel"],.tab-pane,[class*="tab-content"] > *')) {
      if (!isHidden(el) || el.closest('[data-ssk-tab]') || el.querySelector('[data-ssk-tab]')) continue;   // 會另外擷取成頁籤畫面的不列（標記可能在內層或外層元素）
      const tab = (el.id && (doc.querySelector(`[aria-controls="${CSS.escape(el.id)}"],[href="#${CSS.escape(el.id)}"],[data-target="#${CSS.escape(el.id)}"],[data-bs-target="#${CSS.escape(el.id)}"]`)))
        || (el.getAttribute('aria-labelledby') && doc.getElementById(el.getAttribute('aria-labelledby')));
      const nf = el.querySelectorAll('input:not([type=hidden]),select,textarea').length, nt = el.querySelectorAll('table').length;
      const tn = tab ? clean(tab.textContent).slice(0, 20) : '', sn = snippet(el);
      push(hid.panels, (tn && sn.startsWith(tn) ? tn : (tn ? tn + '：' : '') + sn) + (nf ? `（${nf} 個欄位）` : '') + (nt ? `（${nt} 個表格）` : ''));
    }
    for (const el of doc.querySelectorAll('details:not([open])')) {
      const s = el.querySelector('summary');
      push(hid.collapsed, (s ? clean(s.textContent).slice(0, 30) + '：' : '') + clean(textOf(el, s)).slice(0, 40));
    }
    for (const t of doc.querySelectorAll('[aria-expanded="false"],[data-toggle="collapse"],[data-bs-toggle="collapse"]')) {
      const el = target(t);
      if (!el || !isHidden(el) || el.querySelector('a[href]') && el.closest('nav,header,[role="navigation"]')) continue;
      push(hid.collapsed, clean(t.textContent).slice(0, 30) + '：' + snippet(el));
    }
    for (const el of doc.querySelectorAll('[class*="dropdown-menu"],[class*="submenu"],[class*="sub-menu"],[role="menu"],li > ul')) {
      if (!isHidden(el) || el.parentElement && el.parentElement.closest('[class*="dropdown-menu"],[class*="submenu"],[class*="sub-menu"],[role="menu"]')) continue;
      if (el.closest('header,nav,footer,aside,[role="banner"],[role="navigation"],[role="contentinfo"],[role="complementary"]')) continue;   // 共用選單另有選單樹
      const ls = [...el.querySelectorAll('a[href],[role="menuitem"]')].map(a => clean(a.textContent).slice(0, 20)).filter(Boolean);
      if (!ls.length) continue;
      const owner = el.parentElement && el.parentElement.closest('li,[class*="dropdown"]');
      const name = owner ? textOf(owner, el).slice(0, 20) : '';
      push(hid.menus, (name ? name + '：' : '') + ls.slice(0, 12).join('、') + (ls.length > 12 ? `…共 ${ls.length} 項` : ''), 30);
    }
    for (const el of doc.querySelectorAll('[class*="err"],[class*="invalid"],[class*="feedback"],[class*="help-block"],[class*="validat"],[class*="warning"],[role="alert"]')) {
      const t = clean(el.textContent);
      if (t.length >= 2 && t.length <= 60 && isHidden(el)) push(hid.messages, t);
    }
  };

  // 多步驟流程的步驟列（1 填寫資料 → 2 確認 → 3 完成）：記下各步驟與目前在第幾步，給「建議補擷取」用
  const stepInfo = (doc) => {
    for (const box of doc.querySelectorAll('[class*="step" i],[class*="wizard" i],[class*="progress" i],[role="progressbar"]')) {
      if (!box.getClientRects().length || box.querySelector('input,select,textarea,table')) continue;
      let list = box;
      if (list.children.length < 2) list = box.querySelector('ol,ul') || box;
      const kids = [...list.children].filter(c => c.getClientRects().length);
      if (kids.length < 2 || kids.length > 8) continue;
      const items = kids.map(c => clean(c.textContent).replace(/^(步驟|STEP|Step)?\s*\d+[.、:：]?\s*/, '').slice(0, 20));
      if (items.some(t => !t || t.length > 20) || new Set(items).size < items.length) continue;
      let cur = kids.findIndex(c => /(^|[\s_-])(active|current|on|now|is-active)([\s_-]|$)/i.test(c.className) || c.getAttribute('aria-current'));
      return { items, current: Math.max(cur, 0) };
    }
    const m = clean(doc.body.innerText || '').match(/(步驟|STEP|Step)\s*[1-9一二三四五](\s*[\/／of]+\s*\d)?|第[一二三四五1-5]步/);
    return m ? { text: m[0] } : null;
  };

  walk(document, 0, 0, null, 0);
  const steps = stepInfo(document);
  if (steps) sem.steps = steps;
  sem.buttons = [...new Set(sem.buttons.filter(Boolean))];
  for (const k of Object.keys(sem.hidden)) if (!sem.hidden[k].length) delete sem.hidden[k];
  if (!sem.frames.length) delete sem.frames;
  const nav = (performance.getEntriesByType && performance.getEntriesByType('navigation')[0]) || {};
  return { url: location.href, status: nav.responseStatus || 0, ctype: document.contentType || '', viewport: [innerWidth, innerHeight], size: [W, H],
    bodyBg: hex(getComputedStyle(document.body).backgroundColor) || hex(getComputedStyle(root).backgroundColor) || '#ffffff',
    font: getComputedStyle(document.body).fontFamily, els, z, ph, regions, sem, links, hot, acts };
})()
