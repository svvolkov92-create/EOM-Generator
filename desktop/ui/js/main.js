// Сборка экрана и обработка событий.
import {
  addBoard,
  addLine,
  attempt,
  balance,
  copy,
  enter,
  mayDiscard,
  moveLine,
  paste,
  release,
  removeBond,
  removeExtra,
  removeLine,
  removePanel,
  removeSeries,
  renameBoard,
  repeat,
  resetChoice,
  setBuild,
  setKind,
  start,
} from './actions.js';
import './cells.js';
import {idOf} from './checks.js';
import {ACTIONS} from './commands.js';
import {autoSelect, editLine, floorForm, importLoads, moveTo, removeAsked, showCurves} from './dialogs.js';
import {$, h, isRedrawing, redraw, toast} from './dom.js';
import './drag.js';
import {openEditor} from './editor.js';
import {accept, confirmTypical, evenPhases, giveBackup, giveMeters, reasonField, reject} from './fixes.js';
import {guardClose} from './host.js';
import {assign, problemOf, stays, valueAt} from './limits.js';
import {markMenu, markOf, removeMark, repeatMark, turnMark} from './marks.js';
import {openMenu} from './menu.js';
import {navigation, pageOf, sectionOf, status, tabs, WITH_SHEET} from './nav.js';
import {page} from './pages.js';
import {changedSheets, drawThumbs, isPicked} from './release.js';
import {side} from './side.js';
import {saveTemplate, templates} from './start.js';
import {
  arrange,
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
import {applyParts, drawSheet, highlight, paint, zoom} from './view.js';
import {parse, typed} from './words.js';

// --- отрисовка ------------------------------------------------------------------------------------------------------

const TIME = new Intl.DateTimeFormat('ru-RU', {hour: '2-digit', minute: '2-digit'});

function savedText() {
  const {dirty, path, savedAt} = state;
  if (dirty) return path || savedAt ? 'Есть несохранённые изменения' : 'Не сохранён';
  return savedAt ? `Сохранено в ${TIME.format(savedAt)}` : path ? 'Изменений нет' : 'Пример, не сохранён';
}

const FILL = new Set(['board', 'tree', 'faults']); // прокручивается таблица, а не вся страница

/** Что сейчас показано на странице: пока это прежнее, прокрутка остаётся на месте. */
const place = () => (state.page === 'board' ? `board/${state.board}` : state.page);

function render() {
  if (!state.project) return;
  const withSheet = WITH_SHEET.has(state.page);
  const {mode} = state.view;
  $('#work').className = `work ${withSheet && mode !== 'data' ? mode : 'plain'}`;
  $('#pane').hidden = $('#splitPane').hidden = !withSheet || mode === 'data';
  $('#modes').hidden = !withSheet;
  for (const button of $('#modes .seg').children) button.classList.toggle('on', button.dataset.mode === mode);
  applyParts();
  $('#tint').value = state.view.tint;
  $('#tintBox').hidden = state.page === 'bonds';
  $('#title').textContent = state.project.info.name;
  $('#subtitle').textContent = `${state.project.info.code || 'без шифра'} · ${savedText()}`;
  $('#subtitle').title = state.path ?? '';
  $('#subtitle').classList.toggle('dirty', state.dirty);
  $('#undo').disabled = !canUndo();
  $('#redo').disabled = !canRedo();
  $('#problem').hidden = !state.problem;
  $('#problem').textContent = state.problem && `Расчёт остановлен. ${state.problem}`;
  redraw($('#tabs'), tabs());
  redraw($('#nav'), navigation(), sectionOf(state.page));
  $('#page').classList.toggle('fill', FILL.has(state.page));
  redraw($('#page'), page(), place());
  if (withSheet) redraw($('#side'), side(), sidePlace());
  redraw($('#status'), status());
  if (state.page === 'release') drawThumbs();
  showFaults();
}

const sidePlace = () => state.mark ?? state.line ?? '';

function selection() {
  for (const row of $('#page').querySelectorAll('tr[data-pick]')) row.classList.toggle('sel', row.dataset.pick === (state.line ?? ''));
  redraw($('#side'), side(), sidePlace());
  showFaults();
  highlight(true);
}

subscribe(what => {
  if (what === 'line') return selection();
  render();
  if (what === 'project') return undefined;
  if (what === 'result') paint();
  return drawSheet();
});

/** Неверное значение остаётся у поля с объяснением, пока его не исправят или не отменят. */
function showFaults() {
  document.querySelectorAll('.fault').forEach(x => x.remove());
  for (const node of document.querySelectorAll('.wrong')) node.classList.remove('wrong');
  for (const [path, {text, message}] of state.faults) {
    for (const node of document.querySelectorAll('#page [data-key], #side [data-key]')) {
      if (node.dataset.path !== path && node.dataset.key !== path) continue;
      if (node !== document.activeElement && node.tagName === 'INPUT' && node.type !== 'checkbox') node.value = text;
      node.classList.add('wrong');
      node.setAttribute('aria-invalid', 'true');
      node.after(h('span', {class: 'fault', role: 'alert'}, message));
    }
  }
}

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
  number: node => parse(node.value),
};

