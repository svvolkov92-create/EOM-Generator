// Элементы, которые инженер вставляет на лист сам: палитра, установка щелчком, перенос мышью и клавишами.
import {$, h, svgNode, toast} from './dom.js';
import {closeFloat, openFloat} from './menu.js';
import {change, select, state} from './state.js';

const FREE = [
  ['text', 'Надпись'],
  ['line', 'Линия'],
  ['line', 'Пунктир', true],
  ['box', 'Рамка'],
  ['box', 'Рамка пунктиром', true],
];
const START = 4; // пикселей: меньше — это щелчок

export const markOf = id => state.project.marks.find(m => m.id === id);
const sheetId = () => $('#view').dataset.sheet;
/** Элемент под курсором. Пока лист не перерисован, на нём видны и уже удалённые: их не трогаем. */
const isMark = node => {
  const hit = node?.closest?.('#view .hit[data-kind=mark]');
  return hit && markOf(hit.dataset.id) ? hit : null;
};

/** Точка листа в миллиметрах: x вправо, y вниз от верхнего края. */
function point(event) {
  const svg = $('#view svg');
  const box = svg.getBoundingClientRect();
  const {width, height} = svg.viewBox.baseVal;
  return {
    x: Math.max(0, Math.min(width, ((event.clientX - box.left) / box.width) * width)),
    y: Math.max(0, Math.min(height, ((event.clientY - box.top) / box.height) * height)),
  };
}

const number = (node, name) => Number(node.getAttribute(name));

/** Начало отсчёта: у места линии — его левый верхний угол, иначе левый нижний угол листа. */
function originAt({x, y}) {
  const inside = r =>
    x >= number(r, 'x') && x <= number(r, 'x') + number(r, 'width') && y >= number(r, 'y') && y <= number(r, 'y') + number(r, 'height');
  const place = [...$('#view').querySelectorAll('.hit[data-kind=line]')].find(inside);
  if (place) return {line_id: place.dataset.id, x: number(place, 'x'), y: number(place, 'y')};
  return {line_id: null, x: 0, y: $('#view svg').viewBox.baseVal.height};
}

// --- палитра --------------------------------------------------------------------------------------------------------

export function openPalette(anchor) {
  const item = (title, picture, wanted) => {
    const button = h('button', {type: 'button', title}, picture, h('span', {}, title));
    button.addEventListener('click', () => {
      closeFloat();
      begin(wanted);
    });
    return button;
  };
  openFloat(
    anchor,
    'palette',
    h(
      'div',
      {},
      h('div', {class: 'mt'}, 'Вставить на лист'),
      h(
        'div',
        {class: 'free'},
        FREE.map(([kind, title, dashed]) => item(title, null, {kind, dashed: Boolean(dashed)})),
      ),
      h(
        'div',
        {class: 'symbols'},
        state.catalog.symbols.map(s => item(s.title, svgNode(s.svg), {kind: 'symbol', symbol: s.id})),
      ),
    ),
  );
}

let wanted = null;

function begin(next) {
  wanted = next;
  $('#view').classList.add('placing');
  toast(
    ['line', 'box'].includes(next.kind)
      ? 'Проведите мышью от начала до конца. Esc — отмена.'
      : 'Щёлкните место на листе. Рядом с линией элемент привяжется к ней. Esc — отмена.',
  );
}

function stop() {
  wanted = null;
  $('#toast').hidden = true; // подсказка больше не нужна
  $('#view').classList.remove('placing');
}

const EMPTY = {
  line_id: null,
  x2: 0,
  y2: 0,
  symbol: '',
  turn: 0,
  text: '',
  height: 2.5,
  dashed: false,
  spec: '',
  spec_mark: '',
};
const newId = () => `m${crypto.randomUUID().slice(0, 12)}`;

function put(from, to) {
  const extended = ['line', 'box'].includes(wanted.kind);
  // Рамка охватывает несколько линий, поэтому ни к одной из них не привязывается.
  const origin = extended ? {line_id: null, x: 0, y: $('#view svg').viewBox.baseVal.height} : originAt(from);
  const at = p => [Math.round(p.x - origin.x), Math.round(origin.y - p.y)];
  const [x, y] = at(from);
  let [x2, y2] = extended ? at(to) : [0, 0];
  if (extended && x === x2 && y === y2) [x2, y2] = [x + 30, wanted.kind === 'box' ? y - 20 : y];
  const mark = {...EMPTY, ...wanted, id: newId(), sheet: sheetId(), line_id: origin.line_id, x, y, x2, y2};
  if (mark.kind === 'text') mark.text = 'Надпись';
  stop();
  state.mark = mark.id;
  change(project => project.marks.push(mark));
  if (mark.kind === 'text') $('#side [data-first]')?.select();
}

// --- мышь -----------------------------------------------------------------------------------------------------------

