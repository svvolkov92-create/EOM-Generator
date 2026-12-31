// «Найти или сделать»: щиты, линии, страницы, команды и настройки одной строкой. Ctrl+K.
import {commands} from './commands.js';
import {$, h, toast} from './dom.js';
import {badge, issuesOf, SECTIONS} from './nav.js';
import {settingsHere} from './pages.js';
import {addQuick, describe, readLine} from './quick.js';
import {boardOf, select, state} from './state.js';

const SHOWN = 12;

/** Все слова запроса есть в тексте: порядок и окончание не важны. */
const fits = (words, text) => words.every(w => text.toLowerCase().includes(w));

function pages() {
  return Object.values(SECTIONS).flatMap(([section, list]) =>
    list
      .filter(([id]) => id !== 'board')
      .map(([id, title]) => ({title, kind: 'страница', words: section, run: () => select({page: id, line: null})})),
  );
}

function boards() {
  return state.project.boards.map(b => ({
    title: b.name,
    kind: b.role === 'flat' ? 'квартирный щит' : 'щит',
    words: b.floors.map(f => f.name).join(' '),
    extra: badge(issuesOf(b.id)),
    run: () => select({page: 'board', board: b.id, line: null, sheet: 0}),
  }));
}

function lines() {
  return state.project.boards.flatMap(b =>
    b.lines
      .filter(l => l.load)
      .map(l => ({
        title: l.name,
        kind: b.name,
        words: `${l.position} ${b.name}`,
        run: () => select({page: 'board', board: b.id, line: l.id, sheet: 0}),
      })),
  );
}

/** Поля исходных данных: выбранное сразу под курсором. */
function settings() {
  return settingsHere().map(({title, note, key}) => ({
    title,
    kind: 'настройка',
    words: note,
    run: () => {
      select({page: 'project', line: null});
      const node = [...document.querySelectorAll('#page [data-key]')].find(x => x.dataset.key === key);
      node?.scrollIntoView({block: 'center'});
      node?.focus();
      node?.select?.();
    },
  }));
}

function found(text) {
  const words = text.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return [...commands().slice(0, 6), ...boards().slice(0, 6)];
  const all = [...boards(), ...pages(), ...commands(), ...lines(), ...settings()].filter(x => fits(words, `${x.title} ${x.words ?? ''}`));
  // Начинается с запроса — выше того, где он в середине.
  all.sort((a, b) => Number(b.title.toLowerCase().startsWith(words[0])) - Number(a.title.toLowerCase().startsWith(words[0])));
  return [...all, ...[lineToAdd(text)].filter(Boolean)].slice(0, 200);
}

/** Запрос похож на линию — её можно добавить прямо отсюда. */
function lineToAdd(text) {
  const board = state.page === 'board' ? boardOf(state.board) : null;
  if (!board || board.floors.length || !/\d/.test(text)) return null;
  const x = readLine(text, board);
  if (x.problem || x.guessed.includes('мощность')) return null;
  return {title: `Добавить линию в ${board.name}`, kind: describe(x), run: () => addQuick(text, board)};
}

export function openPalette() {
  const dialog = $('#dialog');
  if (dialog.open) return;
  const field = h('input', {
    class: 'inp',
    type: 'search',
    placeholder: 'Щит, линия, страница, команда, настройка',
    'aria-label': 'Найти или сделать',
    autocomplete: 'off',
  });
  const list = h('div', {class: 'finds', role: 'listbox', 'aria-label': 'Найдено'});
  let items = [];
  let now = 0;
  const show = () => {
    list.replaceChildren(
      ...items.slice(0, SHOWN).map((x, i) => {
        const node = h(
          'button',
          {type: 'button', role: 'option', class: i === now && 'on', 'aria-selected': i === now ? 'true' : 'false', tabIndex: -1},
          h('span', {}, x.title),
          x.extra,
          h('small', {}, x.kind),
        );
        node.addEventListener('click', () => take(x));
        return node;
      }),
      items.length ? '' : h('p', {class: 'none'}, 'Ничего не найдено.'),
      items.length > SHOWN ? h('p', {class: 'none'}, `И ещё ${items.length - SHOWN}. Уточните запрос.`) : '',
    );
  };
  const search = () => {
    items = found(field.value);
    now = 0;
    show();
  };
  const take = async x => {
    dialog.close();
    try {
      await x.run();
    } catch (error) {
      toast(error.message);
    }
  };
  field.addEventListener('input', search);
  field.addEventListener('keydown', event => {
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    if (step) {
      event.preventDefault();
      const count = Math.min(items.length, SHOWN);
      if (count) now = (now + step + count) % count;
      show();
    } else if (event.key === 'Enter') {
      event.preventDefault();
      if (items[now]) take(items[now]);
    }
  });
  dialog.className = 'finder';
  dialog.returnValue = '';
  dialog.replaceChildren(field, list);
  dialog.showModal();
  search();
  field.focus();
}
