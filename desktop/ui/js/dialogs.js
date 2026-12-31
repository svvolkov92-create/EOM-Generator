// Окна с вопросами: подбор по маркам, анкета этажных щитов, свойства щита и линии, перенос.
import {attempt, moveLine, removeBoard, removeLine, setKind} from './actions.js';
import {$, ask, h, options, svgNode, toast} from './dom.js';
import {call, pickFolder, pickTable} from './host.js';
import {below, boardOf, change, feeders, isManual, lineOf, ownerOf, pathTo, root, select, state} from './state.js';
import {BUILDS, KINDS, num, parse, PHASES, typed} from './words.js';

const CANCEL = ['', 'Отмена'];
const field = (title, control, note) => h('label', {class: 'fr'}, h('span', {}, title, note && h('small', {}, note)), control);
const box = (name, value, props = {}) => h('input', {class: 'inp', name, value: typed(value), autocomplete: 'off', ...props});
const digits = (name, value) => box(name, value, {inputmode: 'decimal'});
const tick = (name, title, checked) => h('label', {class: 'chkl'}, h('input', {type: 'checkbox', name, checked}), title);

/** Щиты деревом для выбора; except — ветка, внутрь которой переносить нельзя. */
export function boardOptions(current, except = null) {
  const closed = except ? below(except) : [];
  const walk = (board, depth) => {
    if (closed.includes(board)) return [];
    const own = board.floors.length
      ? []
      : [h('option', {value: board.id, selected: board.id === current}, `${'\u00a0\u00a0'.repeat(depth)}${board.name}`)];
    return [...own, ...board.lines.filter(l => l.board_id).flatMap(l => walk(boardOf(l.board_id), depth + 1))];
  };
  return walk(root(), 0);
}

// --- подбор ---------------------------------------------------------------------------------------------------------

const GROUPS = [
  ['feeder', 'Питающие линии'],
  ['final', 'Групповые линии'],
  ['fire', 'Линии СПЗ'],
];