function edited(node) {
  const {path, kind, rename, demand, sift, many} = node.dataset;
  if (sift) {
    state.rows.text = node.value;
    return select({});
  }
  if (many) return (state.many[many] = node.value);
  if (rename) return checked(node, `name-${rename}`, node.value.trim() ? '' : 'не заполнено', () => renameBoard(rename, node.value));
  if (demand) return ownDemand(node, demand);
  if (!path) return undefined;
  const problem = problemOf(path, node.value, kind, Boolean(node.dataset.empty));
  return checked(node, path, problem && `${problem}${stays(path)}`, () => {
    const value = VALUES[kind](node);
    change(() => {
      assign(path, value);
      // Инженер поставил свою мощность: значение больше не «из заготовки».
      const line = /\/load\.(unit_kw|qty)$/.test(path) && lineOf(path.split('/')[0]);
      if (line && line.origin === state.catalog.typical) line.origin = '';
    }, path);
  });
}

/** Неверное значение в проект не попадает: расчёт продолжается по прежнему. */
function checked(node, path, message, apply) {
  if (message) state.faults.set(path, {text: node.value, message});
  else state.faults.delete(path);
  showFaults();
  return message ? undefined : apply();
}

function ownDemand(node, id) {
  const value = parse(node.value);
  const wrong = value === undefined || (value !== null && (value <= 0 || value > 1));
  checked(node, node.dataset.key, wrong ? 'число больше 0 и не больше 1' : '', () =>
    change(() => {
      const {load} = lineOf(id);
      load.demand = value;
      load.demand_reason = value === null ? '' : load.demand_reason || 'решение инженера';
    }, node.dataset.key),
  );
}

document.addEventListener('input', event => {
  const node = event.target;
  if (node.tagName === 'TEXTAREA' || (node.tagName === 'INPUT' && !['checkbox', 'radio'].includes(node.type))) edited(node);
});

document.addEventListener('change', event => {
  const node = event.target;
  const {move, setKind: kindOf, build, source, document: paper, pickSheet} = node.dataset;
  if (move) return moveLine(move, node.value);
  if (kindOf) return change(() => setKind(lineOf(kindOf), node.value));
  if (build) return setBuild(build, node.value);
  if (source) return switchSource(node.value);
  if (paper) {
    if (!state.papers.delete(paper)) state.papers.add(paper);
    return select({});
  }
  if (pickSheet) {
    const all = state.result.sheets.map(s => s.id);
    const next = new Set(all.filter(id => (id === pickSheet) !== isPicked(id)));
    return select({sheets: next.size === all.length ? null : next});
  }
  if (node.tagName === 'SELECT' || node.type === 'checkbox') return edited(node);
  return undefined;
});

/** Раздел раскрыли или закрыли: у следующей линии он останется таким же. */
document.addEventListener(
  'toggle',
  event => {
    const {section} = event.target.dataset ?? {};
    if (!section || event.target.open === state.open.has(section)) return;
    if (event.target.open) state.open.add(section);
    else state.open.delete(section);
    selection();
  },
  true,
);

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
      ['Сохранить как заготовку…', () => saveTemplate(id)],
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
    !inFloor && ['Щит из заготовки…', () => templates(id)],
    line && ['Сохранить как заготовку…', () => saveTemplate(id)],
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

const issueOf = id => state.result.issues.find(i => idOf(i) === id);

