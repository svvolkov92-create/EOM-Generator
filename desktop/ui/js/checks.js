// Замечания: собраны по причине, исправляются на месте или принимаются с объяснением.
import {h} from './dom.js';
import {fixes} from './fixes.js';
import {FILTERS} from './nav.js';
import {heading} from './pages.js';
import {boardOf, errors, lineOf, state} from './state.js';
import {typed} from './words.js';

const keyOf = i => [i.level, i.code, i.title].join('|');
export const idOf = i => [i.code, i.title, i.board, i.line].join('|');

const groupsOf = issues => {
  const groups = new Map();
  for (const issue of issues) groups.set(keyOf(issue), [...(groups.get(keyOf(issue)) ?? []), issue]);
  return [...groups.values()];
};

const where = i => [i.board && boardOf(i.board)?.name, i.line && lineOf(i.line)?.name].filter(Boolean).join(', ') || 'Весь объект';

export function checks() {
  const {issues} = state.result;
  const shown = issues.filter(FILTERS[state.issues][1]);
  const left = issues.filter(i => i.level !== 'error' && !i.accepted).length;
  return [
    heading(
      'Проверки',
      errors().length
        ? `Ошибок ${errors().length}: пока они есть, выпустить можно только черновик. Замечаний без решения: ${left}.`
        : `Ошибок нет. Замечаний без решения: ${left}.`,
    ),
    groupsOf(shown).map(group),
    !shown.length && h('div', {class: 'card'}, h('p', {class: 'note in'}, issues.length ? 'В этом отборе пусто.' : 'Замечаний нет.')),
  ];
}

function group(items) {
  const [first] = items;
  const error = first.level === 'error';
  const done = items.every(i => i.accepted);
  return h(
    'section',
    {class: 'card issue', data: {issue: first.code}},
    h(
      'div',
      {class: 'top'},
      h('span', {class: `lvl ${error ? 'e' : done ? 'o' : 'w'}`}, error ? 'Ошибка' : done ? 'Принято' : 'Внимание'),
      h('h2', {}, first.title, items.length > 1 && h('small', {}, ` ${items.length}`)),
      first.norm && h('span', {class: 'norm'}, first.norm),
    ),
    items.map(i => one(i)),
    ...[fixes(items)].filter(Boolean).map(x => h('div', {class: 'fix'}, x)),
  );
}

function one(issue) {
  const id = idOf(issue);
  const asked = state.accepting === id;
  return h(
    'div',
    {class: 'place'},
    h('div', {class: 'say'}, h('b', {}, where(issue)), h('p', {}, issue.detail), note(issue)),
    issue.board && h('button', {class: 'btn sm', data: {goto: issue.board, line: issue.line}}, 'Показать'),
    issue.accepted
      ? h('button', {class: 'btn sm', data: {reject: id}}, 'Вернуть')
      : issue.level !== 'error' && !asked && h('button', {class: 'btn sm', data: {accepting: id}}, 'Принять…'),
    asked && acceptForm(issue, id),
  );
}

const note = issue =>
  issue.accepted
    ? h('p', {class: 'ok'}, `Принято: ${issue.accepted}`)
    : issue.before && h('p', {class: 'near'}, `Было принято («${issue.before}»), но с тех пор изменилось.`);

const acceptForm = (issue, id) =>
  h(
    'form',
    {class: 'accept', data: {accept: id}},
    h('input', {
      class: 'inp',
      name: 'reason',
      maxlength: 120,
      value: typed(issue.before),
      placeholder: 'Почему так можно: попадёт в расчётный отчёт',
      'aria-label': 'Причина',
      autocomplete: 'off',
      data: {key: 'accept-reason'},
    }),
    h('button', {class: 'btn sm pri'}, 'Принять'),
    h('button', {class: 'btn sm', type: 'button', data: {accepting: ''}}, 'Отмена'),
  );
