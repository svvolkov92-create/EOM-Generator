// Таблица щита как лист Excel: вставка блока ячеек и повтор значения сверху.
import {addLines, setKind} from './actions.js';
import {toast} from './dom.js';
import {boardOf, change, lineOf, state} from './state.js';
import {KINDS, parse, PHASES} from './words.js';

const FIELDS = ['name', 'kind', 'load.qty', 'load.unit_kw', 'phase', 'route.0.length_m', 'level'];
export const COLUMNS = ['Потребитель', 'Вид нагрузки', 'Количество', 'Мощность одного, кВт', 'Фаза', 'Длина, м', 'Этаж'];
const LATIN = {А: 'A', В: 'B', С: 'C'};

/** Разобрать ячейку. Возвращает {value} или {problem}; пустая ячейка ничего не меняет. */
function read(field, text) {
  if (!text) return {};
  if (field === 'name') return text.length <= 120 ? {value: text} : {problem: 'длиннее 120 знаков'};
  if (field === 'level') return text.length <= 200 ? {value: text} : {problem: 'длиннее 200 знаков'};
  if (field === 'kind') {
    const found = Object.entries(KINDS).find(([, title]) => title.toLowerCase() === text.toLowerCase());
    return found ? {value: found[0]} : {problem: `вида «${text}» нет в списке`};
  }
  if (field === 'phase') {
    const phase = text.toUpperCase().replace(/[АВС]/g, x => LATIN[x]);
    return PHASES.some(([x]) => x === phase) ? {value: phase} : {problem: `фаза «${text}»: нужна A, B, C или ABC`};
  }
  const value = parse(text.replace(/[\s\u00a0]/g, ''));
  if (typeof value !== 'number' || value < 0 || (field === 'load.qty' && (!Number.isInteger(value) || !value)))
    return {problem: `«${text}» — ${field === 'load.qty' ? 'нужно целое число' : 'не число'}`};
  return {value};
}

function put(line, field, value) {
  if (field === 'load.qty') line.load.qty = value;
  else if (field === 'load.unit_kw') line.load.unit_kw = value;
  else if (field === 'route.0.length_m') line.route[0].length_m = value;
  else line[field] = value;
}

/** Почему поле этой линии нельзя менять из таблицы. */
function closed(line, field, board, kind = line?.load?.kind) {
  if (field === 'load.unit_kw' && (line?.fixed || kind === 'flats')) return 'мощность здесь считает программа';
  if (line && !line.load && ['kind', 'load.qty', 'load.unit_kw'].includes(field)) return 'линия питает щит, нагрузка считается по нему';
  if (board.floors.length && ['kind', 'load.qty', 'load.unit_kw'].includes(field)) return 'в этажном щите — только квартиры';
  if (line && field === 'route.0.length_m' && line.route.length > 1) return 'у линии несколько участков';
  return '';
}

/** Блок из буфера обмена: первая ячейка — под курсором, недостающие строки добавляются. */
function insert(text, startLine, startField) {
  const board = boardOf(state.board);
  const rows = text
    .replace(/\r/g, '')
    .replace(/\n+$/, '')
    .split('\n')
    .map(row => row.split('\t').map(x => x.trim()));
  const top = startLine ? board.lines.findIndex(l => l.id === startLine) : board.lines.length;
  const left = FIELDS.indexOf(startField);
  const extra = Math.max(0, top + rows.length - board.lines.length);
  const patches = [];
  let problem = '';
  if (board.floors.length && extra) problem = 'в этажный щит квартиры добавляются кнопкой';
  if (board.lines.length + extra > 200) problem = 'в щите не больше 200 линий';
  rows.forEach((cells, r) => {
    const line = board.lines[top + r];
    const patch = {};
    cells.slice(0, FIELDS.length - left).forEach((cell, c) => {
      const field = FIELDS[left + c];
      const answer = read(field, cell);
      const why = answer.problem ?? (answer.value === undefined ? '' : closed(line, field, board, patch.kind ?? line?.load?.kind));
      if (why && !problem) problem = `строка ${r + 1}, «${COLUMNS[left + c]}»: ${why}`;
      if (answer.value !== undefined) patch[field] = answer.value;
    });
    patches.push(patch);
  });
  if (problem) return toast(`Ничего не вставлено: ${problem}.`);
  document.activeElement?.blur?.(); // иначе недописанное поле вернуло бы прежнее значение
  addLines(board, extra, () => {
    patches.forEach((patch, r) => {
      const line = board.lines[top + r];
      if (patch.kind && patch.kind !== line.load.kind) setKind(line, patch.kind);
      for (const [field, value] of Object.entries(patch)) if (field !== 'kind') put(line, field, value);
    });
  });
  return toast(`Вставлено строк: ${rows.length}${extra ? `, из них новых линий: ${extra}` : ''}. Отменить — Ctrl+Z.`);
}

