// Действия над проектом: кнопки, перетаскивание, файлы.
import {ask, h, toast} from './dom.js';
import {call, canReveal, pickFile, pickFolder, pickTarget, reveal} from './host.js';
import {questions} from './start.js';
import {
  below,
  boardOf,
  change,
  feeders,
  forgetRecovery,
  lineOf,
  load,
  newId,
  ownerOf,
  recovery,
  released,
  root,
  saved,
  select,
  state,
} from './state.js';
import {parse} from './words.js';

const DEFAULTS = {
  section: 1,
  reserved: false,
  moment_length_m: null,
  ambient_c: 25,
  grouped: null,
  build: 'multi',
  panel_id: null,
  level: '',
  position: '',
  origin: '',
  control: '',
  control_m: 0,
  brand: null,
  fixed: null,
  arc: null,
  device_a: null,
  cable_mm2: null,
  override_reason: '',
};

const NO_CHOICE = {device_a: null, cable_mm2: null, brand: null, override_reason: ''};
const route = (length_m, way = 'tray') => [{way, length_m, diameter_mm: null, note: ''}];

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
  safety_system: false,
  overload_known: false,
});

export const emptyBoard = (id, name, role = 'board') => ({
  id,
  name,
  lines: [],
  floors: [],
  role,
  grouped: null,
  meter: false,
  tenant: false,
  enclosure: '',
});

export async function attempt(work) {
  try {
    return await work();
  } catch (error) {
    await ask('Не получилось', h('p', {}, error.message), [['', 'Понятно', true]]);
    return undefined;
  }
}

export function addLine(boardId = state.board) {
  const board = boardOf(boardId);
  if (board.floors.length && board.lines.length >= 12) {
    toast('В этажном щите не больше 12 квартир. Добавьте на этаж второй щит.');
    return;
  }
  const line = freshLine(board);
  change(() => board.lines.push(line));
  select({page: 'board', board: boardId, line: line.id});
}

/** Несколько новых линий и их заполнение — одна правка, чтобы отменялась целиком. */
export function addLines(board, count, fill, typing = false) {
  const lines = Array.from({length: count}, () => freshLine(board));
  // Название новой линии ещё набирают: дальнейшие буквы — тот же шаг отмены.
  const key = typing ? `${lines[0].id}/name` : '';
  change(() => {
    board.lines.push(...lines);
    fill(lines);
  }, key);
}

function freshLine(board) {
  const id = newId('l');
  const phase = state.result?.boards[board.id]?.phase ?? 'ABC';
  const line = {
    ...DEFAULTS,
    id,
    name: 'Новая линия',
    board_id: null,
    load: consumer('light'),
    phase: phase === 'ABC' ? 'A' : phase,
    route: route(20),
  };
  if (board.role === 'flat') Object.assign(line, {name: 'Новая группа', load: consumer('socket'), route: route(15, 'pvc')});
  if (board.floors.length) {
    const last = board.lines.at(-1);
    Object.assign(line, {name: `Квартира ${board.lines.length + 1}`, load: consumer('flats'), phase: 'ABC'[board.lines.length % 3]});
    if (last) line.route = structuredClone(last.route);
  }
  return line;
}

