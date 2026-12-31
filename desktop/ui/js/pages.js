// Страницы: что инженер вводит и что получает.
import {selectedBoard} from './actions.js';
import {h, options} from './dom.js';
import {routeText} from './editor.js';
import {COLUMNS} from './cells.js';
import {comparisonIsOld, seriesText} from './exchange.js';
import {below, boardOf, errors, feeders, lengthOf, lineOf, pathTo, root, state} from './state.js';
import {BONDS, BURN, KINDS, MODES, num, PHASES, ROLES, typed} from './words.js';

const input = (path, value, props = {}) =>
  h('input', {class: 'inp', value: typed(value), data: {key: path, path, kind: 'number'}, inputmode: 'decimal', ...props});
const textInput = (path, value, label) => h('input', {class: 'inp', value, data: {key: path, path, kind: 'text'}, 'aria-label': label});

export const issuesOf = id => state.result?.issues.filter(i => i.board === id) ?? [];

export function badge(issues) {
  const bad = issues.filter(i => i.level === 'error').length;
  if (bad) return h('span', {class: 'b e', title: 'Ошибки'}, bad);
  return issues.length ? h('span', {class: 'b w', title: 'Предупреждения'}, issues.length) : null;
}

const heading = (title, text, ...buttons) =>
  h('div', {class: 'ph'}, h('h1', {}, title), text && h('p', {}, text), h('div', {class: 'r'}, buttons));

const table = (columns, rows, props = {class: 'ro'}) =>
  h(
    'div',
    {class: 'card'},
    h(
      'table',
      props,
      h(
        'thead',
        {},
        h(
          'tr',
          {},
          columns.map(([title, right]) => h('th', {class: right && 'n'}, title)),
        ),
      ),
      h('tbody', {}, rows),
    ),
  );

// --- дерево ---------------------------------------------------------------------------------------------------------

function tree() {
  const boards = Object.values(state.result?.boards ?? {});
  const depth = Math.max(0, ...boards.map(b => b.depth)) + 1;
  return [
    heading(
      'Структура объекта',
      `Щитов ${state.project.boards.filter(b => b.role !== 'flat').length}, ступеней ${depth}`,
      h(
        'div',
        {class: 'seg'},
        h('button', {class: state.consumers && 'on', data: {consumers: '1'}}, 'С потребителями'),
        h('button', {class: !state.consumers && 'on', data: {consumers: ''}}, 'Только щиты'),
      ),
      h('button', {class: 'btn sm', data: {act: 'fold'}}, state.folded.size ? 'Развернуть всё' : 'Свернуть всё'),
      h('button', {class: 'btn sm', data: {act: 'autoSelect'}}, 'Подобрать кабели и автоматы…'),
      h('button', {class: 'btn sm', data: {act: 'importLoads'}}, 'Нагрузки из Excel…'),
      h('button', {class: 'btn sm', data: {act: 'floors'}}, 'Этажные щиты…'),
      h('button', {class: 'btn sm pri', data: {act: 'addBoard'}}, `Добавить щит в ${boardOf(selectedBoard()).name}`),
    ),
    table(
      [
        ['Щит или потребитель'],
        ['Аппарат'],
        ['Кабель'],
        ['L, м', 1],
        ['Рр, кВт', 1],
        ['Iр, А', 1],
        ['ΔU от ВРУ, %', 1],
        ['Iк1, А', 1],
        [''],
      ],
      treeRows(root(), null, 0),
      {class: 'tr'},
    ),
    h(
      'p',
      {class: 'note'},
      'Перетащите щит на другой щит или на секцию — в таблице, в списке слева или прямо на схеме. Правая кнопка мыши — меню, двойной щелчок — вход в щит.',
    ),
  ];
}

const guides = depth => Array.from({length: depth}, () => h('i', {class: 'gd'}));

function cells(line) {
  const r = line && state.result?.lines[line.id];
  if (!r) return Array.from({length: 8}, () => h('td', {}, ''));
  const right = value => h('td', {class: 'n'}, value);
  return [
    h('td', {class: line.device_a && 'man'}, r.device),
    h('td', {class: (line.cable_mm2 || line.brand) && 'man'}, r.cable),
    right(num(lengthOf(line), 1)),
    right(num(r.p)),
    right(num(r.current, 1)),
    right(num(r.drop)),
    right(num(r.ik1, 0)),
    more(line.id),
  ];
}

const more = id =>
  h('td', {}, h('button', {class: 'ic', data: {more: id}, title: 'Меню, то же по правой кнопке', 'aria-label': 'Меню'}, '⋯'));

