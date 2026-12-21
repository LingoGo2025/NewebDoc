// App 的第二層圖面工具列。偏好使用現有的專案檔案寫入入口，與補充資料各自存放。
(() => {
  const app = window.SSK_APP;
  if (!app) return;

  const file = 'assets/fill_viewer_layout.json';
  const positions = {top: '上方', left: '左側', right: '右側', bottom: '下方'};
  const validPosition = value => Object.prototype.hasOwnProperty.call(positions, value);
  const modes = ['ask', 'save', 'session'];
  const sideBar = '.lightbox-topbar.ssk-viewer-bar:is([data-dock="left"],[data-dock="right"])';
  const css = `
    .ssk-review-app{--ssk-dock-side-width:56px;--ssk-dock-edge:6px}
    .lightbox-topbar.ssk-viewer-bar[hidden],.ssk-dock-targets[hidden]{display:none!important}
    .lightbox-topbar.ssk-viewer-bar>.ssk-viewer-grip{
      align-self:center;flex:none;position:relative;width:24px;min-height:32px;padding:0;
      border-color:transparent;box-shadow:none;background:transparent;cursor:grab;touch-action:none
    }
    .ssk-viewer-grip::before{
      content:'';position:absolute;inset:50% auto auto 50%;width:12px;height:18px;transform:translate(-50%,-50%);
      background:radial-gradient(circle,#52647c 1.35px,transparent 1.5px) 0 0/6px 6px
    }
    .lightbox-topbar.ssk-viewer-bar[data-dock="bottom"]{
      position:fixed;z-index:1100;inset:auto clamp(8px,1.25vw,20px) var(--ssk-dock-edge);
      max-height:28vh;overflow:auto;margin:0
    }
    ${sideBar}{
      position:fixed;z-index:1100;
      inset:calc(var(--ssk-review-height,48px) + var(--ssk-dock-edge)) auto var(--ssk-dock-edge);
      box-sizing:border-box;width:var(--ssk-dock-side-width);margin:0;min-width:0;min-height:0;
      display:flex;flex-direction:column;flex-wrap:nowrap;align-items:center;gap:4px;
      padding:4px 2px;overflow:auto;overscroll-behavior:contain;scrollbar-width:thin
    }
    ${sideBar}[data-dock="left"]{inset-inline-start:var(--ssk-dock-edge)}
    ${sideBar}[data-dock="right"]{inset-inline-end:var(--ssk-dock-edge)}
    ${sideBar}[data-dock="left"]:not([hidden])~#lightbox{
      inset-inline-start:calc(var(--ssk-dock-side-width) + var(--ssk-dock-edge))
    }
    ${sideBar}[data-dock="right"]:not([hidden])~#lightbox{
      inset-inline-end:calc(var(--ssk-dock-side-width) + var(--ssk-dock-edge))
    }
    .ssk-viewer-bar[data-dock="bottom"]:not([hidden])~#lightbox{
      inset-block-end:calc(var(--ssk-viewer-bottom,0px) + var(--ssk-dock-edge))
    }
    ${sideBar}::-webkit-scrollbar{width:5px}
    ${sideBar}>.ssk-viewer-grip{
      position:sticky;top:0;z-index:1;align-self:stretch;width:auto;background:#edf0f5
    }
    ${sideBar} :is(.ssk-viewer-group,.ssk-annotation-tools){
      display:flex;flex-direction:column;flex-wrap:nowrap;align-items:center;gap:3px
    }
    ${sideBar} .ssk-viewer-group{
      padding:0 0 4px;border-inline:0;border-block-end:1px solid #bdc5ce;min-width:0
    }
    ${sideBar} .ssk-viewer-group button{box-sizing:border-box;width:36px;min-width:36px;height:36px;padding:0}
    ${sideBar} .ssk-viewer-label{display:none}
    ${sideBar} .ssk-viewer-zoom-status{min-width:0;padding:3px 4px;font-size:11px}
    .ssk-dock-targets{position:fixed;inset:0;z-index:1120;pointer-events:none;user-select:none}
    .ssk-dock-target{
      position:absolute;display:grid;place-items:center;box-sizing:border-box;
      border:2px dashed #879db9;border-radius:9px;background:#eaf1faed;
      color:#263e60;font:700 14px system-ui;box-shadow:0 2px 10px #172b4333
    }
    .ssk-dock-target[data-active]{border-style:solid;border-color:#2861a5;background:#d1e4ff}
    .ssk-dock-target[data-edge="top"]{inset:var(--ssk-review-height,48px) 8px auto;height:50px}
    .ssk-dock-target[data-edge="bottom"]{inset:auto 8px 8px;height:50px}
    .ssk-dock-target[data-edge="left"],.ssk-dock-target[data-edge="right"]{
      top:calc(var(--ssk-review-height,48px) + 58px);bottom:66px;width:clamp(56px,11vw,135px)
    }
    .ssk-dock-target[data-edge="left"]{left:8px}
    .ssk-dock-target[data-edge="right"]{right:8px}
    #ssk-viewer-position .inventory-body{display:grid;gap:14px}
    #ssk-viewer-position :is(p,fieldset){margin:0}
    .ssk-dock-buttons{display:flex;flex-wrap:wrap;gap:8px}
    .ssk-dock-buttons button{padding:7px 12px;border:1px solid #aab7c8;border-radius:7px;background:#f5f8fc;color:#253a56;cursor:pointer}
    .ssk-dock-buttons button[aria-pressed="true"],.ssk-dock-buttons .ssk-dock-primary{
      border-color:#7296c6;background:#dbe9fc;color:#183b65
    }
    .ssk-dock-buttons button:disabled{opacity:.55;cursor:wait}
    .ssk-dock-notice{color:#8d2b22;font-size:13px}
    .ssk-dock-notice:empty{display:none}
    .ssk-viewer-bar>.ssk-dock-notice{flex:1 0 100%;margin:0}
    .ssk-viewer-bar>.ssk-viewer-group:has(+.ssk-dock-notice:empty){border-inline-end:0}
    ${sideBar}>.ssk-dock-notice{flex-basis:auto;overflow-wrap:anywhere}
  `;

  window.sskViewerDock = ({box, home, viewer, el, button, makeDialog}) => {
    document.head.append(el('style', {textContent: css}));

    const grip = button('', showPositions, 'ssk-viewer-grip');
    grip.setAttribute('aria-label', '移動圖面工具列');
    grip.setAttribute('aria-haspopup', 'dialog');
    const notice = el('p', {className: 'ssk-dock-notice', role: 'status'});
    viewer.prepend(grip);
    viewer.append(notice);

    const targets = el('div', {className: 'ssk-dock-targets', hidden: true});
    targets.setAttribute('aria-hidden', 'true');
    const zones = Object.entries(positions).map(([edge, label]) => {
      const zone = el('div', {className: 'ssk-dock-target', textContent: label});
      zone.dataset.edge = edge;
      targets.append(zone);
      return zone;
    });
    box.after(targets);
    const dialog = makeDialog('ssk-viewer-position', '圖面工具列位置');
    const status = el('p', {className: 'ssk-dock-notice', role: 'status'});
    let prefs = {position: 'top', mode: 'ask'};
    let current = 'top';
    let saving = false;
    let dragged = false;
    let gesture = null;

    function dock(position) {
      viewer.dataset.dock = current = position;
      if (position === 'top') home.append(viewer);
      else box.before(viewer);
    }

    const loaded = fetch('/' + file, {cache: 'no-store'}).then(async response => {
      if (response.status === 404) return;
      if (!response.ok) throw new Error();
      const stored = await response.json();
      if (!validPosition(stored?.position) || !modes.includes(stored.mode)) throw new Error();
      prefs = stored;
      dock(prefs.position);
    }).catch(() => { notice.textContent = '無法讀取工具列位置，已使用上方。'; });

    async function save(next) {
      saving = true;
      const buttons = [...dialog.body.querySelectorAll('button')];
      buttons.forEach(control => { control.disabled = true; });
      try {
        const response = await fetch('/__app/write?path=' + file, {
          method: 'POST', headers: {'X-SSK-Token': app.token}, body: JSON.stringify(next)
        });
        if (!response.ok) throw new Error();
        prefs = next;
        notice.textContent = '';
        dialog.dialog.close();
      } catch {
        const message = '無法儲存專案偏好，這次的位置仍可使用。';
        if (dialog.dialog.open) status.textContent = message;
        else notice.textContent = message;
      } finally {
        saving = false;
        buttons.forEach(control => { control.disabled = false; });
      }
    }

    function showPositions(event) {
      if ((dragged && event.detail) || saving) return;
      const choices = el('div', {className: 'ssk-dock-buttons'});
      for (const [edge, label] of Object.entries(positions)) {
        const choice = button(label, () => place(edge));
        choice.setAttribute('aria-pressed', String(edge === current));
        choices.append(choice);
      }
      dialog.body.replaceChildren(choices, status);
      status.textContent = '';
      if (prefs.mode !== 'ask') {
        choices.append(button('恢復位置確認', () => save({...prefs, mode: 'ask'})));
      }
      dialog.show();
    }

    async function place(position) {
      await loaded;
      if (saving || viewer.hidden) return;
      if (position === current && position === prefs.position) {
        dialog.dialog.close();
        return;
      }
      const refocus = viewer.contains(document.activeElement);
      dock(position);
      if (refocus) grip.focus({preventScroll: true});
      if (prefs.mode === 'session') {
        dialog.dialog.close();
        return;
      }
      if (prefs.mode === 'save') {
        await save({...prefs, position});
        return;
      }
      status.textContent = '';
      const question = el('p', {textContent: `以後開啟這個專案時，圖面工具列都放在${positions[position]}嗎？`});
      const suppress = el('input', {type: 'checkbox'});
      const label = el('label', {}, suppress, ' 以後不再詢問（沿用這次的選擇）');
      const remember = button('記住位置', () => save({position, mode: suppress.checked ? 'save' : 'ask'}), 'ssk-dock-primary');
      const once = button('僅這次', () => {
        if (suppress.checked) save({...prefs, mode: 'session'});
        else dialog.dialog.close();
      });
      dialog.body.replaceChildren(question, label, el('div', {className: 'ssk-dock-buttons'}, remember, once), status);
      dialog.show();
      remember.focus();
    }

    function targetAt(x, y) {
      return zones.find(zone => {
        const area = zone.getBoundingClientRect();
        return x >= area.left && x <= area.right && y >= area.top && y <= area.bottom;
      });
    }

    function finish(event) {
      if (!gesture || (event.pointerId != null && event.pointerId !== gesture.id)) return;
      const zone = dragged && event.type === 'pointerup' && targetAt(event.clientX, event.clientY);
      const {id} = gesture;
      gesture = null;
      targets.hidden = true;
      if (grip.hasPointerCapture(id)) grip.releasePointerCapture(id);
      if (zone) place(zone.dataset.edge);
    }

    grip.addEventListener('pointerdown', event => {
      if (gesture || saving || !event.isPrimary || event.button !== 0) return;
      dragged = false;
      gesture = {id: event.pointerId, x: event.clientX, y: event.clientY};
      grip.setPointerCapture(event.pointerId);
    });
    grip.addEventListener('pointermove', event => {
      if (event.pointerId !== gesture?.id) return;
      if (!dragged && Math.hypot(event.clientX - gesture.x, event.clientY - gesture.y) < 6) return;
      dragged = true;
      targets.hidden = false;
      const selected = targetAt(event.clientX, event.clientY);
      zones.forEach(zone => zone.toggleAttribute('data-active', zone === selected));
    });
    for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) grip.addEventListener(event, finish);
    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || !gesture) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      finish(event);
    }, true);
    box.addEventListener('ssk-view-change', event => { if (viewer.hidden) finish(event); });
    dialog.dialog.addEventListener('close', () => { if (!viewer.hidden) grip.focus({preventScroll: true}); });
  };
})();
