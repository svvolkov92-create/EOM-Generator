// Страница щита: таблица линий как лист Excel, общая правка отмеченных, строка быстрого ввода.
import {COLUMNS} from './cells.js';
import {h, options} from './dom.js';
import {routeText} from './editor.js';
import './quick.js';
import {boardOf, feeders, lengthOf, pathTo, root, state} from './state.js';
import {KINDS, num, PHASES, ROLES, typed} from './words.js';

const input = (path, value, props = {}) =>
  h('input', {class: 'inp n', value: typed(value), data: {key: path, path, kind: 'number'}, inputmode: 'decimal', ...props});

export function board() {
  const b = boardOf(state.board);
  const r = state.result?.boards[b.id];
  const inFloor = b.floors.length > 0;
  return [
    title(b, r),
    r && summary(b, r),
    traits(b),
    state.marked.size > 0 && many(b, r),
    h(
      'div',
      {class: 'grid', data: {scroll: 'lines'}},
      grid(b, r),
      inFloor && floorTable(b),
      !inFloor &&
        h(
          'p',
          {class: 'note'},
          `Стрелки и Enter — по ячейкам, Esc — вернуть прежнее, Ctrl+D — повторить сверху. Блок из Excel вставляется по Ctrl+V, порядок граф: ${COLUMNS.join(', ')}.`,
        ),
    ),
    !inFloor && quickLine(),
  ];
}

function title(b, r) {
  const feeder = feeders().get(b.id);
  const inFloor = b.floors.length > 0;
  const flat = b.role === 'flat';
  const set = state.view.columns;
  return h(
    'div',
    {class: 'ph'},
    h(
      'div',
      {class: 'who'},
      h(
        'div',
        {class: 'crumb'},
        pathTo(b).length > 1 &&
          pathTo(b).map((x, i) => [i ? ' › ' : '', x === b ? x.name : h('button', {class: 'lnk', data: {board: x.id}}, x.name)]),
        feeder && `, ${num(lengthOf(feeder.line), 1)} м`,
        flat && ` — ${flatUse(b)}`,
      ),
      h('input', {class: 'name', value: b.name, data: {key: `name-${b.id}`, rename: b.id}, 'aria-label': 'Имя щита'}),
    ),
    h(
      'div',
      {class: 'r'},
      h(
        'div',
        {class: 'seg', role: 'group', 'aria-label': 'Набор граф'},
        Object.entries(SETS).map(([id, text]) => h('button', {class: set === id && 'on', data: {columns: id}}, text)),
      ),
      h('button', {class: 'btn sm pri', data: {act: 'addLine'}}, inFloor ? '+ Квартира' : '+ Линия'),
      !inFloor && !flat && h('button', {class: 'btn sm', data: {act: 'addBoard'}}, '+ Щит'),
      h('button', {class: 'btn sm', data: {act: 'boardMenu'}, 'aria-haspopup': 'menu', disabled: !r}, 'Ещё ▾'),
    ),
  );
}

const flatUse = b => {
  const count = state.project.boards.reduce(
    (sum, x) => sum + x.lines.filter(l => l.panel_id === b.id).reduce((n, l) => n + l.load.qty, 0) * Math.max(1, x.floors.length),
    0,
  );
  return count
    ? `типовой щит, квартир: ${count}. Расчёт — для самой удалённой.`
    : 'типовой щит. Назначьте его квартирам: линия к квартире → «Квартирный щит».';
};

// --- свойства щита --------------------------------------------------------------------------------------------------

