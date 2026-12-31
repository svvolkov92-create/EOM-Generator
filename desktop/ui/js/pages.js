// Страницы: что инженер вводит и что получает.
import {selectedBoard} from './actions.js';
import {board} from './board.js';
import {checks} from './checks.js';
import {h, options} from './dom.js';
import {comparisonIsOld, seriesText} from './exchange.js';
import {faults} from './faults.js';
import {badge, issuesOf} from './nav.js';
import {release} from './release.js';
import {below, boardOf, lengthOf, pathTo, root, state} from './state.js';
import {BONDS, BURN, MODES, num, typed} from './words.js';

const input = (path, value, props = {}) =>
  h('input', {class: 'inp', value: typed(value), data: {key: path, path, kind: 'number'}, inputmode: 'decimal', ...props});
const textInput = (path, value, label) => h('input', {class: 'inp', value, data: {key: path, path, kind: 'text'}, 'aria-label': label});

export const heading = (title, text, ...buttons) =>
  h('div', {class: 'ph'}, h('h1', {}, title), text && h('p', {}, text), h('div', {class: 'r'}, buttons));

export const table = (columns, rows, props = {class: 'ro'}) =>
  h(
    'div',
    {class: 'card', data: {scroll: 'table'}},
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

/** Все поля страницы для строки «Найти или сделать»: берутся с самой страницы, второго списка нет. */
export function settingsHere() {
  const rows = h('div', {}, project()).querySelectorAll('.f');
  return [...rows].flatMap(row => {
    const key = row.querySelector('[data-key]')?.dataset.key;
    const note = row.querySelector('small')?.textContent ?? '';
    return key ? [{title: row.querySelector('label').firstChild.textContent, note, key}] : [];
  });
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
      'В программе есть серии IEK и DKC, их выбирают в окне «Марки и серии автоматов». Аппараты других изготовителей загружаются из Excel: заполните шаблон по каталогу завода.',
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
  faults,
  selectivity: () => report('selectivity'),
  journal: () => report('journal', h('button', {class: 'btn sm', data: {act: 'planLengths'}}, 'Длины линий с плана…')),
  spec: () => report('spec'),
};

export function page() {
  if (NEEDS_RESULT.has(state.page) && !state.result) return h('p', {}, 'Считаю…');
  return PAGES[state.page]();
}
