// Новый объект по вопросам и заготовки щитов.
import {attempt, branch, insertTemplate, selectedBoard} from './actions.js';
import {boardOptions} from './dialogs.js';
import {$, ask, h, options, toast} from './dom.js';
import {count} from './effect.js';
import {call} from './host.js';
import {boardOf, feeders, load, state} from './state.js';
import {num, parse} from './words.js';

const CANCEL = ['', 'Отмена'];
const field = (title, control, note) => h('label', {class: 'fr'}, h('span', {}, title, note && h('small', {}, note)), control);

/**
 * Окно с анкетой: ответы сразу проверяет модуль расчёта, и видно, что получится.
 * ask — вопрос (title, body, ok), read(FormData) — ответы или null, make(ответы) — запрос, tell(результат) — строка итога.
 */
export async function questionnaire({title, body, ok, read, make, tell}) {
  const answer = h('div', {class: 'answer', role: 'status'});
  let made = null;
  let turn = 0;
  let asked = '';
  const preview = async () => {
    const form = read(new FormData($('#dialog form')));
    const answers = JSON.stringify(form);
    // Уход из поля повторяет событие с теми же ответами: кнопка не должна гаснуть под щелчком.
    if (answers === asked) return;
    asked = answers;
    const now = ++turn;
    const button = $('#dialog .btn.pri');
    made = null;
    button.disabled = true;
    if (!form) {
      answer.textContent = 'Заполните числа.';
      return;
    }
    await new Promise(resolve => setTimeout(resolve, 200));
    if (now !== turn) return;
    try {
      const result = await make(form);
      if (now !== turn) return;
      made = result;
      button.disabled = false;
      answer.textContent = tell(result, form);
    } catch (error) {
      if (now === turn) answer.textContent = error.message;
    }
  };
  const waiting = ask(title, [body, answer], [CANCEL, ['ok', ok, true]], true);
  for (const name of ['input', 'change']) body.addEventListener(name, preview);
  preview();
  const {choice, fields} = await waiting;
  turn += 1;
  return choice && made ? {made, fields} : null;
}

/** Числа анкеты; у первого непонятного поля появляется красная рамка, и ответа нет. */
export function numbersOf(data, names) {
  const found = Object.fromEntries(names.map(name => [name, parse(String(data.get(name)))]));
  const bad = names.find(name => typeof found[name] !== 'number');
  for (const node of $('#dialog').querySelectorAll('input.inp')) node.classList.toggle('bad', node.name === bad);
  return bad ? null : found;
}

// --- новый объект ---------------------------------------------------------------------------------------------------

const COUNTS = [
  ['floors', 'Этажей', 9],
  ['boards_per_floor', 'Этажных щитов на этаже', 1],
  ['flats_per_board', 'Квартир на один щит', 4],
  ['lifts', 'Лифтов', 1],
];
const PARTS = [
  ['shop', 'Встроенные помещения на первом этаже', false],
  ['itp', 'Тепловой пункт', true],
  ['pumps', 'Насосная водоснабжения', false],
  ['fire_pumps', 'Пожарные насосы', false],
  ['smoke', 'Дымоудаление и подпор воздуха', false],
];

export async function questions(base) {
  const box = (name, value, props) => h('input', {class: 'inp', name, value, autocomplete: 'off', ...props});
  const body = h(
    'div',
    {class: 'cols'},
    h(
      'fieldset',
      {class: 'fs2'},
      h('legend', {}, 'Здание'),
      field('Название', box('name', 'Жилой дом', {maxlength: 120})),
      field('Шифр', box('code', '', {maxlength: 200})),
      COUNTS.map(([name, title, value]) => field(title, box(name, value, {inputmode: 'numeric'}))),
      field(
        'Плиты',
        h(
          'select',
          {class: 'inp', name: 'stove'},
          options(
            [
              ['electric', 'электрические'],
              ['gas', 'газовые'],
            ],
            'electric',
          ),
        ),
      ),
    ),
    h(
      'fieldset',
      {class: 'fs2'},
      h('legend', {}, 'Что есть в здании'),
      PARTS.map(([name, title, checked]) => h('label', {class: 'chkl'}, h('input', {type: 'checkbox', name, checked}), title)),
      h(
        'p',
        {class: 'note'},
        'Общедомовые нагрузки, вентиляция и панель ПЭСПЗ с аварийным освещением добавятся всегда. ' +
          'Мощности и длины — ориентировочные: программа будет напоминать о них, пока вы не поставите значения из заданий.',
      ),
    ),
  );
  const done = await questionnaire({
    title: 'Новый объект по вопросам',
    body,
    ok: 'Создать объект',
    read: data => {
      const numbers = numbersOf(
        data,
        COUNTS.map(([name]) => name),
      );
      const flags = Object.fromEntries(PARTS.map(([name]) => [name, data.has(name)]));
      return numbers && {...numbers, ...flags, name: data.get('name'), code: data.get('code'), stove: data.get('stove')};
    },
    make: form => call('starter', {project: base, form}),
    tell: made =>
      `Получится: ${count(made.boards, 'щит', 'щита', 'щитов')}, ${count(made.risers, 'стояк', 'стояка', 'стояков')}, ` +
      `${count(made.flats, 'квартира', 'квартиры', 'квартир')}, ${count(made.lines, 'линия', 'линии', 'линий')}.`,
  });
  if (!done) return;
  await load(done.made.project, null, true);
  toast('Объект создан. Проверьте мощности и длины: они взяты из заготовок.');
}

