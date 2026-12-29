// Сборка экрана и обработка событий.
import {attempt, BUTTONS, copyLine, mayDiscard, moveLine, release, removeLine, setKind, start} from './actions.js';
import {$, h, redraw, svgNode, toast} from './dom.js';
import {call, guardClose} from './host.js';
import {badge, issuesOf, page, WITH_SHEET} from './pages.js';
import {side} from './side.js';
import {below, boardOf, canRedo, canUndo, change, lineOf, redo, root, select, selectLine, state, subscribe, undo} from './state.js';
import {num, parse} from './words.js';

// --- отрисовка ------------------------------------------------------------------------------------------------------

function navigation() {
  const item = (id, title, extra) => h('button', {class: state.page === id && 'on', data: {page: id}}, title, ' ', extra);
  const row = (board, depth) => {
    const nested = board.lines.filter(l => l.board_id).map(l => boardOf(l.board_id));
    const folded = state.folded.has(board.id);
    const issues = folded ? below(board).flatMap(b => issuesOf(b.id)) : issuesOf(board.id);
    const power = state.result?.boards[board.id]?.worst.p;
    return [
      h(
        'div',
        {class: 'nt'},
        Array.from({length: depth}, () => h('i', {class: 'gd'})),
        h(
          'button',
          {class: 'tg', data: {fold: board.id}, 'aria-label': `Свернуть или развернуть ${board.name}`},
          nested.length ? (folded ? '▸' : '▾') : '',
        ),
        h(
          'button',
          {class: state.page === 'board' && state.board === board.id && 'on', data: {board: board.id}},
          `${board.name} `,
          badge(issues),
          h('small', {}, `${num(power, 1)} кВт`),
        ),
      ),
      folded ? [] : nested.map(b => row(b, depth + 1)),
    ];
  };
  const title = text => h('div', {class: 'grp'}, text);
  return [
    title('Проект'),
    item('project', 'Исходные данные'),
    item('tree', 'Структура объекта'),
    title('Щиты'),
    row(root(), 0),
    title('Результат'),
    item('loads', 'Расчёт нагрузок'),
    item('faults', 'Токи КЗ и защита'),
    item('checks', 'Проверки', badge(state.result?.issues ?? [])),
    item('journal', 'Кабельный журнал'),
    item('spec', 'Спецификация'),
    item('release', 'Выпуск комплекта'),
  ];
}

function render() {
  if (!state.project) return;
  const withSheet = WITH_SHEET.has(state.page);
  $('#work').className = `work ${withSheet ? state.mode : 'data'}`;
  $('#pane').hidden = !withSheet || state.mode === 'data';
  $('#modes').hidden = !withSheet;
  for (const button of $('#modes').children) button.classList.toggle('on', button.dataset.mode === state.mode);
  $('#title').textContent = state.project.info.name;
  $('#subtitle').textContent =
    `${state.project.info.code || 'без шифра'}${state.path ? ` · ${state.path}` : ''}${state.dirty ? ' · не сохранён' : ''}`;
  $('#undo').disabled = !canUndo();
  $('#redo').disabled = !canRedo();
  $('#problem').hidden = !state.problem;
  $('#problem').textContent = state.problem && `Расчёт остановлен. ${state.problem}`;
  redraw($('#nav'), navigation());
  redraw($('#page'), page());
  if (withSheet) redraw($('#side'), side());
}

let drawn = 0;

function sheetsHere() {
  const all = state.result?.sheets ?? [];
  if (state.page === 'tree') return all.filter(s => s.id === 'tree');
  return all.filter(s => s.id.startsWith(`${state.board}-`) && /^\d-\d+$/.test(s.id.slice(state.board.length + 1)));
}

async function drawSheet() {
  if (!WITH_SHEET.has(state.page) || state.mode === 'data') return;
  const list = sheetsHere();
  const sheet = list[Math.min(state.sheet, list.length - 1)];
  const view = $('#view');
  view.classList.toggle('stale', Boolean(state.problem));
  if (!sheet) return;
  const turn = ++drawn;
  const answer = await call('sheet', {sheet_id: sheet.id}).catch(() => null);
  if (!answer || turn !== drawn) return;
  $('#sheetTitle').textContent = sheet.title;
  $('#sheetInfo').textContent = `Формат ${sheet.format}`;
  $('#sheetTabs').hidden = list.length < 2;
  $('#sheetTabs').replaceChildren(
    ...list.map((s, i) => h('button', {class: s === sheet && 'on', data: {sheet: i}, title: s.title}, i + 1)),
  );
  const {scrollTop, scrollLeft} = view;
  view.replaceChildren(svgNode(answer.svg));
  fit(answer.size);
  view.scrollTop = scrollTop;
  view.scrollLeft = scrollLeft;
  highlight();
}

