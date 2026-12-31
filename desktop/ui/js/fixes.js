// Как исправить замечание, не уходя со страницы проверок.
import {attempt, renameBoard} from './actions.js';
import {$, ask, h, toast} from './dom.js';
import {count, effectOf} from './effect.js';
import {call} from './host.js';
import {assign, problemOf, valueAt} from './limits.js';
import {placeOf} from './nav.js';
import {allLines, boardOf, change, lineOf, state} from './state.js';
import {num, parse, typed} from './words.js';

/** Несколько полей, которые записываются вместе: замечание исчезло бы на первой же букве. */
const form = (fields, button = 'Записать') =>
  h(
    'form',
    {class: 'setting', data: {settings: '1'}},
    fields.map(({title, path, kind = 'number', placeholder = '', wide}) =>
      h(
        'label',
        {},
        title,
        h('input', {
          class: `inp ${wide ? 'long' : ''}`,
          value: kind === 'rename' ? boardOf(path).name : typed(valueAt(path)),
          placeholder,
          maxlength: 200,
          autocomplete: 'off',
          data: {key: `fix-${path}`, set: path, kind},
        }),
      ),
    ),
    h('button', {class: 'btn sm pri'}, button),
  );

const button = (title, data) => h('button', {class: 'btn sm pri', data}, title);
const ids = items => items.map(i => i.board).join(' ');

const BY_TITLE = {
  'ДОПУЩЕНИЕ: региональный коэффициент': () =>
    form([
      {title: 'kп.к', path: 'settings.k_flats'},
      {title: 'Откуда взят', path: 'settings.k_flats_origin', kind: 'text', placeholder: 'приказ, письмо, СП 256', wide: true},
    ]),
  'ДОПУЩЕНИЕ: соседние кабели': items =>
    form(
      items.map(i => ({
        title: boardOf(i.board).name,
        path: `@${i.board}/grouped`,
        placeholder: /принято (\d+)/.exec(i.detail)?.[1] ?? '',
      })),
      'Записать, сколько кабелей рядом',
    ),
  'ДОПУЩЕНИЕ: питающая сеть': () => button('Задать питающую сеть', {jump: 'Питающая сеть'}),
};

const BY_CODE = {
  allowed: () => form([{title: 'Разрешённая мощность по ТУ, кВт', path: 'info.allowed_kw'}]),
  together: () => !state.project.settings.selective && button('Подобрать с селективностью…', {act: 'trySelective'}),
  skew: items => items.map(i => button(`Разложить фазы: ${boardOf(i.board).name}`, {even: i.board})),
  backup: items => button('Дать два ввода через АВР', {backup: items.map(i => i.line).join(' ')}),
  meter: items => items[0].level === 'error' && button('Поставить счётчик на вводе', {meters: ids(items)}),
  names: items => form(items.map(i => ({title: 'Новое обозначение', path: i.board, kind: 'rename'}))),
  typical: items => button('Все значения проверены', {typical: ids(items)}),
  marks: () => button('Удалить потерянные элементы', {act: 'removeStray'}),
};

export function fixes(items) {
  const open = items.filter(i => !i.accepted);
  return open.length ? (BY_TITLE[open[0].title] ?? BY_CODE[open[0].code])?.(open) || null : null;
}

document.addEventListener('submit', event => {
  if (!event.target.dataset.settings) return;
  event.preventDefault();
  const edits = [];
  for (const node of event.target.querySelectorAll('[data-set]')) {
    const {set: path, kind} = node.dataset;
    if (kind === 'rename' ? node.value.trim() === boardOf(path).name : node.value === typed(valueAt(path))) continue;
    const problem = kind === 'rename' ? (node.value.trim() ? '' : 'не заполнено') : problemOf(path, node.value, kind, true);
    node.classList.toggle('bad', Boolean(problem));
    if (problem) {
      toast(`Не записано: ${problem}.`);
      node.focus();
      return;
    }
    edits.push([path, kind, node.value]);
  }
  if (!edits.length) {
    toast('Значения не изменились.');
    return;
  }
  const [first] = edits;
  if (first[1] === 'rename') renameBoard(first[0], first[2]);
  else change(() => edits.forEach(([path, kind, text]) => assign(path, kind === 'number' ? parse(text) : text.trim())));
  toast('Записано. Отменить — Ctrl+Z.');
});

// --- действия -------------------------------------------------------------------------------------------------------

export const giveBackup = value => change(() => value.split(' ').forEach(id => (lineOf(id).reserved = true)));
export const giveMeters = value => change(() => value.split(' ').forEach(id => (boardOf(id).meter = true)));

/** Инженер проверил мощности и длины из заготовок. */
export function confirmTypical(value) {
  const {typical} = state.catalog;
  change(() => {
    for (const line of value.split(' ').flatMap(id => boardOf(id).lines)) if (line.origin === typical) line.origin = '';
  });
  toast('Отмечено: значения проверены.');
}

