// Построение экрана без HTML-строк: текст проекта всегда попадает на страницу как текст.

export const $ = (selector, root = document) => root.querySelector(selector);

const PROPERTIES = new Set(['value', 'checked', 'disabled', 'selected', 'hidden', 'draggable', 'tabIndex', 'colSpan', 'indeterminate']);

/** h('button', {class: 'btn', data: {act: 'add'}}, 'Добавить') */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'data') Object.assign(node.dataset, value);
    else if (key === 'width') node.style.width = value;
    else if (PROPERTIES.has(key)) node[key] = value;
    else node.setAttribute(key, value === true ? '' : value);
  }
  node.append(...children.flat(Infinity).filter(x => x !== null && x !== undefined && x !== false));
  return node;
}

export function options(pairs, current) {
  return pairs.map(([value, text]) => h('option', {value, selected: String(value) === String(current ?? '')}, text));
}

let busy = false;
/** Поле под курсором заменяется новым: пользователь из него не уходил. */
export const isRedrawing = () => busy;

const scrollers = node => [node, ...node.querySelectorAll('[data-scroll]')];

/**
 * Перерисовать узел, сохранив поле ввода под курсором вместе с недописанным текстом.
 * place — что сейчас показано: пока оно прежнее, сохраняется и прокрутка, новое открывается сверху.
 */
export function redraw(node, children, place = '') {
  const active = document.activeElement;
  const key = node.contains(active) ? active.dataset.key : undefined;
  const text = key && ['INPUT', 'TEXTAREA'].includes(active.tagName) && active.type !== 'checkbox' ? active.value : undefined;
  const range = text === undefined ? null : [active.selectionStart, active.selectionEnd];
  const kept = node.dataset.place === place ? scrollers(node).map(x => [x.scrollTop, x.scrollLeft]) : [];
  node.dataset.place = place;
  busy = true;
  node.replaceChildren(...[children].flat(Infinity).filter(Boolean));
  busy = false;
  scrollers(node).forEach((x, i) => ([x.scrollTop, x.scrollLeft] = kept[i] ?? [0, 0]));
  if (!key) return;
  const next = [...node.querySelectorAll('[data-key]')].find(x => x.dataset.key === key);
  if (!next) return;
  if (text !== undefined) next.value = text;
  next.focus({preventScroll: true});
  if (range && range[0] !== null) next.setSelectionRange(...range);
}

export function svgNode(text) {
  const doc = new DOMParser().parseFromString(text, 'image/svg+xml');
  if (doc.querySelector('parsererror')) throw new Error('Схема не прочитана.');
  return document.importNode(doc.documentElement, true);
}

/** Щелчок после переноса или сдвига не должен ничего выделить под курсором. */
export function swallowClick() {
  const quiet = event => event.stopPropagation();
  $('#view').addEventListener('click', quiet, {capture: true, once: true});
  setTimeout(() => $('#view').removeEventListener('click', quiet, {capture: true}));
}

let timer;
export function toast(text) {
  const node = $('#toast');
  node.textContent = text;
  node.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (node.hidden = true), 5000);
}

/** Вопрос с кнопками. Возвращает значение кнопки и поля формы; закрытие — пустая строка. */
export function ask(title, body, buttons, wide = false) {
  const dialog = $('#dialog');
  const form = h(
    'form',
    {method: 'dialog'},
    h('h2', {}, title),
    h('div', {class: 'dlgb'}, body),
    h(
      'div',
      {class: 'da'},
      buttons.map(([value, text, main]) => h('button', {class: main ? 'btn pri' : 'btn', value}, text)),
    ),
  );
  form.addEventListener('keydown', event => {
    if (event.key !== 'Enter' || event.target.tagName !== 'INPUT') return;
    event.preventDefault(); // иначе браузер нажал бы первую кнопку, то есть «Отмена»
    $('.btn.pri', form).click();
  });
  dialog.className = wide ? 'wide-dialog' : '';
  dialog.replaceChildren(form);
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise(resolve => {
    const closed = () => {
      // Событие приходит с опозданием: это может быть закрытие прежнего окна, например строки поиска.
      if (dialog.open && form.isConnected) return;
      dialog.removeEventListener('close', closed);
      resolve({choice: dialog.returnValue, fields: new FormData(form)});
    };
    dialog.addEventListener('close', closed);
  });
}