let size = [420, 297];
function fit(next = size) {
  size = next;
  const svg = $('#view').firstElementChild;
  if (!svg) return;
  const width = Math.max(320, $('#view').clientWidth - 16) * 1.25 ** state.zoom;
  svg.style.width = `${width}px`;
  svg.style.height = `${(width * size[1]) / size[0]}px`;
}

function highlight() {
  const board = state.line && lineOf(state.line)?.board_id;
  for (const hit of $('#view').querySelectorAll('.hit')) {
    const {id, kind} = hit.dataset;
    hit.classList.toggle('on', kind === 'line' ? id === state.line : id === (board ?? (state.line ? '' : root().id)));
  }
}

function selection() {
  for (const row of $('#page').querySelectorAll('tr[data-pick]')) row.classList.toggle('sel', row.dataset.pick === (state.line ?? ''));
  redraw($('#side'), side());
  highlight();
}

subscribe(what => {
  if (what === 'line') return selection();
  render();
  return what === 'project' ? undefined : drawSheet();
});

// --- ввод -----------------------------------------------------------------------------------------------------------

const VALUES = {
  text: node => node.value,
  choice: node => node.value,
  integer: node => Number(node.value),
  flag: node => node.checked,
  number: node => {
    const value = parse(node.value);
    return value === null && !node.dataset.empty ? undefined : value;
  },
};

/** Путь: «id линии/поле.поле» или «раздел.поле» проекта. */
function assign(project, path, value) {
  const [head, tail] = path.includes('/') ? path.split('/') : [null, path];
  let target = head ? lineOf(head) : project;
  const keys = tail.split('.');
  const last = keys.pop();
  for (const key of keys) target = target[key];
  target[last] = value;
}

function edited(node) {
  const {path, kind, rename, demand} = node.dataset;
  if (rename) return renameBoard(rename, node.value);
  if (demand) return ownDemand(demand, parse(node.value));
  if (!path) return undefined;
  const value = VALUES[kind](node);
  node.classList.toggle('bad', value === undefined);
  if (value === undefined) return undefined; // недописанное число не трогает проект
  return change(project => assign(project, path, value), path);
}

function renameBoard(id, name) {
  if (!name.trim()) return;
  change(project => {
    const board = boardOf(id);
    const feeder = project.boards.flatMap(b => b.lines).find(l => l.board_id === id);
    if (feeder?.name === `Питание щита ${board.name}`) feeder.name = `Питание щита ${name}`;
    board.name = name;
  }, `name-${id}`);
}

function ownDemand(id, value) {
  if (value === undefined) return;
  change(() => {
    const {load} = lineOf(id);
    load.demand = value;
    load.demand_reason = value === null ? '' : load.demand_reason || 'решение инженера';
  }, `demand-${id}`);
}

document.addEventListener('input', event => {
  const node = event.target;
  if (node.tagName === 'INPUT' && node.type !== 'checkbox') edited(node);
});

document.addEventListener('change', event => {
  const node = event.target;
  if (node.dataset.move) return moveLine(node.dataset.move, node.value);
  if (node.dataset.setKind) return setKind(node.dataset.setKind, node.value);
  if (node.dataset.source) return switchSource(node.value);
  if (node.tagName === 'SELECT' || node.type === 'checkbox') return edited(node);
  return undefined;
});

function switchSource(kind) {
  change(project => {
    project.source =
      kind === 'known'
        ? {kind, ik3_ka: 6, ik1_ka: 3.5, origin: 'уточнить'}
        : {
            kind,
            power_kva: 1000,
            uk_percent: 5.5,
            loss_kw: 10.8,
            r0_mohm: null,
            x0_mohm: null,
            winding: 'D/Yn',
            cable_m: 100,
            cable_mm2: 240,
            cable_metal: 'al',
            cable_parallel: 1,
          };
  });
}

