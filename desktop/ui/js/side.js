// Панель справа от схемы: параметры выбранной линии и объяснение выбора.
import {h, options} from './dom.js';
import {below, boardOf, lineOf, ownerOf, pathTo, root, state} from './state.js';
import {LAYINGS, METALS, num, RATINGS, SECTIONS, STOVES, typed} from './words.js';

const row = (title, control) => h('div', {class: 'row'}, h('label', {}, title), control);
const group = (title, ...items) => h('fieldset', {class: 'fs'}, h('legend', {}, title), items);

export function side() {
  const line = state.line && lineOf(state.line);
  if (!line) return house();
  const r = state.result?.lines[line.id];
  const owner = ownerOf(line.id);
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
    r && h('p', {}, `${r.device}, ${r.cable} мм². ${sentence(r.decided_by)}.`),
    line.board_id && state.page === 'tree' && h('button', {class: 'btn sm', data: {board: line.board_id}}, 'Открыть щит'),
    r && conditions(r),
    group(
      'Линия',
      row(
        'Питается от',
        h('select', {class: 'inp', data: {key: `side/${line.id}/move`, move: line.id}, 'aria-label': 'Питается от'}, parents(line, owner)),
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
      number('length_m', 'Длина, м', line.length_m),
      number('moment_length_m', 'Приведённая длина, м', line.moment_length_m, true),
      choice('laying', 'Прокладка', Object.entries(LAYINGS), line.laying),
      choice('metal', 'Жилы', Object.entries(METALS), line.metal),
      number('ambient_c', 'Температура, °C', line.ambient_c),
      number('grouped', 'Кабелей вместе', line.grouped),
      flag('reserved', 'Два ввода через АВР', line.reserved),
    ),
    line.load && consumer(line, number, choice, flag, at),
    override(line),
  ];
}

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

function parents(line, owner) {
  const own = line.board_id ? below(boardOf(line.board_id)) : [];
  return state.project.boards
    .filter(b => !own.includes(b))
    .map(b => h('option', {value: b.id, selected: b === owner}, `${'\u00a0\u00a0'.repeat(pathTo(b).length - 1)}${b.name}`));
}

function conditions(r) {
  return h(
    'div',
    {},
    r.conditions.map(c =>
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

function override(line) {
  const manual = line.device_a || line.cable_mm2;
  return group(
    'Решение инженера',
    h(
      'form',
      {data: {override: line.id}},
      row(
        'Автомат, А',
        h(
          'select',
          {class: 'inp', name: 'device', data: {key: `ov-device-${line.id}`}, 'aria-label': 'Автомат'},
          options([['', 'авто'], ...RATINGS.map(a => [a, a])], line.device_a),
        ),
      ),
      row(
        'Сечение, мм²',
        h(
          'select',
          {class: 'inp', name: 'cable', data: {key: `ov-cable-${line.id}`}, 'aria-label': 'Сечение'},
          options([['', 'авто'], ...SECTIONS.map(s => [s, typed(s)])], line.cable_mm2),
        ),
      ),
      row(
        'Причина',
        h('input', {
          class: 'inp',
          name: 'reason',
          value: line.override_reason,
          maxlength: 200,
          data: {key: `ov-reason-${line.id}`},
          'aria-label': 'Причина замены',
        }),
      ),
      h('button', {class: 'btn sm'}, 'Применить'),
      ' ',
      manual && h('button', {class: 'btn sm', type: 'button', data: {auto: line.id}}, 'Вернуть автоматический подбор'),
    ),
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