/** Какие марки и автоматы рассматривать. scope — линия или щит, с которых открыли окно. */
export async function autoSelect(scopeLine = null) {
  const {settings, catalog: own} = state.project;
  const brands = state.catalog.brands.map(b =>
    h(
      'tr',
      {},
      h(
        'td',
        {},
        h('b', {}, b.name),
        h('small', {}, [b.metal === 'al' ? 'алюминий, от 16 мм²' : 'медь', b.note].filter(Boolean).join(', ')),
      ),
      GROUPS.map(([group, title]) =>
        h(
          'td',
          {class: 'c'},
          (group !== 'fire' || b.fire) &&
            h('input', {
              type: 'checkbox',
              name: group,
              value: b.name,
              checked: settings.cables[group].includes(b.name),
              'aria-label': `${b.name}: ${title}`,
            }),
        ),
      ),
    ),
  );
  const series = (name, chosen) =>
    [...state.catalog.breakers, ...own.filter(s => ['modular', 'moulded'].includes(s.kind)).map(s => ({...s, series: s.name}))].map(b =>
      h(
        'label',
        {class: 'chkl'},
        h('input', {type: 'checkbox', name, value: b.series, checked: chosen.includes(b.series)}),
        `${b.maker ? `${b.maker} ` : ''}${b.series}, до ${Math.max(...b.rated)} А, ${num(b.icu_ka)} кА`,
      ),
    );
  /** Для дифавтоматов и выключателей нагрузки серия одна: из каталога программы или своя. */
  const single = (name, title) => {
    const found = own.filter(s => s.kind === name).map(s => [s.name, `${s.maker} ${s.name}`]);
    return field(title, h('select', {class: 'inp', name}, options([['', 'из каталога программы'], ...found], settings[name])));
  };
  const line = scopeLine && lineOf(scopeLine);
  const branch = line?.board_id ? below(boardOf(line.board_id)) : [];
  const scopes = {
    none: [],
    all: state.project.boards.flatMap(b => b.lines),
    ...(line?.board_id && {branch: [line, ...branch.flatMap(b => b.lines)]}),
    ...(line && !line.board_id && {line: [line]}),
  };
  const titles = {
    none: 'не трогать',
    all: 'сбросить во всём объекте',
    branch: line?.board_id && `сбросить: ${boardOf(line.board_id).name} со всем, что ниже`,
    line: line && `сбросить в линии «${line.name}»`,
  };
  const pairs = Object.entries(scopes).map(([key, lines]) => [
    key,
    `${titles[key]}${key === 'none' ? '' : ` (${lines.filter(isManual).length})`}`,
  ]);
  const problem = h('p', {class: 'note bad', role: 'alert'});
  const body = [
    h('p', {}, 'Отметьте, что рассматривать. Из отмеченных марок программа берёт наименьшее сечение, прошедшее все проверки.'),
    h(
      'div',
      {class: 'card'},
      h(
        'table',
        {class: 'ro brands'},
        h(
          'thead',
          {},
          h(
            'tr',
            {},
            h('th', {}, 'Марка кабеля'),
            GROUPS.map(([, title]) => h('th', {class: 'c'}, title)),
          ),
        ),
        h('tbody', {}, brands),
      ),
    ),
    h(
      'div',
      {class: 'two'},
      h('fieldset', {class: 'fs2'}, h('legend', {}, 'Автоматы в ВРУ'), series('rootSeries', settings.root_breakers)),
      h('fieldset', {class: 'fs2'}, h('legend', {}, 'Автоматы в остальных щитах'), series('series', settings.breakers)),
    ),
    own.some(s => s.kind === 'rcbo') && single('rcbo', 'Дифавтоматы'),
    own.some(s => s.kind === 'switch') && single('switch', 'Выключатели нагрузки'),
    field(
      'Решения, принятые вручную',
      h('select', {class: 'inp', name: 'scope'}, options(pairs, line && isManual(line) ? Object.keys(scopes).at(-1) : 'none')),
    ),
    problem,
  ].filter(Boolean);
  const watch = () => {
    const form = $('#dialog form');
    const data = new FormData(form);
    const empty = [...GROUPS, ['rootSeries', 'Автоматы в ВРУ'], ['series', 'Автоматы в остальных щитах']]
      .filter(([name]) => !data.has(name))
      .map(([, title]) => title.toLowerCase());
    problem.textContent = empty.length ? `Отметьте хотя бы одну позицию: ${empty.join(', ')}.` : '';
    $('.btn.pri', form).disabled = empty.length > 0;
  };
  body[1].addEventListener('change', watch);
  body[2].addEventListener('change', watch);
  const {choice, fields} = await ask('Подобрать кабели и автоматы', body, [CANCEL, ['ok', 'Подобрать', true]], true);
  if (!choice) return;
  change(project => {
    project.settings.cables = Object.fromEntries(GROUPS.map(([group]) => [group, fields.getAll(group)]));
    project.settings.breakers = fields.getAll('series');
    project.settings.root_breakers = fields.getAll('rootSeries');
    for (const name of ['rcbo', 'switch']) if (fields.has(name)) project.settings[name] = fields.get(name);
    for (const x of scopes[fields.get('scope')]) Object.assign(x, {device_a: null, cable_mm2: null, brand: null, override_reason: ''});
  });
  const left = scopes.all.filter(isManual).length;
  toast(`Подбор выполнен. Линий: ${scopes.all.length}${left ? `, вручную задано: ${left}` : ''}`);
}

// --- этажные щиты ---------------------------------------------------------------------------------------------------

const NUMBERS = [
  'first_floor',
  'last_floor',
  'boards_per_floor',
  'flats_per_board',
  'floors_per_riser',
  'first_flat',
  'floor_height_m',
  'base_m',
  'flat_line_m',
];

