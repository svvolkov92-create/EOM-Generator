// Команды программы: одни и те же для кнопок, меню «Файл» и строки «Найти или сделать».
import {
  addBoard,
  addBond,
  addExtra,
  addLine,
  addPanel,
  applyMany,
  attempt,
  balance,
  createNew,
  foldAll,
  openCopy,
  openFile,
  recent,
  removeMany,
  removePanel,
  save,
  saveOffice,
  selectedBoard,
  usualBonds,
} from './actions.js';
import {autoSelect, floorForm, importLoads, removeAsked} from './dialogs.js';
import {$, ask, h} from './dom.js';
import {catalogTemplate, compareAgain, loadCatalog, openCompareFile, planLengths, saveComparison} from './exchange.js';
import {showEffect, trySelective} from './fixes.js';
import {call} from './host.js';
import {openPalette as openSymbols, removeStray} from './marks.js';
import {openMenu} from './menu.js';
import {openPalette} from './palette.js';
import {saveTemplate, templates} from './start.js';
import {boardOf, feeders, redo, root, select, state, undo} from './state.js';

const place = () => (state.page === 'tree' ? selectedBoard() : state.board);
const under = id => {
  const box = $(id).getBoundingClientRect();
  return [box.left, box.bottom + 4];
};

export const ACTIONS = {
  file: fileMenu,
  find: openPalette,
  new: createNew,
  open: () => openFile(),
  save: () => save(),
  saveAs: () => save(true),
  copies: pickCopy,
  undo,
  redo,
  balance: () => balance(),
  addLine: () => addLine(),
  addBoard: () => addBoard(place()),
  addPanel,
  templates: () => templates(),
  boardMenu,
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
  insert: () => openSymbols($('#insert').getBoundingClientRect()),
  saveOffice,
  importLoads: () => importLoads(),
  removeBoard,
  autoSelect: () => autoSelect(state.line),
  floors: () => floorForm(state.page === 'tree' ? root().id : state.board),
  fold: foldAll,
  applyMany,
  removeMany,
  unmark: () => {
    state.marked.clear();
    select({});
  },
  trySelective,
  effect: showEffect,
};

function removeBoard() {
  return boardOf(state.board).role === 'flat' ? removePanel(state.board) : removeAsked(feeders().get(state.board).line.id);
}

// --- меню «Файл» ----------------------------------------------------------------------------------------------------

function fileMenu() {
  const fresh = recent().filter(x => x.path !== state.path);
  const act = work => () => attempt(work);
  openMenu(...under('#file'), 'Объект', [
    ['Новый…', act(createNew), '', 'Ctrl+N'],
    ['Открыть…', act(() => openFile()), '', 'Ctrl+O'],
    ['Сохранить', act(() => save()), '', 'Ctrl+S'],
    ['Сохранить как…', act(() => save(true))],
    ['Прежние версии…', act(pickCopy), state.path ? '' : 'off'],
    ...(fresh.length ? [null, 'Недавние', ...fresh.map(x => [x.name, act(() => openFile(x.path)), '', x.path])] : []),
  ]);
}

/** Версии, отложенные при сохранении: можно вернуться к утренней. */
async function pickCopy() {
  if (!state.path) return;
  const list = await call('copies', {path: state.path});
  const body = list.length
    ? list.map((x, i) =>
        h('label', {class: 'plate'}, h('input', {type: 'radio', name: 'copy', value: x.name, checked: i === 0}), h('span', {}, x.title)),
      )
    : h('p', {}, 'Версий пока нет. Программа откладывает прежний файл при каждом сохранении и хранит последние десять.');
  const {choice, fields} = await ask('Прежние версии', body, [
    ['', list.length ? 'Отмена' : 'Понятно', !list.length],
    ...(list.length ? [['ok', 'Открыть', true]] : []),
  ]);
  const picked = choice && list.find(x => x.name === fields.get('copy'));
  if (picked) await openCopy(picked.name, picked.title);
}

function boardMenu(event, button) {
  const board = boardOf(state.board);
  const inFloor = board.floors.length > 0;
  const flat = board.role === 'flat';
  const box = button.getBoundingClientRect();
  openMenu(
    box.left,
    box.bottom + 4,
    board.name,
    [
      ['Подобрать кабели и автоматы…', () => attempt(() => autoSelect(state.line))],
      !inFloor && ['Разложить по фазам', () => balance(), state.result?.boards[board.id]?.phase === 'ABC' ? '' : 'off'],
      !inFloor && !flat && ['Этажные щиты по анкете…', () => attempt(() => floorForm(board.id))],
      !inFloor && !flat && ['Щит из заготовки…', () => templates(board.id)],
      !inFloor && ['Нагрузки из Excel…', () => attempt(importLoads)],
      board !== root() && ['Сохранить как заготовку…', () => saveTemplate(board.id)],
      board !== root() && null,
      board !== root() && ['Удалить щит', () => attempt(removeBoard), 'danger'],
    ].filter(x => x !== false),
  );
}

// --- для строки «Найти или сделать» ---------------------------------------------------------------------------------

/** Название, слова для поиска, действие. */
const COMMANDS = [
  ['Новый объект…', 'создать проект по вопросам пустой', 'new'],
  ['Открыть…', 'файл проект', 'open'],
  ['Сохранить', 'файл запись', 'save'],
  ['Сохранить как…', 'файл копия', 'saveAs'],
  ['Прежние версии…', 'файл копия вернуть история', 'copies'],
  ['Добавить щит', 'новый создать', 'addBoard'],
  ['Щит из заготовки…', 'шаблон типовой итп насосная добавить', 'templates'],
  ['Этажные щиты по анкете…', 'стояк квартиры этажи', 'floors'],
  ['Подобрать кабели и автоматы…', 'марка серия iek', 'autoSelect'],
  ['Подобрать с селективностью…', 'автомат кз вместе', 'trySelective'],
  ['Разложить по фазам', 'перекос симметрия', 'balance'],
  ['Нагрузки из Excel…', 'задание смежник загрузить импорт', 'importLoads'],
  ['Длины линий с плана…', 'dxf чертёж трасса', 'planLengths'],
  ['Каталог аппаратов из Excel…', 'серия изготовитель загрузить', 'loadCatalog'],
  ['Сравнить с прежним файлом…', 'версия изменения', 'openCompareFile'],
  ['Сохранить как настройки отдела', 'умолчания', 'saveOffice'],
  ['Отменить правку', 'назад ctrl z', 'undo'],
];

export const commands = () =>
  COMMANDS.filter(([, , name]) => (name === 'copies' ? state.path : name === 'balance' ? state.page === 'board' : true)).map(
    ([title, words, name]) => ({title, words, kind: 'команда', run: () => ACTIONS[name]()}),
  );