const CLICKS = {
  act: (value, data, node, event) => ACTIONS[value](event, node),
  edit: (field, {line}, node) => {
    selectLine(line);
    return openEditor(field, line, node.getBoundingClientRect());
  },
  release: value => {
    const drawings = state.papers.has('dxf') || state.papers.has('pdf');
    return release([...state.papers], value === 'draft', drawings && state.sheets ? [...state.sheets] : null);
  },
  pickSheets: value => {
    const ids = {all: null, none: new Set(), changed: new Set(changedSheets().map(s => s.id))};
    select({sheets: ids[value]});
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
  unfold: id => {
    if (!state.open.delete(id)) state.open.add(id);
    selection();
  },
  consumers: value => select({consumers: Boolean(value)}),
  goto: (id, data) => {
    select({page: 'board', board: id, line: data.line || null, sheet: 0});
    $('tr.sel')?.scrollIntoView({block: 'center'});
  },
  issues: value => select({issues: value}),
  accepting: value => {
    state.accepting = value;
    select({});
    reasonField()?.focus();
  },
  reject: id => reject(issueOf(id)),
  even: evenPhases,
  backup: giveBackup,
  meters: giveMeters,
  typical: confirmTypical,
  only: value => {
    state.rows.only = value;
    select({});
  },
  sort: value => {
    const {rows} = state;
    // Третий щелчок возвращает порядок щитов.
    if (rows.sort !== value) Object.assign(rows, {sort: value, down: false});
    else if (!rows.down) rows.down = true;
    else Object.assign(rows, {sort: '', down: false});
    select({});
  },
  page: value => select({page: value}),
  tab: value => select({page: pageOf(value)}),
  jump: value => {
    if (state.page !== 'project') select({page: 'project'});
    [...document.querySelectorAll('#page h2')].find(x => x.textContent === value)?.scrollIntoView({block: 'start'});
  },
  columns: value => arrange({columns: value}),
  board: enter,
  mode: value => arrange({mode: value}),
  sheet: value => select({sheet: Number(value)}),
  zoom: value => zoom(Number(value)),
};

document.addEventListener('click', event => {
  if (event.target.closest('#float, #dialog')) return;
  if (event.target.dataset?.mark || event.target.dataset?.markAll) return tick(event);
  const button = event.target.closest('button');
  if (button) {
    if ('more' in button.dataset) return showMenu(button.dataset.more, event);
    const name = Object.keys(CLICKS).find(key => key in button.dataset);
    if (name) attempt(() => CLICKS[name](button.dataset[name], button.dataset, button, event));
    return;
  }
  const hit = event.target.closest('.hit');
  if (hit) return clickSheet(hit);
  const line = event.target.closest('tr[data-open]');
  if (line) return CLICKS.goto(line.dataset.open, line.dataset);
  const row = event.target.closest('tr[data-pick]');
  if (row) selectLine(row.dataset.pick || null);
});

let anchor = null; // последняя отмеченная строка: от неё Shift отмечает подряд

function tick(event) {
  const {mark, markAll} = event.target.dataset;
  const ids = boardOf(state.board).lines.map(l => l.id);
  const {marked} = state;
  if (markAll) {
    if (marked.size === ids.length) marked.clear();
    else ids.forEach(id => marked.add(id));
  } else {
    const [from, to] = [ids.indexOf(event.shiftKey ? (anchor ?? mark) : mark), ids.indexOf(mark)];
    const on = !marked.has(mark);
    for (const id of from < 0 ? [mark] : ids.slice(Math.min(from, to), Math.max(from, to) + 1)) {
      if (on) marked.add(id);
      else marked.delete(id);
    }
    anchor = mark;
  }
  select({});
}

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

document.addEventListener('submit', event => {
  const id = event.target.dataset.accept;
  if (!id) return;
  event.preventDefault();
  const reason = reasonField().value.trim();
  if (!reason) {
    toast('Напишите причину: без неё замечание не принимается.');
    return;
  }
  state.accepting = '';
  accept(issueOf(id), reason);
});

let before = null; // значение поля до правки: его возвращает Escape

document.addEventListener('focusin', event => {
  const node = event.target;
  const {path} = node.dataset ?? {};
  if (path && node.tagName === 'INPUT' && before?.path !== path) before = {path, text: typed(valueAt(path))};
  const row = node.closest?.('tr[data-pick]');
  if (row) selectLine(row.dataset.pick || null);
});
document.addEventListener('focusout', () => {
  if (!isRedrawing()) before = null;
});

function takeBackField(node) {
  const {path, kind} = node.dataset;
  if (before?.path !== path || !['text', 'number'].includes(kind) || node.value === before.text) return false;
  node.value = before.text;
  edited(node);
  node.select?.();
  return true;
}

// --- клавиши и запуск -----------------------------------------------------------------------------------------------

const KEYS = {KeyZ: undo, KeyY: redo, KeyS: ACTIONS.save, KeyO: ACTIONS.open, KeyN: ACTIONS.new, KeyK: ACTIONS.find};
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && event.target.matches?.('input[data-path]') && takeBackField(event.target)) {
    event.stopPropagation();
    return;
  }
  if (!(event.ctrlKey || event.metaKey) || event.altKey || $('#dialog').open) return;
  const action = event.code === 'KeyZ' && event.shiftKey ? redo : KEYS[event.code];
  if (!action) return;
  event.preventDefault();
  attempt(action);
});

guardClose(mayDiscard);
start();
