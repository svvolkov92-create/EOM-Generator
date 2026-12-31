// Обмен файлами: каталог аппаратов из Excel, длины линий с плана, сравнение с прежней версией.
import {attempt} from './actions.js';
import {autoSelect} from './dialogs.js';
import {ask, h, options, toast} from './dom.js';
import {call, pickFile, pickFolder, pickPlan, pickTable} from './host.js';
import {change, lineOf, select, state} from './state.js';
import {num, parse, SERIES} from './words.js';

const CANCEL = ['', 'Отмена'];
const field = (title, control, note) => h('label', {class: 'fr'}, h('span', {}, title, note && h('small', {}, note)), control);

const preview = (columns, rows) =>
  h(
    'div',
    {class: 'card preview'},
    h(
      'table',
      {class: 'ro wide'},
      h(
        'thead',
        {},
        h(
          'tr',
          {},
          columns.map(([title, right]) => h('th', {class: right && 'n'}, title)),
        ),
      ),
      h('tbody', {}, rows),
    ),
  );

/** Записать шаблон в папку, которую выберет инженер. */
async function template(cmd, args = {}) {
  const folder = await pickFolder();
  const done = folder && (await attempt(() => call(cmd, {...args, folder})));
  if (done) toast(`Записано: ${done.path}`);
}

// --- каталог аппаратов ----------------------------------------------------------------------------------------------

export const catalogTemplate = () => template('catalog_template');

const STATUS = {new: 'новая', changed: 'заменит прежнюю', same: 'без изменений', error: 'ошибка'};

export async function loadCatalog() {
  const path = await pickTable();
  const made = path && (await attempt(() => call('catalog_load', {project: state.project, path})));
  if (!made) return;
  const fresh = made.rows.filter(r => r.status === 'new' || r.status === 'changed').length;
  const rows = made.rows.map(r =>
    h(
      'tr',
      {class: `st-${r.status}`},
      h('td', {class: 'n'}, r.row),
      h('td', {class: 'w'}, r.name),
      h('td', {class: 'w'}, r.maker),
      h('td', {class: 'w'}, h('b', {}, STATUS[r.status]), r.problems.length ? `: ${r.problems.join('; ')}` : ''),
    ),
  );
  const {choice} = await ask(
    'Каталог аппаратов отдела',
    [
      h('p', {}, made.rows.length ? `Серий в файле: ${made.rows.length}, загрузится: ${fresh}.` : 'В таблице нет ни одной серии.'),
      preview([['Строка', 1], ['Серия'], ['Изготовитель'], ['Что будет']], rows),
    ],
    [CANCEL, ...(fresh ? [['ok', 'Загрузить', true]] : [])],
    true,
  );
  if (!choice) return;
  change(project => (project.catalog = made.catalog));
  toast(`Загружено серий: ${fresh}. Отметьте, какие рассматривать при подборе.`);
  await autoSelect();
}

export const seriesText = s =>
  [SERIES[s.kind], `${Math.min(...s.rated)}–${Math.max(...s.rated)} А`, s.icu_ka && `${num(s.icu_ka)} кА`].filter(Boolean).join(', ');

// --- длины линий с плана --------------------------------------------------------------------------------------------

const UNITS = {mm: 'миллиметры', cm: 'сантиметры', m: 'метры'};

export async function planLengths() {
  const start = await ask(
    'Длины линий с плана',
    [
      h(
        'p',
        {},
        '1. Запишите чертёж со слоями и вставьте его в план: появится слой на каждую линию, например «ЭОМ ЩО-1». ' +
          '2. Проведите трассы полилиниями на этих слоях. 3. Сохраните план как DXF и выберите его здесь.',
      ),
      field(
        'Единицы чертежа',
        h('select', {class: 'inp', name: 'unit'}, options([['', 'как записано в файле'], ...Object.entries(UNITS)], '')),
      ),
      field(
        'Добавить к каждой линии, м',
        h('input', {class: 'inp', name: 'extra', value: '0', inputmode: 'decimal', autocomplete: 'off'}),
        'Подъёмы и спуски: на плане их не видно',
      ),
    ],
    [CANCEL, ['template', 'Записать слои…'], ['file', 'Выбрать план…', true]],
  );
  if (!start.choice) return;
  if (start.choice === 'template') {
    await template('plan_template', {project: state.project});
    return;
  }
  const extra = parse(start.fields.get('extra')) ?? 0;
  const path = await pickPlan();
  if (!path) return;
  const made = await attempt(() => call('plan_read', {project: state.project, path, unit: start.fields.get('unit'), extra_m: extra}));
  if (made) await applyPlan(made);
}

async function applyPlan(made) {
  const good = made.rows.filter(r => !r.problem && r.now !== r.was);
  const names = list => `${list.slice(0, 6).join(', ')}${list.length > 6 ? ` и ещё ${list.length - 6}` : ''}`;
  const rows = made.rows.map(r =>
    h(
      'tr',
      {class: r.problem ? 'st-error' : r.now === r.was && 'st-same'},
      h('td', {}, r.layer),
      h('td', {class: 'w'}, r.name),
      h('td', {class: 'n'}, num(r.was, 1)),
      h('td', {class: 'n'}, h('b', {}, num(r.now, 1))),
      h('td', {class: 'w'}, r.problem),
    ),
  );
  const {choice} = await ask(
    'Длины линий с плана',
    [
      h('p', {}, `Единицы чертежа — ${UNITS[made.unit]}. Найдено линий: ${made.rows.length}, изменится: ${good.length}.`),
      preview([['Слой'], ['Линия'], ['Было, м', 1], ['Станет, м', 1], ['']], rows),
      made.unknown.length > 0 && h('p', {class: 'note bad'}, `Таких линий в проекте нет: ${names(made.unknown)}.`),
      made.missing.length > 0 && h('p', {class: 'note'}, `Не начерчены, длина останется прежней: ${names(made.missing)}.`),
    ].filter(Boolean),
    [CANCEL, ...(good.length ? [['ok', 'Загрузить', true]] : [])],
    true,
  );
  if (!choice) return;
  change(() => {
    for (const r of good) lineOf(r.line).route[0].length_m = r.now;
  });
  toast(`Изменено длин: ${good.length}. Отменить — Ctrl+Z.`);
}

// --- сравнение версий -----------------------------------------------------------------------------------------------

export async function compareWith(path = null) {
  const old = path ?? (await pickFile());
  if (!old) return;
  const project = JSON.stringify(state.project);
  const made = await attempt(() => call('compare', {project: state.project, path: old}));
  if (!made) return;
  state.compare = {...made, path: old, project};
  select({page: 'compare'});
}

export const compareAgain = () => compareWith(state.compare.path);

export async function saveComparison() {
  const folder = await pickFolder();
  const done = folder && (await attempt(() => call('compare_export', {project: state.project, path: state.compare.path, folder})));
  if (done) toast(`Записано: ${done.path}`);
}

export const comparisonIsOld = () => state.compare.project !== JSON.stringify(state.project);
export const openCompareFile = () => compareWith();
