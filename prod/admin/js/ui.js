// Small helpers for the admin site: making elements, formatting numbers and
// dates, and hand-made SVG charts. No libraries; nothing from a CDN. The
// site's Content-Security-Policy allows no inline styles, so nothing here
// sets a style="" attribute: only classes, SVG attributes and el.style.

const SVG = 'http://www.w3.org/2000/svg';

/**
 * Make an element: h('a', { href: '#x', class: 'link' }, 'text', child, …).
 * Children may be strings, numbers, elements, arrays, null or false.
 * @param {string} tag
 * @param {Record<string, any>} [attrs]
 * @param {...any} children
 * @returns {HTMLElement}
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  setAttrs(el, attrs);
  append(el, children);
  return el;
}

/** The same for SVG elements. */
export function s(tag, attrs = {}, ...children) {
  const el = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value !== null && value !== undefined && value !== false) el.setAttribute(key, String(value));
  }
  append(el, children);
  return el;
}

/** Replace an element's contents, skipping nulls (replaceChildren would print "null"). */
export function fill(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

function setAttrs(el, attrs) {
  for (const [key, value] of Object.entries(attrs ?? {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on') && typeof value === 'function') el.addEventListener(key.slice(2), value);
    else if (key === 'class') el.className = value;
    else if (key === 'dataset') Object.assign(el.dataset, value);
    else if (key in el && typeof value !== 'string') el[key] = value;
    else el.setAttribute(key, value === true ? '' : String(value));
  }
}

function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

// ─── Numbers and dates ──────────────────────────────────────────────────────

export function bytes(n) {
  if (n === null || n === undefined) return '—';
  const units = ['bytes', 'KB', 'MB', 'GB', 'TB'];
  let value = n;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return unit === 0 ? `${value} bytes` : `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}

export function number(n) {
  return n === null || n === undefined ? '—' : Number(n).toLocaleString();
}

export function money(n) {
  return n === null || n === undefined ? '—' : `$${Number(n).toFixed(2)}`;
}

export function percent(fraction) {
  return `${Math.round(fraction * 100)}%`;
}

export function plural(n, one, many = `${one}s`) {
  return `${number(n)} ${n === 1 ? one : many}`;
}

/** "Dec 11, 2026, 3:04 PM", in this browser's time zone. */
export function exact(iso) {
  if (!iso) return '';
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

/** "Dec 11, 2026" (a date-only value like "2026-12-11" stays that day). */
export function day(iso) {
  if (!iso) return '—';
  const date = iso.length === 10 ? new Date(`${iso}T12:00:00`) : new Date(iso);
  return date.toLocaleDateString(undefined, { dateStyle: 'medium' });
}

/** "3 hours ago", "in 5 days". */
export function ago(iso) {
  if (!iso) return 'never';
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000;
  const future = seconds < 0;
  const abs = Math.abs(seconds);
  const steps = [
    [60, 'second', 1],
    [3600, 'minute', 60],
    [86400, 'hour', 3600],
    [86400 * 30, 'day', 86400],
    [86400 * 365, 'month', 86400 * 30],
    [Infinity, 'year', 86400 * 365],
  ];
  if (abs < 45) return future ? 'in a moment' : 'just now';
  for (const [limit, unit, size] of steps) {
    if (abs < limit) {
      const n = Math.max(1, Math.round(abs / size));
      const text = `${n} ${unit}${n === 1 ? '' : 's'}`;
      return future ? `in ${text}` : `${text} ago`;
    }
  }
  return '';
}

/** A relative time, with the exact time when you hover. */
export function when(iso) {
  return h('time', { datetime: iso ?? '', title: exact(iso) }, ago(iso));
}

export function duration(seconds) {
  if (seconds === null || seconds === undefined) return '—';
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  if (days) return `${plural(days, 'day')}, ${plural(hours, 'hour')}`;
  const minutes = Math.floor((seconds % 3600) / 60);
  return hours ? `${plural(hours, 'hour')}, ${plural(minutes, 'minute')}` : plural(minutes, 'minute');
}

// ─── Building blocks ────────────────────────────────────────────────────────

export function card(title, ...body) {
  return h('section', { class: 'card' }, title ? h('h2', { class: 'card__title' }, title) : null, ...body);
}

/** A big number with a label under it. */
export function stat(value, label, note = null) {
  return h('div', { class: 'stat' },
    h('div', { class: 'stat__value' }, value),
    h('div', { class: 'stat__label' }, label),
    note ? h('div', { class: 'stat__note' }, note) : null);
}

export function stats(...items) {
  return h('div', { class: 'stats' }, ...items);
}

/** A table that scrolls sideways on a phone. rows: arrays of cells. */
export function table(headers, rows, { empty = 'Nothing yet.', className = '', limit = 0 } = {}) {
  if (!rows.length) return h('p', { class: 'muted' }, empty);
  const line = (row) => h('tr', {}, row.map((cell) => h('td', {}, cell)));
  const shown = limit && rows.length > limit + 2 ? rows.slice(0, limit) : rows;
  const body = h('tbody', {}, shown.map(line));
  const wrap = h('div', { class: 'table-wrap' },
    h('table', { class: `table ${className}` },
      h('thead', {}, h('tr', {}, headers.map((x) => h('th', { scope: 'col' }, x)))),
      body));
  if (shown.length === rows.length) return wrap;
  const more = button(`Show all ${rows.length}`, () => {
    body.append(...rows.slice(limit).map(line));
    more.remove();
  }, 'quiet');
  more.classList.add('show-all');
  return h('div', {}, wrap, more);
}

/** A label and value list. */
export function facts(pairs) {
  return h('dl', { class: 'facts' }, pairs.filter(Boolean).map(([term, value]) => [
    h('dt', {}, term), h('dd', {}, value ?? '—'),
  ]));
}

/** A bar showing how full something is. Above `warnAt`, it turns orange. */
export function meter(used, total, warnAt = 0.8) {
  const fraction = total ? Math.min(used / total, 1) : 0;
  const fill = h('div', { class: `meter__fill${fraction > warnAt ? ' meter__fill--warn' : ''}` });
  fill.style.width = `${(fraction * 100).toFixed(1)}%`;
  return h('div', {
    class: 'meter', role: 'meter', 'aria-valuemin': '0', 'aria-valuemax': '100',
    'aria-valuenow': String(Math.round(fraction * 100)),
  }, fill);
}

export function badge(text, kind = '') {
  return h('span', { class: `badge${kind ? ` badge--${kind}` : ''}` }, text);
}

export function button(label, onclick, kind = '') {
  return h('button', { type: 'button', class: `button${kind ? ` button--${kind}` : ''}`, onclick }, label);
}

export function notice(text, kind = 'info') {
  return h('p', { class: `notice notice--${kind}`, role: kind === 'error' ? 'alert' : 'status' }, text);
}

/** Range buttons: 1 day, 1 week, 1 month, All time. */
export function rangePicker(current, onPick) {
  const choices = [['day', '1 day'], ['week', '1 week'], ['month', '1 month'], ['all', 'All time']];
  return h('div', { class: 'range', role: 'group', 'aria-label': 'Time range' },
    choices.map(([value, label]) => h('button', {
      type: 'button',
      class: `range__button${value === current ? ' is-on' : ''}`,
      'aria-pressed': value === current ? 'true' : 'false',
      dataset: { range: value },
      onclick: () => onPick(value),
    }, label)));
}

/** A link and a Copy button. */
export function copyable(url) {
  const input = h('input', { class: 'input copy__input', value: url, readOnly: true, 'aria-label': 'Link' });
  const copy = button('Copy', async () => {
    try {
      await navigator.clipboard.writeText(url);
      copy.textContent = 'Copied';
    } catch {
      input.select();
      copy.textContent = 'Press ⌘C';
    }
    setTimeout(() => { copy.textContent = 'Copy'; }, 2000);
  });
  return h('div', { class: 'copy' }, input, copy);
}

// ─── Charts ─────────────────────────────────────────────────────────────────

function niceMax(n) {
  if (n <= 5) return 5;
  const power = 10 ** Math.floor(Math.log10(n));
  for (const step of [1, 2, 2.5, 5, 10]) {
    if (step * power >= n) return step * power;
  }
  return 10 * power;
}

/**
 * A bar chart. series: [{ name, values, className }], stacked when there's
 * more than one. Each bar has a hover tooltip.
 */
export function barChart(labels, series, { height = 180, caption = '' } = {}) {
  const width = 640;
  const left = 36;
  const bottom = 26;
  const top = 8;
  const plotH = height - bottom - top;
  const plotW = width - left - 8;
  const totals = labels.map((_, i) => series.reduce((sum, one) => sum + (one.values[i] ?? 0), 0));
  const max = niceMax(Math.max(1, ...totals));
  const slot = plotW / Math.max(labels.length, 1);
  const barW = Math.max(2, Math.min(40, slot * 0.7));
  const svg = s('svg', {
    viewBox: `0 0 ${width} ${height}`, class: 'chart', role: 'img',
    'aria-label': caption || series.map((x) => x.name).join(', '),
  });
  for (const fraction of [0, 0.5, 1]) {
    const y = top + plotH - fraction * plotH;
    svg.append(
      s('line', { x1: left, x2: width - 8, y1: y, y2: y, class: 'chart__grid' }),
      s('text', { x: left - 6, y: y + 4, class: 'chart__axis', 'text-anchor': 'end' }, String(Math.round(max * fraction))),
    );
  }
  const every = Math.ceil(labels.length / 12);
  labels.forEach((label, i) => {
    const x = left + slot * i + (slot - barW) / 2;
    let y = top + plotH;
    for (const one of series) {
      const value = one.values[i] ?? 0;
      if (!value) continue;
      const barH = (value / max) * plotH;
      y -= barH;
      svg.append(s('rect', { x, y, width: barW, height: barH, class: `chart__bar ${one.className ?? ''}` },
        s('title', {}, `${label}: ${value} ${one.name}`)));
    }
    if (i % every === 0) {
      svg.append(s('text', { x: x + barW / 2, y: height - 8, class: 'chart__axis', 'text-anchor': 'middle' }, label));
    }
  });
  const legend = series.length > 1
    ? h('div', { class: 'legend' }, series.map((one) => h('span', { class: 'legend__item' },
      h('span', { class: `legend__swatch ${one.className ?? ''}` }), one.name)))
    : null;
  return h('figure', { class: 'chart-box' }, svg, legend, caption ? h('figcaption', { class: 'muted' }, caption) : null);
}

/** A tiny bar chart with no axes, for a feature card. */
export function sparkline(values, label) {
  const width = 120;
  const height = 28;
  const max = Math.max(1, ...values);
  const slot = width / Math.max(values.length, 1);
  const svg = s('svg', { viewBox: `0 0 ${width} ${height}`, class: 'spark', role: 'img', 'aria-label': label });
  values.forEach((value, i) => {
    const barH = value ? Math.max(1.5, (value / max) * height) : 0;
    svg.append(s('rect', {
      x: i * slot + slot * 0.1, y: height - barH, width: Math.max(1, slot * 0.8), height: barH, class: 'spark__bar',
    }, s('title', {}, String(value))));
  });
  return svg;
}

/** A heat map: rows × columns of counts, darker for more. */
export function heatmap(rows, rowLabels, columnLabels, caption) {
  const max = Math.max(1, ...rows.flat());
  const cell = 22;
  const left = 40;
  const top = 18;
  const width = left + cell * columnLabels.length;
  const height = top + cell * rowLabels.length;
  const svg = s('svg', { viewBox: `0 0 ${width} ${height}`, class: 'heat', role: 'img', 'aria-label': caption });
  columnLabels.forEach((label, c) => {
    if (c % 3 === 0) svg.append(s('text', { x: left + c * cell + cell / 2, y: 12, class: 'chart__axis', 'text-anchor': 'middle' }, label));
  });
  rows.forEach((row, r) => {
    svg.append(s('text', { x: left - 6, y: top + r * cell + cell / 2 + 4, class: 'chart__axis', 'text-anchor': 'end' }, rowLabels[r]));
    row.forEach((value, c) => {
      const level = value ? Math.ceil((value / max) * 4) : 0;
      svg.append(s('rect', {
        x: left + c * cell + 1, y: top + r * cell + 1, width: cell - 2, height: cell - 2, rx: 3,
        class: `heat__cell heat__cell--${level}`,
      }, s('title', {}, `${rowLabels[r]} ${columnLabels[c]}: ${value}`)));
    });
  });
  return h('figure', { class: 'chart-box' }, svg, h('figcaption', { class: 'muted' }, caption));
}
