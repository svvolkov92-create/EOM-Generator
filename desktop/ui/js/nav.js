// Навигация: разделы сверху, щиты или страницы раздела слева, внизу — что изменила последняя правка.
import {h} from './dom.js';
import {count} from './effect.js';
import {below, boardOf, errors, feeders, lineOf, ownerOf, root, state} from './state.js';
import {num} from './words.js';

export const SECTIONS = {
  object: [
    'Объект',
    [
      ['project', 'Исходные данные'],
      ['bonds', 'Уравнивание потенциалов'],
    ],
  ],
  boards: [
    'Щиты',
    [
      ['tree', 'Весь объект'],
      ['board', 'Щит'],
    ],
  ],
  calc: [
    'Расчёт',
    [
      ['loads', 'Нагрузки'],
      ['faults', 'Токи КЗ и защита'],
      ['selectivity', 'Селективность'],
    ],
  ],
  checks: ['Проверки', [['checks', 'Замечания']]],
  papers: [
    'Документы',
    [
      ['release', 'Выпуск комплекта'],
      ['journal', 'Кабельный журнал'],
      ['spec', 'Спецификация'],
      ['compare', 'Сравнение версий'],
    ],
  ],
};
export const WITH_SHEET = new Set(['tree', 'board', 'bonds']);
export const sectionOf = page => Object.keys(SECTIONS).find(id => SECTIONS[id][1].some(([name]) => name === page));

/** Раздел открывается на той странице, с которой ушли. */
const last = {};
export function pageOf(section) {
  return last[section] ?? SECTIONS[section][1][0][0];
}

export const issuesOf = id => state.result?.issues.filter(i => i.board === id && !i.accepted) ?? [];

export function badge(issues) {
  const open = issues.filter(i => !i.accepted);
  const bad = open.filter(i => i.level === 'error').length;
  if (bad) return h('span', {class: 'b e', title: 'Ошибки'}, bad);
  return open.length ? h('span', {class: 'b w', title: 'Предупреждения'}, open.length) : null;
}

export function tabs() {
  const now = sectionOf(state.page);
  last[now] = state.page;
  return Object.entries(SECTIONS).map(([id, [title]]) =>
    h(
      'button',
      {class: id === now && 'on', data: {tab: id}, 'aria-current': id === now && 'page'},
      title,
      id === 'checks' && badge(state.result?.issues ?? []),
    ),
  );
}

// --- слева ----------------------------------------------------------------------------------------------------------

export function navigation() {
  const section = sectionOf(state.page);
  if (section === 'boards') return boards();
  if (section === 'checks') return filters();
  const pages = SECTIONS[section][1].map(([id, title]) => h('button', {class: state.page === id && 'on', data: {page: id}}, title));
  return state.page === 'project' ? [...pages, h('div', {class: 'grp'}, 'На этой странице'), ...PARTS.map(part)] : pages;
}

const PARTS = ['Объект', 'Питающая сеть', 'Нагрузки', 'Сети', 'Принято в отделе', 'Каталог аппаратов отдела'];
const part = title => h('button', {class: 'jump', data: {jump: title}}, title);

function boards() {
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
          h('span', {class: 'nm', title: board.name}, board.name),
          ' ',
          badge(issues),
          h('small', {}, num(power, 1)),
        ),
      ),
      folded ? [] : nested.map(b => row(b, depth + 1)),
    ];
  };
  const flats = state.project.boards.filter(b => b.role === 'flat');
  return [
    h('button', {class: state.page === 'tree' && 'on', data: {page: 'tree'}}, 'Весь объект', h('small', {}, 'кВт')),
    row(root(), 0),
    flats.length > 0 && h('div', {class: 'grp'}, 'Квартирные щиты'),
    flats.map(b => row(b, 0)),
    h('button', {class: 'add', data: {act: 'templates'}}, 'Щит из заготовки…'),
    h('button', {class: 'add', data: {act: 'addPanel'}}, 'Добавить квартирный щит'),
  ];
}

export const FILTERS = {
  '': ['Все', () => true],
  error: ['Ошибки', i => i.level === 'error'],
  warning: ['Требуют решения', i => i.level !== 'error' && !i.accepted],
  accepted: ['Принятые', i => Boolean(i.accepted)],
};

function filters() {
  const issues = state.result?.issues ?? [];
  return Object.entries(FILTERS).map(([id, [title, fits]]) =>
    h('button', {class: state.issues === id && 'on', data: {issues: id}}, title, h('small', {}, issues.filter(fits).length)),
  );
}

// --- внизу ----------------------------------------------------------------------------------------------------------

/** «ЩО, QF1» — где линия. */
export function placeOf(id) {
  const owner = ownerOf(id);
  return owner ? `${owner.name}, QF${owner.lines.findIndex(l => l.id === id) + 1}` : '';
}

export function status() {
  const {effect: e, result, problem} = state;
  if (problem || !result) return h('span', {}, problem ? 'Расчёт остановлен' : 'Считаю…');
  const bad = errors().length;
  const left = result.issues.filter(i => i.level !== 'error' && !i.accepted).length;
  const total = h(
    'span',
    {class: 'total'},
    bad ? h('b', {class: 'bad'}, count(bad, 'ошибка', 'ошибки', 'ошибок')) : 'Ошибок нет',
    `, ${count(left, 'замечание', 'замечания', 'замечаний')}`,
  );
  if (!e) return [h('span', {}, 'Здесь будет видно, что изменила правка'), total];
  const parts = [
    e.cables.length && count(e.cables.length, 'кабель', 'кабеля', 'кабелей'),
    e.devices.length && count(e.devices.length, 'автомат', 'автомата', 'автоматов'),
  ].filter(Boolean);
  const sample = e.cables.length === 1 ? e.cables[0] : e.devices.length === 1 && !e.cables.length ? e.devices[0] : null;
  return [
    h('span', {}, 'Последняя правка: ', h('b', {}, parts.length ? `изменила ${parts.join(' и ')}` : 'кабели и автоматы прежние')),
    sample && lineOf(sample.id) && h('span', {}, `${placeOf(sample.id)}: ${sample.was} → ${sample.now}`),
    e.errors !== 0 &&
      h('b', {class: e.errors > 0 ? 'bad' : 'good'}, e.errors > 0 ? `появилось ошибок: ${e.errors}` : `исправлено ошибок: ${-e.errors}`),
    e.sheets.length > 0 && h('span', {title: e.sheets.map(s => s.title).join('\n')}, `Листов к перевыпуску: ${e.sheets.length}`),
    (parts.length > 0 || e.sheets.length > 0 || e.came.length > 0) && h('button', {class: 'lnk', data: {act: 'effect'}}, 'Подробно'),
    total,
  ];
}