export async function floorForm(parentId) {
  const target = boardOf(parentId);
  const place = target.floors.length ? feeders().get(parentId).board : target;
  const ways = state.catalog.ways.map(w => [w.id, w.title]);
  const list = (name, value, pairs) => h('select', {class: 'inp', name}, options(pairs, value));
  const old = place.lines.some(l => l.load?.kind === 'flats' || (l.board_id && boardOf(l.board_id).floors.length));
  const answer = h('div', {class: 'answer', role: 'status'});
  const part = (title, ...items) => h('fieldset', {class: 'fs2'}, h('legend', {}, title), items);
  const body = [
    h(
      'div',
      {class: 'cols'},
      part(
        'Этажи и квартиры',
        field('Питание от', h('select', {class: 'inp', name: 'parent_id'}, boardOptions(place.id))),
        field('Первый жилой этаж', digits('first_floor', 2)),
        field('Последний жилой этаж', digits('last_floor', state.project.info.floors)),
        field('Щитов на этаже', digits('boards_per_floor', 1)),
        field('Квартир на щит', digits('flats_per_board', 4)),
        field('Номер первой квартиры', digits('first_flat', 1)),
        field(
          'Плиты',
          list('stove', 'electric', [
            ['electric', 'электрические'],
            ['gas', 'газовые'],
            ['lpg', 'сжиженный газ'],
          ]),
        ),
        field('Обозначение щита', box('mask', 'ЩЭ{этаж}.{щит}')),
      ),
      part(
        'Стояк',
        field('Этажей на одну линию', digits('floors_per_riser', 6)),
        field('Высота этажа, м', digits('floor_height_m', 3)),
        field('До щита первого этажа, м', digits('base_m', 30), 'по трассе от щита питания'),
        field('Чем выполнен', list('riser_build', 'multi', Object.entries(BUILDS))),
        field('Прокладка стояка', list('riser_way', 'tray', ways)),
        field(
          'Марка стояка',
          list('riser_brand', '', [['', 'из подбора'], ...state.catalog.brands.filter(b => !b.fire).map(b => [b.name, b.name])]),
        ),
      ),
      part(
        'Линия к квартире',
        field('Длина, м', digits('flat_line_m', 10)),
        field('Прокладка', list('flat_way', 'pvc', ways)),
        field('Диаметр трубы, мм', digits('flat_diameter_mm', 32)),
        field(
          'Квартирный щит',
          list('panel', 'full', [
            ['full', 'ЩК с разводкой'],
            ['bare', 'ЩК без разводки'],
            ['', 'не показывать'],
          ]),
        ),
        tick('three_phase_flats', 'Трёхфазный ввод', false),
        tick('arc', 'УЗДП в этажном щите', true),
        old && tick('replace_flats', 'Убрать прежние квартиры и стояки у этого щита', true),
      ),
    ),
    answer,
  ];
  let made = null;
  let turn = 0;
  let asked = '';
  const read = () => {
    const data = new FormData($('#dialog form'));
    const form = Object.fromEntries(data);
    for (const name of [...NUMBERS, 'flat_diameter_mm']) form[name] = parse(form[name]);
    const bad = NUMBERS.find(name => typeof form[name] !== 'number') ?? (form.flat_diameter_mm === undefined && 'flat_diameter_mm');
    for (const node of $('#dialog').querySelectorAll('input.inp')) node.classList.toggle('bad', node.name === bad);
    for (const name of ['three_phase_flats', 'arc', 'replace_flats']) form[name] = data.has(name);
    form.riser_brand ||= null;
    return bad ? null : form;
  };
  const preview = async () => {
    const form = read();
    const answers = JSON.stringify(form);
    // Уход из поля повторяет событие с теми же ответами: кнопка не должна гаснуть под щелчком.
    if (answers === asked) return undefined;
    asked = answers;
    const now = ++turn;
    const ok = $('#dialog .btn.pri');
    made = null;
    ok.disabled = true;
    if (!form) return (answer.textContent = 'Заполните числа.');
    await new Promise(resolve => setTimeout(resolve, 200));
    if (now !== turn) return undefined;
    try {
      const result = await call('floors', {project: state.project, form});
      if (now !== turn) return undefined;
      made = result;
      ok.disabled = false;
      const {names} = result;
      const last = form.first_flat + result.flats - 1;
      answer.textContent =
        `Стояков ${result.risers}, этажных щитов ${names.length}: ${names[0]} … ${names.at(-1)}. ` +
        `Квартир ${result.flats}, № ${form.first_flat}–${last}.`;
    } catch (error) {
      if (now === turn) answer.textContent = error.message;
    }
    return undefined;
  };
  const waiting = ask('Этажные щиты', body, [CANCEL, ['ok', 'Создать щиты и схемы', true]], true);
  for (const node of body) for (const name of ['input', 'change']) node.addEventListener(name, preview);
  preview();
  const {choice, fields} = await waiting;
  turn += 1;
  if (!choice || !made) return;
  change(project => {
    project.boards = made.project.boards;
    project.info.levels = made.project.info.levels;
  });
  const first = made.project.boards.find(b => b.floors.some(f => f.name === made.names[0]));
  state.folded.delete(fields.get('parent_id'));
  select({page: 'board', board: first.id, line: null, sheet: 0});
  toast(`Создано этажных щитов: ${made.names.length}. Отменить — Ctrl+Z.`);
}

