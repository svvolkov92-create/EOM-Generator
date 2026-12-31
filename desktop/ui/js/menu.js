// Меню по правой кнопке и всплывающее окно правки: одно на экране, закрываются щелчком мимо и клавишей Escape.
import {$, h} from './dom.js';

let closed = null;

export function closeFloat() {
  const node = $('#float');
  if (node.hidden) return;
  node.hidden = true;
  node.replaceChildren();
  const after = closed;
  closed = null;
  after?.();
}

/** Показать содержимое у прямоугольника на экране, не выходя за края окна. */
export function openFloat(anchor, kind, content, onClose = null) {
  closeFloat();
  const node = $('#float');
  node.className = kind;
  node.replaceChildren(content);
  node.hidden = false;
  closed = onClose;
  place(anchor);
}

export function place(anchor) {
  const node = $('#float');
  const {offsetWidth: width, offsetHeight: height} = node;
  const under = anchor.bottom + 4;
  const top = under + height <= window.innerHeight - 8 ? under : anchor.top - height - 4;
  node.style.left = `${Math.max(8, Math.min(anchor.left, window.innerWidth - width - 8))}px`;
  node.style.top = `${Math.max(8, Math.min(top, window.innerHeight - height - 8))}px`;
}

/** items: [название, действие, признак, пояснение], строка — подзаголовок, null — черта. Признаки: 'main', 'danger', 'off'. */
export function openMenu(x, y, title, items) {
  const buttons = items.map(item => {
    if (!item) return h('hr');
    if (typeof item === 'string') return h('div', {class: 'mg'}, item);
    const [text, action, mark, hint] = item;
    const button = h('button', {role: 'menuitem', class: mark, disabled: mark === 'off', title: hint}, text, hint && h('small', {}, hint));
    button.addEventListener('click', () => {
      closeFloat();
      action();
    });
    return button;
  });
  const menu = h('div', {role: 'menu', 'aria-label': title}, h('div', {class: 'mt'}, title), buttons);
  menu.addEventListener('keydown', event => {
    const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
    if (!step) return;
    event.preventDefault();
    const list = [...menu.querySelectorAll('button:enabled')];
    list[(list.indexOf(document.activeElement) + step + list.length) % list.length].focus();
  });
  openFloat({left: x, top: y, bottom: y - 4}, 'menu', menu);
  $('button:enabled', menu)?.focus({preventScroll: true});
}

document.addEventListener('pointerdown', event => {
  if (!$('#float').contains(event.target)) closeFloat();
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') closeFloat();
});
window.addEventListener('resize', closeFloat);
