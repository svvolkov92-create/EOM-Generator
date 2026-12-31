// Панель справа от схемы: параметры выбранной линии и объяснение выбора.
import {h, options} from './dom.js';
import {boardOptions} from './dialogs.js';
import {routeText} from './editor.js';
import {call} from './host.js';
import {boardOf, feeders, isManual, lengthOf, lineOf, ownerOf, pathTo, refreshSide, root, state} from './state.js';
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
    head(line, r, owner),
    r && path(line, r, owner),
    r && conditions(r),
    section('why', 'Почему такой кабель', () => why(line, r)),
    r?.selectivity.length > 0 && section('neighbours', 'Селективность при КЗ', () => neighbours(line, r), verdict(r)),
    section(
      'line',
      'Линия',
      () => [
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
      ],
      `${num(lengthOf(line), 1)} м, ${routeText(line)}`,
    ),
    section(
      'load',
      line.load ? 'Нагрузка и приёмник' : 'Нагрузка',
      () => [
        row(
          line.fixed ? `Задано: ${num(line.fixed.p_kw)} кВт` : `Рр ${num(r?.p)} кВт`,
          h('button', {class: 'btn sm', data: {edit: 'load', line: line.id}}, 'Изменить…'),
        ),
        line.fixed && h('p', {class: 'note'}, line.fixed.reason),
        line.load?.kind === 'flats' && panelChoice(line, at),
        line.load && !inFloor && consumer(line, number, choice, flag, at),
        line.load && !inFloor && line.load.kind !== 'flats' && task(line, at),
      ],
      `${num(r?.p)} кВт, ${num(r?.current, 1)} А`,
    ),
  ];
}

/** Раскрытый раздел запоминается: у следующей линии он тоже открыт. */
const section = (id, title, body, brief = '') => {
  const open = state.open.has(id);
  return h(
    'details',
    {class: 'sect', open, data: {section: id}},
    h('summary', {}, title, brief && h('span', {}, brief)),
    open && h('div', {class: 'inside'}, body()),
  );
};

function head(line, r, owner) {
  const failed = r ? r.conditions.filter(c => !c.ok).length : 0;
  const pick = (kind, text, own) =>
    h('button', {class: `pickb ${own ? 'man' : ''}`, data: {edit: kind, line: line.id}, title: 'Выбрать другой'}, text ?? '…');
  return h(
    'div',
    {class: 'head'},
    h(
      'div',
      {class: 'top'},
      h('h3', {}, line.board_id ? boardOf(line.board_id).name : line.name),
      h('span', {}, `${owner.name}, QF${owner.lines.indexOf(line) + 1}`),
      r && h('span', {class: `lvl ${failed ? 'e' : 'o'}`}, failed ? `Не проходит: ${failed}` : 'Проходит все проверки'),
    ),
    h(
      'div',
      {class: 'picks'},
      pick('device', r?.device, line.device_a),
      pick('cable', r?.cable, line.cable_mm2 || line.brand),
      line.board_id && state.page === 'tree' && h('button', {class: 'btn sm', data: {board: line.board_id}}, 'Открыть щит'),
      isManual(line) && h('button', {class: 'btn sm', data: {auto: line.id}}, 'Вернуть автоматический подбор'),
    ),
    (line.device_a || line.cable_mm2) &&
      row(
        'Причина',
        h('input', {
          class: 'inp',
          value: line.override_reason,
          maxlength: 200,
          'aria-label': 'Причина замены',
          data: {key: `side/${line.id}/override_reason`, path: `${line.id}/override_reason`, kind: 'text'},
        }),
      ),
  );
}

/** Путь тока от ВРУ до конца линии: где набегает потеря напряжения и как падает ток КЗ. */
function path(line, r, owner) {
  const {boards, lines} = state.result;
  const feeds = feeders();
  const stop = (name, drop, ik1, go) =>
    h(
      go ? 'button' : 'div',
      {class: 'stop', ...(go && {data: {board: go}, title: 'Открыть щит'})},
      h('b', {}, name),
      h('small', {}, `ΔU ${num(drop)} %`),
      h('small', {}, `Iк1 ${num(ik1, 0)} А`),
    );
  const leg = x => h('span', {class: 'leg'}, `${num(lengthOf(x), 1)} м`, h('small', {}, `${num(lines[x.id]?.mm2)} мм²`));
  return h(
    'div',
    {class: 'way', role: 'group', 'aria-label': 'Путь от ВРУ'},
    pathTo(owner).flatMap(b => {
      const feeder = feeds.get(b.id)?.line;
      return [feeder && leg(feeder), boards[b.id] && stop(b.name, boards[b.id].drop, boards[b.id].ik1_ka * 1000, b.id)];
    }),
    leg(line),
    stop(line.board_id ? boardOf(line.board_id).name : 'конец линии', r.drop, r.ik1),
  );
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
  return [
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
  ];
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
  const {typical} = state.catalog;
  return [
    plain('Позиция по заданию', line.position, at('position')),
    line.origin &&
      h(
        'p',
        {class: 'note'},
        line.origin === typical ? 'Мощность и длина из заготовки, проверьте по заданию.' : `Из файла: ${line.origin}`,
      ),
  ];
}

