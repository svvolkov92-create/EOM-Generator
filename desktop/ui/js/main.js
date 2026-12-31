// Сборка экрана и обработка событий.
import {
  addBoard,
  addBond,
  addExtra,
  addLine,
  addPanel,
  attempt,
  balance,
  copy,
  createNew,
  enter,
  foldAll,
  mayDiscard,
  moveLine,
  openFile,
  paste,
  release,
  removeBond,
  removeExtra,
  removeLine,
  removePanel,
  removeSeries,
  repeat,
  resetChoice,
  save,
  saveOffice,
  selectedBoard,
  setBuild,
  setKind,
  start,
  usualBonds,
} from './actions.js';
import './cells.js';
import {autoSelect, editLine, floorForm, importLoads, moveTo, removeAsked, showCurves} from './dialogs.js';
import {$, h, redraw, svgNode, toast} from './dom.js';
import './drag.js';
import {openEditor} from './editor.js';
import {catalogTemplate, compareAgain, loadCatalog, openCompareFile, planLengths, saveComparison} from './exchange.js';
import {call, guardClose} from './host.js';
import {markMenu, markOf, openPalette, removeMark, removeStray, repeatMark, turnMark} from './marks.js';
import {openMenu} from './menu.js';
import {badge, issuesOf, page, WITH_SHEET} from './pages.js';
import {side} from './side.js';
import {
  below,
  boardOf,
  canRedo,
  canUndo,
  change,
  feeders,
  isManual,
  lineOf,
  ownerOf,
  redo,
  root,
  select,
  selectLine,
  state,
  subscribe,
  undo,
} from './state.js';
import {num, parse} from './words.js';

// --- отрисовка ------------------------------------------------------------------------------------------------------