let grab = null;

/** Щелчок после установки или переноса не должен выделить линию под курсором. */
function swallowClick() {
  const quiet = event => event.stopPropagation();
  $('#view').addEventListener('click', quiet, {capture: true, once: true});
  setTimeout(() => $('#view').removeEventListener('click', quiet, {capture: true}));
}

$('#view').addEventListener(
  'pointerdown',
  event => {
    if (event.button !== 0 || !$('#view svg')) return;
    const hit = isMark(event.target);
    if (!wanted && !hit) return;
    event.stopPropagation(); // иначе началось бы перетаскивание щита под курсором
    event.preventDefault();
    closeFloat();
    document.activeElement?.blur?.();
    grab = {
      id: hit?.dataset.id,
      hit,
      from: point(event),
      px: event.clientX,
      py: event.clientY,
      place: Boolean(wanted),
      moved: false,
      frame: null,
    };
  },
  {capture: true},
);
document.addEventListener('pointermove', event => {
  if (!grab) return;
  if (!grab.moved && Math.hypot(event.clientX - grab.px, event.clientY - grab.py) < START) return;
  grab.moved = true;
  const now = point(event);
  if (!grab.place) {
    grab.hit.setAttribute('transform', `translate(${Math.round(now.x - grab.from.x)} ${Math.round(now.y - grab.from.y)})`);
    return;
  }
  if (!wanted || !['line', 'box'].includes(wanted.kind)) return;
  if (!grab.frame) {
    grab.frame = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    grab.frame.setAttribute('class', 'rubber');
    $('#view svg').append(grab.frame);
  }
  const {x, y} = grab.from;
  grab.frame.setAttribute('d', wanted.kind === 'line' ? `M${x} ${y}L${now.x} ${now.y}` : `M${x} ${y}H${now.x}V${now.y}H${x}Z`);
});
document.addEventListener('pointerup', event => {
  if (!grab) return;
  const {id, from, moved, place, frame} = grab;
  grab = null;
  frame?.remove();
  swallowClick();
  const now = point(event);
  if (place) {
    if (wanted) put(from, now);
    return;
  }
  if (!markOf(id)) return; // за время переноса правку отменили
  if (moved) shift(id, Math.round(now.x - from.x), -Math.round(now.y - from.y));
  select({mark: id});
});
document.addEventListener('pointercancel', () => {
  grab?.frame?.remove();
  grab?.hit?.removeAttribute('transform');
  grab = null;
});

function shift(id, dx, dy, key = '') {
  if (!dx && !dy) return;
  change(() => {
    const mark = markOf(id);
    mark.x += dx;
    mark.y += dy;
    if (['line', 'box'].includes(mark.kind)) {
      mark.x2 += dx;
      mark.y2 += dy;
    }
  }, key);
}

// --- действия -------------------------------------------------------------------------------------------------------

export function removeMark(id) {
  change(project => (project.marks = project.marks.filter(m => m.id !== id)));
  toast('Элемент удалён. Вернуть — «Отменить».');
}

export function removeStray() {
  const gone = new Set(state.result.stray);
  change(project => (project.marks = project.marks.filter(m => !gone.has(m.id))));
  toast(`Удалено элементов: ${gone.size}. Вернуть — «Отменить».`);
}

export function turnMark(id) {
  change(() => {
    const mark = markOf(id);
    mark.turn = (mark.turn + 90) % 360;
  });
}

export function repeatMark(id) {
  const copy = {...markOf(id), id: newId()};
  for (const name of ['x', 'x2']) copy[name] += 5;
  for (const name of ['y', 'y2']) copy[name] -= 5;
  state.mark = copy.id;
  change(project => project.marks.push(copy));
}

export function markMenu(id) {
  const {kind} = markOf(id);
  return [
    ['Надпись и спецификация…', () => $('#side [data-first]')?.focus(), 'main'],
    ['symbol', 'text'].includes(kind) && ['Повернуть на 90°', () => turnMark(id)],
    ['Копировать рядом', () => repeatMark(id)],
    null,
    ['Удалить элемент', () => removeMark(id), 'danger'],
  ].filter(x => x !== false);
}

const ARROWS = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1]};

document.addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    grab?.frame?.remove();
    grab?.hit?.removeAttribute('transform');
    grab = null;
    if (wanted) stop();
    else if (state.mark && !$('#dialog').open) select({mark: null});
    return;
  }
  const busy = $('#dialog').open || !$('#float').hidden || event.target.matches?.('input, select, textarea');
  if (!state.mark || busy || event.ctrlKey || event.metaKey || event.altKey) return;
  if (event.key === 'Delete') removeMark(state.mark);
  else if (ARROWS[event.key]) shift(state.mark, ...ARROWS[event.key], `nudge-${state.mark}`);
  else return;
  event.preventDefault();
});