/** От этих свойств зависят проверки, учёт и допустимые токи. В закрытом виде они перечислены одной строкой. */
function traits(b) {
  const at = name => ({key: `@${b.id}/${name}`, path: `@${b.id}/${name}`});
  const flag = (name, text) =>
    h('label', {class: 'tr1'}, h('input', {type: 'checkbox', checked: b[name], data: {...at(name), kind: 'flag'}}), text);
  const own = feeders().has(b.id) && !b.floors.length;
  const brief = [
    b.role !== 'flat' && ROLES[b.role],
    b.role !== 'flat' && (b.grouped === null ? 'кабелей рядом в лотке — не задано' : `кабелей рядом в лотке — ${b.grouped}`),
    b.meter && 'со счётчиком',
    b.tenant && 'встроенное помещение',
    b.enclosure,
  ].filter(Boolean);
  return h(
    'details',
    {class: 'traits', open: state.open.has('traits'), data: {section: 'traits'}},
    h('summary', {}, 'Свойства щита: ', h('span', {}, brief.join(', ') || 'не заданы')),
    h(
      'div',
      {class: 'inside'},
      own &&
        h(
          'label',
          {class: 'tr1'},
          'Назначение',
          h(
            'select',
            {class: 'inp', 'aria-label': 'Назначение', data: {...at('role'), kind: 'choice'}},
            options(Object.entries(ROLES), b.role),
          ),
        ),
      b.role !== 'flat' &&
        h(
          'label',
          {class: 'tr1', title: 'Сколько кабелей этого щита лежит вплотную в лотке или коробе. От этого зависит допустимый ток.'},
          'Кабелей рядом в лотке',
          h('input', {
            class: `inp n ${b.grouped === null ? 'ask' : ''}`,
            value: typed(b.grouped),
            placeholder: 'задайте',
            inputmode: 'numeric',
            'aria-label': 'Кабелей рядом в лотке',
            'data-empty': 'null',
            data: {...at('grouped'), kind: 'number'},
          }),
        ),
      own && flag('meter', 'Счётчик на вводе'),
      own && flag('tenant', 'Встроенное помещение'),
      h(
        'label',
        {class: 'tr1'},
        'Корпус, IP',
        h('input', {
          class: 'inp',
          value: b.enclosure,
          maxlength: 200,
          'aria-label': 'Корпус, IP',
          data: {...at('enclosure'), kind: 'text'},
        }),
      ),
    ),
    h(
      'datalist',
      {id: 'levels'},
      state.project.info.levels.map(x => h('option', {value: x})),
    ),
  );
}

const percent = (current, rated) => `${num((100 * current) / rated, 0)} %`;

function summary(b, r) {
  const feeder = state.result.lines[feeders().get(b.id)?.line.id];
  const value = (text, x) => h('span', {}, `${text} `, h('b', {}, x));
  const top = Math.max(...Object.values(r.worst.phases), 0.001);
  const phases =
    r.phase === 'ABC'
      ? [
          'Фазы ',
          ...Object.entries(r.worst.phases).flatMap(([name, kva]) => [`${name} `, h('i', {width: `${Math.round((kva / top) * 46)}px`})]),
          ` разница ${num(r.worst.skew, 0)} %`,
        ]
      : [b.role === 'flat' ? 'Однофазный' : `Однофазный, фаза ${r.phase}`];
  return h(
    'div',
    {class: 'sum'},
    value('Установлено', `${num(r.worst.installed)} кВт`),
    value('Расчётная', `${num(r.worst.p)} кВт`),
    value('cos φ', num(r.worst.cos)),
    value('Ток', `${num(r.worst.current, 1)} А`),
    b === root()
      ? state.result.inputs.map(i => value(`Ввод ${i.section}`, `${i.breaker}, загрузка ${percent(i.current, i.rated)}`))
      : value('На вводе', r.switch),
    feeder && value('Загрузка автомата линии', percent(r.worst.current, feeder.rated)),
    h('span', {class: 'phs'}, phases),
  );
}

// --- таблица линий --------------------------------------------------------------------------------------------------

const SETS = {input: 'Ввод', result: 'Результат', all: 'Все графы'};

const editor = (line, field, text, why) =>
  h('button', {class: 'cellb', data: {key: `${line.id}/~${field}`, edit: field, line: line.id}, title: why}, text || '—');

