// Панель справа от схемы: параметры выбранной линии и объяснение выбора.
import {h, options} from './dom.js';
import {boardOptions} from './dialogs.js';
import {routeText} from './editor.js';
import {boardOf, isManual, lengthOf, lineOf, ownerOf, pathTo, root, state} from './state.js';
import {BUILDS, CONTROLS, num, STOVES, typed} from './words.js';

const row = (title, control) => h('div', {class: 'row'}, h('label', {}, title), control);
const group = (title, ...items) => h('fieldset', {class: 'fs'}, h('legend', {}, title), items);

export function side() {
  if (state.mark) return element();
  if (state.page === 'bonds')
    return [
      h('h3', {}, 'Схема'),
      h('p', {}, 'Проводники и сечения берутся из таблицы «Уравнивание потенциалов». Лист меняется вместе с ней.'),
    ];
  const line = state.line && lineOf(state.line);
  if (!line) return house();
  const r = state.result?.lines[line.id];
  const owner = ownerOf(line.id);
  const inFloor = owner.floors.length > 0;
  const at = field => ({key: `side/${line.id}/${field}`, path: `${line.id}/${field}`});
  const number = (field, title, value, empty) =>
    row(
      title,
      h('input', {
        class: 'inp',
        value: typed(value),
        inputmode: 'decimal',
        'aria-label': title,
        'data-empty': empty && 'null',
        data: {...at(field), kind: 'number'},
      }),
    );
  const choice = (field, title, pairs, value, kind = 'choice') =>
    row(title, h('select', {class: 'inp', 'aria-label': title, data: {...at(field), kind}}, options(pairs, value)));
  const flag = (field, title, value) =>
    row(title, h('input', {type: 'checkbox', checked: value, 'aria-label': title, data: {...at(field), kind: 'flag'}}));
  return [
    h('h3', {}, line.board_id ? boardOf(line.board_id).name : line.name),
    h(
      'p',
      {},
      `${pathTo(owner)
        .map(b => b.name)
        .join(' › ')}, QF${owner.lines.indexOf(line) + 1}`,
    ),
    r && h('p', {}, `${r.device}, ${r.cable}. ${sentence(r.decided_by)}.`),
    line.board_id && state.page === 'tree' && h('button', {class: 'btn sm', data: {board: line.board_id}}, 'Открыть щит'),
    decision(line, r, at),
    r && conditions(r),
    r?.selectivity.length > 0 && neighbours(line, r),
    group(
      'Линия',
      !inFloor &&
        row(
          'Питается от',
          h(
            'select',
            {class: 'inp', data: {key: `side/${line.id}/move`, move: line.id}, 'aria-label': 'Питается от'},
            boardOptions(owner.id, line.board_id ? boardOf(line.board_id) : null),
          ),
        ),
      owner === root() &&
        choice(
          'section',
          'Секция шин',
          [
            [1, '1'],
            [2, '2'],
          ],
          line.section,
          'integer',
        ),
      row('Длина, м', h('button', {class: 'btn sm', data: {edit: 'length', line: line.id}}, num(lengthOf(line), 1))),
      row(routeText(line), h('button', {class: 'btn sm', data: {edit: 'route', line: line.id}}, 'Прокладка…')),
      number('moment_length_m', 'Приведённая длина, м', line.moment_length_m, true),
      number('ambient_c', 'Температура, °C', line.ambient_c),
      number('grouped', 'Кабелей рядом, пусто — как у щита', line.grouped, true),
      line.board_id &&
        row(
          'Чем выполнена',
          h(
            'select',
            {class: 'inp', 'aria-label': 'Чем выполнена', data: {key: at('build').key, build: line.id}},
            options(Object.entries(BUILDS), line.build),
          ),
        ),
      level(line, at),
      !inFloor && flag('reserved', 'Два ввода через АВР', line.reserved),
      line.load && choice('arc', 'УЗДП', ARC, line.arc === null ? '' : line.arc ? 'yes' : 'no', 'rule'),
    ),
    group(
      'Нагрузка',
      row(
        line.fixed ? `Задано: ${num(line.fixed.p_kw)} кВт` : `Рр ${num(r?.p)} кВт`,
        h('button', {class: 'btn sm', data: {edit: 'load', line: line.id}}, 'Изменить…'),
      ),
      line.fixed && h('p', {class: 'note'}, line.fixed.reason),
    ),
    line.load?.kind === 'flats' && group('Квартира', panelChoice(line, at)),
    line.load && !inFloor && consumer(line, number, choice, flag, at),
    line.load && !inFloor && line.load.kind !== 'flats' && task(line, at),
  ];
}

