// Линия одной строкой: «Розетки кухни 5×0,2 В 25 м». Разбор, предпросмотр и добавление.
import {addLines, setKind} from './actions.js';
import {$, toast} from './dom.js';
import {boardOf, state} from './state.js';
import {KINDS, num} from './words.js';

const QUICK_HINT = 'Название, количество × мощность, фаза, длина. Порядок после названия любой.';

const NUMBER = '\\d+(?:[.,]\\d+)?';
const PARTS = [
  // «5×0,2 кВт», «5 х 200 Вт»
  ['power', new RegExp(`(?:^|\\s)(\\d+)\\s*(?:шт\\.?)?\\s*[×xх*]\\s*(${NUMBER})\\s*(кВт|квт|Вт|вт)?(?=\\s|,|$)`)],
  ['single', new RegExp(`(?:^|\\s)(${NUMBER})\\s*(кВт|квт|Вт|вт)(?=\\s|,|$)`)],
  ['length', new RegExp(`(?:^|\\s)(${NUMBER})\\s*(?:метров|метра|м)\\.?(?=\\s|,|$)`)],
  ['qty', /(?:^|\s)(\d+)\s*шт\.?(?=\s|,|$)/],
  ['phase', /(?:^|\s)(?:фаза\s+)?(ABC|АВС|[ABCАВС])(?=\s|,|$)/],
  ['three', /(?:^|\s)(?:3ф|3 ?фазы|тр[её]хфазн\p{L}*)(?=\s|,|$)/iu],
];
const LATIN = {А: 'A', В: 'B', С: 'C'};

/** Вид нагрузки по словам названия. Порядок важен: «аварийное освещение» — не просто освещение. */
const WORDS = [
  ['emergency', /аварийн|эвакуац|указател|выход»/i],
  ['fire', /дымоудал|подпор|пожарн\p{L}* насос|огнезадерж/iu],
  ['cleaning', /уборочн/i],
  ['light', /освещ|светильн|подсветк/i],
  ['cooker', /плит[аы]/i],
  ['lift', /лифт/i],
  ['heat', /обогрев|нагрев|завес|тэн|калорифер|конвектор/i],
  ['motor', /насос|вентил|двигат|кондиц|компресс|привод|ворота/i],
  ['socket', /розет/i],
];
const THREE = new Set(['lift', 'fire']);

/** Самая свободная фаза щита. */
function freePhase(board) {
  const {phase, worst} = state.result?.boards[board.id] ?? {phase: 'ABC', worst: {phases: {A: 0, B: 0, C: 0}}};
  if (phase !== 'ABC') return phase;
  return Object.entries(worst.phases).sort((a, b) => a[1] - b[1])[0][0];
}

const value = text => Number(text.replace(',', '.'));

/** {name, kind, qty, unit, phase, length, guessed} или {problem}. guessed — что программа взяла сама. */
export function readLine(text, board) {
  let rest = ` ${text.trim()} `;
  const found = {};
  for (const [name, pattern] of PARTS) {
    const match = pattern.exec(rest);
    if (!match || (name === 'single' && found.power)) continue;
    found[name] = match;
    rest = `${rest.slice(0, match.index)} ${rest.slice(match.index + match[0].length)}`;
  }
  const name = rest.replace(/[\s,;]+/g, ' ').trim();
  if (!name) return {problem: 'Начните с названия потребителя.'};
  if (name.length > 120) return {problem: 'Название длиннее 120 знаков.'};
  const kind = WORDS.find(([, pattern]) => pattern.test(name))?.[0] ?? 'other';
  const watts = found.power?.[3] ?? found.single?.[2] ?? 'кВт';
  const power = found.power?.[2] ?? found.single?.[1];
  const guessed = [];
  if (power === undefined) guessed.push('мощность');
  if (!found.length) guessed.push('длина');
  const phases = state.result?.boards[board.id]?.phase ?? 'ABC';
  let phase = found.three ? 'ABC' : found.phase?.[1].replace(/[АВС]/g, x => LATIN[x]);
  if (phases !== 'ABC') phase = phases;
  else if (!phase) {
    phase = THREE.has(kind) ? 'ABC' : freePhase(board);
    guessed.push('фаза');
  }
  const qty = Number(found.power?.[1] ?? found.qty?.[1] ?? 1);
  const unit = (power === undefined ? 0.5 : value(power)) / (watts.toLowerCase() === 'вт' ? 1000 : 1);
  const length = found.length ? value(found.length[1]) : 20;
  if (qty < 1 || qty > 5000) return {problem: 'Количество — от 1 до 5000.'};
  if (unit > 5000 || length > 5000) return {problem: 'Слишком большое число.'};
  return {name, kind, qty, unit, phase, length, guessed};
}

export const describe = x =>
  `${x.name} · ${KINDS[x.kind].toLowerCase()} · ${x.qty} × ${num(x.unit, 3)} кВт · фаза ${x.phase} · ${num(x.length, 1)} м` +
  (x.guessed.length ? ` · программа взяла сама: ${x.guessed.join(', ')}` : '');

/** Добавить линию в щит. Возвращает false, если строка не понята. */
export function addQuick(text, board = boardOf(state.board)) {
  const x = readLine(text, board);
  if (x.problem) {
    toast(x.problem);
    return false;
  }
  if (board.lines.length >= 200) {
    toast('В щите не больше 200 линий.');
    return false;
  }
  addLines(board, 1, ([line]) => {
    setKind(line, x.kind);
    Object.assign(line, {name: x.name, phase: x.phase});
    Object.assign(line.load, {qty: x.qty, unit_kw: x.unit});
    line.route[0].length_m = x.length;
    state.line = line.id;
  });
  toast(`Добавлено: ${describe(x)}`);
  return true;
}

document.addEventListener('input', event => {
  if (event.target.dataset.key !== 'quick') return;
  state.quick = event.target.value;
  const x = state.quick.trim() && readLine(state.quick, boardOf(state.board));
  $('#said').textContent = x ? (x.problem ?? describe(x)) : '';
});

document.addEventListener('submit', event => {
  if (!event.target.dataset.quick) return;
  event.preventDefault();
  const field = $('input', event.target);
  if (!state.quick.trim()) {
    toast(QUICK_HINT);
    return;
  }
  const text = state.quick;
  state.quick = field.value = '';
  if (addQuick(text)) return;
  state.quick = field.value = text;
});