const TIGHT = 4; // сколько условий видно сразу

/** Условия полосами, самое жёсткое сверху: полная полоса — запаса нет. */
function conditions(r) {
  const all = [...r.conditions, ...r.extra_conditions];
  const order = all.filter(c => !(c.exact && c.ok)).sort((a, b) => Number(a.ok) - Number(b.ok) || a.margin - b.margin);
  const whole = state.open.has('conditions');
  const shown = whole ? [...order, ...all.filter(c => c.exact && c.ok)] : order.slice(0, TIGHT);
  return h(
    'div',
    {class: 'conds'},
    shown.map(c => {
      const share = c.at_most ? c.value / c.limit : c.limit / c.value;
      const used = c.ok ? Math.max(3, Math.min(100, share * 100)) : 100;
      return h(
        'div',
        {class: `cond ${c.ok ? (c.margin < 10 && !c.exact ? 'near' : '') : 'no'}`, title: c.source},
        h('span', {}, c.title),
        h('i', {class: 'bar'}, h('i', {width: `${used}%`})),
        h('span', {}, `${num(c.value)} ${c.at_most ? '≤' : '≥'} ${num(c.limit)} ${c.unit}`),
      );
    }),
    all.length > TIGHT &&
      h('button', {class: 'lnk', data: {unfold: 'conditions'}}, whole ? 'Только самые жёсткие' : `Все условия: ${all.length}`),
  );
}

// --- почему такой кабель --------------------------------------------------------------------------------------------

const ladder = {result: null, id: '', cables: null};

/** Лестница сечений: на чём не прошло каждое меньшее. Варианты считает модуль, поэтому приходят чуть позже. */
function why(line, r) {
  if (!r) return h('p', {class: 'note'}, 'Считаю…');
  if (ladder.result !== state.result || ladder.id !== line.id) {
    Object.assign(ladder, {result: state.result, id: line.id, cables: null});
    call('offers', {project: state.project, line_id: line.id})
      .then(answer => (ladder.id === line.id ? (ladder.cables = answer.cables) : null))
      .catch(() => (ladder.cables = []))
      .then(refreshSide);
  }
  if (!ladder.cables) return h('p', {class: 'note'}, 'Считаю варианты…');
  const same = ladder.cables.filter(c => c.brand === r.brand && c.mm2 <= r.mm2).sort((a, b) => a.mm2 - b.mm2);
  return [
    h('p', {class: 'note'}, `${sentence(r.decided_by)}.`),
    h(
      'ol',
      {class: 'ladder'},
      same.map(c =>
        h(
          'li',
          {class: c.current ? 'on' : c.problems.length ? 'no' : ''},
          h('b', {}, `${num(c.mm2)} мм²`),
          c.current
            ? isManual(line)
              ? ' — выбрал инженер'
              : ' — первое, которое проходит все проверки'
            : ` — ${c.problems.length ? c.problems.join('; ') : 'подходит'}`,
        ),
      ),
    ),
    r.options.length > 1 && h('p', {class: 'note'}, `Ещё подходят: ${r.options.slice(1).join('; ')}.`),
    h('button', {class: 'btn sm', data: {edit: 'cable', line: line.id}}, 'Выбрать другой…'),
  ];
}

const VERDICTS = {full: ['ok', 'полная'], partial: ['ok', 'частичная'], none: ['no', 'нет']};
const verdict = r => VERDICTS[r.selectivity[0].verdict][1];

/** Селективность с аппаратом выше и с самым неудобным ниже. */
function neighbours(line, r) {
  return [
    r.selectivity.map(x => {
      const [mark, title] = VERDICTS[x.verdict];
      const limit = x.verdict === 'partial' ? `, до ${num(x.limit, 0)} из ${num(x.fault, 0)} А` : '';
      return h(
        'div',
        {class: 'pair', title: 'До этого тока верхний аппарат мгновенно не сработает'},
        h('span', {class: mark}, mark === 'ok' ? '✓' : '✕'),
        h('span', {}, x.with),
        h('span', {}, `${title}${limit}`),
      );
    }),
    h('button', {class: 'btn sm', data: {curves: line.id}}, 'Показать кривые'),
  ];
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