export function addBoard(parentId) {
  if (!mayHold(boardOf(parentId), null)) return;
  const id = newId('b');
  const names = new Set(state.project.boards.map(b => b.name));
  let n = 1;
  while (names.has(`ЩР-${n}`)) n += 1;
  const name = `ЩР-${n}`;
  const line = newId('l');
  const phase = state.result?.boards[parentId]?.phase ?? 'ABC';
  change(project => {
    project.boards.push(emptyBoard(id, name));
    boardOf(parentId).lines.push({...DEFAULTS, id: line, name: `Питание щита ${name}`, board_id: id, load: null, phase, route: route(10)});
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

/** Правка сразу всех отмеченных линий — один шаг отмены. */
export function applyMany() {
  const {phase, length, way, level} = state.many;
  const metres = length.trim() ? parse(length) : null;
  if (metres === undefined || metres < 0 || metres > 5000) return toast('Длина — число от 0 до 5000 м.');
  if (![phase, length.trim(), way, level.trim()].some(Boolean)) return toast('Задайте, что изменить: фазу, длину, прокладку или этаж.');
  const lines = boardOf(state.board).lines.filter(l => state.marked.has(l.id));
  const parts = lines.filter(l => l.route.length > 1).length;
  change(() => {
    lines.forEach((line, i) => {
      if (phase) line.phase = phase === 'turn' ? 'ABC'[i % 3] : phase;
      if (level.trim()) line.level = level.trim();
      if (line.route.length > 1) return;
      if (metres !== null) line.route[0].length_m = metres;
      if (way) line.route[0].way = way;
    });
  });
  const kept = parts && (metres !== null || way) ? ` У линий с участками (${parts}) длина и прокладка прежние.` : '';
  return toast(`Изменено линий: ${lines.length}.${kept} Отменить — Ctrl+Z.`);
}

export async function removeMany() {
  const lines = boardOf(state.board).lines.filter(l => state.marked.has(l.id));
  const boards = lines.filter(l => l.board_id).flatMap(l => below(boardOf(l.board_id)));
  if (boards.length) {
    const {choice} = await ask(
      `Удалить линий: ${lines.length}?`,
      h('p', {}, `Вместе с ними удалятся щиты: ${boards.map(b => b.name).join(', ')}.`),
      [
        ['', 'Отмена'],
        ['ok', 'Удалить', true],
      ],
    );
    if (!choice) return;
  }
  const gone = new Set(boards.map(b => b.id));
  change(project => {
    const board = boardOf(state.board);
    board.lines = board.lines.filter(l => !state.marked.has(l.id));
    project.boards = project.boards.filter(b => !gone.has(b.id));
  });
  toast(`Удалено линий: ${lines.length}. Отменить — Ctrl+Z.`);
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

/** Линия вместе со щитом, который она питает, и всем, что под ним. */
export const branch = line => structuredClone({line, boards: line.board_id ? below(boardOf(line.board_id)) : []});

export function copy(id) {
  state.clipboard = branch(lineOf(id));
  const {line, boards} = state.clipboard;
  toast(`Скопировано: ${boards.length ? boards[0].name : line.name}. Вставить — правой кнопкой по щиту.`);
}

export function paste(targetId) {
  if (state.clipboard) insert(structuredClone(state.clipboard), targetId);
}

/** Заготовка могла быть сохранена прежней версией программы: сначала её проверяет и дополняет модуль расчёта. */
export async function insertTemplate(template, targetId) {
  const {line, boards} = structuredClone(template);
  if (!line) {
    const [panel] = boards;
    panel.id = newId('b');
    panel.name = freeName(panel.name, new Set(state.project.boards.map(b => b.name)));
    panel.lines.forEach(l => (l.id = newId('l')));
    const next = await call('restore', {project: {...state.project, boards: [...state.project.boards, panel]}});
    change(project => project.boards.push(next.boards.at(-1)));
    return enter(panel.id);
  }
  const target = boardOf(targetId);
  if (!mayHold(target, line)) return undefined;
  const panels = state.project.boards.filter(b => b.role === 'flat');
  for (const l of boards.flatMap(b => b.lines)) if (l.panel_id && !panels.some(p => p.id === l.panel_id)) l.panel_id = null;
  const trial = {...state.project, boards: [{...root(), lines: [line]}, ...boards, ...panels], marks: []};
  const [checked, ...inner] = (await call('restore', {project: trial})).boards;
  return insert({line: checked.lines[0], boards: inner.slice(0, boards.length)}, targetId);
}

export function repeat(id) {
  const {id: owner, lines} = ownerOf(id);
  insert(branch(lineOf(id)), owner, lines.findIndex(l => l.id === id) + 1);
}

function insert({line, boards}, targetId, at = Infinity) {
  const target = boardOf(targetId);
  if (!mayHold(target, line)) return;
  const names = new Set(state.project.boards.map(b => b.name));
  const ids = new Map(boards.map(b => [b.id, newId('b')]));
  const renew = l => {
    l.id = newId('l');
    if (l.board_id) l.board_id = ids.get(l.board_id);
  };
  for (const board of boards) {
    const old = board.name;
    board.id = ids.get(board.id);
    board.name = freeName(old, names);
    names.add(board.name);
    for (const l of [line, ...boards.flatMap(b => b.lines)]) if (l.name === `Питание щита ${old}`) l.name = `Питание щита ${board.name}`;
  }
  [line, ...boards.flatMap(b => b.lines)].forEach(renew);
  const single = state.result?.boards[targetId]?.phase;
  if (single && single !== 'ABC') line.phase = single;
  if (target !== root()) line.section = 1;
  change(project => {
    project.boards.push(...boards);
    boardOf(targetId).lines.splice(at, 0, line);
  });
  state.folded.delete(targetId);
  select({line: line.id});
  toast(`${boards.length ? boards[0].name : line.name}: добавлено в ${target.name}`);
}

/** ЩВ → ЩВ-2, ЩР-2 → ЩР-3. */
function freeName(name, used) {
  if (!used.has(name)) return name;
  const [, base, number] = /^(.*?)(?:-(\d+))?$/.exec(name);
  let n = Number(number ?? 1);
  do n += 1;
  while (used.has(`${base}-${n}`));
  return `${base}-${n}`;
}

function mayHold(board, line) {
  if (board.role === 'flat') {
    if (line?.load && line.load.kind !== 'flats') return true;
    toast('В квартирном щите — только групповые линии квартиры.');
    return false;
  }
  if (!board.floors.length || (line?.load?.kind === 'flats' && line.load.qty === 1)) return true;
  toast('В этажном щите могут быть только линии к квартирам.');
  return false;
}

export function setChoice(id, patch, reason) {
  change(() => Object.assign(lineOf(id), patch, {override_reason: reason}));
}

/** Вместе со щитом переименовывается и его питающая линия, если её название не меняли. */
export function renameBoard(id, name) {
  change(project => {
    const board = boardOf(id);
    const feeder = project.boards.flatMap(b => b.lines).find(l => l.board_id === id);
    if (feeder?.name === `Питание щита ${board.name}`) feeder.name = `Питание щита ${name}`;
    board.name = name;
  }, `name-${id}`);
}

export function resetChoice(id, kind) {
  change(() => {
    const line = lineOf(id);
    Object.assign(line, kind === 'devices' ? {device_a: null} : kind === 'cables' ? {cable_mm2: null, brand: null} : NO_CHOICE);
    if (!line.device_a && !line.cable_mm2) line.override_reason = '';
  });
}

export function enter(boardId) {
  select({page: 'board', board: boardId, line: null, sheet: 0});
}

/** Сменить щит питания, а у ВРУ — и секцию шин. */
export function moveLine(id, targetId, section) {
  const line = lineOf(id);
  const from = ownerOf(id);
  const target = boardOf(targetId);
  if (!target || line.board_id === targetId) return;
  const bus = target === root() ? (section ?? (target === from ? line.section : 1)) : 1;
  if (target === from && bus === line.section) return;
  if (!mayHold(target, line)) return;
  if (line.board_id && below(boardOf(line.board_id)).includes(target)) {
    toast('Щит нельзя запитать от самого себя или от вложенного щита.');
    return;
  }
  change(() => {
    from.lines.splice(from.lines.indexOf(line), 1);
    target.lines.push(line);
    line.section = bus;
  });
  state.folded.delete(targetId);
  select(state.page === 'board' ? {board: targetId, line: id, sheet: 0} : {line: id});
  toast(`Питание теперь от ${target.name}${target === root() ? `, секция ${bus}` : ''}`);
}

export async function balance(boardId = state.board) {
  const next = await attempt(() => call('balance', {project: state.project, board_id: boardId}));
  if (!next) return;
  change(project => (project.boards = next.boards));
  toast('Фазы разложены в этом щите и во всех щитах ниже');
}

/** Сечения кабеля и шинопровода разные, поэтому прежний ручной выбор сбрасывается. */
export function setBuild(id, build) {
  change(() => Object.assign(lineOf(id), {build, cable_mm2: null, brand: null, ...(lineOf(id).device_a ? {} : {override_reason: ''})}));
}

/** Другой вид нагрузки — другие cos φ, пуск и защита: они начинаются заново. */
export function setKind(line, kind) {
  const old = line.load;
  line.load = {...consumer(kind), qty: old.qty, unit_kw: kind === 'flats' ? 0 : old.unit_kw || 0.5, reserve: old.reserve};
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
  const text = 'По вопросам — программа спросит этажи, квартиры и что есть в здании и соберёт щиты сама. Пустой — только ВРУ.';
  const {choice} = await ask('Новый объект', h('p', {}, text), [
    ['', 'Отмена'],
    ['example', 'Пример'],
    ['empty', 'Пустой'],
    ['questions', 'По вопросам', true],
  ]);
  if (!choice) return;
  const example = await attempt(() => call('example'));
  if (!example) return;
  if (choice !== 'example') {
    example.boards = [emptyBoard('vru', 'ВРУ')];
    Object.assign(example, {extras: [], marks: [], ...(choice === 'empty' && {bonds: []})});
    Object.assign(example.info, {name: 'Новый объект', code: '', allowed_kw: null, levels: []});
  }
  const project = await withOffice(example);
  if (choice === 'questions') await questions(project);
  else await load(project, null);
}

// --- настройки отдела ----------------------------------------------------------------------------------------------

const OFFICE = 'eom-office';
const OFFICE_SETTINGS = [
  'cables',
  'breakers',
  'root_breakers',
  'light_mm2',
  'socket_mm2',
  'cable_spare',
  'spare_slots',
  'pipe_step_m',
  'step',
  'arc_protection',
  'selective',
  'burn_by',
  'rcbo',
  'switch',
  'meters',
];
const OFFICE_INFO = ['company', 'author', 'checker', 'chief'];
const part = (source, names) => Object.fromEntries(names.map(name => [name, source[name]]));

export function saveOffice() {
  const {settings, info, catalog} = state.project;
  try {
    localStorage.setItem(OFFICE, JSON.stringify({settings: part(settings, OFFICE_SETTINGS), info: part(info, OFFICE_INFO), catalog}));
    toast('Настройки отдела сохранены: с них начнётся каждый новый проект на этом компьютере');
  } catch {
    toast('Не сохранено: хранилище программы недоступно.');
  }
}

/** Новый проект с настройками отдела. Если они от прежней версии и не подходят, проект остаётся как есть. */
async function withOffice(project) {
  try {
    const office = JSON.parse(localStorage.getItem(OFFICE));
    if (!office) return project;
    const next = structuredClone(project);
    Object.assign(next.settings, office.settings);
    Object.assign(next.info, office.info);
    next.catalog = office.catalog ?? [];
    return await call('restore', {project: next});
  } catch {
    toast('Настройки отдела не подошли к этой версии. Сохраните их заново.');
    return project;
  }
}

export async function openFile(known = null) {
  if (!(await mayDiscard())) return;
  const path = known ?? (await pickFile());
  if (!path) return;
  const project = await attempt(() => call('open', {path}));
  if (!project) {
    if (known) forgetRecent(path);
    return;
  }
  await load(project, path);
  remember(path, project.info.name);
}

/** Прежняя версия открывается вместо нынешней, но файл не меняется, пока её не сохранят. */
export async function openCopy(name, title) {
  const {path} = state;
  if (!(await mayDiscard())) return;
  const project = await attempt(() => call('open_copy', {path, name}));
  if (!project) return;
  await load(project, path, true);
  toast(`Открыта версия от ${title}. Файл прежний, пока вы не нажмёте «Сохранить».`);
}

const RECENT = 'eom-recent';
const RECENT_COUNT = 8;

/** Недавние объекты: [{path, name}], свежие — первыми. */
export function recent() {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT));
    return Array.isArray(list) ? list.filter(x => typeof x?.path === 'string' && typeof x.name === 'string') : [];
  } catch {
    return [];
  }
}

function keepRecent(list) {
  try {
    localStorage.setItem(RECENT, JSON.stringify(list.slice(0, RECENT_COUNT)));
  } catch {
    // Хранилище недоступно: списка недавних не будет.
  }
}

const remember = (path, name) => keepRecent([{path, name}, ...recent().filter(x => x.path !== path)]);
const forgetRecent = path => keepRecent(recent().filter(x => x.path !== path));

export async function save(as = false) {
  const path = (!as && state.path) || (await pickTarget(state.project.info.code || state.project.info.name));
  if (!path) return false;
  const done = await attempt(() => call('save', {project: state.project, path}));
  if (!done) return false;
  saved(done.path);
  remember(done.path, state.project.info.name);
  toast('Проект сохранён');
  return true;
}

export async function release(kinds, draft, sheets = null) {
  const folder = await pickFolder();
  if (!folder) return;
  const done = await attempt(() => call('export', {project: state.project, folder, kinds, draft, sheets}));
  if (!done) return;
  if (!done.draft && Object.keys(done.prints).length) released(done.at, done.prints);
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
  state.catalog = await attempt(() => call('catalog'));
  if (!state.catalog) return;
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
    const restored = choice === 'yes' && (await attempt(() => call('restore', {project: copy.project})));
    if (restored) {
      await load(restored, copy.path, true);
      return;
    }
    if (choice !== 'yes') forgetRecovery();
  }
  const project = await attempt(() => call('example'));
  if (project) await load(project, null);
}