const skewOf = (result, id) => {
  const {demands} = result.boards[id];
  return (demands.normal ?? demands.one_input).skew;
};

/** Раскладка применяется, только если от неё есть польза. */
export async function evenPhases(id) {
  const next = await attempt(() => call('balance', {project: state.project, board_id: id}));
  const trial = next && (await attempt(() => call('calculate', {project: next, keep: false})));
  if (!trial) return;
  const [was, now] = [skewOf(state.result, id), skewOf(trial, id)];
  if (now > was - 0.5) {
    toast(`${boardOf(id).name}: лучше не разложить, разница останется ${num(was, 0)} %. Замечание можно принять с причиной.`);
    return;
  }
  change(project => (project.boards = next.boards));
  toast(`${boardOf(id).name}: разница фаз была ${num(was, 0)} %, стала ${num(now, 0)} %. Отменить — Ctrl+Z.`);
}

/** Селективность делает автоматы и кабели крупнее: сначала видно, во что это обойдётся. */
export async function trySelective() {
  const project = {...state.project, settings: {...state.project.settings, selective: true}};
  const trial = await attempt(() => call('calculate', {project, keep: false}));
  if (!trial) return;
  const e = effectOf(state.result, trial);
  const names = list => [...new Set(list.map(i => `${i.title}${i.board ? `: ${boardOf(i.board).name}` : ''}`))];
  const list = (title, rows) =>
    rows.length > 0 &&
    h(
      'div',
      {},
      h('b', {}, title),
      h(
        'ul',
        {},
        rows.map(x => h('li', {}, x)),
      ),
    );
  const {choice} = await ask(
    'Подобрать с селективностью при КЗ',
    [
      h(
        'p',
        {},
        `Изменится: ${count(e.devices.length, 'автомат', 'автомата', 'автоматов')} и ${count(e.cables.length, 'кабель', 'кабеля', 'кабелей')}. ` +
          'Питающие автоматы станут крупнее, вместе с ними — кабели.',
      ),
      h('div', {class: 'cols'}, list('Уйдут замечания', names(e.gone)), list('Появятся замечания', names(e.came))),
      changes(e),
    ],
    [
      ['', 'Отмена'],
      ['ok', 'Включить', true],
    ],
    true,
  );
  if (choice) change(p => (p.settings.selective = true));
}

/** Таблица «было — стало» по линиям. */
export function changes(e) {
  const rows = new Map();
  for (const [kind, list] of [
    ['device', e.devices],
    ['cable', e.cables],
  ])
    for (const x of list) rows.set(x.id, {...rows.get(x.id), [kind]: `${x.was} → ${x.now}`});
  const order = allLines().filter(l => rows.has(l.id));
  if (!order.length) return h('p', {}, 'Кабели и автоматы не изменились.');
  return h(
    'div',
    {class: 'card preview'},
    h(
      'table',
      {class: 'ro wide'},
      h('thead', {}, h('tr', {}, h('th', {}, 'Линия'), h('th', {}, 'Автомат'), h('th', {}, 'Кабель'))),
      h(
        'tbody',
        {},
        order.map(l => {
          const row = rows.get(l.id);
          return h('tr', {}, h('td', {}, placeOf(l.id)), h('td', {class: 'w'}, row.device ?? ''), h('td', {class: 'w'}, row.cable ?? ''));
        }),
      ),
    ),
  );
}

/** Подробности последней правки. */
export async function showEffect() {
  const {effect: e} = state;
  const list = (title, rows) =>
    rows.length > 0 &&
    h(
      'div',
      {},
      h('b', {}, title),
      h(
        'ul',
        {},
        rows.map(x => h('li', {}, x)),
      ),
    );
  await ask(
    'Что изменила последняя правка',
    [
      changes(e),
      h(
        'div',
        {class: 'cols'},
        list(
          'Листы к перевыпуску',
          e.sheets.map(s => s.title),
        ),
        list(
          'Появилось в проверках',
          e.came.map(i => i.title),
        ),
        list(
          'Ушло из проверок',
          e.gone.map(i => i.title),
        ),
      ),
    ],
    [['', 'Закрыть', true]],
    true,
  );
}

// --- принять с причиной ---------------------------------------------------------------------------------------------

const same = (a, i) => a.code === i.code && a.title === i.title && (a.board ?? '') === i.board && (a.line ?? '') === i.line;

export function accept(issue, reason) {
  change(project => {
    const {code, title, detail, board, line} = issue;
    project.accepted = project.accepted.filter(a => !same(a, issue));
    project.accepted.push({code, title, detail, board: board || null, line: line || null, reason});
  });
  toast('Замечание принято. Причина попадёт в расчётный отчёт.');
}

export function reject(issue) {
  change(project => (project.accepted = project.accepted.filter(a => !same(a, issue))));
}

export const reasonField = () => $('.accept input');