document.addEventListener('submit', event => {
  const id = event.target.dataset.override;
  if (!id) return;
  event.preventDefault();
  const data = new FormData(event.target);
  const [device, cable, reason] = ['device', 'cable', 'reason'].map(name => String(data.get(name)).trim());
  if ((device || cable) && !reason) return toast('Укажите причину: она попадёт в отчёт.');
  return change(() =>
    Object.assign(lineOf(id), {
      device_a: device ? Number(device) : null,
      cable_mm2: cable ? Number(cable) : null,
      override_reason: device || cable ? reason : '',
    }),
  );
});

// --- щелчки ---------------------------------------------------------------------------------------------------------

const CLICKS = {
  act: value => BUTTONS[value](),
  release: value => {
    const kinds = [...document.querySelectorAll('[data-document]:checked')].map(x => x.dataset.document);
    return kinds.length ? release(kinds, value === 'draft') : toast('Выберите хотя бы один документ.');
  },
  copy: copyLine,
  remove: removeLine,
  auto: id => change(() => Object.assign(lineOf(id), {device_a: null, cable_mm2: null, override_reason: ''})),
  fold: id => {
    if (!state.folded.delete(id)) state.folded.add(id);
    select({});
  },
  consumers: value => select({consumers: Boolean(value)}),
  goto: (id, data) =>
    id
      ? select({page: 'board', board: id, line: data.line || null, sheet: 0, mode: state.mode === 'data' ? 'split' : state.mode})
      : select({page: data.open}),
  page: value => select({page: value}),
  board: id => select({page: 'board', board: id, line: null, sheet: 0}),
  mode: value => select({mode: value}),
  sheet: value => select({sheet: Number(value)}),
  zoom: value => {
    state.zoom = Number(value) ? Math.max(-2, Math.min(8, state.zoom + Number(value))) : 0;
    fit();
  },
};

document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button) {
    const name = Object.keys(CLICKS).find(key => key in button.dataset);
    if (name) attempt(() => CLICKS[name](button.dataset[name], button.dataset));
    return;
  }
  const hit = event.target.closest('.hit');
  if (hit) {
    const id =
      hit.dataset.kind === 'line'
        ? hit.dataset.id
        : (state.project.boards.flatMap(b => b.lines).find(l => l.board_id === hit.dataset.id)?.id ?? null);
    selectLine(id);
    $('tr.sel')?.scrollIntoView({block: 'nearest'});
    return;
  }
  const row = event.target.closest('tr[data-pick]');
  if (row) selectLine(row.dataset.pick || null);
});

document.addEventListener('focusin', event => {
  const row = event.target.closest?.('tr[data-pick]');
  if (row) selectLine(row.dataset.pick || null);
});

// --- перетаскивание -------------------------------------------------------------------------------------------------

let dragged = null;
const dropRow = event => event.target.closest?.('tr[data-drop]');
const clearDrop = () => document.querySelectorAll('tr.over').forEach(x => x.classList.remove('over'));

document.addEventListener('dragstart', event => {
  const row = event.target.closest?.('tr[data-drag]');
  if (!row) return;
  dragged = row.dataset.drag;
  event.dataTransfer.setData('text/plain', dragged); // с пустыми данными Chromium перетаскивание не начинает
  event.dataTransfer.effectAllowed = 'move';
});
document.addEventListener('dragover', event => {
  const row = dragged && dropRow(event);
  clearDrop();
  if (!row) return;
  event.preventDefault();
  row.classList.add('over');
});
document.addEventListener('drop', event => {
  const row = dragged && dropRow(event);
  if (!row) return;
  event.preventDefault();
  moveLine(dragged, row.dataset.drop);
  dragged = null;
});
document.addEventListener('dragend', () => {
  dragged = null;
  clearDrop();
});

// --- клавиши и запуск -----------------------------------------------------------------------------------------------

const KEYS = {KeyZ: undo, KeyY: redo, KeyS: BUTTONS.save, KeyO: BUTTONS.open, KeyN: BUTTONS.new};
document.addEventListener('keydown', event => {
  if (!(event.ctrlKey || event.metaKey) || event.altKey || $('#dialog').open) return;
  const action = event.code === 'KeyZ' && event.shiftKey ? redo : KEYS[event.code];
  if (!action) return;
  event.preventDefault();
  attempt(action);
});

new ResizeObserver(() => fit()).observe($('#view'));
guardClose(mayDiscard);
start();
