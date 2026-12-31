// Токи КЗ и защита: одна строка на линию, отбор слабых мест и порядок по любой графе.
import {h} from './dom.js';
import {placeOf} from './nav.js';
import {heading} from './pages.js';
import {boardOf, lineOf, ownerOf, state} from './state.js';
import {num} from './words.js';

const LOW = 10; // процентов
export const VERDICTS = {full: 'полная', partial: 'частичная', none: 'нет'};
const alone = r => r.selectivity[0]?.verdict === 'none';

const ONLY = {
  '': ['Все линии', () => true],
  low: [`Запас меньше ${LOW} %`, r => r.tight.margin < LOW],
  failed: ['Не проходят', r => r.conditions.some(c => !c.ok)],
  alone: ['Без селективности', alone],
};

const limitOf = (r, key, name) => r.conditions.find(c => c.key === key)?.[name];
/** id графы, название, число ли, значение. По значению идёт и показ, и порядок строк. */
const GRAPHS = [
  ['place', 'Линия', false, (r, id) => placeOf(id)],
  ['name', 'Потребитель', false, (r, id) => nameOf(id)],
  ['device', 'Аппарат', false, r => r.device],
  ['cable', 'Кабель', false, r => r.cable],
  ['current', 'Iр, А', true, r => r.current],
  ['ik3', 'Iк3 в начале, кА', true, r => limitOf(r, 'breaking', 'limit')],
  ['icu', 'Icu, кА', true, r => limitOf(r, 'breaking', 'value')],
  ['ik1', 'Iк1 в конце, А', true, r => r.ik1, 0],
  ['need', 'Нужно для отключения, А', true, r => limitOf(r, 'shutdown', 'limit'), 0],
  ['drop', 'ΔU от ВРУ, %', true, r => r.drop],
  ['tight', 'Самое жёсткое условие', false, r => r.tight.title],
  ['margin', 'Запас, %', true, r => r.tight.margin, 1],
  ['selectivity', 'Селективность', false, r => VERDICTS[r.selectivity[0]?.verdict] ?? '—'],
];

const WIDE = new Set(['name', 'tight']); // остальное — в одну строку

const nameOf = id => {
  const line = lineOf(id);
  return line.board_id ? boardOf(line.board_id).name : line.name;
};

export function faults() {
  const {text, only, sort, down} = state.rows;
  const words = text.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const all = state.project.boards.flatMap(b => b.lines).flatMap(l => (state.result.lines[l.id] ? [[l.id, state.result.lines[l.id]]] : []));
  const fits = ([id, r]) => {
    const line = `${placeOf(id)} ${nameOf(id)} ${r.device} ${r.cable}`.toLowerCase();
    return ONLY[only][1](r) && words.every(w => line.includes(w));
  };
  const rows = all.filter(fits);
  const graph = GRAPHS.find(([id]) => id === sort);
  if (graph) {
    const [, , isNumber, read] = graph;
    const order = (a, b) =>
      isNumber
        ? (read(a[1]) ?? Infinity) - (read(b[1]) ?? Infinity)
        : read(a[1], a[0]).localeCompare(read(b[1], b[0]), 'ru', {numeric: true});
    rows.sort((a, b) => (down ? -order(a, b) : order(a, b)));
  }
  return [
    heading('Токи КЗ и защита', `Показано линий: ${rows.length} из ${all.length}`),
    h(
      'div',
      {class: 'sift'},
      h('input', {
        class: 'inp',
        type: 'search',
        value: text,
        placeholder: 'Щит, потребитель, кабель',
        'aria-label': 'Найти линию',
        data: {key: 'rows-text', sift: '1'},
      }),
      Object.entries(ONLY).map(([id, [title, test]]) =>
        h('button', {class: `chip ${only === id ? 'on' : ''}`, data: {only: id}}, title, h('b', {}, all.filter(([, r]) => test(r)).length)),
      ),
      only === 'alone' &&
        !state.project.settings.selective &&
        h('button', {class: 'btn sm', data: {act: 'trySelective'}}, 'Подобрать с селективностью…'),
    ),
    h(
      'div',
      {class: 'card', data: {scroll: 'faults'}},
      h(
        'table',
        {class: 'ro wide'},
        h(
          'thead',
          {},
          h(
            'tr',
            {},
            GRAPHS.map(([id, title, isNumber]) =>
              h(
                'th',
                {class: isNumber && 'n', 'aria-sort': sort === id && (down ? 'descending' : 'ascending')},
                h('button', {class: 'sort', data: {sort: id}}, title, sort === id && (down ? ' ▼' : ' ▲')),
              ),
            ),
          ),
        ),
        h('tbody', {}, rows.length ? rows.map(row) : h('tr', {}, h('td', {colSpan: GRAPHS.length}, 'Таких линий нет.'))),
      ),
    ),
    h('p', {class: 'note'}, 'Щёлкните заголовок графы, чтобы упорядочить. Щелчок по строке открывает линию в её щите.'),
  ];
}

function row([id, r]) {
  const worst = r.tight.margin;
  const mark = {margin: worst < 0 ? 'bad' : worst < LOW && 'near', selectivity: alone(r) && 'near'};
  return h(
    'tr',
    {class: 'go', data: {open: ownerOf(id).id, line: id}},
    GRAPHS.map(([key, , isNumber, read, digits]) => {
      const value = read(r, id);
      return h(
        'td',
        {class: [isNumber ? 'n' : WIDE.has(key) ? 'w' : 't', mark[key]].filter(Boolean).join(' ')},
        isNumber ? num(value, digits) : value,
      );
    }),
  );
}