function treeRows(board, feeder, depth) {
  const folded = state.folded.has(board.id);
  const id = feeder?.id ?? '';
  const own = folded ? below(board).flatMap(b => issuesOf(b.id)) : issuesOf(board.id);
  const row = h(
    'tr',
    {
      class: `bd ${(state.line ?? '') === id ? 'sel' : ''}`,
      draggable: Boolean(feeder),
      data: {pick: id, drop: board.id, menu: id, ...(feeder && {drag: id})},
    },
    h(
      'td',
      {},
      h(
        'div',
        {class: 'el'},
        guides(depth),
        h(
          'button',
          {class: 'tg', data: {fold: board.id}, 'aria-label': `${folded ? 'Развернуть' : 'Свернуть'} ${board.name}`},
          board.lines.length ? (folded ? '▸' : '▾') : '',
        ),
        h('b', {}, board.name),
        '\u00a0',
        badge(own),
      ),
    ),
    feeder ? cells(feeder) : inputCells(),
  );
  if (folded) return [row];
  const rows = line => {
    if (line.board_id) return treeRows(boardOf(line.board_id), line, depth + 1);
    if (!state.consumers) return [];
    const name = h(
      'td',
      {},
      h('div', {class: 'el'}, guides(depth + 1), h('span', {class: 'tg'}), line.name, line.load.reserve ? '\u00a0(резерв)' : ''),
    );
    return [
      h(
        'tr',
        {class: state.line === line.id && 'sel', draggable: true, data: {pick: line.id, drag: line.id, menu: line.id}},
        name,
        cells(line),
      ),
    ];
  };
  if (board !== root() || new Set(board.lines.map(l => l.section)).size < 2) return [row, ...board.lines.flatMap(rows)];
  return [
    row,
    ...[1, 2].flatMap(n => [
      h(
        'tr',
        {class: 'secrow', data: {drop: board.id, section: n}},
        h('td', {colSpan: 9}, h('div', {class: 'el'}, guides(1), h('span', {class: 'tg'}), `Секция ${n}`)),
      ),
      ...board.lines.filter(l => l.section === n).flatMap(rows),
    ]),
  ];
}

function inputCells() {
  const r = state.result?.boards[root().id];
  const right = value => h('td', {class: 'n'}, value);
  if (!r) return cells(null);
  return [
    h('td', {}, state.result.inputs.map(i => i.breaker).join('; ')),
    h('td', {}, '—'),
    right('—'),
    right(num(r.worst.p)),
    right(num(r.worst.current, 1)),
    right('0'),
    right(num(r.ik1_ka * 1000, 0)),
    more(''),
  ];
}

// --- щит ------------------------------------------------------------------------------------------------------------

function board() {
  const b = boardOf(state.board);
  const feeder = feeders().get(b.id);
  const r = state.result?.boards[b.id];
  const chain = pathTo(b);
  const inFloor = b.floors.length > 0;
  const flat = b.role === 'flat';
  return [
    h(
      'div',
      {class: 'ph'},
      h(
        'div',
        {class: 'crumb'},
        chain.map((x, i) => [i ? ' › ' : '', x === b ? x.name : h('button', {class: 'lnk', data: {board: x.id}}, x.name)]),
      ),
      h('input', {class: 'name', value: b.name, data: {key: `name-${b.id}`, rename: b.id}, 'aria-label': 'Имя щита'}),
      h(
        'p',
        {},
        feeder
          ? `Питание от ${feeder.board.name}, ${num(lengthOf(feeder.line), 1)} м`
          : flat
            ? flatUse(b)
            : 'Вводно-распределительное устройство',
      ),
      h(
        'div',
        {class: 'r'},
        h('button', {class: 'btn sm pri', data: {act: 'addLine'}}, inFloor ? 'Добавить квартиру' : 'Добавить линию'),
        !inFloor && !flat && h('button', {class: 'btn sm', data: {act: 'addBoard'}}, 'Добавить щит'),
        !inFloor && !flat && h('button', {class: 'btn sm', data: {act: 'floors'}}, 'Этажные щиты…'),
        h('button', {class: 'btn sm', data: {act: 'autoSelect'}}, 'Подобрать кабели и автоматы…'),
        !inFloor && h('button', {class: 'btn sm', data: {act: 'balance'}, disabled: r?.phase !== 'ABC'}, 'Разложить по фазам'),
        (feeder || flat) && h('button', {class: 'btn sm', data: {act: 'removeBoard'}}, 'Удалить щит'),
      ),
    ),
    r && summary(b, r),
    traits(b),
    table(
      [
        ['№', 1],
        ['Потребитель'],
        ['Вид нагрузки'],
        ['Кол.', 1],
        ['Р одного, кВт', 1],
        ['Фаза'],
        ['L, м', 1],
        ['Прокладка'],
        ['Этаж'],
        ['Iр, А', 1],
        ['Аппарат'],
        ['Кабель'],
        ['ΔU, %', 1],
        ['Iк1, А', 1],
        [''],
      ],
      b.lines.length ? b.lines.map((line, i) => lineRow(line, i, r)) : h('tr', {}, h('td', {colSpan: 15}, 'Линий пока нет.')),
      {},
    ),
    !inFloor &&
      h(
        'p',
        {class: 'note'},
        `Блок ячеек из Excel вставляется в таблицу по Ctrl+V. Порядок граф: ${COLUMNS.join(', ')}. Ctrl+D — повторить значение сверху.`,
      ),
    inFloor && floorTable(b),
  ];
}