// --- свойства -------------------------------------------------------------------------------------------------------

export async function editLine(id) {
  const line = lineOf(id);
  const owner = ownerOf(id);
  const board = line.board_id && boardOf(line.board_id);
  const {load} = line;
  const single = state.result?.boards[owner.id]?.phase;
  const inFloor = owner.floors.length > 0;
  const body = [
    field(board ? 'Обозначение щита' : 'Название', box('name', board ? board.name : line.name, {maxlength: 120})),
    board && field('Название линии', box('line', line.name, {maxlength: 120})),
    !inFloor && field('Питается от', h('select', {class: 'inp', name: 'parent'}, boardOptions(owner.id, board || null))),
    owner === root() &&
      field(
        'Секция шин ВРУ',
        h(
          'select',
          {class: 'inp', name: 'section'},
          options(
            [
              [1, '1'],
              [2, '2'],
            ],
            line.section,
          ),
        ),
      ),
    load && !inFloor && field('Вид нагрузки', h('select', {class: 'inp', name: 'kind'}, options(Object.entries(KINDS), load.kind))),
    load && !inFloor && field('Количество', digits('qty', load.qty)),
    load && !inFloor && field('Мощность одного, кВт', digits('unit', load.unit_kw), 'для квартир не нужна'),
    (!single || single === 'ABC') && field('Фаза', h('select', {class: 'inp', name: 'phase'}, options(PHASES, line.phase))),
    !inFloor && tick('reserved', 'Два ввода через АВР', line.reserved),
  ];
  const {choice, fields} = await ask(board ? `Щит ${board.name}` : line.name, body, [CANCEL, ['ok', 'Применить', true]]);
  if (!choice) return;
  const name = fields.get('name').trim();
  const qty = fields.has('qty') ? parse(fields.get('qty')) : null;
  const unit = fields.has('unit') ? parse(fields.get('unit')) : null;
  if (!name || (fields.has('qty') && !(qty > 0 && unit >= 0))) {
    toast('Не сохранено: проверьте название и числа.');
    return;
  }
  const kind = fields.get('kind');
  change(() => {
    const target = lineOf(id);
    if (kind && kind !== load.kind) setKind(target, kind);
    if (board) {
      const wasDefault = target.name === `Питание щита ${board.name}` && fields.get('line').trim() === target.name;
      boardOf(board.id).name = name;
      target.name = wasDefault ? `Питание щита ${name}` : fields.get('line').trim() || target.name;
    } else target.name = name;
    if (fields.has('qty')) Object.assign(target.load, {qty, unit_kw: target.load.kind === 'flats' ? 0 : unit});
    if (fields.has('phase')) target.phase = fields.get('phase');
    if (!inFloor) target.reserved = fields.has('reserved');
  });
  if (!inFloor) moveLine(id, fields.get('parent'), fields.has('section') ? Number(fields.get('section')) : undefined);
}

export async function moveTo(id) {
  const line = lineOf(id);
  const board = line.board_id && boardOf(line.board_id);
  const owner = ownerOf(id);
  const body = field('Новое питание', h('select', {class: 'inp', name: 'parent'}, boardOptions(owner.id, board || null)));
  const {choice, fields} = await ask(`Переместить: ${board ? board.name : line.name}`, body, [CANCEL, ['ok', 'Переместить', true]]);
  if (choice) moveLine(id, fields.get('parent'));
}

export async function removeAsked(id) {
  const line = lineOf(id);
  if (!line.board_id) return removeLine(id);
  const inside = below(boardOf(line.board_id));
  const count = inside.reduce((sum, b) => sum + b.lines.length, 0);
  if (count) {
    const nested = inside.length > 1 ? `, вложенных щитов: ${inside.length - 1}` : '';
    const {choice} = await ask(
      `Удалить ${inside[0].name}?`,
      h('p', {}, `Вместе с ним удалятся линии: ${count}${nested}. Удаление можно отменить.`),
      [CANCEL, ['ok', 'Удалить', true]],
    );
    if (!choice) return undefined;
  }
  return removeBoard(line.board_id);
}

export const pathText = board =>
  pathTo(board)
    .map(b => b.name)
    .join(' › ');

// --- нагрузки из Excel ----------------------------------------------------------------------------------------------

const STATUS = {new: 'новая', changed: 'изменена', same: 'без изменений', error: 'ошибка'};

