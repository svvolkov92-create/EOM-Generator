// Лист схемы на экране: масштаб колесом к курсору, сдвиг мышью, миникарта, раскраска по расчёту.
import {$, h, swallowClick, svgNode} from './dom.js';
import {call} from './host.js';
import {WITH_SHEET} from './nav.js';
import {arrange, boardOf, feeders, lineOf, root, state} from './state.js';
import {num} from './words.js';

const STEP = 1.25;
const LARGEST = 20;
const START = 5; // пикселей: меньше — это щелчок
const EDGE = 8;

const view = $('#view');
const map = $('#map');
let size = [420, 297];
let scale = 1; // 1 — лист целиком
let shown = '';
let turn = 0;

function sheetsHere() {
  const all = state.result?.sheets ?? [];
  if (state.page === 'tree') return all.filter(s => s.id === 'tree');
  if (state.page === 'bonds') return all.filter(s => /^bonds-[a-z]+$/.test(s.id));
  return all.filter(s => s.id.startsWith(`${state.board}-`) && /^\d-\d+$/.test(s.id.slice(state.board.length + 1)));
}

export async function drawSheet() {
  if (!WITH_SHEET.has(state.page) || state.view.mode === 'data') return;
  const list = sheetsHere();
  const sheet = list[Math.min(state.sheet, list.length - 1)];
  view.classList.toggle('stale', Boolean(state.problem));
  $('#insert').disabled = !sheet;
  if (!sheet) {
    turn += 1;
    shown = '';
    $('#sheetTitle').textContent = 'Листа пока нет';
    $('#sheetInfo').textContent = '';
    $('#sheetTabs').hidden = map.hidden = $('#legend').hidden = true;
    view.replaceChildren();
    return;
  }
  const now = ++turn;
  const answer = await call('sheet', {sheet_id: sheet.id}).catch(() => null);
  if (!answer || now !== turn) return;
  $('#sheetTitle').textContent = sheet.title;
  $('#sheetInfo').textContent = `Формат ${sheet.format}`;
  $('#sheetTabs').hidden = list.length < 2;
  $('#sheetTabs').replaceChildren(
    ...list.map((s, i) => h('button', {class: s === sheet && 'on', data: {sheet: i}, title: s.title}, i + 1)),
  );
  const {scrollTop, scrollLeft} = view;
  view.replaceChildren(svgNode(answer.svg));
  view.dataset.sheet = sheet.id;
  size = answer.size;
  if (shown !== sheet.id) scale = 1;
  resize();
  if (shown === sheet.id) Object.assign(view, {scrollTop, scrollLeft});
  shown = sheet.id;
  const small = view.firstElementChild.cloneNode(true);
  small.removeAttribute('style');
  small.querySelectorAll('.hit').forEach(x => x.remove());
  map.replaceChildren(small, h('i', {class: 'win'}));
  paint();
  highlight();
  showFrame();
}

// --- масштаб --------------------------------------------------------------------------------------------------------

/** Пикселей в миллиметре, когда лист виден целиком. */
const whole = () => Math.max(0.1, Math.min((view.clientWidth - 2 * EDGE) / size[0], (view.clientHeight - 2 * EDGE) / size[1]));

const margins = () => {
  const svg = view.firstElementChild;
  return svg ? [parseFloat(svg.style.marginLeft) || 0, parseFloat(svg.style.marginTop) || 0] : [0, 0];
};

function resize() {
  const svg = view.firstElementChild;
  if (!svg) return;
  const k = whole() * scale;
  const [width, height] = [size[0] * k, size[1] * k];
  svg.style.width = `${width}px`;
  svg.style.height = `${height}px`;
  svg.style.marginLeft = `${Math.max(EDGE, (view.clientWidth - width) / 2)}px`;
  svg.style.marginTop = `${Math.max(EDGE, (view.clientHeight - height) / 2)}px`;
}

/** Точка листа под курсором остаётся на месте. */
function zoomAt(factor, x = view.clientWidth / 2, y = view.clientHeight / 2) {
  if (!view.firstElementChild) return;
  const old = whole() * scale;
  const [left, top] = margins();
  const point = [(view.scrollLeft + x - left) / old, (view.scrollTop + y - top) / old];
  scale = Math.max(1, Math.min(LARGEST, scale * factor));
  resize();
  const now = whole() * scale;
  const [nextLeft, nextTop] = margins();
  view.scrollLeft = point[0] * now + nextLeft - x;
  view.scrollTop = point[1] * now + nextTop - y;
  showFrame();
}

export function zoom(step) {
  if (step) return zoomAt(STEP ** (2 * step));
  scale = 1;
  resize();
  return showFrame();
}

