// Чем один расчёт отличается от другого: показывает последствия правки и цену настройки до её включения.

const errorsIn = result => result.issues.filter(i => i.level === 'error').length;

/** Кабели и автоматы тех линий, что есть в обоих расчётах, и листы, которые придётся выпустить заново. */
export function effectOf(before, after) {
  const pairs = Object.entries(after.lines).filter(([id]) => before.lines[id]);
  const changed = name =>
    pairs.filter(([id, r]) => before.lines[id][name] !== r[name]).map(([id, r]) => ({id, was: before.lines[id][name], now: r[name]}));
  const prints = new Map(before.sheets.map(s => [s.id, s.print]));
  const place = i => [i.code, i.title, i.board, i.line].join('|');
  const old = new Set(before.issues.map(place));
  const now = new Set(after.issues.map(place));
  return {
    cables: changed('cable'),
    devices: changed('device'),
    sheets: after.sheets.filter(s => prints.get(s.id) !== s.print),
    errors: errorsIn(after) - errorsIn(before),
    came: after.issues.filter(i => !old.has(place(i))),
    gone: before.issues.filter(i => !now.has(place(i))),
  };
}

/** 1 кабель, 2 кабеля, 5 кабелей. */
export function count(n, one, few, many) {
  const [tens, last] = [Math.floor(n / 10) % 10, n % 10];
  const word = tens === 1 || last === 0 || last > 4 ? many : last === 1 ? one : few;
  return `${n} ${word}`;
}