/** Графа: набор, заголовок, справа ли числа, ячейка. ctx — {b, r, index, inFloor}, r — расчёт линии. */
const GRAPHS = [
  {
    set: 'input',
    title: 'Вид нагрузки',
    cell: ({l, line, at, inFloor}) =>
      inFloor
        ? 'Квартира'
        : l
          ? h(
              'select',
              {class: 'inp kd', data: {key: at('kind'), setKind: line.id}, 'aria-label': 'Вид нагрузки'},
              options(Object.entries(KINDS), l.kind),
            )
          : h('button', {class: 'lnk', data: {key: at('~board'), board: line.board_id}}, 'Щит, открыть'),
  },
  {
    set: 'input',
    title: 'Кол.',
    right: true,
    cell: ({l, at, inFloor}) => l && (inFloor ? 1 : input(at('load.qty'), l.qty, {'aria-label': 'Количество'})),
  },
  {
    set: 'input',
    title: 'Р\u00a0одного, кВт',
    right: true,
    mark: ({line}) => line.fixed && 'man',
    cell: ({l, line, at, r}) =>
      l && l.kind !== 'flats' && !line.fixed
        ? input(at('load.unit_kw'), l.unit_kw, {'aria-label': 'Мощность одного, кВт'})
        : editor(line, 'load', num(r?.p), line.fixed ? `Задана инженером: ${line.fixed.reason}` : 'Расчётная нагрузка'),
  },
  {
    set: 'input',
    title: 'Фаза',
    cell: ({b, line, at, phase}) =>
      phase && phase !== 'ABC'
        ? b.role === 'flat'
          ? 'L'
          : phase
        : h(
            'select',
            {class: 'inp', data: {key: at('phase'), path: at('phase'), kind: 'choice', k: 'ph'}, 'aria-label': 'Фаза'},
            options(PHASES, line.phase),
          ),
  },
  {
    set: 'input',
    title: 'L, м',
    right: true,
    cell: ({line, at}) =>
      line.route.length === 1
        ? input(at('route.0.length_m'), line.route[0].length_m, {'aria-label': 'Длина, м'})
        : editor(line, 'length', num(lengthOf(line), 1), 'Длина по участкам'),
  },
  {set: 'input', title: 'Прокладка', cell: ({line}) => editor(line, 'route', routeText(line), 'Способ прокладки')},
  {
    set: 'input',
    title: 'Этаж',
    cell: ({line, at}) =>
      h('input', {
        class: 'inp lv',
        value: line.level,
        list: 'levels',
        data: {key: at('level'), path: at('level'), kind: 'text'},
        'aria-label': 'Этаж',
      }),
  },
  {set: 'result', title: 'Рр, кВт', right: true, cell: ({r}) => num(r?.p)},
  {set: 'result', title: 'Iр, А', right: true, cell: ({r}) => num(r?.current, 1)},
  {
    set: 'result',
    title: 'Аппарат',
    mark: ({line}) => line.device_a && 'man',
    cell: ({line, r}) => r && editor(line, 'device', `${r.device}${r.extras ? `, ${r.extras}` : ''}`, 'Выбрать автомат'),
  },
  {
    set: 'result',
    title: 'Кабель',
    mark: ({line, r}) => (r?.conditions.some(c => !c.ok) ? 'bad' : (line.cable_mm2 || line.brand) && 'man'),
    cell: ({line, r}) => r && editor(line, 'cable', r.cable, 'Выбрать кабель'),
  },
  {set: 'result', title: 'ΔU, %', right: true, cell: ({r}) => num(r?.drop)},
  {set: 'result', title: 'Iк1, А', right: true, cell: ({r}) => num(r?.ik1, 0)},
  {
    set: 'result',
    title: 'Запас, %',
    right: true,
    mark: ({r}) => r && (r.tight.margin < 0 ? 'bad' : r.tight.margin < 10 && 'near'),
    cell: ({r}) => r && h('span', {title: `Самое жёсткое условие: ${r.tight.title}`}, num(r.tight.margin, 0)),
  },
];

function grid(b, r) {
  const set = state.view.columns;
  const graphs = GRAPHS.filter(g => set === 'all' || g.set === set);
  const inFloor = b.floors.length > 0;
  const every = b.lines.length > 0 && b.lines.every(l => state.marked.has(l.id));
  const all = h('input', {
    type: 'checkbox',
    checked: every,
    indeterminate: !every && state.marked.size > 0,
    'aria-label': 'Отметить все линии',
    data: {key: 'mark-all', markAll: '1'},
  });
  return h(
    'table',
    {class: 'lines'},
    h(
      'thead',
      {},
      h(
        'tr',
        {},
        h('th', {class: 'c0'}, h('span', {}, all, '№')),
        h('th', {class: 'c1'}, 'Потребитель'),
        graphs.map(g => h('th', {class: g.right && 'n'}, g.title)),
        h('th'),
      ),
    ),
    h(
      'tbody',
      {},
      b.lines.map((line, index) => lineRow({b, line, index, inFloor, phase: r?.phase, l: line.load}, graphs)),
      !inFloor && b.lines.length < 200 && freshRow(graphs.length),
    ),
  );
}

function lineRow(place, graphs) {
  const {line, index} = place;
  const at = field => `${line.id}/${field}`;
  const ctx = {...place, at, r: state.result?.lines[line.id]};
  const marked = state.marked.has(line.id);
  return h(
    'tr',
    {class: `${state.line === line.id ? 'sel' : ''} ${marked ? 'marked' : ''}`, data: {pick: line.id, menu: line.id}},
    h(
      'td',
      {class: 'c0'},
      h(
        'label',
        {},
        h('input', {
          type: 'checkbox',
          checked: marked,
          'aria-label': `Отметить линию ${index + 1}`,
          data: {key: at('~mark'), mark: line.id},
        }),
        index + 1,
      ),
    ),
    h(
      'td',
      {class: 'c1'},
      h('input', {
        class: 'inp nm',
        value: line.name,
        title: line.name,
        data: {key: at('name'), path: at('name'), kind: 'text'},
        'aria-label': 'Потребитель',
      }),
    ),
    graphs.map(g => h('td', {class: [g.right && 'n', g.mark?.(ctx)].filter(Boolean).join(' ')}, g.cell(ctx))),
    h(
      'td',
      {class: 'ends'},
      line.load && h('button', {class: 'ic', data: {copy: line.id}, title: 'Повторить линию', 'aria-label': 'Повторить линию'}, '⧉'),
      line.load && h('button', {class: 'ic', data: {remove: line.id}, title: 'Удалить линию', 'aria-label': 'Удалить линию'}, '✕'),
      h('button', {class: 'ic', data: {more: line.id}, title: 'Меню, то же по правой кнопке', 'aria-label': 'Меню'}, '⋯'),
    ),
  );
}

