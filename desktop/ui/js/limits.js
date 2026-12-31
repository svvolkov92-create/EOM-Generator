// Проверка поля до правки проекта. Пределы приходят из модели модуля расчёта.
import {boardOf, lineOf, state} from './state.js';
import {num, parse, typed} from './words.js';

/** Путь: «id линии/поле.поле», «@id щита/поле.поле» или «раздел.поле» проекта. */
function targetOf(path) {
  const [head, tail] = path.includes('/') ? path.split('/') : [null, path];
  let target = !head ? state.project : head.startsWith('@') ? boardOf(head.slice(1)) : lineOf(head);
  const keys = tail.split('.');
  const last = keys.pop();
  for (const key of keys) target = target?.[key];
  return [target, last];
}

export function assign(path, value) {
  const [target, last] = targetOf(path);
  target[last] = value;
}

export const valueAt = path => {
  const [target, last] = targetOf(path);
  return target?.[last];
};

function limitOf(path) {
  const [head, tail] = path.includes('/') ? path.split('/') : ['', path];
  const place = !head ? '' : head.startsWith('@') ? 'board/' : 'line/';
  return state.catalog.limits[place + tail.replace(/\.\d+\./g, '.*.')] ?? {};
}

/** Что не так с введённым; пустая строка — всё в порядке. empty — пустое поле допустимо. */
export function problemOf(path, text, kind, empty = false) {
  const limit = limitOf(path);
  if (kind === 'text') {
    if (limit.least && !text.trim()) return 'не заполнено';
    return limit.longest && text.length > limit.longest ? `длиннее ${limit.longest} знаков` : '';
  }
  if (kind !== 'number') return '';
  const value = parse(text);
  if (value === null) return empty ? '' : 'не заполнено';
  if (value === undefined) return 'не число';
  if (limit.whole && !Number.isInteger(value)) return 'нужно целое число';
  if (value <= limit.above) return `должно быть больше ${num(limit.above)}`;
  if (value < limit.min) return `не меньше ${num(limit.min)}`;
  if (value > limit.max) return `не больше ${num(limit.max)}`;
  return '';
}

/** Напоминание, что в расчёте осталось прежнее значение. */
export function stays(path) {
  const value = valueAt(path);
  return value === null || value === undefined || value === '' || typeof value === 'object' ? '' : `. В расчёте осталось: ${typed(value)}`;
}