/** Поле таблицы под курсором: линия и имя графы. */
function place(node) {
  const row = node.closest?.('#page tr[data-pick]');
  const field = node.dataset?.key?.split('/')[1];
  return state.page === 'board' && row && FIELDS.includes(field) ? {line: row.dataset.pick, field} : null;
}

document.addEventListener('paste', event => {
  const text = event.clipboardData?.getData('text/plain') ?? '';
  if (state.page !== 'board' || !/[\t\n]/.test(text.replace(/[\r\n]+$/, ''))) return;
  const here = place(event.target);
  // Вне таблицы блок добавляется новыми линиями, а в чужое поле вставляется как обычный текст.
  if (!here && event.target.matches?.('input, select, textarea')) return;
  event.preventDefault();
  insert(text, here?.line, here?.field ?? 'name');
});

document.addEventListener('keydown', event => {
  if (event.code !== 'KeyD' || !(event.ctrlKey || event.metaKey)) return;
  const here = place(event.target);
  if (!here) return;
  event.preventDefault();
  const {lines} = boardOf(state.board);
  const above = lines[lines.findIndex(l => l.id === here.line) - 1];
  if (!above) return;
  const {field} = here;
  const value = field === 'kind' ? above.load?.kind : field.split('.').reduce((x, key) => x?.[key], above);
  const why = value === undefined ? 'в строке выше значения нет' : closed(lineOf(here.line), field, boardOf(state.board));
  if (why) {
    toast(`Не повторено: ${why}.`);
    return;
  }
  const {key} = event.target.dataset;
  event.target.blur();
  change(() => (field === 'kind' ? setKind(lineOf(here.line), value) : put(lineOf(here.line), field, value)));
  [...document.querySelectorAll('#page [data-key]')].find(x => x.dataset.key === key)?.focus();
});

// --- клавиатура -----------------------------------------------------------------------------------------------------

const CONTROL = 'input:not([type=checkbox]), select, button';

/** Ячейка в соседней строке: та же графа. Ниже последней линии — пустая строка для новой. */
function beside(cell, step) {
  const row = cell.parentElement;
  const rows = [...row.parentElement.children].filter(x => x.matches('[data-pick], .fresh'));
  const next = rows[rows.indexOf(row) + step];
  if (!next) return null;
  return next.matches('.fresh') ? next.querySelector('input') : next.children[cell.cellIndex]?.querySelector(CONTROL);
}

function along(cell, step) {
  for (let next = cell; (next = step > 0 ? next.nextElementSibling : next.previousElementSibling); ) {
    const control = !next.matches('.c0, .ends') && next.querySelector(CONTROL);
    if (control) return control;
  }
  return null;
}

/** Курсор на краю текста или текст выделен целиком: стрелка уходит в соседнюю ячейку. */
function atEdge(node, step) {
  if (node.tagName !== 'INPUT') return true;
  const {selectionStart: from, selectionEnd: to, value} = node;
  if (value && from === 0 && to === value.length) return true;
  return from === to && (step < 0 ? from === 0 : to === value.length);
}

function go(node) {
  if (!node) return;
  node.focus();
  node.select?.();
  node.scrollIntoView({block: 'nearest', inline: 'nearest'});
}

document.addEventListener('keydown', event => {
  const node = event.target;
  const cell = node.closest?.('.lines td');
  if (!cell || event.ctrlKey || event.metaKey || event.altKey) return;
  const rows =
    {ArrowUp: -1, ArrowDown: 1}[event.key] ?? (event.key === 'Enter' && node.tagName !== 'BUTTON' ? (event.shiftKey ? -1 : 1) : 0);
  const cells = {ArrowLeft: -1, ArrowRight: 1}[event.key] ?? 0;
  if (!rows && !(cells && atEdge(node, cells))) return;
  event.preventDefault();
  go(rows ? beside(cell, rows) : along(cell, cells));
});

/** Первая буква в пустой строке превращает её в линию; набор продолжается в том же поле. */
document.addEventListener('input', event => {
  const node = event.target;
  if (!node.dataset.fresh || !node.value.trim()) return;
  const name = node.value;
  addLines(
    boardOf(state.board),
    1,
    ([line]) => {
      line.name = name;
      node.dataset.key = `${line.id}/name`;
      state.line = line.id;
    },
    true,
  );
});
