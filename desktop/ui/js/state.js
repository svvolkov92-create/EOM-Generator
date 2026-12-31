// Проект, история изменений и последний расчёт. Экран читает состояние отсюда и меняет только через change().
import {effectOf} from './effect.js';
import {call} from './host.js';

const HISTORY = 100;
const RECOVERY = 'eom-recovery';
const VIEW = 'eom-view';
/** Вид окна: где схема, доли частей окна в процентах, набор граф, раскраска щитов. */
const USUAL = {mode: 'right', across: 40, down: 46, card: 48, columns: 'input', tint: ''};

export const state = {
  project: null,
  result: null,
  problem: '',
  path: null,
  savedAt: null,
  dirty: false,
  page: 'tree',
  board: null,
  line: null,
  view: {...USUAL, ...stored(VIEW)},
  sheet: 0,
  marked: new Set(), // линии, отмеченные галочками
  faults: new Map(), // неверный ввод: путь поля → {text, message}; в проект он не попадает
  open: new Set(), // раскрытые разделы
  effect: null,
  rows: {text: '', only: '', sort: '', down: false}, // отбор и порядок в таблице токов КЗ
  issues: '', // отбор замечаний
  sheets: null, // листы к выпуску; null — все
  accepting: '', // замечание, причину которого сейчас пишут
  many: {phase: '', length: '', way: '', level: ''}, // общая правка отмеченных линий
  quick: '', // недописанная линия одной строкой
  papers: new Set(['dxf', 'pdf', 'xlsx', 'curves', 'docx']),
  consumers: true,
  folded: new Set(),
  catalog: null,
  clipboard: null,
  mark: null,
  compare: null,
};

function stored(name) {
  try {
    return JSON.parse(localStorage.getItem(name));
  } catch {
    return null;
  }
}

/** Вид окна запоминается на этом компьютере и к проекту не относится. */
export function arrange(patch) {
  Object.assign(state.view, patch);
  try {
    localStorage.setItem(VIEW, JSON.stringify(state.view));
  } catch {
    // Хранилище недоступно: вид окна не запомнится, работе это не мешает.
  }
  notify('view');
}

const undoStack = [];
const redoStack = [];
const listeners = [];
let lastKey = '';
let lastTime = 0;
let wanted = 0;
let good = ''; // последний проект, который расчёт принял
let before = null; // результат до текущей правки

export const subscribe = listener => listeners.push(listener);
const notify = what => listeners.forEach(f => f(what));

export const boardOf = id => state.project.boards.find(b => b.id === id);
export const root = () => state.project.boards[0];
export const feeders = () =>
  new Map(state.project.boards.flatMap(b => b.lines.filter(l => l.board_id).map(l => [l.board_id, {board: b, line: l}])));
export const ownerOf = id => state.project.boards.find(b => b.lines.some(l => l.id === id));
export const lineOf = id => ownerOf(id)?.lines.find(l => l.id === id);
export const errors = () => (state.result?.issues ?? []).filter(i => i.level === 'error');

/** Щит и всё, что питается от него. */
export function below(board) {
  return [board, ...board.lines.filter(l => l.board_id).flatMap(l => below(boardOf(l.board_id)))];
}

export function pathTo(board) {
  const up = feeders();
  const chain = [board];
  while (up.has(chain[0].id)) chain.unshift(up.get(chain[0].id).board);
  return chain;
}

export function newId(prefix) {
  const used = new Set(state.project.boards.flatMap(b => [b.id, ...b.lines.map(l => l.id)]));
  let id;
  do id = `${prefix}${crypto.randomUUID().slice(0, 8)}`;
  while (used.has(id));
  return id;
}

export const allLines = () => state.project.boards.flatMap(b => b.lines);
export const lengthOf = line => line.route.reduce((sum, part) => sum + part.length_m, 0);
export const isManual = line => Boolean(line.device_a || line.cable_mm2 || line.brand);

export const wayTitle = part => {
  const way = state.catalog.ways.find(w => w.id === part.way);
  return `${way.title}${way.pipe && part.diameter_mm ? ` Ø${part.diameter_mm}` : ''}`;
};

/** Правка проекта. Подряд идущие правки одного поля отменяются одним шагом. */
export function change(edit, key = '') {
  const now = Date.now();
  if (!key || key !== lastKey || now - lastTime > 2000) {
    undoStack.push(JSON.stringify(state.project));
    if (undoStack.length > HISTORY) undoStack.shift();
    redoStack.length = 0;
    before = state.result;
  }
  lastKey = key;
  lastTime = now;
  edit(state.project);
  for (const line of allLines()) {
    // Приведённая длина не бывает больше полной: после укорочения линии считается заново.
    if (line.moment_length_m !== null && line.moment_length_m > lengthOf(line)) line.moment_length_m = null;
  }
  dropOrphans(state.project);
  touched();
}

