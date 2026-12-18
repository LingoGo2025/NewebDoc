// 在背景執行緒將點陣圖轉成 SVG 色塊路徑。像素資料來自匯入視窗的 Canvas。
'use strict';

function paletteFor(rgba) {
  const histogram = new Map();
  for (let i = 0; i < rgba.length; i += 4) {
    if (rgba[i + 3] < 128) continue;
    const key = colorKey(rgba[i], rgba[i + 1], rgba[i + 2]);
    let bin = histogram.get(key);
    if (!bin) {
      bin = {key, count: 0, color: [0, 0, 0]};
      histogram.set(key, bin);
    }
    bin.count++;
    for (let channel = 0; channel < 3; channel++) bin.color[channel] += rgba[i + channel];
  }
  for (const bin of histogram.values()) bin.color = bin.color.map(value => value / bin.count);

  function measure(bins) {
    let count = 0;
    const sum = [0, 0, 0];
    const squares = [0, 0, 0];
    for (const bin of bins) {
      count += bin.count;
      bin.color.forEach((value, channel) => {
        sum[channel] += value * bin.count;
        squares[channel] += value * value * bin.count;
      });
    }
    const mean = sum.map(value => value / count);
    const errors = squares.map((value, channel) => value - mean[channel] * sum[channel]);
    const channel = errors.indexOf(Math.max(...errors));
    return {bins, channel, count, mean, error: bins.length > 1 ? errors[channel] : 0};
  }

  if (!histogram.size) return [];
  const groups = [measure([...histogram.values()])];
  while (groups.length < 40) {
    const index = groups.reduce((best, group, i) => group.error > groups[best].error ? i : best, 0);
    const {bins, channel, count, error} = groups[index];
    if (error <= 0) break;
    bins.sort((a, b) => a.color[channel] - b.color[channel]);
    let split = 1;
    let left = bins[0].count;
    while (split < bins.length - 1 && left < count / 2) left += bins[split++].count;
    groups.splice(index, 1, measure(bins.slice(0, split)), measure(bins.slice(split)));
  }
  return groups;
}

function colorKey(red, green, blue) {
  return (red >> 3) * 1024 + (green >> 3) * 32 + (blue >> 3);
}

function simplify(points, stride, tolerance) {
  // 閉合輪廓拆成兩段再簡化，避免首尾重合造成細長輪廓消失。
  if (points.length <= 4) return points;
  const middle = Math.floor(points.length / 2);
  const closed = [...points, points[0]];
  const keep = new Uint8Array(closed.length);
  keep[0] = keep[middle] = keep[points.length] = 1;
  const work = [[0, middle], [middle, points.length]];
  while (work.length) {
    const [start, end] = work.pop();
    const ax = closed[start] % stride;
    const ay = Math.floor(closed[start] / stride);
    const dx = closed[end] % stride - ax;
    const dy = Math.floor(closed[end] / stride) - ay;
    const length = dx * dx + dy * dy;
    let furthest = -1;
    let largest = tolerance * tolerance;
    for (let i = start + 1; i < end; i++) {
      const x = closed[i] % stride - ax;
      const y = Math.floor(closed[i] / stride) - ay;
      const t = length ? Math.min(1, Math.max(0, (x * dx + y * dy) / length)) : 0;
      const distance = (x - t * dx) ** 2 + (y - t * dy) ** 2;
      if (distance > largest) {
        largest = distance;
        furthest = i;
      }
    }
    if (furthest < 0) continue;
    keep[furthest] = 1;
    work.push([start, furthest], [furthest, end]);
  }
  const result = points.filter((_, i) => keep[i]);
  return result.length >= 3 ? result : points;
}

function trace(rgba, width, height, originalWidth, originalHeight) {
  const palette = paletteFor(rgba);
  if (!palette.length) throw new Error('圖片沒有可描繪的可見內容。');
  const lookup = new Uint8Array(32768);
  palette.forEach(({bins}, index) => bins.forEach(bin => { lookup[bin.key] = index + 1; }));
  const labels = new Uint8Array(width * height);
  let opaque = true;
  for (let i = 0; i < labels.length; i++) {
    const offset = i * 4;
    if (rgba[offset + 3] >= 128) labels[i] = lookup[colorKey(rgba[offset], rgba[offset + 1], rgba[offset + 2])];
    else opaque = false;
  }

  // 頂點的四個出邊依序向東、南、西、北，色塊永遠在行進方向右側。
  const stride = width + 1;
  const edges = new Uint8Array(stride * (height + 1));
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const pixel = y * width + x;
      const color = labels[pixel];
      if (!color) continue;
      const vertex = y * stride + x;
      if (y === 0 || labels[pixel - width] !== color) edges[vertex] |= 1;
      if (x === width - 1 || labels[pixel + 1] !== color) edges[vertex + 1] |= 2;
      if (y === height - 1 || labels[pixel + width] !== color) edges[vertex + stride + 1] |= 4;
      if (x === 0 || labels[pixel - 1] !== color) edges[vertex + stride] |= 8;
    }
  }

  const step = [1, stride, -1, -stride];
  const owner = [0, -1, -width - 1, -width];
  const contours = palette.map(() => []);
  const turns = [1, 0, 3];
  function edgeColor(vertex, direction) {
    return labels[Math.floor(vertex / stride) * width + vertex % stride + owner[direction]];
  }
  for (let start = 0; start < edges.length; start++) {
    while (edges[start]) {
      let direction = Math.log2(edges[start] & -edges[start]);
      const initialDirection = direction;
      const color = edgeColor(start, direction);
      const points = [start];
      let vertex = start;
      do {
        edges[vertex] &= ~(1 << direction);
        const next = vertex + step[direction];
        let choice = -1;
        for (const turn of turns) {
          const candidate = (direction + turn) % 4;
          if ((next === start && candidate === initialDirection) ||
              ((edges[next] & (1 << candidate)) && edgeColor(next, candidate) === color)) {
            choice = candidate;
            break;
          }
        }
        if (choice < 0) throw new Error('無法完成圖片的輪廓描繪。');
        if (next === start && choice === initialDirection) break;
        if (choice !== direction) points.push(next);
        direction = choice;
        vertex = next;
      } while (true);
      const simplified = simplify(points, stride, 0.72);
      contours[color - 1].push('M' + simplified.map(point =>
        point % stride + ' ' + Math.floor(point / stride)).join(' ') + 'Z');
    }
  }
  const colors = palette.map(({mean}) =>
    '#' + mean.map(value => Math.round(value).toString(16).padStart(2, '0')).join(''));
  const paths = colors.map((fill, index) => '<path fill="' + fill + '" d="' + contours[index].join('') + '"/>');
  // 不透明圖片用面積最大的色塊作底色，減少相鄰輪廓反鋸齒留下的透明細縫。
  const dominant = palette.reduce((largest, group, index) => group.count > palette[largest].count ? index : largest, 0);
  if (opaque) paths.unshift('<rect width="' + width + '" height="' + height + '" fill="' + colors[dominant] + '"/>');
  return '<svg xmlns="http://www.w3.org/2000/svg" width="' + originalWidth + '" height="' + originalHeight +
    '" viewBox="0 0 ' + width + ' ' + height + '" fill-rule="evenodd">' + paths.join('') + '</svg>';
}

self.onmessage = ({data}) => {
  try {
    const {pixels, width, height, originalWidth, originalHeight} = data;
    self.postMessage({svg: trace(pixels, width, height, originalWidth, originalHeight)});
  } catch (error) {
    self.postMessage({error: error.message});
  }
};