export function foldAll() {
  const nested = state.project.boards.slice(1).map(b => b.id);
  state.folded = new Set(state.folded.size ? [] : nested);
  select({});
}

// --- квартирные щиты и свои позиции ----------------------------------------------------------------------------------

export function addPanel() {
  const id = newId('b');
  const names = new Set(state.project.boards.map(b => b.name));
  const name = names.has('ЩК') ? freeName('ЩК', names) : 'ЩК';
  change(project => project.boards.push(emptyBoard(id, name, 'flat')));
  select({page: 'board', board: id, line: null, sheet: 0});
}

export function removePanel(id) {
  const {name} = boardOf(id);
  change(project => {
    project.boards = project.boards.filter(b => b.id !== id);
    for (const line of project.boards.flatMap(b => b.lines)) if (line.panel_id === id) line.panel_id = null;
  });
  select({page: 'tree', board: root().id, line: null, sheet: 0});
  toast(`${name} удалён. Вернуть — «Отменить».`);
}

export function addExtra() {
  change(project =>
    project.extras.push({group: 'Материалы', name: 'Новая позиция', mark: '', code: '', maker: '', unit: 'шт.', qty: 1, note: ''}),
  );
}

export function removeExtra(index) {
  change(project => project.extras.splice(Number(index), 1));
}

