// Действия над проектом: кнопки, перетаскивание, файлы.
import {ask, h, toast} from './dom.js';
import {call, canReveal, pickFile, pickFolder, pickTarget, reveal} from './host.js';
import {
  below,
  boardOf,
  change,
  errors,
  feeders,
  forgetRecovery,
  lineOf,
  load,
  newId,
  ownerOf,
  recovery,
  redo,
  root,
  saved,
  select,
  state,
  undo,
} from './state.js';

const DEFAULTS = {
  section: 1,
  reserved: false,
  moment_length_m: null,
  laying: 'E',
  ambient_c: 25,
  grouped: 1,
  metal: 'cu',
  device_a: null,
  cable_mm2: null,
  override_reason: '',
};

const consumer = kind => ({
  kind,
  qty: 1,
  unit_kw: kind === 'flats' ? 0 : 0.5,
  on_shaft: false,
  efficiency: 1,
  cos: null,
  start_ratio: 7,
  demand: null,
  demand_reason: '',
  coincidence: 1,
  stove: 'electric',
  reserve: false,
  fire_safety: false,
  off_in_fire: false,
});

export async function attempt(work) {
  try {
    return await work();
  } catch (error) {
    await ask('Не получилось', h('p', {}, error.message), [['', 'Понятно', true]]);
    return undefined;
  }
}

export function addLine() {
  const id = newId('l');
  const phase = state.result?.boards[state.board]?.phase ?? 'ABC';
  change(() =>
    boardOf(state.board).lines.push({
      ...DEFAULTS,
      id,
      name: 'Новая линия',
      board_id: null,
      load: consumer('light'),
      phase: phase === 'ABC' ? 'A' : phase,
      length_m: 20,
    }),
  );
  select({line: id});
}

export function addBoard(parentId) {
  const id = newId('b');
  const names = new Set(state.project.boards.map(b => b.name));
  let n = 1;
  while (names.has(`ЩР-${n}`)) n += 1;
  const name = `ЩР-${n}`;
  const line = newId('l');
  const phase = state.result?.boards[parentId]?.phase ?? 'ABC';
  change(project => {
    project.boards.push({id, name, lines: []});
    boardOf(parentId).lines.push({...DEFAULTS, id: line, name: `Питание щита ${name}`, board_id: id, load: null, phase, length_m: 10});
  });
  state.folded.delete(parentId);
  select(state.page === 'tree' ? {line} : {page: 'board', board: id, line: null, sheet: 0});
  toast(`${name} добавлен в ${boardOf(parentId).name}`);
}

export function removeBoard(id) {
  const {board: parent, line} = feeders().get(id);
  const gone = new Set(below(boardOf(id)).map(b => b.id));
  const {name} = boardOf(id);
  change(project => {
    parent.lines.splice(parent.lines.indexOf(line), 1);
    project.boards = project.boards.filter(b => !gone.has(b.id));
  });
  select({board: parent.id, line: null, sheet: 0});
  toast(`${name} удалён${gone.size > 1 ? ` вместе с вложенными: ${gone.size - 1}` : ''}. Вернуть — «Отменить».`);
}

export function removeLine(id) {
  change(() => {
    const {lines} = ownerOf(id);
    lines.splice(
      lines.findIndex(l => l.id === id),
      1,
    );
  });
  toast('Линия удалена. Вернуть — «Отменить».');
}

export function copyLine(id) {
  const copy = newId('l');
  change(() => {
    const {lines} = ownerOf(id);
    const at = lines.findIndex(l => l.id === id);
    lines.splice(at + 1, 0, {...structuredClone(lines[at]), id: copy});
  });
  select({line: copy});
}

export function moveLine(id, targetId) {
  const line = lineOf(id);
  const from = ownerOf(id);
  const target = boardOf(targetId);
  if (!target || target === from || line.board_id === targetId) return;
  if (line.board_id && below(boardOf(line.board_id)).includes(target)) {
    toast('Щит нельзя запитать от самого себя или от вложенного щита.');
    return;
  }
  change(() => {
    from.lines.splice(from.lines.indexOf(line), 1);
    target.lines.push(line);
    if (target !== root()) line.section = 1;
  });
  state.folded.delete(targetId);
  select(state.page === 'board' ? {board: targetId, line: id, sheet: 0} : {line: id});
  toast(`Питание теперь от ${target.name}`);
}