/** Вставленные элементы живут, пока есть их линия и щит. */
function dropOrphans(project) {
  if (!project.marks.length) return;
  const lines = new Set(allLines().map(l => l.id));
  const boards = new Set(project.boards.map(b => b.id));
  const kept = project.marks.filter(m => {
    if (m.line_id) return lines.has(m.line_id);
    const board = /^(.+)-\d-\d+$/.exec(m.sheet)?.[1];
    return !board || boards.has(board);
  });
  if (kept.length < project.marks.length) project.marks = kept;
}

function touched() {
  state.dirty = true;
  keepSelection();
  keepRecovery();
  notify('project');
  recalculate();
}

function keepRecovery() {
  try {
    localStorage.setItem(RECOVERY, JSON.stringify({project: state.project, path: state.path}));
  } catch {
    // Хранилище переполнено или недоступно: аварийной копии не будет, работа продолжается.
  }
}

function step(from, to) {
  if (!from.length) return;
  to.push(JSON.stringify(state.project));
  // Отметка о выпуске — не правка: отмена её не трогает.
  const {released} = state.project;
  state.project = {...JSON.parse(from.pop()), released};
  lastKey = '';
  before = state.result;
  state.faults.clear();
  touched();
}

export const undo = () => step(undoStack, redoStack);
export const redo = () => step(redoStack, undoStack);
export const canUndo = () => undoStack.length > 0;
export const canRedo = () => redoStack.length > 0;

export function load(project, path, dirty = false) {
  state.project = project;
  Object.assign(state, {path, dirty, result: null, problem: '', page: 'tree', board: project.boards[0].id, line: null, sheet: 0});
  Object.assign(state, {mark: null, compare: null, savedAt: null, effect: null, issues: '', sheets: null});
  Object.assign(state.rows, {text: '', only: '', sort: '', down: false});
  for (const set of [state.folded, state.marked, state.faults]) set.clear();
  state.quick = '';
  lastKey = good = '';
  before = null;
  undoStack.length = redoStack.length = 0;
  if (!dirty) forgetRecovery();
  notify('project');
  return recalculate();
}

export function saved(path) {
  state.path = path;
  state.dirty = false;
  state.savedAt = new Date();
  forgetRecovery();
  notify('view');
}

export function forgetRecovery() {
  try {
    localStorage.removeItem(RECOVERY);
  } catch {
    // Нет хранилища — нечего и удалять.
  }
}

export const recovery = () => stored(RECOVERY);

/** Комплект выпущен: отпечатки листов хранятся в проекте, поэтому «изменённые» видны и на другом компьютере. */
export function released(at, sheets) {
  const here = new Set(state.result.sheets.map(s => s.id));
  const known = Object.entries({...state.project.released?.sheets, ...sheets}).filter(([id]) => here.has(id));
  state.project.released = {at, sheets: Object.fromEntries(known)};
  state.dirty = true;
  notify('view');
}

export function select(patch) {
  // Щит, линия или страница сменились — вставленный элемент больше не выделен.
  const {page, board} = state;
  Object.assign(state, {mark: null}, patch);
  if (page !== state.page || board !== state.board) {
    state.faults.clear();
    state.marked.clear();
  }
  keepSelection();
  notify('view');
}

/** Выделить линию, не перестраивая таблицу: иначе раскрытый список закрылся бы под курсором. */
export function selectLine(id) {
  if ((state.line ?? null) === id && !state.mark) return;
  state.line = id;
  state.mark = null;
  notify('line');
}

/** Пришли данные для карточки линии: перерисовать только её. */
export const refreshSide = () => notify('line');

function keepSelection() {
  if (!boardOf(state.board)) state.board = root().id;
  if (state.line && !lineOf(state.line)) state.line = null;
  if (!state.project.marks.some(m => m.id === state.mark)) state.mark = null;
  for (const id of state.marked) if (!lineOf(id)) state.marked.delete(id);
}

/** Пока считается одна версия, следующие правки копятся; на экран попадает только последняя. */
export async function recalculate() {
  const turn = ++wanted;
  await new Promise(resolve => setTimeout(resolve, 60));
  if (turn !== wanted) return;
  try {
    const result = await call('calculate', {project: state.project});
    if (turn !== wanted) return;
    state.result = result;
    state.problem = '';
    state.effect = before && effectOf(before, result);
    good = JSON.stringify(state.project);
  } catch (error) {
    if (turn !== wanted) return;
    if (error.kind === 'data' && lastKey && good) return takeBack(error.message);
    state.problem = error.message;
  }
  notify('result');
}

/** Поля не сошлись друг с другом: значение остаётся у поля с объяснением, а расчёт — прежний. */
function takeBack(message) {
  const {activeElement: node} = document;
  const text = [node.dataset?.path, node.dataset?.key].includes(lastKey) ? node.value : '';
  state.faults.set(lastKey, {text, message});
  state.project = JSON.parse(good);
  if (undoStack.at(-1) === good) undoStack.pop();
  lastKey = '';
  keepRecovery();
  notify('project');
}