// --- заготовки щитов ------------------------------------------------------------------------------------------------

const OWN = 'eom-templates';

function own() {
  try {
    const list = JSON.parse(localStorage.getItem(OWN));
    return Array.isArray(list) ? list.filter(x => x?.title && Array.isArray(x.boards)) : [];
  } catch {
    return [];
  }
}

function keepOwn(list) {
  try {
    localStorage.setItem(OWN, JSON.stringify(list));
    return true;
  } catch {
    toast('Не сохранено: хранилище программы недоступно или переполнено.');
    return false;
  }
}

/** Щит со всеми линиями и вложенными щитами — в заготовки отдела на этом компьютере. */
export async function saveTemplate(boardId) {
  const board = boardOf(boardId);
  const line = feeders().get(boardId)?.line;
  const title = h('input', {class: 'inp', name: 'title', value: board.name, maxlength: 60, autocomplete: 'off'});
  const {choice, fields} = await ask(
    'Сохранить щит как заготовку',
    [h('p', {}, 'Заготовка появится в окне «Щит из заготовки» во всех объектах на этом компьютере.'), field('Название заготовки', title)],
    [CANCEL, ['ok', 'Сохранить', true]],
  );
  const name = choice && String(fields.get('title')).trim();
  if (!name) return;
  const made = line ? branch(line) : {line: null, boards: [structuredClone(board)]};
  const list = own();
  const same = list.findIndex(x => x.title === name);
  if (same >= 0) list.splice(same, 1);
  if (keepOwn([{title: name, own: true, ...made}, ...list])) toast(`${same >= 0 ? 'Заменена' : 'Сохранена'} заготовка «${name}»`);
}

const inside = template => {
  const lines = template.boards.flatMap(b => b.lines).filter(l => l.load);
  const power = lines.reduce((sum, l) => sum + (l.load.reserve ? 0 : l.load.qty * l.load.unit_kw), 0);
  return `${template.boards.map(b => b.name).join(', ')} · ${count(lines.length, 'линия', 'линии', 'линий')} · ${num(power, 1)} кВт`;
};

export async function templates(target = null) {
  const usual = await attempt(() => call('templates'));
  if (!usual) return;
  const parent = target ?? (state.page === 'board' ? state.board : selectedBoard());
  const where = boardOf(parent).floors.length || boardOf(parent).role === 'flat' ? state.project.boards[0].id : parent;
  const list = h('div', {class: 'plates'});
  let all = [];
  const show = () => {
    all = [...own(), ...usual];
    list.replaceChildren(
      ...all.map((t, i) =>
        h(
          'label',
          {class: 'plate'},
          h('input', {type: 'radio', name: 'template', value: i, checked: i === 0}),
          h(
            'span',
            {},
            h('b', {}, t.title, t.own && h('em', {}, 'своя')),
            h('small', {}, inside(t)),
            h(
              'small',
              {},
              t.boards[0].lines
                .slice(0, 4)
                .map(l => l.name)
                .join(', ') + (t.boards[0].lines.length > 4 ? '…' : ''),
            ),
          ),
          t.own &&
            h(
              'button',
              {
                type: 'button',
                class: 'ic',
                'data-forget': t.title,
                title: 'Удалить заготовку',
                'aria-label': `Удалить заготовку ${t.title}`,
              },
              '✕',
            ),
        ),
      ),
    );
  };
  show();
  list.addEventListener('click', event => {
    const name = event.target.closest('button')?.dataset.forget;
    if (!name) return;
    event.preventDefault();
    if (keepOwn(own().filter(x => x.title !== name))) show();
  });
  const {choice, fields} = await ask(
    'Щит из заготовки',
    [
      field('Питание от', h('select', {class: 'inp', name: 'parent'}, boardOptions(where)), 'квартирному щиту питание не нужно'),
      list,
      h('p', {class: 'note'}, 'Свой щит сохраняется в заготовки из меню щита: «Сохранить как заготовку…».'),
    ],
    [CANCEL, ['ok', 'Добавить щит', true]],
    true,
  );
  if (choice) await attempt(() => insertTemplate(all[Number(fields.get('template'))], fields.get('parent')));
}
