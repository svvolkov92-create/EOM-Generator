// Выпуск: какие документы и какие листы, что ещё не готово.
import {h, svgNode} from './dom.js';
import {count} from './effect.js';
import {call} from './host.js';
import {heading} from './pages.js';
import {errors, state} from './state.js';

const PAPERS = [
  ['dxf', 'Схемы, DXF.', 'Отмеченные листы, для AutoCAD и nanoCAD.'],
  ['pdf', 'Схемы, PDF.', 'Те же листы одним файлом, с оглавлением.'],
  ['xlsx', 'Таблицы, XLSX.', 'Нагрузки, токи КЗ, кабельный журнал, спецификация.'],
  ['curves', 'Карты селективности, PDF.', 'Характеристики автоматов от ввода до групповой линии.'],
  ['docx', 'Расчёт, DOCX.', 'Формулы, подстановки, источники, допущения и замены.'],
];

export const isPicked = id => !state.sheets || state.sheets.has(id);
/** Листы, которых не было в последнем выпуске или которые с тех пор стали другими. */
export const changedSheets = () => state.result.sheets.filter(s => state.project.released?.sheets[s.id] !== s.print);

function ready() {
  const {info} = state.project;
  const bad = errors().length;
  const left = state.result.issues.filter(i => i.level !== 'error' && !i.accepted).length;
  const signs = [
    ['author', 'Разработал'],
    ['checker', 'Проверил'],
    ['chief', 'ГИП'],
  ].filter(([key]) => !info[key]);
  return [
    [!bad, bad ? `Ошибок проверки: ${bad}. Можно записать только черновик.` : 'Ошибок проверки нет', {tab: 'checks'}],
    [!left, left ? `Замечаний без решения: ${left}` : 'Все замечания исправлены или приняты', {tab: 'checks'}],
    [
      !signs.length,
      signs.length ? `Не заполнены подписи: ${signs.map(([, title]) => title).join(', ')}` : 'Подписи заполнены',
      {jump: 'Объект'},
    ],
    [Boolean(info.code), info.code ? `Шифр: ${info.code}` : 'Не задан шифр: его не будет в штампе', {jump: 'Объект'}],
    [!state.dirty, state.dirty ? 'Проект не сохранён' : 'Проект сохранён', {act: 'save'}],
  ];
}

export function release() {
  const {sheets} = state.result;
  const last = state.project.released;
  const changed = changedSheets();
  const picked = sheets.filter(s => isPicked(s.id));
  const drawings = state.papers.has('dxf') || state.papers.has('pdf');
  const draft = errors().length > 0;
  return [
    heading('Выпуск комплекта', 'Проверяет и подписывает ответственный специалист.'),
    h(
      'div',
      {class: 'g2'},
      h(
        'div',
        {class: 'card'},
        h('h2', {}, 'Готовность'),
        ready().map(([ok, text, go]) =>
          h(
            'div',
            {class: 'ready'},
            h('span', {class: ok ? 'ok' : 'no', 'aria-label': ok ? 'готово' : 'не готово'}, ok ? '✓' : '!'),
            h('span', {}, text),
            !ok && h('button', {class: 'btn sm', data: go}, go.act ? 'Сохранить' : 'Перейти'),
          ),
        ),
      ),
      h(
        'div',
        {class: 'card'},
        h('h2', {}, 'Документы'),
        PAPERS.map(([id, title, text]) =>
          h(
            'label',
            {class: 'pick'},
            h('input', {type: 'checkbox', checked: state.papers.has(id), data: {document: id, key: `doc-${id}`}}),
            h('span', {}, h('b', {}, title), ` ${text}`),
          ),
        ),
        h(
          'div',
          {class: 'da'},
          h(
            'button',
            {
              class: 'btn pri',
              data: {release: draft ? 'draft' : 'final'},
              disabled: !state.papers.size || (drawings && !picked.length),
            },
            draft ? 'Записать черновик…' : 'Выпустить…',
          ),
        ),
      ),
    ),
    h(
      'div',
      {class: `card below ${drawings ? '' : 'off'}`},
      h('h2', {}, `Листы: ${picked.length} из ${sheets.length}`),
      h(
        'div',
        {class: 'sift in'},
        h('button', {class: 'btn sm', data: {pickSheets: 'all'}}, 'Все'),
        h(
          'button',
          {class: 'btn sm', data: {pickSheets: 'changed'}, disabled: !last || !changed.length},
          last ? `Изменённые: ${changed.length}` : 'Изменённые',
        ),
        h('button', {class: 'btn sm', data: {pickSheets: 'none'}}, 'Снять отметки'),
        h(
          'span',
          {class: 'note'},
          last
            ? `Последний выпуск — ${last.at.split('-').reverse().join('.')}. С тех пор ${changed.length ? `изменилось: ${count(changed.length, 'лист', 'листа', 'листов')}` : 'листы не менялись'}.`
            : 'После первого выпуска программа будет показывать, какие листы изменились.',
        ),
      ),
      h(
        'div',
        {class: 'sheets'},
        sheets.map((s, i) => plate(s, i, last && changed.includes(s))),
      ),
    ),
  ];
}

const plate = (s, i, fresh) =>
  h(
    'label',
    {class: `sheet ${isPicked(s.id) ? 'on' : ''}`},
    h('span', {class: 'pic', data: {thumb: s.id, print: `${s.print}-${i}`}}),
    h(
      'span',
      {class: 'cap'},
      h('input', {
        type: 'checkbox',
        checked: isPicked(s.id),
        'aria-label': `Лист ${i + 1}. ${s.title}`,
        data: {pickSheet: s.id, key: `sheet-${s.id}`},
      }),
      h('span', {}, h('b', {}, `${i + 1}. `), s.title, h('small', {}, `${s.format}${fresh ? ', изменён' : ''}`)),
    ),
  );

// --- картинки листов ------------------------------------------------------------------------------------------------

const pictures = new Map(); // отпечаток листа → картинка; одинаковые листы второй раз не запрашиваются
const LIMIT = 300;

/** Картинка запрашивается, когда лист показался на экране. */
const watcher = new IntersectionObserver(entries => {
  for (const {isIntersecting, target} of entries) {
    if (!isIntersecting) continue;
    watcher.unobserve(target);
    draw(target);
  }
});

async function draw(node) {
  const {thumb, print} = node.dataset;
  const key = `${thumb}/${print}`;
  if (!pictures.has(key)) {
    const answer = await call('sheet', {sheet_id: thumb}).catch(() => null);
    if (!answer) return;
    if (pictures.size >= LIMIT) pictures.clear();
    const picture = svgNode(answer.svg);
    picture.querySelectorAll('.hit').forEach(x => x.remove());
    pictures.set(key, picture);
  }
  node.replaceChildren(pictures.get(key).cloneNode(true));
}

export function drawThumbs() {
  watcher.disconnect();
  for (const node of document.querySelectorAll('[data-thumb]')) {
    const known = pictures.get(`${node.dataset.thumb}/${node.dataset.print}`);
    if (known) node.replaceChildren(known.cloneNode(true));
    else watcher.observe(node);
  }
}