/** Пустая строка: первая же буква превращает её в линию. */
const freshRow = width =>
  h(
    'tr',
    {class: 'fresh'},
    h('td', {class: 'c0'}),
    h(
      'td',
      {class: 'c1'},
      h('input', {
        class: 'inp nm',
        placeholder: 'Новая линия: начните печатать',
        'aria-label': 'Новая линия',
        data: {key: 'fresh', fresh: '1'},
      }),
    ),
    h('td', {colSpan: width + 1}),
  );

// --- общая правка ---------------------------------------------------------------------------------------------------

function many(b, r) {
  const value = state.many;
  const field = (name, text, control) => h('label', {}, text, control);
  const props = (name, text) => ({class: 'inp', 'aria-label': `${text} для отмеченных`, data: {key: `many-${name}`, many: name}});
  const list = (name, text, pairs) =>
    field(name, text, h('select', props(name, text), options([['', 'не менять'], ...pairs], value[name])));
  const text = (name, title, extra) =>
    field(name, title, h('input', {...props(name, title), value: value[name], placeholder: 'не менять', ...extra}));
  return h(
    'div',
    {class: 'many', role: 'group', 'aria-label': 'Правка отмеченных линий'},
    h('b', {}, `Отмечено: ${state.marked.size}`),
    r?.phase === 'ABC' && list('phase', 'Фаза', [...PHASES, ['turn', 'по очереди A, B, C']]),
    text('length', 'Длина, м', {inputmode: 'decimal', class: 'inp n'}),
    list(
      'way',
      'Прокладка',
      state.catalog.ways.map(w => [w.id, w.title]),
    ),
    text('level', 'Этаж', {list: 'levels'}),
    h('button', {class: 'btn sm pri', data: {act: 'applyMany'}}, 'Применить'),
    h('button', {class: 'btn sm', data: {act: 'removeMany'}}, 'Удалить'),
    h('button', {class: 'btn sm', data: {act: 'unmark'}}, 'Снять отметки'),
  );
}

// --- линия одной строкой --------------------------------------------------------------------------------------------

const quickLine = () =>
  h(
    'form',
    {class: 'quick', data: {quick: '1'}},
    h('input', {
      class: 'inp',
      'aria-label': 'Линия одной строкой',
      placeholder: 'Линия одной строкой: Розетки кухни 5×0,2 В 25 м',
      autocomplete: 'off',
      value: state.quick,
      data: {key: 'quick'},
    }),
    h('button', {class: 'btn sm pri'}, 'Добавить'),
    h('span', {class: 'said', id: 'said', role: 'status'}),
  );

// --- этажные щиты ---------------------------------------------------------------------------------------------------

/** Одинаковые щиты стояка: имя, высота от нижнего щита и номера квартир. */
function floorTable(b) {
  const cell = (i, name, value, title, kind = 'number') => {
    const path = `@${b.id}/floors.${i}.${name}`;
    return h('input', {
      class: kind === 'text' ? 'inp nm' : 'inp n',
      value: typed(value),
      data: {key: path, path, kind},
      'aria-label': title,
    });
  };
  return h(
    'div',
    {class: 'card'},
    h('h2', {}, `Этажные щиты стояка: ${b.floors.length}`),
    h(
      'table',
      {},
      h(
        'thead',
        {},
        h(
          'tr',
          {},
          h('th', {}, 'Щит'),
          ['Этаж', 'От нижнего щита, м', 'Первая квартира', 'Последняя'].map(t => h('th', {class: 'n'}, t)),
        ),
      ),
      h(
        'tbody',
        {},
        b.floors.map((f, i) =>
          h(
            'tr',
            {},
            h('td', {}, cell(i, 'name', f.name, 'Обозначение щита', 'text')),
            h('td', {class: 'n'}, f.number),
            h('td', {class: 'n'}, cell(i, 'offset_m', f.offset_m, 'От нижнего щита, м')),
            h('td', {class: 'n'}, cell(i, 'first_flat', f.first_flat, 'Номер первой квартиры')),
            h('td', {class: 'n'}, b.lines.length ? f.first_flat + b.lines.length - 1 : '—'),
          ),
        ),
      ),
    ),
  );
}