const flatUse = b => {
  const count = state.project.boards.reduce(
    (sum, x) => sum + x.lines.filter(l => l.panel_id === b.id).reduce((n, l) => n + l.load.qty, 0) * Math.max(1, x.floors.length),
    0,
  );
  return count
    ? `Типовой щит, квартир: ${count}. Расчёт — для самой удалённой.`
    : 'Типовой щит. Назначьте его квартирам: линия к квартире → «Квартирный щит».';
};

/** Свойства щита: от них зависят проверки, учёт и допустимые токи. */
function traits(b) {
  const at = name => ({key: `@${b.id}/${name}`, path: `@${b.id}/${name}`});
  const flag = (name, title) =>
    h('label', {class: 'tr1'}, h('input', {type: 'checkbox', checked: b[name], data: {...at(name), kind: 'flag'}}), title);
  const own = feeders().has(b.id) && !b.floors.length;
  return h(
    'div',
    {class: 'sum traits'},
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
      h('input', {class: 'inp', value: b.enclosure, maxlength: 200, 'aria-label': 'Корпус, IP', data: {...at('enclosure'), kind: 'text'}}),
    ),
    levelList(),
  );
}

const levelList = () =>
  h(
    'datalist',
    {id: 'levels'},
    state.project.info.levels.map(x => h('option', {value: x})),
  );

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

const percent = (current, rated) => `${num((100 * current) / rated, 0)} %`;