export async function balance() {
  const next = await attempt(() => call('balance', {project: state.project, board_id: state.board}));
  if (!next) return;
  change(project => (project.boards = next.boards));
  toast('Фазы разложены в этом щите и во всех щитах ниже');
}

export function setKind(id, kind) {
  change(() => {
    const line = lineOf(id);
    const old = line.load;
    line.load = {...consumer(kind), qty: old.qty, unit_kw: kind === 'flats' ? 0 : old.unit_kw || 0.5, reserve: old.reserve};
  });
}

// --- файлы ----------------------------------------------------------------------------------------------------------

export async function mayDiscard() {
  if (!state.dirty) return true;
  const {choice} = await ask('Сохранить изменения?', h('p', {}, 'Проект изменён после последнего сохранения.'), [
    ['', 'Отмена'],
    ['drop', 'Не сохранять'],
    ['save', 'Сохранить', true],
  ]);
  if (choice === 'save') return save();
  if (choice === 'drop') forgetRecovery();
  return choice === 'drop';
}

export async function createNew() {
  if (!(await mayDiscard())) return;
  const {choice} = await ask('Новый проект', h('p', {}, 'Начать с примера жилого дома или с пустого ВРУ?'), [
    ['', 'Отмена'],
    ['empty', 'Пустой'],
    ['example', 'Пример', true],
  ]);
  if (!choice) return;
  const project = await attempt(() => call('example'));
  if (!project) return;
  if (choice === 'empty') {
    project.boards = [{id: 'vru', name: 'ВРУ', lines: []}];
    Object.assign(project.info, {name: 'Новый объект', code: '', allowed_kw: null});
  }
  await load(project, null);
}

export async function openFile() {
  if (!(await mayDiscard())) return;
  const path = await pickFile();
  if (!path) return;
  const project = await attempt(() => call('open', {path}));
  if (project) await load(project, path);
}

export async function save(as = false) {
  const path = (!as && state.path) || (await pickTarget(state.project.info.code || state.project.info.name));
  if (!path) return false;
  const done = await attempt(() => call('save', {project: state.project, path}));
  if (!done) return false;
  saved(done.path);
  toast('Проект сохранён');
  return true;
}

export async function release(kinds, draft) {
  const folder = await pickFolder();
  if (!folder) return;
  const done = await attempt(() => call('export', {project: state.project, folder, kinds, draft}));
  if (!done) return;
  const {choice} = await ask(
    done.draft ? 'Черновик записан' : 'Комплект записан',
    done.files.map(f => h('div', {}, f)),
    canReveal
      ? [
          ['show', 'Показать в папке'],
          ['', 'Готово', true],
        ]
      : [['', 'Готово', true]],
  );
  if (choice === 'show') await attempt(() => reveal(done.files[0]));
}

export async function start() {
  const copy = recovery();
  if (copy?.project) {
    const {choice} = await ask(
      'Есть несохранённая работа',
      h('p', {}, 'В прошлый раз программа закрылась без сохранения. Продолжить с того же места?'),
      [
        ['', 'Нет'],
        ['yes', 'Продолжить', true],
      ],
    );
    if (choice === 'yes') {
      await load(copy.project, copy.path, true);
      return;
    }
    forgetRecovery();
  }
  const project = await attempt(() => call('example'));
  if (project) await load(project, null);
}

export const BUTTONS = {
  new: createNew,
  open: openFile,
  save: () => save(),
  saveAs: () => save(true),
  undo,
  redo,
  balance,
  addLine,
  addBoard: () => addBoard(state.page === 'tree' ? selectedBoard() : state.board),
  removeBoard: () => removeBoard(state.board),
  fold: () => {
    const nested = state.project.boards.slice(1).map(b => b.id);
    state.folded = new Set(state.folded.size ? [] : nested);
    select({});
  },
};

/** Щит, к которому относится выделение в дереве. */
export function selectedBoard() {
  const line = state.line && lineOf(state.line);
  if (!line) return root().id;
  return line.board_id ?? ownerOf(line.id).id;
}

export const hasErrors = () => errors().length > 0;