view.addEventListener(
  'wheel',
  event => {
    if (!view.firstElementChild) return;
    event.preventDefault();
    const pixels = event.deltaMode === 1 ? 32 : event.deltaMode === 2 ? 400 : 1;
    if (event.shiftKey) {
      view.scrollLeft += (event.deltaY || event.deltaX) * pixels;
      return;
    }
    const box = view.getBoundingClientRect();
    zoomAt(Math.exp((-event.deltaY * pixels) / 500), event.clientX - box.left, event.clientY - box.top);
  },
  {passive: false},
);

new ResizeObserver(() => {
  resize();
  showFrame();
}).observe(view);

// --- сдвиг мышью ----------------------------------------------------------------------------------------------------

let grab = null;

/** Щит на структурной схеме мышью переносится, поэтому лист за него не тянут. */
const movable = node => {
  const hit = node.closest?.('.hit');
  return state.page === 'tree' && hit?.dataset.kind === 'board' && hit.dataset.id !== root().id;
};

view.addEventListener('pointerdown', event => {
  const middle = event.button === 1;
  if (!middle && (event.button !== 0 || movable(event.target))) return;
  if (middle) event.preventDefault(); // иначе включилась бы прокрутка средней кнопкой
  grab = {x: event.clientX, y: event.clientY, left: view.scrollLeft, top: view.scrollTop, moved: false};
});
document.addEventListener('pointermove', event => {
  if (!grab) return;
  const [dx, dy] = [event.clientX - grab.x, event.clientY - grab.y];
  if (!grab.moved && Math.hypot(dx, dy) < START) return;
  grab.moved = true;
  view.classList.add('panning');
  view.scrollLeft = grab.left - dx;
  view.scrollTop = grab.top - dy;
});
const release = () => {
  if (grab?.moved) swallowClick();
  grab = null;
  view.classList.remove('panning');
};
document.addEventListener('pointerup', release);
document.addEventListener('pointercancel', release);

// --- миникарта ------------------------------------------------------------------------------------------------------

function showFrame() {
  const frame = $('.win', map);
  if (!frame || !view.firstElementChild) return;
  const hidden = scale < 1.2;
  map.hidden = hidden;
  if (hidden) return;
  const k = whole() * scale;
  const [left, top] = margins();
  const part = (from, length, total) => {
    const start = Math.max(0, Math.min(1, from / total));
    return [start, Math.min(1, (from + length) / total) - start];
  };
  const [x, width] = part(view.scrollLeft - left, view.clientWidth, size[0] * k);
  const [y, height] = part(view.scrollTop - top, view.clientHeight, size[1] * k);
  for (const [name, value] of Object.entries({left: x, top: y, width, height})) frame.style[name] = `${value * 100}%`;
}
view.addEventListener('scroll', showFrame);

function jump(event) {
  const box = map.firstElementChild.getBoundingClientRect();
  const k = whole() * scale;
  view.scrollLeft = ((event.clientX - box.left) / box.width) * size[0] * k - view.clientWidth / 2;
  view.scrollTop = ((event.clientY - box.top) / box.height) * size[1] * k - view.clientHeight / 2;
}
map.addEventListener('pointerdown', event => {
  event.preventDefault();
  map.setPointerCapture(event.pointerId);
  jump(event);
});
map.addEventListener('pointermove', event => event.buttons && jump(event));

// --- выделение ------------------------------------------------------------------------------------------------------

export function highlight(follow = false) {
  const board = state.line && lineOf(state.line)?.board_id;
  let place = null;
  for (const hit of view.querySelectorAll('.hit')) {
    const {id, kind} = hit.dataset;
    const chosen = {
      mark: id === state.mark,
      line: !state.mark && id === state.line,
      board: id === (board ?? (state.line ? '' : root().id)),
    };
    hit.classList.toggle('on', Boolean(chosen[kind]));
    if (chosen[kind] && kind !== 'mark' && (state.page !== 'tree' || kind === 'board')) place = hit;
  }
  if (follow && place && scale > 1) reveal(place);
}

/** Линию выбрали в таблице — на увеличенной схеме она должна быть видна. */
function reveal(hit) {
  const [box, own] = [view.getBoundingClientRect(), hit.getBoundingClientRect()];
  if (own.right < box.left + 20 || own.left > box.right - 20) view.scrollLeft += own.left + own.width / 2 - (box.left + box.width / 2);
  if (own.bottom < box.top + 20 || own.top > box.bottom - 20) view.scrollTop += own.top + own.height / 2 - (box.top + box.height / 2);
}

// --- раскраска ------------------------------------------------------------------------------------------------------

const GRADES = [
  [0.7, 'lv0'],
  [0.9, 'lv1'],
  [1, 'lv2'],
  [Infinity, 'lv3'],
];
const grade = share => GRADES.find(([limit]) => share <= limit + 1e-9)[1];