function summary(b, r) {
  const feeder = state.result.lines[feeders().get(b.id)?.line.id];
  const value = (title, text) => h('span', {}, `${title} `, h('b', {}, text));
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

function lineRow(line, index, boardResult) {
  const r = state.result?.lines[line.id];
  const l = line.load;
  const at = field => `${line.id}/${field}`;
  const inFloor = boardOf(state.board).floors.length > 0;
  const edit = (field, text, title) => h('button', {class: 'cellb', data: {edit: field, line: line.id}, title}, text || '—');
  const bad = r?.conditions.some(c => !c.ok);
  const fixed = boardResult && boardResult.phase !== 'ABC';
  return h(
    'tr',
    {class: state.line === line.id && 'sel', data: {pick: line.id, menu: line.id}},
    h('td', {class: 'n'}, index + 1),
    h(
      'td',
      {},
      h('input', {class: 'inp nm', value: line.name, data: {key: at('name'), path: at('name'), kind: 'text'}, 'aria-label': 'Потребитель'}),
    ),
    h(
      'td',
      {},
      inFloor
        ? 'Квартира'
        : l
          ? h(
              'select',
              {class: 'inp kd', data: {key: at('kind'), setKind: line.id}, 'aria-label': 'Вид нагрузки'},
              options(Object.entries(KINDS), l.kind),
            )
          : h('button', {class: 'lnk', data: {board: line.board_id}}, 'Щит, открыть'),
    ),
    h('td', {class: 'n'}, l && (inFloor ? 1 : input(at('load.qty'), l.qty, {class: 'inp n', 'aria-label': 'Количество'}))),
    h(
      'td',
      {class: `n ${line.fixed ? 'man' : ''}`},
      l && l.kind !== 'flats' && !line.fixed
        ? input(at('load.unit_kw'), l.unit_kw, {class: 'inp n', 'aria-label': 'Мощность одного, кВт'})
        : edit('load', num(r?.p), line.fixed ? `Задана инженером: ${line.fixed.reason}` : 'Расчётная нагрузка'),
    ),
    h(
      'td',
      {},
      fixed
        ? boardOf(state.board).role === 'flat'
          ? 'L'
          : boardResult.phase
        : h(
            'select',
            {class: 'inp', data: {key: at('phase'), path: at('phase'), kind: 'choice', k: 'ph'}, 'aria-label': 'Фаза'},
            options(PHASES, line.phase),
          ),
    ),
    h(
      'td',
      {class: 'n'},
      line.route.length === 1
        ? input(at('route.0.length_m'), line.route[0].length_m, {class: 'inp n', 'aria-label': 'Длина, м'})
        : edit('route', num(lengthOf(line), 1), 'Длина по участкам'),
    ),
    h('td', {}, edit('route', routeText(line), 'Способ прокладки')),
    h(
      'td',
      {},
      h('input', {
        class: 'inp lv',
        value: line.level,
        list: 'levels',
        data: {key: at('level'), path: at('level'), kind: 'text'},
        'aria-label': 'Этаж',
      }),
    ),
    h('td', {class: 'n'}, num(r?.current, 1)),
    h('td', {class: line.device_a && 'man'}, r && edit('device', `${r.device}${r.extras ? `, ${r.extras}` : ''}`, 'Выбрать автомат')),
    h('td', {class: bad ? 'bad' : (line.cable_mm2 || line.brand) && 'man'}, r && edit('cable', r.cable, 'Выбрать кабель')),
    h('td', {class: 'n'}, num(r?.drop)),
    h('td', {class: 'n'}, num(r?.ik1, 0)),
    h(
      'td',
      {},
      l && h('button', {class: 'ic', data: {copy: line.id}, title: 'Повторить линию', 'aria-label': 'Повторить линию'}, '⧉'),
      l && h('button', {class: 'ic', data: {remove: line.id}, title: 'Удалить линию', 'aria-label': 'Удалить линию'}, '✕'),
      h('button', {class: 'ic', data: {more: line.id}, title: 'Меню, то же по правой кнопке', 'aria-label': 'Меню'}, '⋯'),
    ),
  );
}

// --- исходные данные ------------------------------------------------------------------------------------------------

const field = (title, control, note, assumed) =>
  h('div', {class: 'f'}, h('label', {}, title, assumed && h('span', {class: 'as'}, 'допущение')), control, note && h('small', {}, note));

function project() {
  const {info, source, settings: s} = state.project;
  const text = (key, title) => field(title, textInput(`info.${key}`, info[key], title));
  const number = (key, title, note, assumed) => field(title, input(`settings.${key}`, s[key], {'aria-label': title}), note, assumed);
  const section = (key, title) =>
    field(
      title,
      h(
        'select',
        {class: 'inp', 'aria-label': title, data: {key: `settings.${key}`, path: `settings.${key}`, kind: 'integer'}},
        options(
          state.catalog.sections.filter(x => x <= 10).map(x => [x, num(x)]),
          s[key],
        ),
      ),
    );
  return [
    heading('Исходные данные'),
    h(
      'div',
      {class: 'g2'},
      h(
        'div',
        {class: 'card'},
        h('h2', {}, 'Объект'),
        text('name', 'Наименование'),
        text('code', 'Шифр'),
        field(
          'Стадия',
          h(
            'select',
            {class: 'inp', data: {key: 'stage', path: 'info.stage', kind: 'choice'}},
            options(
              [
                ['Р', 'Р'],
                ['П', 'П'],
              ],
              info.stage,
            ),
          ),
        ),
        field('Этажей', input('info.floors', info.floors), 'От этажности зависит Кс лифтов, табл. 7.4.'),
        field(
          'Этажи и отметки снизу вверх',
          h(
            'textarea',
            {class: 'inp', rows: 5, 'aria-label': 'Этажи и отметки', data: {key: 'levels', path: 'info.levels', kind: 'lines'}},
            info.levels.join('\n'),
          ),
          'По одному в строке. На схемах щитов появятся строки этажей.',
        ),
        field('Разрешённая мощность по ТУ, кВт', input('info.allowed_kw', info.allowed_kw, {'data-empty': 'null'})),
        text('company', 'Организация'),
        text('author', 'Разработал'),
        text('checker', 'Проверил'),
        text('chief', 'ГИП'),
      ),
      sourceCard(source),
      h(
        'div',
        {class: 'card'},
        h('h2', {}, 'Нагрузки'),
        number('k_flats', 'kп.к для региона', 'СП 256, табл. 7.5а. Для расчёта дома от 6 квартир. 1 — в запас.'),
        field(
          'Откуда взят kп.к',
          textInput('settings.k_flats_origin', s.k_flats_origin, 'Источник'),
          'Пока поле пустое, программа показывает допущение.',
        ),
        number('k_power', 'Коэффициент при силовой нагрузке', 'Формула (6) СП 256: 0,9.'),
        number('u_line', 'Линейное напряжение, В'),
        number('u_phase', 'Фазное напряжение, В'),
      ),
      h(
        'div',
        {class: 'card'},
        h('h2', {}, 'Сети'),
        number('feeder_du', 'Потери на питающие линии, %', 'Делятся поровну между ступенями щитов.', true),
        number('flat_du', 'Запас потерь на сети квартир, %', 'Вычитается из предела 4 % для стояков.', true),
        number('hot_c', 'Температура жилы, °C', 'Для потерь напряжения и наименьших токов КЗ.', true),
        number('arc_mohm', 'Сопротивление дуги, мОм', 'Для наименьших токов КЗ.', true),
        number('contact_mohm', 'Переходные контакты, мОм', null, true),
        number('step', 'Ступень номиналов между щитами', 'Порядок по перегрузке. Селективность при КЗ — ниже.', true),
        field(
          'Подбирать с селективностью при КЗ',
          h('input', {
            type: 'checkbox',
            checked: s.selective,
            'aria-label': 'Подбирать с селективностью при КЗ',
            data: {key: 'selective', path: 'settings.selective', kind: 'flag'},
          }),
          'Питающие автоматы станут крупнее, вместе с ними — кабели.',
        ),
        field(
          'Невозгорание кабеля проверять',
          h(
            'select',
            {
              class: 'inp',
              'aria-label': 'Невозгорание кабеля проверять',
              data: {key: 'burn_by', path: 'settings.burn_by', kind: 'choice'},
            },
            options(Object.entries(BURN), s.burn_by),
          ),
          'Ц-02-98(Э): свой автомат отказал, КЗ отключает питающий.',
        ),
        field(
          'УЗДП на групповых линиях',
          h('input', {type: 'checkbox', checked: s.arc_protection, data: {key: 'arc', path: 'settings.arc_protection', kind: 'flag'}}),
          'СП 256, п. 10.14.',
        ),
      ),
      h(
        'div',
        {class: 'card'},
        h('h2', {}, 'Принято в отделе'),
        section('light_mm2', 'Освещение не тоньше, мм²'),
        section('socket_mm2', 'Розетки не тоньше, мм²'),
        number('cable_spare', 'Запас кабеля и труб, %'),
        number('spare_slots', 'Резервные места в щитах, %'),
        number('pipe_step_m', 'Шаг крепления труб, м'),
        field(
          'Марки и серии автоматов',
          h('button', {class: 'btn sm', data: {act: 'autoSelect'}}, 'Выбрать…'),
          'Для ВРУ и для остальных щитов — отдельно.',
        ),
        field(
          'Для новых проектов',
          h('button', {class: 'btn sm', data: {act: 'saveOffice'}}, 'Сохранить как настройки отдела'),
          'Вместе с марками, сериями, каталогом, организацией и подписями. Хранятся на этом компьютере.',
        ),
      ),
    ),
    ownCatalog(),
  ];
}

/** Серии других изготовителей, загруженные из Excel. */
function ownCatalog() {
  const {catalog} = state.project;
  return h(
    'div',
    {class: 'card below'},
    h('h2', {}, 'Каталог аппаратов отдела'),
    catalog.length > 0 &&
      h(
        'table',
        {class: 'ro wide'},
        h(
          'thead',
          {},
          h(
            'tr',
            {},
            ['Серия', 'Изготовитель', 'Что это', 'Источник', ''].map(t => h('th', {}, t)),
          ),
        ),
        h(
          'tbody',
          {},
          catalog.map(s =>
            h(
              'tr',
              {},
              h('td', {}, s.name),
              h('td', {}, s.maker),
              h('td', {class: 'w'}, seriesText(s)),
              h('td', {class: s.source ? 'w' : 'w bad'}, s.source || 'не указан'),
              h(
                'td',
                {class: 'n'},
                h('button', {class: 'ic', data: {removeSeries: s.name}, title: 'Убрать серию', 'aria-label': `Убрать ${s.name}`}, '✕'),
              ),
            ),
          ),
        ),
      ),
    h(
      'p',
      {class: 'note in'},
      'В программе есть серии IEK. Аппараты других изготовителей загружаются из Excel: заполните шаблон по каталогу завода.',
    ),
    h(
      'div',
      {class: 'da'},
      h('button', {class: 'btn sm', data: {act: 'catalogTemplate'}}, 'Записать шаблон…'),
      h('button', {class: 'btn sm', data: {act: 'loadCatalog'}}, 'Загрузить из Excel…'),
    ),
  );
}

// --- уравнивание потенциалов ----------------------------------------------------------------------------------------

function bonds() {
  const {bonds: list, supply_pe_mm2: own} = state.project;
  const found = state.result?.bonds;
  const cell = (i, name, value, title, props = {}) => {
    const path = `bonds.${i}.${name}`;
    return h('input', {class: 'inp', value: typed(value), 'aria-label': title, data: {key: path, path, kind: 'text'}, ...props});
  };
  const rows = list.map((b, i) =>
    h(
      'tr',
      {},
      h('td', {class: 'n'}, i + 1),
      h('td', {}, cell(i, 'name', b.name, 'Что присоединяется', {class: 'inp nm'})),
      h(
        'td',
        {},
        h(
          'select',
          {class: 'inp kd', 'aria-label': 'Система', data: {key: `bonds.${i}.kind`, path: `bonds.${i}.kind`, kind: 'choice'}},
          options(Object.entries(BONDS), b.kind),
        ),
      ),
      h('td', {}, cell(i, 'conductor', b.conductor, 'Проводник', {class: 'inp nm', placeholder: found?.conductors[i] ?? ''})),
      h(
        'td',
        {class: 'n'},
        cell(i, 'length_m', b.length_m, 'Длина, м', {
          class: 'inp n',
          inputmode: 'decimal',
          data: {key: `bonds.${i}.length_m`, path: `bonds.${i}.length_m`, kind: 'number'},
        }),
      ),
      h('td', {}, h('button', {class: 'ic', data: {removeBond: i}, title: 'Удалить строку', 'aria-label': 'Удалить строку'}, '✕')),
    ),
  );
  const section = h(
    'select',
    {class: 'inp', 'aria-label': 'PE вводного кабеля', data: {key: 'supply', path: 'supply_pe_mm2', kind: 'size'}},
    options([['', 'не задано'], ...state.catalog.sections.map(x => [x, num(x)])], own),
  );
  return [
    heading(
      'Уравнивание потенциалов',
      null,
      h('button', {class: 'btn sm', data: {act: 'usualBonds'}}, 'Обычный набор для жилого дома'),
      h('button', {class: 'btn sm pri', data: {act: 'addBond'}}, 'Добавить строку'),
    ),
    h(
      'div',
      {class: 'sum traits'},
      h('label', {class: 'tr1'}, 'PE вводного кабеля, мм²', section),
      found &&
        h(
          'span',
          {},
          'Наибольший PE ',
          h('b', {}, `${num(found.pe_mm2)} мм²`),
          found.assumed ? ' — допущение: взят по отходящим линиям' : '',
        ),
    ),
    table(
      [['№', 1], ['Что присоединяется'], ['Система'], ['Проводник'], ['Длина, м', 1], ['']],
      rows.length ? rows : h('tr', {}, h('td', {colSpan: 6}, 'Пусто: листов с этой схемой в комплекте не будет.')),
      {},
    ),
    h(
      'p',
      {class: 'note'},
      'Проводник пустой — сечение считает программа: половина наибольшего PE, от 6 до 25 мм² меди; в ванной 4 мм². Длина нужна только для спецификации.',
    ),
  ];
}

// --- сравнение версий -----------------------------------------------------------------------------------------------

function comparison() {
  const found = state.compare;
  const pick = h('button', {class: 'btn sm pri', data: {act: 'openCompareFile'}}, found ? 'Другой файл…' : 'Выбрать прежний файл…');
  if (!found) {
    return [
      heading('Сравнение версий', null, pick),
      h(
        'p',
        {class: 'note'},
        'Выберите сохранённый раньше файл .eom. Программа покажет, что изменилось с тех пор и какие листы перевыпустить.',
      ),
    ];
  }
  const file = found.path.split(/[\\/]/).at(-1);
  return [
    heading(
      'Сравнение версий',
      `Прежняя версия: ${file}`,
      comparisonIsOld() && h('button', {class: 'btn sm', data: {act: 'compareAgain'}}, 'Обновить'),
      h('button', {class: 'btn sm', data: {act: 'saveComparison'}}, 'Записать в Excel…'),
      pick,
    ),
    comparisonIsOld() && h('p', {class: 'note bad'}, 'После сравнения проект изменился. Нажмите «Обновить».'),
    h(
      'div',
      {class: 'sum'},
      h('span', {}, 'Изменений ', h('b', {}, found.rows.length)),
      h('span', {}, 'Листов к перевыпуску ', h('b', {}, found.sheets.length)),
    ),
    found.sheets.length > 0 &&
      table(
        [['Лист', 1], ['Наименование'], ['Что с ним']],
        found.sheets.map(s => h('tr', {}, h('td', {class: 'n'}, s.number ?? '—'), h('td', {class: 'w'}, s.title), h('td', {}, s.kind))),
      ),
    table(
      found.columns.map(c => [c]),
      found.rows.length
        ? found.rows.map(r =>
            h(
              'tr',
              {},
              r.map(v => h('td', {class: 'w'}, v)),
            ),
          )
        : h('tr', {}, h('td', {colSpan: 5}, 'Различий нет.')),
      {class: 'ro wide'},
    ),
  ];
}

function sourceCard(source) {
  const number = (key, title, props) => field(title, input(`source.${key}`, source[key], {'aria-label': title, ...props}));
  const known = source.kind === 'known';
  return h(
    'div',
    {class: 'card'},
    h('h2', {}, 'Питающая сеть'),
    field(
      'Что известно',
      h(
        'select',
        {class: 'inp', data: {key: 'source', source: '1'}},
        options(
          [
            ['known', 'токи КЗ на вводе'],
            ['transformer', 'трансформатор и кабель'],
          ],
          source.kind,
        ),
      ),
    ),
    known
      ? [
          number('ik3_ka', 'Трёхфазный ток КЗ, кА'),
          number('ik1_ka', 'Однофазный ток КЗ, кА'),
          field('Источник', textInput('source.origin', source.origin, 'Источник'), 'Письмо сетевой организации, ТУ или расчёт.'),
        ]
      : [
          number('power_kva', 'Мощность трансформатора, кВА'),
          number('uk_percent', 'Напряжение КЗ, %'),
          number('loss_kw', 'Потери КЗ, кВт'),
          number('cable_m', 'Кабель до ВРУ, м'),
          number('cable_mm2', 'Сечение, мм²'),
          number('cable_parallel', 'Кабелей параллельно'),
        ],
  );
}

// --- результаты -----------------------------------------------------------------------------------------------------

function loads() {
  const list = state.result.order.map(id => {
    const r = state.result.boards[id];
    return h(
      'div',
      {class: 'card'},
      h(
        'h2',
        {},
        pathTo(boardOf(id))
          .map(b => b.name)
          .join(' › '),
      ),
      Object.entries(r.demands).map(([mode, d]) => [
        h(
          'table',
          {class: 'ro'},
          h(
            'thead',
            {},
            h(
              'tr',
              {},
              [[MODES[mode]], ['Кол.', 1], ['Ру, кВт', 1], ['Кс', 1], ['Рр, кВт', 1], ['Qр, квар', 1], ['Источник']].map(([t, n]) =>
                h('th', {class: n && 'n'}, t),
              ),
            ),
          ),
          h(
            'tbody',
            {},
            d.rows.map(x =>
              h(
                'tr',
                {},
                h('td', {}, x.title),
                [num(x.qty, 0), num(x.installed), num(x.k, 3), num(x.p), num(x.q)].map(v => h('td', {class: 'n'}, v)),
                h('td', {class: 'w'}, x.source),
              ),
            ),
          ),
        ),
        h(
          'ul',
          {class: 'steps'},
          d.steps.map(s =>
            h(
              'li',
              {},
              `${s.title}: ${s.formula} = ${s.substitution} = `,
              h('b', {}, `${num(s.value)} ${s.unit}`),
              s.source ? ` · ${s.source}` : '',
            ),
          ),
          d.idle > 0 && h('li', {}, `Не учтено ${num(d.idle)} кВт: резерв, уборочные и противопожарные приёмники (п. 7.1.9)`),
        ),
      ]),
    );
  });
  return [heading('Расчёт нагрузок', 'СП 256.1325800.2016 с Изменением № 9, раздел 7'), list];
}

function checks() {
  const {issues} = state.result;
  const where = i => [i.board && boardOf(i.board)?.name, i.line && `«${lineOf(i.line)?.name}»`].filter(Boolean).join(', ');
  return [
    heading('Проверки', `Ошибок ${errors().length}, предупреждений ${issues.length - errors().length}. Пока есть ошибки, выпуск закрыт.`),
    h(
      'div',
      {class: 'card'},
      issues.map(i =>
        h(
          'div',
          {class: 'chk'},
          h('span', {class: `lvl ${i.level === 'error' ? 'e' : 'w'}`}, i.level === 'error' ? 'Ошибка' : 'Внимание'),
          h('div', {}, h('b', {}, i.title), where(i) && ` · ${where(i)}`, h('p', {}, i.detail, i.norm && ` ${i.norm}.`)),
          i.board && h('button', {class: 'btn sm', data: {goto: i.board, line: i.line}}, 'Показать'),
          i.code === 'marks' && h('button', {class: 'btn sm', data: {act: 'removeStray'}}, 'Удалить элементы'),
        ),
      ),
      !issues.length && h('div', {class: 'chk'}, h('span', {class: 'lvl o'}, 'Чисто'), h('div', {}, 'Замечаний нет.')),
    ),
  ];
}

/** Главное сверху: сколько линий прошло и где меньше всего запас. */
function faultsSummary() {
  const lines = Object.values(state.result.lines);
  const failed = lines.filter(r => r.conditions.some(c => !c.ok)).length;
  const alone = lines.filter(r => r.selectivity[0]?.verdict === 'none').length;
  const value = (title, text, bad) => h('span', {}, `${title} `, h('b', {class: bad && 'bad'}, text));
  return h(
    'div',
    {class: 'sum'},
    value('Линий проверено', lines.length),
    value('Не проходят', failed, failed > 0),
    value('Без селективности с питающим автоматом', alone, alone > 0),
  );
}

function report(id, ...buttons) {
  const t = state.result.tables.find(x => x.id === id);
  const right = t.columns.map((_, i) => t.rows.some(r => typeof r[i] === 'number'));
  return [
    heading(t.title, t.note, ...buttons),
    table(
      t.columns.map((c, i) => [c, right[i]]),
      t.rows.map(r =>
        h(
          'tr',
          {class: id === 'spec' && !String(r[0]).includes('.') && 'group'},
          r.map((v, i) => h('td', {class: right[i] ? 'n' : 'w'}, typeof v === 'number' ? num(v) : v)),
        ),
      ),
      {class: 'ro wide'},
    ),
    id === 'spec' && extras(),
  ];
}

/** Позиции, которых нет в модели: лотки, светильники, коробки. */
function extras() {
  const cell = (i, name, value, title, kind = 'text') => {
    const path = `extras.${i}.${name}`;
    return h('td', {}, h('input', {class: 'inp', value: typed(value), 'aria-label': title, data: {key: path, path, kind}}));
  };
  const titles = ['Раздел', 'Наименование', 'Тип, марка', 'Код', 'Изготовитель', 'Ед.', 'Кол.', 'Примечание'];
  const names = ['group', 'name', 'mark', 'code', 'maker', 'unit', 'qty', 'note'];
  return h(
    'div',
    {class: 'card'},
    h('h2', {}, 'Свои позиции'),
    h(
      'table',
      {class: 'extras'},
      h(
        'thead',
        {},
        h(
          'tr',
          {},
          [...titles, ''].map(t => h('th', {}, t)),
        ),
      ),
      h(
        'tbody',
        {},
        state.project.extras.map((x, i) =>
          h(
            'tr',
            {},
            names.map((name, j) => cell(i, name, x[name], titles[j], name === 'qty' ? 'number' : 'text')),
            h('td', {}, h('button', {class: 'ic', data: {removeExtra: i}, title: 'Удалить позицию', 'aria-label': 'Удалить позицию'}, '✕')),
          ),
        ),
      ),
    ),
    h('div', {class: 'da'}, h('button', {class: 'btn sm', data: {act: 'addExtra'}}, 'Добавить позицию')),
  );
}

function release() {
  const bad = errors().length;
  const pick = (kind, title, text) =>
    h(
      'label',
      {class: 'pick'},
      h('input', {type: 'checkbox', checked: true, data: {document: kind, key: `doc-${kind}`}}),
      h('span', {}, h('b', {}, title), ` ${text}`),
    );
  return [
    heading(
      'Выпуск комплекта',
      bad ? `Ошибок проверки: ${bad}. Можно записать только черновик.` : 'Ошибок нет. Проверяет и подписывает ответственный специалист.',
    ),
    h(
      'div',
      {class: 'card'},
      pick('dxf', 'Схемы, DXF.', `Листов: ${state.result.sheets.length}. Ведомость листов, структурная схема, ВРУ и все щиты.`),
      pick('pdf', 'Схемы, PDF.', 'Те же листы одним файлом, с оглавлением.'),
      pick('xlsx', 'Таблицы, XLSX.', 'Нагрузки, токи КЗ, кабельный журнал, спецификация.'),
      pick('curves', 'Карты селективности, PDF.', 'Характеристики автоматов от ввода до групповой линии.'),
      pick('docx', 'Расчёт, DOCX.', 'Формулы, подстановки, источники, допущения и замены.'),
      h(
        'div',
        {class: 'da'},
        bad > 0 && h('button', {class: 'btn', data: {goto: '', open: 'checks'}}, 'К проверкам'),
        h('button', {class: 'btn pri', data: {release: bad ? 'draft' : 'final'}}, bad ? 'Записать черновик…' : 'Выпустить…'),
      ),
    ),
  ];
}

export const WITH_SHEET = new Set(['tree', 'board', 'bonds']);
const NEEDS_RESULT = new Set(['loads', 'faults', 'selectivity', 'checks', 'journal', 'spec', 'release']);
const PAGES = {
  tree,
  board,
  project,
  loads,
  checks,
  release,
  bonds,
  compare: comparison,
  faults: () => [faultsSummary(), report('faults')],
  selectivity: () => report('selectivity'),
  journal: () => report('journal', h('button', {class: 'btn sm', data: {act: 'planLengths'}}, 'Длины линий с плана…')),
  spec: () => report('spec'),
};

export function page() {
  if (NEEDS_RESULT.has(state.page) && !state.result) return h('p', {}, 'Считаю…');
  return PAGES[state.page]();
}