export function addBond() {
  change(project => project.bonds.push({name: 'Новая часть', kind: 'main', conductor: '', length_m: 0}));
}

export const removeBond = index => change(project => project.bonds.splice(Number(index), 1));

/** То, что присоединяют почти в каждом жилом доме. Уже вписанное не повторяется. */
export function usualBonds() {
  const present = new Set(state.project.bonds.map(b => b.name));
  const fresh = Object.entries(state.catalog.usual_bonds).flatMap(([kind, names]) =>
    names.filter(name => !present.has(name)).map(name => ({name, kind, conductor: '', length_m: 0})),
  );
  if (!fresh.length) return toast('Обычный набор уже в таблице.');
  return change(project => (project.bonds = [...project.bonds, ...fresh].slice(0, 40)));
}

/** Серия из каталога отдела; в настройках подбора её тоже больше нет. */
export function removeSeries(name) {
  const {settings} = state.project;
  const lists = ['breakers', 'root_breakers'].map(key => [key, settings[key].filter(x => x !== name)]);
  if (lists.some(([, left]) => !left.length)) {
    toast('Это единственная отмеченная серия. Сначала отметьте другую в окне «Подобрать кабели и автоматы…».');
    return;
  }
  change(project => {
    project.catalog = project.catalog.filter(s => s.name !== name);
    Object.assign(project.settings, Object.fromEntries(lists));
    for (const key of ['rcbo', 'switch']) if (settings[key] === name) project.settings[key] = '';
  });
}

/** Щит, к которому относится выделение в дереве. */
export function selectedBoard() {
  const line = state.line && lineOf(state.line);
  if (!line) return root().id;
  return line.board_id ?? ownerOf(line.id).id;
}
