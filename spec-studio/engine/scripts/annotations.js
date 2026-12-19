// App 第二層圖面工具列：把標註畫在獨立的畫布上，另存整張 PNG。
(() => {
  if (!window.SSK_APP) return;

  const instructions = {
    select: '點選標註，或拖曳移動。', text: '點圖選位置，輸入文字後按 Enter。',
    arrow: '從箭尾拖到箭頭的位置。', box: '拖曳畫出方框。', cover: '拖曳畫出白底遮蓋區。'
  };

  function pointDistance(a, b) {
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  function bounds(mark, ctx, unit) {
    if (mark.kind === 'text') {
      const {x, y} = mark.start;
      return {x: x - unit, y: y - unit, w: ctx.measureText(mark.text).width + 2 * unit, h: 11 * unit};
    }
    const {start, end} = mark;
    return {x: Math.min(start.x, end.x), y: Math.min(start.y, end.y),
      w: Math.abs(start.x - end.x), h: Math.abs(start.y - end.y)};
  }

  function paintMark(ctx, mark, unit) {
    const {start, end, kind, color} = mark;
    const {x, y, w, h} = bounds(mark, ctx, unit);
    ctx.lineWidth = 1.5 * unit;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    if (kind === 'text') {
      ctx.lineWidth = 2 * unit;
      ctx.strokeStyle = '#fff';
      ctx.strokeText(mark.text, start.x, start.y);
      ctx.fillText(mark.text, start.x, start.y);
    } else if (kind === 'cover') {
      ctx.fillStyle = '#fff';
      ctx.fillRect(x, y, w, h);
    } else if (kind === 'box') {
      ctx.strokeRect(x, y, w, h);
    } else {
      const angle = Math.atan2(end.y - start.y, end.x - start.x);
      const tip = Math.min(5 * unit, pointDistance(start, end) * 0.45);
      ctx.beginPath();
      ctx.moveTo(start.x, start.y);
      ctx.lineTo(end.x, end.y);
      for (const side of [-1, 1]) {
        ctx.moveTo(end.x, end.y);
        ctx.lineTo(end.x - tip * Math.cos(angle + side * 0.55), end.y - tip * Math.sin(angle + side * 0.55));
      }
      ctx.stroke();
    }
  }

  function hitMark(point, mark, ctx, unit) {
    const padding = 3 * unit;
    if (mark.kind !== 'arrow') {
      const {x, y, w, h} = bounds(mark, ctx, unit);
      return point.x >= x - padding && point.x <= x + w + padding &&
        point.y >= y - padding && point.y <= y + h + padding;
    }
    const {start, end} = mark;
    const dx = end.x - start.x, dy = end.y - start.y;
    const along = ((point.x - start.x) * dx + (point.y - start.y) * dy) / (dx * dx + dy * dy);
    const t = Math.max(0, Math.min(1, along));
    return pointDistance(point, {x: start.x + t * dx, y: start.y + t * dy}) <= padding;
  }

  function pngBlob(canvas) {
    return new Promise((resolve, reject) => canvas.toBlob(blob => {
      if (blob) resolve(blob);
      else reject(new Error('無法產生 PNG'));
    }, 'image/png'));
  }

  async function savePng(blob, filename) {
    const nativeSave = window.webkit?.messageHandlers?.saveAnnotation;
    if (nativeSave) {
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(reader.error);
        reader.readAsDataURL(blob);
      });
      return await nativeSave.postMessage({filename, data}) ? '已另存 PNG。' : '已取消另存。';
    }
    const url = URL.createObjectURL(blob);
    const link = Object.assign(document.createElement('a'), {href: url, download: filename});
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    return '已開始下載 PNG。';
  }

  window.sskAnnotations = (box, viewer, viewerGroup, decorateControl) => {
    const lightbox = window.sskLightbox;
    const drafts = new Map();
    let active = null, gesture = null, textPoint = null, selected = -1, tool = 'text';
    let saving = false;

    const style = document.createElement('style');
    style.textContent = `
      .ssk-viewer-bar.ssk-annotating > :not(.ssk-annotation-tools){display:none}
      .ssk-annotation-entry[hidden],.ssk-annotation-tools[hidden],.ssk-annotation-text[hidden]{display:none!important}
      .ssk-annotation-tools{display:flex;flex-wrap:wrap;align-items:center;gap:5px;min-width:0}
      .ssk-annotation-tools .ssk-viewer-group{padding-inline:4px}
      .ssk-annotation-color{display:flex;align-items:center;gap:4px;padding-inline:4px}
      .ssk-annotation-color input{width:30px;min-height:30px;padding:2px;cursor:pointer}
      .ssk-annotation-text{display:flex;align-items:center;gap:4px}
      .ssk-annotation-text input{width:min(180px,45vw);padding:6px;border:1px solid #aab3c0;border-radius:5px}
      .ssk-annotation-status{margin:0 5px;color:#535d6c;font-size:12px}
      .ssk-annotation-panel{position:relative;overflow:hidden!important;min-height:260px}
      .ssk-annotation-panel > :not(.ssk-annotation-surface){visibility:hidden}
      .ssk-annotation-surface{position:absolute;inset:0;overflow:auto;padding:10px;background:#2d3941;border-radius:8px}
      .ssk-annotation-surface canvas{display:block;margin:auto;max-width:100%;height:auto;background:#fff;touch-action:none;cursor:crosshair}
      .ssk-annotation-surface canvas[data-tool="select"]{cursor:default}
    `;
    document.head.append(style);

    function button(label, icon, action) {
      const node = Object.assign(document.createElement('button'), {type: 'button'});
      decorateControl(node, icon, label);
      node.addEventListener('click', action);
      return node;
    }

    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-label', '示意圖標註畫布');
    const ctx = canvas.getContext('2d');
    const surface = document.createElement('div');
    surface.className = 'ssk-annotation-surface';
    surface.append(canvas);

    const entry = button('標註圖片', '✎', start);
    const entryGroup = viewerGroup('圖片標註', entry);
    entryGroup.classList.add('ssk-annotation-entry');
    const toolButtons = new Map([
      ['select', button('選取／移動', '↖', () => setTool('select'))],
      ['text', button('文字', 'T', () => setTool('text'))],
      ['arrow', button('箭頭', '↗', () => setTool('arrow'))],
      ['box', button('方框', '□', () => setTool('box'))],
      ['cover', button('白底遮蓋', '▧', () => setTool('cover'))]
    ]);
    const undo = button('復原', '↶', () => {
      if (!active.draft.undo.length) return;
      active.draft.marks = active.draft.undo.pop();
      selected = -1;
      refresh();
      draw();
    });
    const remove = button('刪除標註', '−', () => {
      changeMarks(active.draft.marks.filter((_, index) => index !== selected));
      selected = -1;
      refresh();
      draw();
    });
    const save = button('另存 PNG', '⤓', exportImage);
    const exit = button('結束標註', '✓', () => stop(true));
    const color = Object.assign(document.createElement('input'), {type: 'color', value: '#b42318'});
    const colorLabel = document.createElement('label');
    colorLabel.className = 'ssk-annotation-color';
    colorLabel.append('顏色', color);
    const text = Object.assign(document.createElement('input'), {type: 'text', maxLength: 100, placeholder: '輸入標註文字'});
    text.setAttribute('aria-label', '標註文字');
    const applyText = Object.assign(document.createElement('button'), {type: 'submit', textContent: '套用文字'});
    const textForm = document.createElement('form');
    textForm.className = 'ssk-annotation-text';
    textForm.append(text, applyText);
    textForm.addEventListener('submit', event => {
      event.preventDefault();
      if (textPoint || tool === 'select') commitText();
      else status.textContent = '點圖放置文字。';
    });
    const status = document.createElement('p');
    status.className = 'ssk-annotation-status';
    status.setAttribute('role', 'status');
    const controls = document.createElement('div');
    controls.className = 'ssk-annotation-tools';
    controls.append(viewerGroup('標註工具', ...toolButtons.values()), colorLabel, textForm,
      viewerGroup('標註與匯出', undo, remove, save, exit), status);
    controls.hidden = true;
    viewer.append(entryGroup, controls);

    function currentTarget() {
      const target = lightbox.annotationImage();
      return target && {...target, key: JSON.stringify(target)};
    }

    function sync() {
      const target = currentTarget();
      if (active && target?.key !== active.key) stop();
      entryGroup.hidden = !target;
      if (!lightbox.context()) drafts.clear();
    }

    const observe = new MutationObserver(sync);
    for (const id of ['lightbox-svg-stage', 'lightbox-mobile-stage']) {
      observe.observe(document.getElementById(id), {childList: true});
    }
    box.addEventListener('ssk-view-change', sync);
    sync();

    async function start() {
      const target = currentTarget();
      if (!target || active) return;
      window.sskFill?.cancelPin();
      const panel = document.getElementById(target.tab);
      const draft = drafts.get(target.key) || {marks: [], undo: []};
      drafts.set(target.key, draft);
      const session = {...target, panel, draft};
      active = session;
      viewer.classList.add('ssk-annotating');
      controls.hidden = false;
      setTool('text');
      exit.focus();
      status.textContent = '載入示意圖…';
      try {
        const base = new Image();
        base.src = target.source;
        await base.decode();
        if (active !== session) return;
        const {naturalWidth: w, naturalHeight: h} = base;
        if (!ctx || !w || !h) throw new Error('圖片沒有有效的大小');
        // 保留整張圖的比例，限制畫布記憶體，讓較長的示意圖也能匯出。
        const scale = Math.min(1, 8192 / Math.max(w, h), Math.sqrt(15000000 / (w * h)));
        canvas.width = Math.max(1, Math.round(w * scale));
        canvas.height = Math.max(1, Math.round(h * scale));
        canvas.style.width = (target.tab === 'lightbox-panel-mobile' ? Math.min(w, 390) : w) + 'px';
        session.unit = Math.max(1, canvas.width / (target.tab === 'lightbox-panel-mobile' ? 420 : 540));
        session.base = base;
        panel.classList.add('ssk-annotation-panel');
        panel.append(surface);
        refresh();
        draw();
        if (document.activeElement === exit) toolButtons.get('text').focus();
      } catch (error) {
        if (active === session) status.textContent = '無法載入這張示意圖，請結束標註後重試。';
      }
    }

    function stop(focus = false) {
      active.panel.classList.remove('ssk-annotation-panel');
      surface.remove();
      active = gesture = textPoint = null;
      selected = -1;
      text.value = '';
      viewer.classList.remove('ssk-annotating');
      controls.hidden = true;
      if (focus) entry.focus();
    }

    function refresh() {
      if (!active) return;
      const mark = active.draft.marks[selected];
      for (const [kind, control] of toolButtons) {
        control.disabled = !active.base;
        control.setAttribute('aria-pressed', String(tool === kind));
      }
      color.disabled = !active.base || tool === 'select' || tool === 'cover';
      undo.disabled = !active.draft.undo.length;
      remove.disabled = !mark;
      save.disabled = !active.base || !active.draft.marks.length || saving;
      textForm.hidden = !active.base || !(tool === 'text' || (tool === 'select' && mark?.kind === 'text'));
      status.textContent = instructions[tool];
    }

    function setTool(kind) {
      tool = kind;
      canvas.dataset.tool = kind;
      gesture = textPoint = null;
      selected = -1;
      text.value = '';
      refresh();
      draw();
    }

    function changeMarks(marks) {
      const draft = active.draft;
      draft.undo.push(draft.marks);
      draft.marks = marks;
    }

    function draw(showEditing = true) {
      if (!active?.base) return;
      const {unit, draft, base} = active;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(base, 0, 0, canvas.width, canvas.height);
      ctx.font = `700 ${9 * unit}px system-ui, sans-serif`;
      ctx.textBaseline = 'top';
      draft.marks.forEach((mark, index) => paintMark(ctx,
        showEditing && gesture?.index === index ? gesture.mark : mark, unit));
      if (!showEditing) return;
      if (gesture?.index === -1) paintMark(ctx, gesture.mark, unit);
      const chosen = gesture?.index >= 0 ? gesture.mark : draft.marks[selected];
      if (chosen || textPoint) {
        const {x, y, w, h} = chosen ? bounds(chosen, ctx, unit) : {...textPoint, w: 0, h: 0};
        ctx.lineWidth = unit;
        ctx.strokeStyle = '#1763a0';
        ctx.setLineDash([2 * unit, 2 * unit]);
        ctx.strokeRect(x - 2 * unit, y - 2 * unit, w + 4 * unit, h + 4 * unit);
        ctx.setLineDash([]);
      }
    }

    function commitText() {
      const value = text.value.trim();
      if (!value) return text.focus();
      const marks = active.draft.marks;
      if (tool === 'text' && textPoint) {
        changeMarks([...marks, {kind: 'text', start: textPoint, color: color.value, text: value}]);
        textPoint = null;
        text.value = '';
      } else if (tool === 'select' && marks[selected]?.kind === 'text' && marks[selected].text !== value) {
        changeMarks(marks.map((mark, index) => index === selected ? {...mark, text: value} : mark));
      }
      refresh();
      draw();
    }

    function pointOnCanvas(event) {
      const rect = canvas.getBoundingClientRect();
      return {
        x: Math.max(0, Math.min(canvas.width, (event.clientX - rect.left) * canvas.width / rect.width)),
        y: Math.max(0, Math.min(canvas.height, (event.clientY - rect.top) * canvas.height / rect.height))
      };
    }

    canvas.addEventListener('pointerdown', event => {
      if (!active?.base || event.button !== 0 || gesture) return;
      const point = pointOnCanvas(event);
      if (tool === 'text') {
        textPoint = point;
        if (text.value.trim()) commitText();
        else {
          draw();
          text.focus();
        }
        return;
      }
      const marks = active.draft.marks;
      if (tool === 'select') {
        selected = marks.length - 1;
        while (selected >= 0 && !hitMark(point, marks[selected], ctx, active.unit)) selected--;
        const mark = marks[selected];
        text.value = mark?.text || '';
        if (mark) gesture = {pointer: event.pointerId, index: selected, point, mark};
      } else {
        gesture = {pointer: event.pointerId, index: -1, point,
          mark: {kind: tool, start: point, end: point, color: color.value}};
      }
      if (gesture) canvas.setPointerCapture(event.pointerId);
      refresh();
      draw();
    });

    function moveGesture(point) {
      if (gesture.index === -1) {
        gesture.mark = {...gesture.mark, end: point};
      } else {
        const original = active.draft.marks[gesture.index];
        const dx = point.x - gesture.point.x, dy = point.y - gesture.point.y;
        const move = p => ({x: p.x + dx, y: p.y + dy});
        gesture.mark = {...original, start: move(original.start), end: original.end && move(original.end)};
      }
    }

    canvas.addEventListener('pointermove', event => {
      if (gesture?.pointer !== event.pointerId) return;
      moveGesture(pointOnCanvas(event));
      draw();
    });
    canvas.addEventListener('pointerup', event => {
      if (gesture?.pointer !== event.pointerId) return;
      const point = pointOnCanvas(event);
      moveGesture(point);
      if (pointDistance(gesture.point, point) > active.unit) {
        const {index, mark} = gesture;
        const marks = active.draft.marks.slice();
        if (index < 0) marks.push(mark);
        else marks[index] = mark;
        changeMarks(marks);
      }
      gesture = null;
      refresh();
      draw();
    });
    canvas.addEventListener('lostpointercapture', () => {
      if (!gesture) return;
      gesture = null;
      draw();
    });

    document.addEventListener('keydown', event => {
      if (event.defaultPrevented || !active || event.key !== 'Escape' || document.querySelector('dialog[open]')) return;
      event.preventDefault();
      if (textPoint || gesture) {
        textPoint = gesture = null;
        draw();
      } else stop(true);
    }, true);

    async function exportImage() {
      if (saving || !active?.base) return;
      const session = active;
      saving = true;
      refresh();
      status.textContent = '正在產生 PNG…';
      let message;
      try {
        draw(false);
        const pending = pngBlob(canvas);
        draw();
        const blob = await pending;
        const variant = session.variant.replace(/[<>:"/\\|?*]/g, '_');
        const filename = [session.screenId, variant, '標註'].filter(Boolean).join('-') + '.png';
        message = await savePng(blob, filename);
      } catch (error) {
        message = '另存 PNG 失敗。' + (error.message ? ' ' + error.message : '');
      } finally {
        saving = false;
        refresh();
        if (active === session) status.textContent = message;
      }
    }
  };
})();