/** Элемент, вставленный вручную: надпись, размеры, спецификация. */
function element() {
  const index = state.project.marks.findIndex(m => m.id === state.mark);
  const mark = state.project.marks[index];
  const at = name => ({key: `mark/${mark.id}/${name}`, path: `marks.${index}.${name}`});
  const text = (name, title, first = false) =>
    row(
      title,
      h('input', {
        class: 'inp',
        value: mark[name],
        maxlength: 200,
        'aria-label': title,
        'data-first': first,
        data: {...at(name), kind: 'text'},
      }),
    );
  const number = (name, title) =>
    row(
      title,
      h('input', {class: 'inp', value: typed(mark[name]), inputmode: 'decimal', 'aria-label': title, data: {...at(name), kind: 'number'}}),
    );
  const extended = ['line', 'box'].includes(mark.kind);
  const line = mark.line_id && lineOf(mark.line_id);
  const symbol = state.catalog.symbols.find(s => s.id === mark.symbol)?.title;
  return [
    h('h3', {}, symbol ?? {text: 'Надпись', line: 'Линия', box: 'Рамка'}[mark.kind]),
    h('p', {}, line ? `Привязан к линии «${line.name}» и двигается вместе с ней.` : 'Стоит на листе свободно.'),
    !extended && text('text', 'Надпись', true),
    !extended && number('height', 'Высота букв, мм'),
    extended &&
      row(
        'Пунктир',
        h('input', {
          type: 'checkbox',
          checked: mark.dashed,
          'aria-label': 'Пунктир',
          'data-first': true,
          data: {...at('dashed'), kind: 'flag'},
        }),
      ),
    group(
      'Место, мм',
      number('x', extended ? 'Начало, X' : 'X'),
      number('y', extended ? 'Начало, Y' : 'Y'),
      extended && [number('x2', 'Конец, X'), number('y2', 'Конец, Y')],
    ),
    mark.kind === 'symbol' &&
      group(
        'Спецификация',
        text('spec', 'Наименование'),
        text('spec_mark', 'Тип, марка'),
        h('p', {class: 'note'}, mark.spec ? 'Войдёт в спецификацию: 1 шт.' : 'Пока наименование пустое, в спецификацию не входит.'),
      ),
    h(
      'div',
      {class: 'acts'},
      !extended && h('button', {class: 'btn sm', data: {turn: mark.id}}, 'Повернуть'),
      h('button', {class: 'btn sm', data: {twin: mark.id}}, 'Копировать'),
      h('button', {class: 'btn sm', data: {removeMark: mark.id}}, 'Удалить'),
    ),
    h('p', {class: 'note'}, 'Перетащите мышью или двигайте стрелками на 1 мм. Delete — удалить, Esc — снять выделение.'),
  ];
}

const ARC = [
  ['', 'по правилам'],
  ['yes', 'есть'],
  ['no', 'нет'],
];
const sentence = text => text.charAt(0).toUpperCase() + text.slice(1);

function consumer(line, number, choice, flag, at) {
  const l = line.load;
  const motor = l.kind === 'motor' || l.kind === 'fire' || l.kind === 'lift';
  return group(
    'Электроприёмник',
    l.kind === 'flats' && choice('load.stove', 'Плиты', Object.entries(STOVES), l.stove),
    number('load.cos', 'cos φ, пусто — по СП', l.cos, true),
    motor && number('load.start_ratio', 'Кратность пуска', l.start_ratio),
    motor && l.kind !== 'lift' && flag('load.on_shaft', 'Мощность на валу', l.on_shaft),
    motor && l.on_shaft && number('load.efficiency', 'КПД', l.efficiency),
    l.kind === 'builtin' && number('load.coincidence', 'Участие в максимуме', l.coincidence),
    flag('load.reserve', 'Резервный', l.reserve),
    flag('load.fire_safety', 'Работает при пожаре (СПЗ)', l.fire_safety),
    flag('load.off_in_fire', 'Отключается при пожаре', l.off_in_fire),
    flag('load.safety_system', 'Система безопасности (СБС)', l.safety_system),
    l.kind === 'fire' && flag('load.overload_known', 'Перегрузка известна, нужен тепловой расцепитель', l.overload_known),
    ['light', 'emergency'].includes(l.kind) && choice('control', 'Управление', Object.entries(CONTROLS), line.control),
    line.control && number('control_m', 'Кабель до датчика, м', line.control_m),
    l.kind !== 'flats' && [
      row(
        'Свой Кс',
        h('input', {
          class: 'inp',
          value: typed(l.demand),
          'aria-label': 'Свой Кс',
          data: {key: at('demand').key, demand: line.id},
          inputmode: 'decimal',
        }),
      ),
      l.demand !== null &&
        row(
          'Причина',
          h('input', {class: 'inp', value: l.demand_reason, 'aria-label': 'Причина', data: {...at('load.demand_reason'), kind: 'text'}}),
        ),
    ],
  );
}