function navigation() {
  const item = (id, title, extra) => h('button', {class: state.page === id && 'on', data: {page: id}}, title, ' ', extra);
  const row = (board, depth) => {
    const nested = board.lines.filter(l => l.board_id).map(l => boardOf(l.board_id));
    const folded = state.folded.has(board.id);
    const issues = folded ? below(board).flatMap(b => issuesOf(b.id)) : issuesOf(board.id);
    const power = state.result?.boards[board.id]?.worst.p;
    const feeder = feeders().get(board.id)?.line.id;
    return [
      h(
        'div',
        {class: 'nt', data: {drop: board.id, menu: feeder ?? board.id, ...(feeder && {drag: feeder})}, draggable: Boolean(feeder)},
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
  const find = h('input', {
    class: 'inp find',
    type: 'search',
    value: state.find,
    placeholder: 'Найти щит или линию',
    'aria-label': 'Найти щит или линию',
    data: {key: 'find'},
  });
  return [
    title('Проект'),
    item('project', 'Исходные данные'),
    item('tree', 'Структура объекта'),
    title('Щиты'),
    find,
    state.find.trim() ? matches() : row(root(), 0),
    title('Квартирные щиты'),
    state.project.boards.filter(b => b.role === 'flat').map(b => row(b, 0)),
    h('button', {class: 'add', data: {act: 'addPanel'}}, 'Добавить квартирный щит'),
    title('Объект'),
    item('bonds', 'Уравнивание потенциалов'),
    title('Результат'),
    item('loads', 'Расчёт нагрузок'),
    item('faults', 'Токи КЗ и защита'),
    item('selectivity', 'Селективность'),
    item('checks', 'Проверки', badge(state.result?.issues ?? [])),
    item('journal', 'Кабельный журнал'),
    item('spec', 'Спецификация'),
    item('compare', 'Сравнение версий'),
    item('release', 'Выпуск комплекта'),
  ];
}

const FOUND = 30;

/** Щиты и линии, в названии которых есть все слова запроса. */
function matches() {
  const words = state.find.trim().toLowerCase().split(/\s+/);
  const fits = text => words.every(w => text.toLowerCase().includes(w));
  const {boards} = state.project;
  const list = [
    ...boards
      .filter(b => fits([b.name, ...b.floors.map(f => f.name)].join(' ')))
      .map(b => h('button', {data: {board: b.id}}, b.name, ' ', badge(issuesOf(b.id)))),
    ...boards.flatMap(b =>
      b.lines
        .filter(l => l.load && fits(`${l.name} ${l.position} ${b.name}`))
        .map(l => h('button', {data: {goto: b.id, line: l.id}}, h('span', {class: 'hitn'}, l.name), h('small', {}, b.name))),
    ),
  ];
  if (!list.length) return h('p', {class: 'none'}, 'Ничего не найдено.');
  return [...list.slice(0, FOUND), list.length > FOUND && h('p', {class: 'none'}, `И ещё ${list.length - FOUND}. Уточните запрос.`)];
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
  if (state.page === 'bonds') return all.filter(s => /^bonds-[a-z]+$/.test(s.id));
  return all.filter(s => s.id.startsWith(`${state.board}-`) && /^\d-\d+$/.test(s.id.slice(state.board.length + 1)));
}

async function drawSheet() {
  if (!WITH_SHEET.has(state.page) || state.mode === 'data') return;
  const list = sheetsHere();
  const sheet = list[Math.min(state.sheet, list.length - 1)];
  const view = $('#view');
  view.classList.toggle('stale', Boolean(state.problem));
  $('#insert').disabled = !sheet;
  if (!sheet) {
    drawn += 1;
    $('#sheetTitle').textContent = 'Листа пока нет';
    $('#sheetInfo').textContent = '';
    $('#sheetTabs').hidden = true;
    view.replaceChildren();
    return;
  }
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
  view.dataset.sheet = sheet.id;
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
    const chosen = {
      mark: id === state.mark,
      line: !state.mark && id === state.line,
      board: id === (board ?? (state.line ? '' : root().id)),
    };
    hit.classList.toggle('on', Boolean(chosen[kind]));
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
  lines: node =>
    node.value
      .split('\n')
      .map(x => x.trim())
      .filter(Boolean),
  choice: node => node.value,
  integer: node => Number(node.value),
  flag: node => node.checked,
  optional: node => node.value || null,
  size: node => (node.value ? Number(node.value) : null),
  rule: node => ({yes: true, no: false})[node.value] ?? null,
  number: node => {
    const value = parse(node.value);
    return value === null && !node.dataset.empty ? undefined : value;
  },
};

/** Путь: «id линии/поле.поле», «@id щита/поле.поле» или «раздел.поле» проекта. */
function assign(project, path, value) {
  const [head, tail] = path.includes('/') ? path.split('/') : [null, path];
  let target = !head ? project : head.startsWith('@') ? boardOf(head.slice(1)) : lineOf(head);
  const keys = tail.split('.');
  const last = keys.pop();
  for (const key of keys) target = target[key];
  target[last] = value;
}

function edited(node) {
  const {path, kind, rename, demand, key} = node.dataset;
  if (key === 'find') return select({find: node.value});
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
  if (node.tagName === 'TEXTAREA' || (node.tagName === 'INPUT' && node.type !== 'checkbox')) edited(node);
});

document.addEventListener('change', event => {
  const node = event.target;
  if (node.dataset.move) return moveLine(node.dataset.move, node.value);
  if (node.dataset.setKind) return change(() => setKind(lineOf(node.dataset.setKind), node.value));
  if (node.dataset.build) return setBuild(node.dataset.build, node.value);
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

// --- меню по правой кнопке -------------------------------------------------------------------------------------------

const at = event => ({left: event.clientX, top: event.clientY, bottom: event.clientY});

function boardMenu(id, event) {
  const board = boardOf(id);
  const feeder = feeders().get(id);
  const line = feeder?.line;
  const inFloor = board.floors.length > 0;
  const {clipboard} = state;
  if (board.role === 'flat') {
    return [
      ['Войти в щит', () => enter(id), 'main'],
      ['Добавить линию', () => addLine(id)],
      ['Вставить сюда', () => paste(id), clipboard?.line.load && clipboard.line.load.kind !== 'flats' ? '' : 'off'],
      null,
      ['Удалить квартирный щит', () => removePanel(id), 'danger'],
    ];
  }
  const own = feeder?.board === root() ? line.section : 0;
  return [
    ['Войти в щит', () => enter(id), 'main'],
    line && ['Изменить…', () => editLine(line.id)],
    line && ['Задать нагрузку…', () => openEditor('load', line.id, at(event))],
    line && ['Способ прокладки…', () => openEditor('route', line.id, at(event))],
    null,
    [inFloor ? 'Добавить квартиру' : 'Добавить линию', () => addLine(id)],
    !inFloor && ['Добавить щит внутрь', () => addBoard(id)],
    !inFloor && ['Этажные щиты по анкете…', () => floorForm(id)],
    !inFloor && ['Загрузить нагрузки из Excel…', () => importLoads()],
    null,
    line && ['Копировать', () => copy(line.id)],
    ['Вставить сюда', () => paste(id), clipboard && !(inFloor && clipboard.line.board_id) ? '' : 'off'],
    line && ['Повторить рядом', () => repeat(line.id)],
    line && ['Переместить в…', () => moveTo(line.id)],
    own && [`Перенести в секцию ${3 - own}`, () => moveLine(line.id, root().id, 3 - own)],
    null,
    ['Подобрать кабели и автоматы…', () => autoSelect(line?.id)],
    !inFloor && ['Разложить по фазам', () => balance(id), state.result?.boards[id]?.phase === 'ABC' ? '' : 'off'],
    line && null,
    line && ['Удалить щит', () => removeAsked(line.id), 'danger'],
  ];
}

function lineMenu(line, event) {
  const inFloor = ownerOf(line.id).floors.length > 0;
  return [
    ['Изменить…', () => editLine(line.id), 'main'],
    ['Нагрузка…', () => openEditor('load', line.id, at(event))],
    ['Длина…', () => openEditor('length', line.id, at(event))],
    ['Способ прокладки…', () => openEditor('route', line.id, at(event))],
    null,
    ['Выбрать автомат…', () => openEditor('device', line.id, at(event))],
    ['Выбрать кабель…', () => openEditor('cable', line.id, at(event))],
    ['Подобрать кабели и автоматы…', () => autoSelect(line.id)],
    isManual(line) && ['Вернуть автоматический подбор', () => resetChoice(line.id)],
    null,
    ['Копировать', () => copy(line.id)],
    ['Повторить', () => repeat(line.id)],
    !inFloor && ['Переместить в…', () => moveTo(line.id)],
    null,
    ['Удалить линию', () => removeAsked(line.id), 'danger'],
  ];
}

/** id — линия или щит; пустая строка — щит, на экране которого щёлкнули. */
function showMenu(id, event) {
  const line = id && lineOf(id);
  const own = id && !line && boardOf(id)?.id; // щит без питающей линии: ВРУ и квартирный
  const board = line ? line.board_id : own || (state.page === 'board' && !event.target.closest('#nav') ? state.board : root().id);
  if (line) selectLine(line.id);
  const items = board ? boardMenu(board, event) : lineMenu(line, event);
  const title = board ? boardOf(board).name : line.name;
  openMenu(
    event.clientX,
    event.clientY,
    title,
    items.filter(x => x || x === null),
  );
}

document.addEventListener('contextmenu', event => {
  if (event.target.matches('input, select, textarea') && !event.target.closest('tr[data-menu]')) return;
  const hit = event.target.closest('.hit');
  const row = event.target.closest('[data-menu]');
  if (!hit && !row && !event.target.closest('#view')) return;
  event.preventDefault();
  if (!hit && !row && state.page === 'bonds') return undefined;
  if (!hit) return showMenu(row?.dataset.menu ?? '', event);
  const {kind, id} = hit.dataset;
  if (kind === 'mark') {
    if (!markOf(id)) return undefined;
    select({mark: id});
    return openMenu(event.clientX, event.clientY, 'Элемент на схеме', markMenu(id));
  }
  if (kind === 'section') return showMenu('', event);
  return showMenu(kind === 'board' ? (feeders().get(id)?.line.id ?? '') : id, event);
});

// --- щелчки ---------------------------------------------------------------------------------------------------------

const ACTIONS = {
  new: createNew,
  open: openFile,
  save: () => save(),
  saveAs: () => save(true),
  undo,
  redo,
  balance: () => balance(),
  addLine: () => addLine(),
  addBoard: () => addBoard(state.page === 'tree' ? selectedBoard() : state.board),
  addPanel,
  addExtra,
  addBond,
  usualBonds,
  catalogTemplate,
  loadCatalog,
  planLengths,
  compareAgain,
  openCompareFile,
  saveComparison,
  removeStray,
  insert: () => openPalette($('#insert').getBoundingClientRect()),
  saveOffice,
  importLoads: () => importLoads(),
  removeBoard: () => (boardOf(state.board).role === 'flat' ? removePanel(state.board) : removeAsked(feeders().get(state.board).line.id)),
  autoSelect: () => autoSelect(state.line),
  floors: () => floorForm(state.page === 'tree' ? root().id : state.board),
  fold: foldAll,
};

const CLICKS = {
  act: value => ACTIONS[value](),
  edit: (field, {line}, node) => {
    selectLine(line);
    return openEditor(field, line, node.getBoundingClientRect());
  },
  release: value => {
    const kinds = [...document.querySelectorAll('[data-document]:checked')].map(x => x.dataset.document);
    return kinds.length ? release(kinds, value === 'draft') : toast('Выберите хотя бы один документ.');
  },
  copy: repeat,
  remove: removeLine,
  removeExtra,
  removeBond,
  removeSeries,
  removeMark,
  turn: turnMark,
  twin: repeatMark,
  auto: id => resetChoice(id),
  curves: showCurves,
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
  board: enter,
  mode: value => select({mode: value}),
  sheet: value => select({sheet: Number(value)}),
  zoom: value => {
    state.zoom = Number(value) ? Math.max(-2, Math.min(8, state.zoom + Number(value))) : 0;
    fit();
  },
};

document.addEventListener('click', event => {
  if (event.target.closest('#float, #dialog')) return;
  const button = event.target.closest('button');
  if (button) {
    if ('more' in button.dataset) return showMenu(button.dataset.more, event);
    const name = Object.keys(CLICKS).find(key => key in button.dataset);
    if (name) attempt(() => CLICKS[name](button.dataset[name], button.dataset, button));
    return;
  }
  const hit = event.target.closest('.hit');
  if (hit) return clickSheet(hit);
  const row = event.target.closest('tr[data-pick]');
  if (row) selectLine(row.dataset.pick || null);
});

function clickSheet(hit) {
  const {kind, id, field} = hit.dataset;
  if (kind === 'section' || kind === 'mark') return;
  selectLine(kind === 'board' ? (feeders().get(id)?.line.id ?? null) : id);
  $('tr.sel')?.scrollIntoView({block: 'nearest'});
  if (kind === 'cell') attempt(() => openEditor(field, id, hit.getBoundingClientRect()));
}

document.addEventListener('dblclick', event => {
  const hit = event.target.closest('.hit[data-kind=board]');
  const row = event.target.closest('tr[data-drop]');
  const id = hit?.dataset.id ?? (event.target.closest('button') ? null : row?.dataset.drop);
  if (id && !row?.dataset.section) enter(id);
});

document.addEventListener('focusin', event => {
  const row = event.target.closest?.('tr[data-pick]');
  if (row) selectLine(row.dataset.pick || null);
});

// --- клавиши и запуск -----------------------------------------------------------------------------------------------

const KEYS = {KeyZ: undo, KeyY: redo, KeyS: ACTIONS.save, KeyO: ACTIONS.open, KeyN: ACTIONS.new};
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