/** Файл сравнивается с проектом, и только после просмотра нагрузки попадают в него. */
export async function importLoads() {
  const source = h('input', {class: 'inp', name: 'source', value: 'ОВ', maxlength: 40, autocomplete: 'off'});
  const start = await ask(
    'Нагрузки из Excel',
    [
      h('p', {}, 'Шаблон уже содержит графы, виды нагрузки и щиты проекта. Подойдёт и своя таблица с такими же заголовками.'),
      field('Чьё задание', source, 'ОВ, ВК, ТХ. По разделу узнаётся повторная загрузка'),
    ],
    [CANCEL, ['template', 'Сохранить шаблон…'], ['file', 'Выбрать файл…', true]],
  );
  if (!start.choice) return;
  if (start.choice === 'template') {
    const folder = await pickFolder();
    const done = folder && (await attempt(() => call('import_template', {project: state.project, folder})));
    if (done) toast(`Шаблон записан: ${done.path}`);
    return;
  }
  const path = await pickTable();
  if (path) await previewLoads(path, start.fields.get('source').trim());
}

async function previewLoads(path, source) {
  const read = options =>
    attempt(() => call('import_loads', {project: state.project, path, source, create_boards: options.boards, drop_missing: options.drop}));
  let made = await read({boards: false, drop: false});
  if (!made) return;
  const area = h('div', {class: 'dlgb0'});
  const show = () => {
    const count = status => made.rows.filter(r => r.status === status).length;
    const useful = count('new') + count('changed') + (made.removed.length && $('#dialog [name=drop]')?.checked ? 1 : 0);
    area.replaceChildren(
      h('p', {}, `Новых ${count('new')}, изменённых ${count('changed')}, без изменений ${count('same')}, с ошибками ${count('error')}.`),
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
              ['Строка', 'Поз.', 'Наименование', 'Щит', 'Что будет'].map(t => h('th', {}, t)),
            ),
          ),
          h(
            'tbody',
            {},
            made.rows.map(r =>
              h(
                'tr',
                {class: `st-${r.status}`},
                h('td', {class: 'n'}, r.row),
                h('td', {}, r.position),
                h('td', {class: 'w'}, r.name),
                h('td', {}, r.board),
                h(
                  'td',
                  {class: 'w'},
                  h('b', {}, STATUS[r.status]),
                  [...r.problems, ...r.changes].length ? `: ${[...r.problems, ...r.changes].join('; ')}` : '',
                ),
              ),
            ),
          ),
        ),
      ),
      made.removed.length ? h('p', {class: 'note'}, `Нет в файле, но есть в проекте: ${made.removed.join(', ')}.`) : '',
    );
    const ok = $('#dialog .btn.pri');
    if (ok) ok.disabled = !useful;
  };
  const boards = tick('boards', 'Создать недостающие щиты с питанием от ВРУ', false);
  const drop = tick('drop', 'Удалить из проекта то, чего нет в файле', false);
  const waiting = ask(`Нагрузки раздела ${source}`, [area, boards, drop], [CANCEL, ['ok', 'Загрузить', true]], true);
  show();
  for (const node of [boards, drop]) {
    node.addEventListener('change', async () => {
      const next = await call('import_loads', {
        project: state.project,
        path,
        source,
        create_boards: $('input', boards).checked,
        drop_missing: $('input', drop).checked,
      }).catch(error => toast(error.message));
      if (next) made = next;
      show();
    });
  }
  const {choice} = await waiting;
  if (!choice) return;
  const loaded = made.rows.filter(r => r.status === 'new' || r.status === 'changed').length;
  change(project => (project.boards = made.project.boards));
  select({page: 'tree', line: null});
  toast(`Загружено линий: ${loaded}. Отменить — Ctrl+Z.`);
}

// --- карта селективности --------------------------------------------------------------------------------------------

/** Характеристики аппаратов от ввода до линии. Лист тот же, что в выпуске PDF. */
export async function showCurves(lineId) {
  const answer = await call('curves', {line_id: lineId});
  const legend =
    'Толстая линия — нижний аппарат. Если зоны не пересекаются, отключится только он. Вертикали — токи КЗ за нижним аппаратом и в конце линии.';
  await ask(
    answer.title,
    [h('div', {class: 'curves'}, svgNode(answer.svg)), h('p', {class: 'note'}, legend)],
    [['', 'Закрыть', true]],
    true,
  );
}