/** Доля предела и подпись для щита или линии; null — считать нечего. */
const MEASURES = {
  load: (board, line) => {
    const {inputs, lines} = state.result;
    const share = line
      ? lines[line.id].current / lines[line.id].rated
      : board === root() && Math.max(...inputs.map(i => i.current / i.rated));
    return share ? [share, `${num(share * 100, 0)} %`] : null;
  },
  drop: (board, line) => {
    const r = line && state.result.lines[line.id];
    const limit = r?.conditions.find(c => c.key === 'drop');
    return limit ? [limit.value / limit.limit, `${num(r.drop)} %`] : null;
  },
  skew: board => {
    const r = board && state.result.boards[board.id];
    if (!r || r.phase !== 'ABC' || board.role === 'flat') return null;
    const {skew} = r.demands.normal ?? r.demands.one_input;
    return [skew / state.catalog.skew[r.depth ? 'board' : 'feeder'], `${num(skew, 0)} %`];
  },
};
const LEGENDS = {
  load: 'Расчётный ток в долях номинала автомата',
  drop: 'Потеря напряжения от ВРУ, цвет — доля допустимой',
  skew: 'Разница фаз, цвет — доля предела СП 256',
};

/** Только на экране: в чертежи цвет не попадает. */
export function paint() {
  const {tint} = state.view;
  view.querySelectorAll('.value').forEach(x => x.remove());
  const feeds = feeders();
  const kind = state.page === 'tree' ? 'board' : 'line';
  for (const hit of view.querySelectorAll('.hit')) {
    hit.classList.remove('lv0', 'lv1', 'lv2', 'lv3');
    if (!tint || !state.result || hit.dataset.kind !== kind) continue;
    const line = kind === 'line' ? lineOf(hit.dataset.id) : feeds.get(hit.dataset.id)?.line;
    const board = kind === 'board' ? boardOf(hit.dataset.id) : line?.board_id && boardOf(line.board_id);
    if (!(line ? state.result.lines[line.id] : board && state.result.boards[board.id])) continue;
    const found = MEASURES[tint](board, line);
    if (!found) continue;
    hit.classList.add(grade(found[0]));
    label(hit, found[1]);
  }
  const legend = $('#legend');
  legend.hidden = !tint || state.page === 'bonds';
  if (legend.hidden) return;
  const names = ['до 70 %', '70–90 %', '90–100 %', 'больше предела'];
  legend.replaceChildren(h('b', {}, LEGENDS[tint]), ...names.map((name, i) => h('span', {class: `lv${i}`}, name)));
}

function label(hit, text) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', 'text');
  const at = name => Number(hit.getAttribute(name));
  node.setAttribute('class', 'value');
  node.setAttribute('x', at('x') + at('width') - 1);
  node.setAttribute('y', at('y') + 4);
  node.textContent = text;
  hit.after(node);
}

$('#tint').addEventListener('change', event => arrange({tint: event.target.value}));

// --- границы частей окна --------------------------------------------------------------------------------------------

const PARTS = {
  pane: () => (state.view.mode === 'right' ? ['across', $('#work'), 'x'] : ['down', $('#work'), 'y']),
  card: () => (state.view.mode === 'right' ? ['card', $('#pb'), 'y'] : ['card', $('#pb'), 'x']),
};
const NAMES = {across: '--across', down: '--down', card: '--card'};
const clamp = value => Math.max(15, Math.min(80, value));

export function applyParts() {
  for (const [name, property] of Object.entries(NAMES)) $('#work').style.setProperty(property, `${state.view[name]}%`);
}

let drag = null;
document.addEventListener('pointerdown', event => {
  const bar = event.target.closest?.('.split');
  if (!bar || event.button !== 0) return;
  event.preventDefault();
  const [name, box, axis] = PARTS[bar.dataset.split]();
  drag = {name, box: box.getBoundingClientRect(), axis, bar};
  bar.classList.add('on');
  document.body.classList.add(axis === 'x' ? 'sizing-x' : 'sizing-y');
});
document.addEventListener('pointermove', event => {
  if (!drag) return;
  const {box, axis, name} = drag;
  const rest = axis === 'x' ? (box.right - event.clientX) / box.width : (box.bottom - event.clientY) / box.height;
  state.view[name] = clamp(Math.round(rest * 1000) / 10);
  applyParts();
});
const stop = () => {
  if (!drag) return;
  drag.bar.classList.remove('on');
  drag = null;
  document.body.classList.remove('sizing-x', 'sizing-y');
  arrange({});
};
document.addEventListener('pointerup', stop);
document.addEventListener('pointercancel', stop);
document.addEventListener('keydown', event => {
  const bar = event.target.closest?.('.split');
  const step = {ArrowLeft: 3, ArrowUp: 3, ArrowRight: -3, ArrowDown: -3}[event.key];
  if (!bar || !step) return;
  event.preventDefault();
  const [name] = PARTS[bar.dataset.split]();
  arrange({[name]: clamp(state.view[name] + step)});
});
