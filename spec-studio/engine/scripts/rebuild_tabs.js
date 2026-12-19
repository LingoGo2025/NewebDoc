// 頁籤：找出內容區的頁籤組，切換到指定頁籤（給 rebuild_crawl.py 擷取各頁籤的畫面）。
// 一律不送出、不換頁：先用 DOM 切換（把目前頁籤的 active 樣式搬到目標頁籤與內容），
// 內容是空的（網站點了才載入）才由呼叫端點「安全的頁籤」（role=tab、data-toggle=tab、連到同頁 #id 的連結）。
// 用法：evaluate 這段後呼叫 window.__sskTabs.find() / .show(g, i) / .safe(g, i) / .click(g, i) / .state(g, i)
(() => {
  if (window.__sskTabs) return 1;
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const vis = (el) => {
    if (!el || !el.isConnected) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  // 內容區：data-target、href="#id"（Bootstrap 實際用的）優先，再看 aria-controls；網站常把 aria-controls 寫錯（指到不存在的 id）
  const panelOf = (t) => {
    const cands = [t.getAttribute('data-target'), t.getAttribute('data-bs-target'), t.getAttribute('href'), t.getAttribute('aria-controls')];
    for (const raw of cands) {
      if (!raw) continue;
      const id = raw.startsWith('#') ? raw.slice(1) : (raw === t.getAttribute('aria-controls') ? raw : '');
      if (!id) continue;
      let el = null;
      try { el = document.getElementById(decodeURIComponent(id)); } catch (e) { el = null; }
      if (el) return el;
    }
    return null;
  };
  // 頁籤名稱：文字 → 替代文字 → 內容區的標題或第一行（加「內容：」，表示是推測的）→ 第 N 個頁籤
  const labelOf = (t, i, panel) => {
    const s = clean(t.innerText || t.textContent);
    if (s) return s.slice(0, 30);
    const im = t.querySelector('img[alt],img[title],[aria-label],[title]');
    const alt = clean(t.getAttribute('aria-label') || t.getAttribute('title') || (im && (im.getAttribute('alt') || im.getAttribute('title') || im.getAttribute('aria-label'))));
    if (alt) return alt.slice(0, 30);
    if (panel) {
      const h = panel.querySelector('h1,h2,h3,h4,h5,h6,legend,caption,[class*="title"]');
      const line = clean(h ? h.textContent : (panel.textContent || '').trim().split(/\n|\t| {2,}/)[0]);
      if (line) return '內容：' + line.slice(0, 16);
    }
    return `第 ${i + 1} 個頁籤`;
  };
  // 頁籤之外的導覽（網站選單、頁尾）不算
  const outside = (el) => el.closest('header,footer,[role=banner],[role=contentinfo],[role=menu],[role=menubar]');
  const TABSEL = '[role=tab],[data-toggle=tab],[data-toggle=pill],[data-bs-toggle=tab],[data-bs-toggle=pill],'
    + '.nav-tabs a[href^="#"],.nav-pills a[href^="#"],[class*="tabs"] > li > a[href^="#"],[class*="tab-nav"] a[href^="#"]';
  const G = [];   // [{list, tabs: [{el, item, panel}], active}]
  const form = (root) => {
    if (!root) return [0, false];
    const nf = [...root.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=image]),select,textarea')].length;
    const submit = !!root.querySelector('button[type=submit],input[type=submit],input[type=image],form button:not([type])')
      || [...root.querySelectorAll('button,a,[role=button],input[type=button]')].some(b => {
        const t = clean(b.innerText || b.value).replace(/\s/g, '');
        return t.length <= 12 && /登入|送出|確認|確定|申請|查詢|註冊|下一步|儲存|提交|login|signin|submit|search/i.test(t);
      });
    return [nf, submit];
  };
  const hasContent = (p) => vis(p) && (clean(p.innerText).length > 0 || !!p.querySelector('img,svg,canvas,iframe,input,select,textarea,table,video'));
  const find = () => {
    G.length = 0;
    document.querySelectorAll('[data-ssk-tab]').forEach(el => el.removeAttribute('data-ssk-tab'));
    const seen = new Set();
    for (const t of document.querySelectorAll(TABSEL)) {
      if (seen.has(t) || outside(t) || !vis(t)) continue;
      const list = t.closest('[role=tablist]') || (t.parentElement && t.parentElement.tagName === 'LI' ? t.parentElement.parentElement : t.parentElement);
      if (!list || G.some(g => g.list === list)) continue;
      const tabs = [...list.querySelectorAll(TABSEL)].filter(x => vis(x) && !outside(x) && (x.closest('[role=tablist]') || x.parentElement.closest('ul,ol,div,nav')) && list.contains(x));
      tabs.forEach(x => seen.add(x));
      // 同一個頁籤元素裡的巢狀符合項（li > a 都符合時）只留外層
      const uniq = tabs.filter(x => !tabs.some(y => y !== x && y.contains(x)));
      if (uniq.length < 2 || uniq.length > 12) continue;
      const items = uniq.map(el => ({ el, item: el.parentElement && el.parentElement.tagName === 'LI' ? el.parentElement : el, panel: panelOf(el) }));
      const withPanel = items.filter(x => x.panel);
      const roleTabs = items.every(x => x.el.getAttribute('role') === 'tab' || /tab|pill/.test(x.el.getAttribute('data-toggle') || x.el.getAttribute('data-bs-toggle') || ''));
      if (withPanel.length < 2 && !roleTabs) continue;   // 連到別頁的一排連結（例如「微型商店｜企業級商店」）不算頁籤
      let active = items.findIndex(x => x.panel && vis(x.panel));
      if (active < 0) active = items.findIndex(x => x.el.getAttribute('aria-selected') === 'true' || /\bactive\b|\bselected\b|\bcurrent\b/.test(x.item.className + ' ' + x.el.className));
      if (active < 0) active = 0;
      G.push({ list, tabs: items, active, now: active, orig: active });
      items.forEach(x => x.panel && x.panel.setAttribute('data-ssk-tab', String(G.length - 1)));
    }
    const used = {};
    return G.map((g, gi) => ({ g: gi, active: g.active, tabs: g.tabs.map((x, i) => {
      let label = labelOf(x.el, i, x.panel);
      used[label] = (used[label] || 0) + 1;
      if (used[label] > 1) label += `（${used[label]}）`;   // 同名的頁籤加序號，檔名與網址才不會重複
      const r = (x.item || x.el).getBoundingClientRect();   // 頁籤位置（頁面座標）：燈箱在頁籤上加熱區，圖片頁籤也找得到
      const box = [Math.round(r.left + scrollX), Math.round(r.top + scrollY), Math.round(r.width), Math.round(r.height)];
      return { i, label, panel: !!x.panel, safe: safe(gi, i), form: form(x.panel), box };
    }) }));
  };
  const classDiff = (a, b) => [...a.classList].filter(c => !b.classList.contains(c));
  // 從目前頁籤 from 切到 to：from 有、to 沒有的樣式（active、in、show…）搬過去；aria 屬性一併更新
  const move = (from, to) => {
    if (!from || !to || from === to) return;
    const cls = classDiff(from, to).filter(c => /active|show|in$|^in$|current|selected|open|on$/i.test(c));
    for (const c of cls) { from.classList.remove(c); to.classList.add(c); }
  };
  const show = (gi, i) => {
    const g = G[gi];
    if (!g) return { ok: false };
    const a = g.tabs[g.now], b = g.tabs[i];
    // 沒有內容區（網站用程式換內容）：樣式不動，留給呼叫端真的點；先搬了 active，網站會以為已經選了而不切換
    if (g.now !== i && !(a.panel && b.panel)) return { ok: false, panel: !!b.panel, form: form(b.panel), url: location.href.split('#')[0] };
    if (g.now !== i) {
      move(a.item, b.item);
      if (a.item !== a.el) move(a.el, b.el);
      a.el.setAttribute('aria-selected', 'false'); b.el.setAttribute('aria-selected', 'true');
      if (a.panel && b.panel) {
        const disp = a.panel.style.display ? '' : getComputedStyle(a.panel).display;
        move(a.panel, b.panel);
        if (a.panel.hidden || b.panel.hidden) { a.panel.hidden = true; b.panel.hidden = false; }
        if (vis(a.panel)) a.panel.style.setProperty('display', 'none', 'important');
        if (!vis(b.panel)) b.panel.style.setProperty('display', disp && disp !== 'none' ? disp : 'block', 'important');
        if (!vis(b.panel)) { b.panel.style.setProperty('visibility', 'visible', 'important'); b.panel.style.setProperty('opacity', '1', 'important'); }
        b.panel.style.setProperty('opacity', '1', 'important');   // 淡入效果（fade）不等
      }
      g.now = i;
    }
    return state(gi, i);
  };
  const state = (gi, i) => {
    const g = G[gi], x = g && g.tabs[i];
    if (!x) return { ok: false };
    return { ok: x.panel ? hasContent(x.panel) : false, panel: !!x.panel, form: form(x.panel), url: location.href.split('#')[0] };
  };
  // 可以點的頁籤：role=tab 或 data-toggle=tab／pill、連到同頁 #id 的連結；送出鈕、表單裡的 submit、連到別頁的連結都不點
  const safe = (gi, i) => {
    const g = G[gi], x = g && g.tabs[i];
    if (!x) return false;
    const el = x.el;
    if (el.tagName === 'BUTTON' && (el.getAttribute('type') || 'submit').toLowerCase() !== 'button') return false;
    if (el.tagName === 'INPUT') return false;
    if (el.tagName === 'A') {
      const h = el.getAttribute('href') || '';
      if (h && !h.startsWith('#') && !/^javascript:\s*(void\(0\)|;)?\s*$/i.test(h)) return false;
      if (el.target && el.target !== '_self') return false;
    }
    return el.getAttribute('role') === 'tab' || /tab|pill/.test(el.getAttribute('data-toggle') || el.getAttribute('data-bs-toggle') || '')
      || (el.tagName === 'A' && (el.getAttribute('href') || '').startsWith('#') && !!x.panel);
  };
  // 頁籤不是功能、不會改資料：一律可以點（呼叫端用真的滑鼠點 point() 的位置；找不到位置才用 click()）
  const point = (gi, i) => {
    const g = G[gi], x = g && g.tabs[i];
    if (!x || !x.el.isConnected) return null;
    x.el.scrollIntoView({ block: 'center', inline: 'center' });
    const r = x.el.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const top = document.elementFromPoint(cx, cy);   // 被其他元素蓋住時改用 click()
    if (!top || !(x.el.contains(top) || top.contains(x.el) || x.item.contains(top))) return null;
    g.now = i;
    return [cx, cy];
  };
  const click = (gi, i) => {
    const g = G[gi], x = g && g.tabs[i];
    if (!x) return false;
    x.el.click();
    g.now = i;
    return true;
  };
  window.__sskTabs = { find, show, state, safe, click, point };
  return 1;
})()
