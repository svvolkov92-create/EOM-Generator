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
  cooker: 'Электроплита',
  fire: 'Противопожарное устройство',
  builtin: 'Встроенное помещение',
  other: 'Прочее',
};
export const STOVES = {electric: 'электроплиты', gas: 'природный газ', lpg: 'сжиженный газ', cottage: 'летние домики'};
export const MODES = {normal: 'Рабочий режим', one_input: 'Работа от одного ввода', fire: 'Режим «пожар»'};
export const BUILDS = {multi: 'многожильный кабель', single: 'одножильные кабели', busbar: 'шинопровод'};
export const CONTROLS = {'': 'без управления', photo: 'фотореле', sensor: 'датчик движения', contactor: 'контактор'};
export const ROLES = {board: 'обычный щит', fire: 'панель ПЭСПЗ'};
export const BURN = {backup: 'по питающему автомату', own: 'по своему автомату'};
export const SERIES = {modular: 'модульный автомат', moulded: 'силовой автомат', rcbo: 'дифавтомат', switch: 'выключатель нагрузки'};
export const BONDS = {ground: 'заземлитель', main: 'основная система', local: 'ванная, дополнительная'};
export const PHASES = [
  ['ABC', 'ABC'],
  ['A', 'A'],
  ['B', 'B'],
  ['C', 'C'],
];

export const num = (value, digits = 2) =>
  Number.isFinite(value) ? value.toLocaleString('ru-RU', {maximumFractionDigits: digits, useGrouping: false}) : '—';

export const typed = value => (typeof value === 'number' ? String(value).replace('.', ',') : (value ?? ''));

/** Число из поля: запятая и точка равноправны. Непонятное — undefined, пустое — null. */
export function parse(text) {
  const clean = text.trim().replace(',', '.');
  if (!clean) return null;
  const value = Number(clean);
  return Number.isFinite(value) ? value : undefined;
}
