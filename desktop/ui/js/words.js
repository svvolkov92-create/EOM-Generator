// Слова и числа интерфейса.

export const KINDS = {
  flats: 'Квартиры',
  light: 'Освещение',
  emergency: 'Аварийное освещение',
  socket: 'Розетки',
  cleaning: 'Уборочные машины',
  motor: 'Насос, вентилятор',
  lift: 'Лифт',
  heat: 'Электронагрев',
  fire: 'Противопожарное устройство',
  builtin: 'Встроенное помещение',
  other: 'Прочее',
};
export const STOVES = {electric: 'электроплиты', gas: 'природный газ', lpg: 'сжиженный газ', cottage: 'летние домики'};
export const LAYINGS = {E: 'лоток', C: 'по стене', B2: 'труба', A2: 'скрыто в стене', D1: 'в земле, в трубе'};
export const METALS = {cu: 'медь', al: 'алюминий'};
export const MODES = {normal: 'Рабочий режим', one_input: 'Работа от одного ввода', fire: 'Режим «пожар»'};
export const SECTIONS = [1.5, 2.5, 4, 6, 10, 16, 25, 35, 50, 70, 95, 120, 150, 185, 240];
export const RATINGS = [6, 10, 16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630];
export const PHASES = [
  ['ABC', 'ABC'],
  ['A', 'A'],
  ['B', 'B'],
  ['C', 'C'],
];

export const num = (value, digits = 2) =>
  Number.isFinite(value) ? value.toLocaleString('ru-RU', {maximumFractionDigits: digits, useGrouping: false}) : '—';

export const typed = value => (value === null || value === undefined ? '' : String(value).replace('.', ','));

/** Число из поля: запятая и точка равноправны. Непонятное — undefined, пустое — null. */
export function parse(text) {
  const clean = text.trim().replace(',', '.');
  if (!clean) return null;
  const value = Number(clean);
  return Number.isFinite(value) ? value : undefined;
}
