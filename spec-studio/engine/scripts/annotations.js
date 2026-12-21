// App 第二層圖面工具列：把標註畫在獨立的畫布上，另存整張 PNG。
(() => {
  if (!(window.SSK_APP?.version >= 3)) return;

  const instructions = {
    select: '點選標註，或拖曳移動。', text: '點圖直接輸入文字，Enter 完成，Shift + Enter 換行。',
    arrow: '從箭尾拖到箭頭的位置。', box: '拖曳畫出方框。', cover: '拖曳畫出實色填充區。'
  };

  function pointDistance(a, b) {
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  function shapeBounds(mark) {
    const {start, end} = mark;
    return {x: Math.min(start.x, end.x), y: Math.min(start.y, end.y),
      w: Math.abs(start.x - end.x), h: Math.abs(start.y - end.y)};
  }

  function textBounds(mark, ctx, unit) {
    if (!mark.text && mark.kind !== 'text') return null;
    const size = (mark.fontSize || 9) * unit;
    ctx.font = `700 ${size}px system-ui, sans-serif`;
    const width = mark.kind === 'text' ? mark.width || 100 * unit : ctx.canvas.width;
    const lines = [];
    for (const paragraph of (mark.text || '').split('\n')) {
      let line = '';
      for (const char of paragraph) {
        if (line && ctx.measureText(line + char).width > width - 2 * unit) {
          lines.push(line);
          line = '';
        }
        line += char;
      }
      lines.push(line);
    }
    const h = Math.max(2 * unit + size * 1.3, lines.length * size * 1.3 + 2 * unit);
    if (mark.kind === 'text') return {...mark.start, w: width, h, lines, size};
    const w = Math.min(Math.max(...lines.map(line => ctx.measureText(line).width)) + 2 * unit, width);
    const anchor = mark.kind === 'arrow' ? mark.start : shapeBounds(mark);
    const x = Math.max(0, Math.min(anchor.x, ctx.canvas.width - w));
    const y = anchor.y >= h + unit ? anchor.y - h - unit : Math.min(anchor.y + unit, ctx.canvas.height - h);
    return {x, y: Math.max(0, y), w, h, lines, size};
  }

  function paintMark(ctx, mark, unit) {
    const {start, end, kind, color} = mark;
    ctx.lineWidth = (mark.strokeWidth ?? (kind === 'cover' ? 0 : 1.5)) * unit;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    if (kind === 'arrow') {
      const angle = Math.atan2(end.y - start.y, end.x - start.x);
      const tip = Math.min(Math.max(5 * unit, ctx.lineWidth * 2.5), pointDistance(start, end) * 0.45);
      ctx.beginPath();
      ctx.moveTo(start.x, start.y);
      ctx.lineTo(end.x, end.y);
      for (const side of [-1, 1]) {
        ctx.moveTo(end.x, end.y);
        ctx.lineTo(end.x - tip * Math.cos(angle + side * 0.55), end.y - tip * Math.sin(angle + side * 0.55));
      }
      ctx.stroke();
    } else if (kind !== 'text') {
      const {x, y, w, h} = shapeBounds(mark);
      if (kind === 'cover') {
        ctx.save();
        ctx.globalAlpha = (mark.opacity ?? 100) / 100;
        ctx.fillRect(x, y, w, h);
        ctx.restore();
        ctx.strokeStyle = mark.strokeColor || '#222222';
      }
      if (kind !== 'cover' || mark.strokeWidth > 0) ctx.strokeRect(x, y, w, h);
    }
    const label = textBounds(mark, ctx, unit);
    if (label) {
      ctx.lineWidth = 2 * unit;
      ctx.strokeStyle = kind === 'cover' ? '#313131' : '#fff';
      if (kind === 'cover') ctx.fillStyle = '#ffffff';
      label.lines.forEach((line, index) => {
        const y = label.y + unit + index * label.size * 1.3;
        ctx.strokeText(line, label.x + unit, y);
        ctx.fillText(line, label.x + unit, y);
      });
    }
  }

  function hitMark(point, mark, ctx, unit) {
    const padding = Math.max(3, (mark.strokeWidth || 0) / 2 + 2) * unit;
    const contains = ({x, y, w, h}) => point.x >= x - padding && point.x <= x + w + padding &&
      point.y >= y - padding && point.y <= y + h + padding;
    const label = textBounds(mark, ctx, unit);
    if (label && contains(label)) return true;
    if (mark.kind === 'text') return false;
    if (mark.kind !== 'arrow') return contains(shapeBounds(mark));
    const {start, end} = mark;
    const dx = end.x - start.x, dy = end.y - start.y;
    if (!dx && !dy) return pointDistance(point, start) <= padding;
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

  window.sskAnnotations = (box, viewer, viewerGroup, decorateControl) => {
    const lightbox = window.sskLightbox;
    const drafts = new Map();
    let active = null, gesture = null, selected = -1, tool = 'text';
    let drawingColor = '#b42318';
    let fillColor = '#404040';
    let saving = false, writing = false;

    const style = document.createElement('style');
    style.textContent = `
      /* 模式切換的可見性優先於停靠位置的排版。 */
      .ssk-viewer-bar.ssk-annotating > :not(.ssk-annotation-tools,.ssk-viewer-grip){display:none!important}
      .ssk-annotation-entry[hidden],.ssk-annotation-tools[hidden]{display:none!important}
      .ssk-annotation-tools{display:flex;flex-wrap:wrap;align-items:center;gap:4px;min-width:0}
      .ssk-annotation-tools .ssk-annotation-style-button .ssk-viewer-icon{
        box-sizing:border-box;width:16px;height:16px;border-radius:50%;
        background:var(--ssk-mark-color,#b42318);outline:1px solid #78889b;border:2px solid #fff;color:transparent
      }
      .ssk-viewer-bar .ssk-annotation-tools .ssk-annotation-save:not(:disabled){
        background:#e1ebfb;border-color:#a8bfdf;color:#214675
      }
      .ssk-annotation-status{
        position:absolute;z-index:1;bottom:8px;left:50%;transform:translateX(-50%);
        width:max-content;max-width:calc(100% - 24px);box-sizing:border-box;margin:0;
        padding:5px 9px;border-radius:6px;background:#263645e8;color:#fff;
        font:500 12px/1.4 system-ui;pointer-events:none;text-align:center
      }
      .ssk-annotation-panel{position:relative;overflow:hidden!important;min-height:0}
      .ssk-annotation-panel > :not(.ssk-annotation-surface,.ssk-annotation-status){visibility:hidden}
      .ssk-annotation-surface{position:absolute;inset:0;overflow:auto;padding:10px;background:#2d3941;border-radius:8px}
      .ssk-annotation-surface canvas{display:block;margin:auto;max-width:100%;height:auto;background:#fff;touch-action:none;cursor:crosshair}
      .ssk-annotation-surface canvas[data-tool="select"]{cursor:default}
      .ssk-annotation-editor{position:absolute;z-index:2;box-sizing:border-box;resize:none;line-height:1.3;
        border:2px solid #1763a0;border-radius:2px;background:#f5f8fd;color:#142842;caret-color:#142842;
        font-family:system-ui,sans-serif;white-space:pre-wrap;overflow-wrap:anywhere}
      .ssk-annotation-editor::selection{background:#aacaf0;color:#142842}
      .ssk-annotation-menu{position:fixed;z-index:1200;padding:6px;border:1px solid #aab3c0;border-radius:6px;background:#fff}
      .ssk-annotation-style{
        position:fixed;z-index:1130;display:grid;gap:8px;box-sizing:border-box;
        width:min(240px,calc(100vw - 16px));max-height:calc(100vh - 16px);overflow:auto;
        padding:12px;border:1px solid #aab7c8;border-radius:9px;background:#fbfcfe;color:#27374b;
        box-shadow:0 4px 18px #22365433;font:500 13px/1.35 system-ui
      }
      .ssk-annotation-style[hidden],.ssk-annotation-style [hidden]{display:none!important}
      .ssk-mark-property{display:grid;grid-template-columns:1fr auto;align-items:center;gap:8px}
      .ssk-mark-property input{
        box-sizing:border-box;width:64px;min-height:30px;border:1px solid #b8c3d2;
        border-radius:6px;padding:3px 5px;background:#fff;color:inherit;font:inherit
      }
      .ssk-mark-property input[type=color]{cursor:pointer}
    `;
    document.head.append(style);

    function button(label, icon, action) {
      const node = Object.assign(document.createElement('button'), {type: 'button'});
      decorateControl(node, icon, label);
      node.addEventListener('click', action);
      return node;
    }

    const canvas = document.createElement('canvas');
    canvas.tabIndex = 0;
    canvas.setAttribute('aria-label', '示意圖標註畫布');
    const ctx = canvas.getContext('2d');
    const surface = document.createElement('div');
    surface.className = 'ssk-annotation-surface';
    surface.append(canvas);
    const editor = document.createElement('textarea');
    editor.className = 'ssk-annotation-editor';
    editor.setAttribute('aria-label', '圖上文字');
    editor.hidden = true;
    const menu = document.createElement('div');
    menu.className = 'ssk-annotation-menu';
    menu.hidden = true;
    surface.append(editor, menu);
    editor.addEventListener('input', () => positionEditor());
    editor.addEventListener('blur', finishEditor);

    const entry = button('製作設計稿', '✎', start);
    const entryGroup = viewerGroup('圖片標註', entry);
    entryGroup.classList.add('ssk-annotation-entry');
    const toolButtons = new Map([
      ['select', button('選取／移動', '✥', () => setTool('select'))],
      ['text', button('文字', 'T', () => setTool('text'))],
      ['arrow', button('箭頭', '↗', () => setTool('arrow'))],
      ['box', button('方框', '□', () => setTool('box'))],
      ['cover', button('填充', '▧', () => setTool('cover'))]
    ]);
    const undo = button('復原', '↶', () => {
      if (!active.draft.undo.length) return;
      active.draft.marks = active.draft.undo.pop();
      if (selected >= active.draft.marks.length) selected = -1;
      refresh();
      draw();
    });
    const remove = button('刪除標註', '−', () => {
      changeMarks(active.draft.marks.filter((_, index) => index !== selected));
      selected = -1;
      refresh();
      draw();
    });
    const menuDelete = button('刪除', '−', () => {
      menu.hidden = true;
      remove.click();
      canvas.focus();
    });
    menuDelete.addEventListener('pointerdown', event => event.preventDefault());
    menu.append(menuDelete);
    const propertyFields = [
      ['fontSize', '文字大小', 'number', 6, 80, 9, mark => mark.kind !== 'cover'],
      ['opacity', '填充透明度 %', 'number', 0, 100, 100, mark => mark.kind === 'cover'],
      ['strokeColor', '外框顏色', 'color', 0, 0, '#222222', mark => mark.kind === 'cover'],
      ['strokeWidth', '箭頭粗細', 'number', 0.5, 30, 1.5, mark => mark.kind === 'arrow'],
      ['strokeWidth', '框線粗細', 'number', 0, 30, 0, mark => ['box', 'cover'].includes(mark.kind)]
    ].map(([key, name, type, min, max, fallback, applies]) => {
      const input = Object.assign(document.createElement('input'), {type, min, max, step: '0.5'});
      const label = document.createElement('label');
      label.className = 'ssk-mark-property';
      label.append(name, input);
      input.addEventListener('change', () => {
        const mark = active?.draft.marks[selected];
        if (!mark || !applies(mark)) return;
        const minimum = key === 'strokeWidth' && mark.kind === 'box' ? 0.5 : min;
        const value = type === 'color' ? input.value : Math.min(max, Math.max(minimum, input.valueAsNumber || minimum));
        updateSelected({[key]: value});
        refresh();
        draw();
      });
      return {key, label, input, fallback, applies};
    });
    const save = button('轉為設計稿', '✓', exportImage);
    save.classList.add('ssk-annotation-save');
    const exit = button('返回示意圖', '↩', () => stop(true));
    const color = Object.assign(document.createElement('input'), {type: 'color', value: drawingColor});
    color.addEventListener('change', () => {
      if (tool === 'select') {
        const mark = active?.draft.marks[selected];
        if (mark && mark.color !== color.value) {
          updateSelected({color: color.value});
          draw();
        }
      } else if (tool === 'cover') fillColor = color.value;
      else drawingColor = color.value;
      refresh();
    });
    const colorLabel = document.createElement('label');
    colorLabel.className = 'ssk-mark-property';
    colorLabel.append('顏色', color);
    const stylePanel = document.createElement('div');
    stylePanel.id = 'ssk-annotation-style';
    stylePanel.className = 'ssk-annotation-style';
    stylePanel.hidden = true;
    stylePanel.setAttribute('role', 'group');
    stylePanel.setAttribute('aria-label', '標註樣式');
    stylePanel.append(colorLabel, ...propertyFields.map(field => field.label));
    box.after(stylePanel);
    const styleButton = button('標註樣式', '◉', () => {
      if (!stylePanel.hidden) {
        closeStyle();
        return;
      }
      stylePanel.hidden = false;
      styleButton.setAttribute('aria-expanded', 'true');
      positionStyle();
      color.focus({preventScroll: true});
    });
    styleButton.classList.add('ssk-annotation-style-button');
    styleButton.setAttribute('aria-expanded', 'false');
    styleButton.setAttribute('aria-controls', stylePanel.id);
    const status = document.createElement('p');
    status.className = 'ssk-annotation-status';
    status.setAttribute('role', 'status');
    const controls = document.createElement('div');
    controls.className = 'ssk-annotation-tools';
    controls.append(viewerGroup('標註工具', ...toolButtons.values()), viewerGroup('樣式', styleButton),
      viewerGroup('編輯', undo, remove), viewerGroup('完成標註', save, exit));
    controls.hidden = true;
    viewer.append(entryGroup, controls);

    function closeStyle(restoreFocus = false) {
      stylePanel.hidden = true;
      styleButton.setAttribute('aria-expanded', 'false');
      if (restoreFocus) styleButton.focus({preventScroll: true});
    }

    function positionStyle() {
      if (stylePanel.hidden) return;
      const anchor = styleButton.getBoundingClientRect();
      const {width, height} = stylePanel.getBoundingClientRect();
      const edge = viewer.dataset.dock;
      let x = anchor.left;
      let y = anchor.bottom + 8;
      if (edge === 'left' || edge === 'right') {
        const rail = viewer.getBoundingClientRect();
        x = edge === 'left' ? rail.right + 8 : rail.left - width - 8;
        y = anchor.top;
      } else if (edge === 'bottom') y = anchor.top - height - 8;
      stylePanel.style.left = Math.max(8, Math.min(x, innerWidth - width - 8)) + 'px';
      stylePanel.style.top = Math.max(8, Math.min(y, innerHeight - height - 8)) + 'px';
    }

    viewer.addEventListener('scroll', positionStyle);
    window.addEventListener('resize', positionStyle);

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
      panel.classList.add('ssk-annotation-panel');
      panel.append(surface, status);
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
        refresh();
        draw();
        if (document.activeElement === exit) toolButtons.get('text').focus();
      } catch (error) {
        if (active === session) status.textContent = '無法載入這張示意圖，請結束標註後重試。';
      }
    }

    function stop(focus = false) {
      writing = false;
      editor.hidden = menu.hidden = true;
      closeStyle();
      active.panel.classList.remove('ssk-annotation-panel');
      surface.remove();
      status.remove();
      active = gesture = null;
      selected = -1;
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
      for (const field of propertyFields) {
        field.label.hidden = !mark || !field.applies(mark);
        if (!field.label.hidden) field.input.value = mark[field.key] ??
          (field.key === 'strokeWidth' && mark.kind === 'box' ? 1.5 : field.fallback);
      }
      color.disabled = !active.base || (tool === 'select' && !mark);
      color.value = mark ? mark.color : tool === 'cover' ? fillColor : drawingColor;
      styleButton.disabled = color.disabled;
      styleButton.style.setProperty('--ssk-mark-color', color.value);
      if (styleButton.disabled) closeStyle();
      else positionStyle();
      undo.disabled = !active.draft.undo.length;
      remove.disabled = !mark;
      save.disabled = !active.base || !active.draft.marks.length || saving;
      status.textContent = mark ? '拖曳可移動，拖藍色控制點可調整大小。' : instructions[tool];
    }

    function setTool(kind, markIndex = -1) {
      finishEditor();
      menu.hidden = true;
      tool = kind;
      canvas.dataset.tool = kind;
      canvas.style.cursor = '';
      gesture = null;
      selected = markIndex;
      refresh();
      draw();
    }

    function changeMarks(marks) {
      const draft = active.draft;
      draft.undo.push(draft.marks);
      draft.marks = marks;
    }

    function updateSelected(values) {
      const marks = active.draft.marks.slice();
      marks[selected] = {...marks[selected], ...values};
      changeMarks(marks);
    }

    function draw(showEditing = true) {
      if (!active?.base) return;
      const {unit, draft, base} = active;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(base, 0, 0, canvas.width, canvas.height);
      ctx.font = `700 ${9 * unit}px system-ui, sans-serif`;
      ctx.textBaseline = 'top';
      draft.marks.forEach((mark, index) => {
        const visible = showEditing && gesture?.index === index ? gesture.mark : mark;
        paintMark(ctx, showEditing && writing && selected === index ? {...visible, text: ''} : visible, unit);
      });
      if (!showEditing) return;
      if (gesture?.index === -1) paintMark(ctx, gesture.mark, unit);
      const chosen = gesture?.index >= 0 ? gesture.mark : draft.marks[selected];
      if (chosen) {
        ctx.lineWidth = unit;
        ctx.strokeStyle = '#1763a0';
        ctx.setLineDash([2 * unit, 2 * unit]);
        const outline = ({x, y, w, h}) => ctx.strokeRect(x - 2 * unit, y - 2 * unit, w + 4 * unit, h + 4 * unit);
        if (chosen.kind !== 'text') outline(shapeBounds(chosen));
        const label = textBounds(chosen, ctx, unit);
        if (label) outline(label);
        const handle = resizePoint(chosen);
        if (handle && !writing) {
          ctx.fillStyle = '#1763a0';
          ctx.fillRect(handle.x - 3 * unit, handle.y - 3 * unit, 6 * unit, 6 * unit);
        }
        ctx.setLineDash([]);
      }
    }

    function pointOnCanvas(event) {
      const rect = canvas.getBoundingClientRect();
      return {
        x: Math.max(0, Math.min(canvas.width, (event.clientX - rect.left) * canvas.width / rect.width)),
        y: Math.max(0, Math.min(canvas.height, (event.clientY - rect.top) * canvas.height / rect.height))
      };
    }

    function resizePoint(mark) {
      if (mark.kind === 'arrow') return mark.end;
      if (mark.kind === 'text') return {x: mark.start.x + mark.width, y: mark.start.y + 6 * active.unit};
      const {x, y, w, h} = shapeBounds(mark);
      return {x: x + w, y: y + h};
    }

    function findMark(point) {
      const marks = active.draft.marks;
      let index = marks.length - 1;
      while (index >= 0 && !hitMark(point, marks[index], ctx, active.unit)) index--;
      return index;
    }

    function positionEditor() {
      if (!writing) return;
      const mark = active.draft.marks[selected];
      const label = textBounds({...mark, text: editor.value || ' '}, ctx, active.unit);
      const scale = canvas.clientWidth / canvas.width;
      const width = mark.kind === 'text' ? label.w : Math.max(label.w, 95 * active.unit);
      editor.style.left = Math.min(canvas.offsetLeft + label.x * scale, canvas.offsetLeft + canvas.clientWidth - width * scale) + 'px';
      editor.style.top = canvas.offsetTop + label.y * scale + 'px';
      editor.style.width = width * scale + 'px';
      editor.style.height = Math.max(30, label.h * scale + 7) + 'px';
      editor.style.fontSize = label.size * scale + 'px';
      editor.style.fontWeight = '700';
    }

    function startEditor() {
      const mark = active.draft.marks[selected];
      writing = true;
      editor.value = mark.text || '';
      editor.hidden = false;
      positionEditor();
      editor.focus();
      editor.select();
      draw();
    }

    function finishEditor() {
      if (!writing) return;
      writing = false;
      editor.hidden = true;
      const mark = active.draft.marks[selected];
      const value = editor.value.trim();
      if (mark.kind === 'text' && !mark.text && !value) {
        active.draft.marks = active.draft.undo.pop();
        selected = -1;
      } else if ((mark.text || '') !== value) updateSelected({text: value});
      refresh();
      draw();
    }

    canvas.addEventListener('dblclick', event => {
      if (!active?.base || tool !== 'select') return;
      const index = findMark(pointOnCanvas(event));
      if (index < 0) return;
      selected = index;
      startEditor();
    });

    canvas.addEventListener('contextmenu', event => {
      if (!active?.base) return;
      event.preventDefault();
      const index = findMark(pointOnCanvas(event));
      if (index < 0) return;
      setTool('select', index);
      menu.style.left = Math.min(event.clientX, innerWidth - 95) + 'px';
      menu.style.top = Math.min(event.clientY, innerHeight - 48) + 'px';
      menu.hidden = false;
    });
    document.addEventListener('pointerdown', event => {
      if (!menu.contains(event.target)) menu.hidden = true;
      if (!stylePanel.contains(event.target) && !styleButton.contains(event.target)) closeStyle();
    }, true);

    canvas.addEventListener('pointerdown', event => {
      if (!active?.base || event.button !== 0 || gesture) return;
      finishEditor();
      const point = pointOnCanvas(event);
      if (tool === 'text') {
        event.preventDefault();
        const marks = active.draft.marks;
        const width = Math.min(120 * active.unit, canvas.width);
        const start = {x: Math.min(point.x, canvas.width - width), y: point.y};
        changeMarks([...marks, {kind: 'text', start, width, color: color.value, text: ''}]);
        setTool('select', marks.length);
        startEditor();
        return;
      }
      const marks = active.draft.marks;
      if (tool === 'select') {
        const chosen = marks[selected];
        const resize = chosen && pointDistance(point, resizePoint(chosen)) <= 7 * active.unit;
        const index = resize ? selected : findMark(point);
        selected = index;
        if (index >= 0) gesture = {pointer: event.pointerId, index, point, mark: marks[index], resize};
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
        if (gesture.resize) {
          if (original.kind === 'text') {
            gesture.mark = {...original, width: Math.max(20 * active.unit, point.x - original.start.x)};
          } else if (original.kind === 'arrow') {
            gesture.mark = {...original, end: point};
          } else {
            const {x, y} = shapeBounds(original);
            gesture.mark = {...original, start: {x, y},
              end: {x: Math.max(x + active.unit, point.x), y: Math.max(y + active.unit, point.y)}};
          }
          return;
        }
        const dx = point.x - gesture.point.x, dy = point.y - gesture.point.y;
        const move = p => ({x: p.x + dx, y: p.y + dy});
        gesture.mark = {...original, start: move(original.start), end: original.end && move(original.end)};
      }
    }

    canvas.addEventListener('pointermove', event => {
      if (!gesture && tool === 'select' && active?.base) {
        const point = pointOnCanvas(event);
        canvas.style.cursor = active.draft.marks.some(mark => hitMark(point, mark, ctx, active.unit)) ? 'grab' : '';
      }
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
        if (index < 0) {
          setTool('select', marks.length - 1);
          return;
        }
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
      if (event.defaultPrevented || !active || document.querySelector('dialog[open]')) return;
      if (event.key === 'Escape' && !stylePanel.hidden) {
        event.preventDefault();
        closeStyle(true);
        return;
      }
      if (event.target === editor) {
        if (event.isComposing || (event.key !== 'Escape' && event.key !== 'Enter') || event.shiftKey) return;
        event.preventDefault();
        if (event.key === 'Escape') editor.value = active.draft.marks[selected].text || '';
        finishEditor();
        canvas.focus();
        return;
      }
      if (event.key === 'Escape' && !menu.hidden) {
        event.preventDefault();
        menu.hidden = true;
        return;
      }
      if (['Delete', 'Backspace'].includes(event.key) && !event.target.closest?.('input, textarea, [contenteditable]') &&
          selected >= 0 && !gesture) {
        event.preventDefault();
        remove.click();
        return;
      }
      if (event.key !== 'Escape') return;
      event.preventDefault();
      if (gesture) {
        gesture = null;
        draw();
      } else stop(true);
    }, true);

    async function exportImage() {
      if (saving || !active?.base) return;
      finishEditor();
      const session = active;
      saving = true;
      refresh();
      status.textContent = '正在準備設計稿…';
      let message;
      try {
        draw(false);
        const pending = pngBlob(canvas);
        draw();
        const blob = await pending;
        if (active !== session) return;
        const title = [session.screenId, session.variant, '設計稿'].filter(Boolean).join(' ');
        window.sskDesigns.stageAnnotation(session.screenId, blob, title);
      } catch (error) {
        message = '無法建立設計稿。' + (error.message || '');
      } finally {
        saving = false;
        refresh();
        if (active === session && message) status.textContent = message;
      }
    }
  };
})();