const plain = (title, value, at, props = {}) =>
  row(title, h('input', {class: 'inp', value, maxlength: 200, 'aria-label': title, ...props, data: {...at, kind: 'text'}}));

const level = (line, at) => plain('Этаж, отметка', line.level, at('level'), {list: 'levels'});

function panelChoice(line, at) {
  const panels = state.project.boards.filter(b => b.role === 'flat');
  const pairs = [['', 'не показан'], ...panels.map(b => [b.id, b.name])];
  return [
    row(
      'Квартирный щит',
      h(
        'select',
        {class: 'inp', 'aria-label': 'Квартирный щит', data: {...at('panel_id'), kind: 'optional'}},
        options(pairs, line.panel_id),
      ),
    ),
    line.panel_id && h('button', {class: 'btn sm', data: {board: line.panel_id}}, 'Открыть щит'),
  ];
}

function task(line, at) {
  return group(
    'Задание',
    plain('Позиция', line.position, at('position')),
    line.origin && h('p', {class: 'note'}, `Из файла: ${line.origin}`),
  );
}

function conditions(r) {
  return h(
    'div',
    {},
    [...r.conditions, ...r.extra_conditions].map(c =>
      h(
        'div',
        {class: 'cond', title: c.source},
        h('span', {class: c.ok ? 'ok' : 'no'}, c.ok ? '✓' : '✕'),
        h('span', {}, c.title),
        h('span', {}, `${num(c.value)} ${c.at_most ? '≤' : '≥'} ${num(c.limit)} ${c.unit}`),
      ),
    ),
    r.options.length > 1 && h('p', {class: 'note'}, `Ещё подходят: ${r.options.slice(1).join('; ')}.`),
  );
}

const VERDICTS = {full: ['ok', 'полная'], partial: ['ok', 'частичная'], none: ['no', 'нет']};

/** Селективность с аппаратом выше и с самым неудобным ниже. */
function neighbours(line, r) {
  return group(
    'Селективность при КЗ',
    r.selectivity.map(x => {
      const [mark, title] = VERDICTS[x.verdict];
      const limit = x.verdict === 'partial' ? `, до ${num(x.limit, 0)} из ${num(x.fault, 0)} А` : '';
      return h(
        'div',
        {class: 'cond', title: 'До этого тока верхний аппарат мгновенно не сработает'},
        h('span', {class: mark}, mark === 'ok' ? '✓' : '✕'),
        h('span', {}, x.with),
        h('span', {}, `${title}${limit}`),
      );
    }),
    h('button', {class: 'btn sm', data: {curves: line.id}}, 'Показать кривые'),
  );
}

function decision(line, r, at) {
  const button = (kind, text) => h('button', {class: 'btn sm', data: {edit: kind, line: line.id}}, text);
  return group(
    'Аппарат и кабель',
    row(r?.device ?? 'Автомат', button('device', 'Выбрать…')),
    row(r?.cable ?? 'Кабель', button('cable', 'Выбрать…')),
    (line.device_a || line.cable_mm2) &&
      row(
        'Причина',
        h('input', {
          class: 'inp',
          value: line.override_reason,
          maxlength: 200,
          'aria-label': 'Причина замены',
          data: {...at('override_reason'), kind: 'text'},
        }),
      ),
    isManual(line) && h('button', {class: 'btn sm', data: {auto: line.id}}, 'Вернуть автоматический подбор'),
  );
}

function house() {
  const r = state.result?.boards[root().id];
  if (!r) return h('p', {}, 'Выберите линию в таблице или на схеме.');
  const item = (title, value) => [h('dt', {}, title), h('dd', {}, value)];
  return [
    h('h3', {}, root().name),
    h('p', {}, 'Весь объект. Выберите линию, чтобы увидеть, почему принят такой кабель.'),
    h(
      'dl',
      {},
      item('Установлено', `${num(r.worst.installed)} кВт`),
      item('Работа от одного ввода', `${num(r.demands.one_input.p)} кВт, ${num(r.demands.one_input.current, 1)} А`),
      item('Режим «пожар»', `${num(r.demands.fire.p)} кВт, ${num(r.demands.fire.current, 1)} А`),
      state.result.inputs.map(i => item(`Секция ${i.section}`, `${num(i.p)} кВт, ${i.breaker}`)),
      item('Iк3 / Iк1 min', `${num(r.ik3_ka)} / ${num(r.ik1_ka)} кА`),
    ),
    state.page === 'tree' && h('p', {}, h('button', {class: 'btn sm', data: {board: root().id}}, 'Открыть ВРУ')),
  ];
}
