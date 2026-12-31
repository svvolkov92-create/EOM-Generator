// Правка прямо на схеме: щелчок по ячейке или подписи открывает поле рядом с ней.
import {resetChoice, setChoice} from './actions.js';
import {$, h, options, toast} from './dom.js';
import {call} from './host.js';
import {closeFloat, openFloat, place} from './menu.js';
import {boardOf, change, lengthOf, lineOf, ownerOf, state, wayTitle} from './state.js';
import {num, parse, PHASES, STOVES, typed} from './words.js';

const reasons = offer => offer.problems.map(x => x.charAt(0).toLowerCase() + x.slice(1)).join('; ');
const CHOSEN = 'выбрано инженером из подходящих';
const row = (title, control) => h('label', {class: 'er'}, h('span', {}, title), control);
const input = (name, title, value, props = {}) =>
  row(title, h('input', {class: 'inp', name, value: typed(value), inputmode: 'decimal', autocomplete: 'off', ...props}));
const text = (name, title, value, props = {}) =>
  row(title, h('input', {class: 'inp', name, value, maxlength: 120, autocomplete: 'off', ...props}));
const button = (title, action, main = false) => {
  const node = h('button', {class: main ? 'btn sm pri' : 'btn sm', type: main ? 'submit' : 'button'}, title);
  if (action) node.addEventListener('click', action);
  return node;
};

/** Форма правки. apply(values) возвращает текст ошибки или ничего. */
function show(anchor, title, body, apply, extra = [], onTab = null) {
  const form = h(
    'form',
    {class: 'ed'},
    h('div', {class: 'mt'}, title),
    body,
    h('div', {class: 'eb'}, extra, button('Применить', null, true)),
  );
  const submit = () => {
    const problem = apply(Object.fromEntries(new FormData(form)), form);
    if (problem) toast(problem);
    else closeFloat();
    return !problem;
  };
  form.addEventListener('submit', event => {
    event.preventDefault();
    submit();
  });
  if (onTab) {
    form.addEventListener('keydown', event => {
      if (event.key !== 'Tab') return;
      event.preventDefault();
      if (submit()) onTab(event.shiftKey ? -1 : 1);
    });
  }
  openFloat(anchor, 'edit', form);
  const first = $('input, select', form);
  first?.focus({preventScroll: true});
  first?.select?.();
}

/** Tab в поле длины переходит к соседней линии той же схемы. */
function neighbour(id, step) {
  const cells = [...document.querySelectorAll('#view .hit[data-kind=cell][data-field=length]')];
  const next = cells[cells.findIndex(x => x.dataset.id === id) + step];
  if (next) openEditor('length', next.dataset.id, next.getBoundingClientRect());
}

const EDITORS = {
  name(line, anchor) {
    show(anchor, 'Потребитель', text('name', 'Название', line.name, {class: 'inp wide-inp'}), ({name}) => {
      if (!name.trim()) return 'Название не может быть пустым.';
      return change(() => (lineOf(line.id).name = name.trim()));
    });
  },

  phase(line, anchor) {
    const fixed = state.result?.boards[ownerOf(line.id).id]?.phase;
    if (fixed && fixed !== 'ABC') return toast(`Щит однофазный, все его линии на фазе ${fixed}.`);
    const select = h('select', {class: 'inp', name: 'phase'}, options(PHASES, line.phase));
    return show(anchor, line.name, row('Фаза', select), ({phase}) => change(() => (lineOf(line.id).phase = phase)));
  },

  length(line, anchor) {
    if (line.route.length > 1) return EDITORS.route(line, anchor);
    return show(
      anchor,
      line.name,
      input('length', 'Длина линии, м', lengthOf(line)),
      ({length}) => {
        const value = parse(length);
        if (value === null || value === undefined || value < 0) return 'Длина — число в метрах.';
        return change(() => (lineOf(line.id).route[0].length_m = value));
      },
      [button('Способ прокладки…', () => EDITORS.route(line, anchor))],
      step => neighbour(line.id, step),
    );
  },

  route(line, anchor) {
    const parts = h('div', {class: 'parts'});
    const add = (part = {way: line.route.at(-1).way, length_m: 0, diameter_mm: null, note: ''}) => {
      const remove = button('✕', () => {
        if (parts.children.length > 1) node.remove();
        else toast('У линии остаётся хотя бы один участок.');
      });
      remove.setAttribute('aria-label', 'Убрать участок');
      const ways = state.catalog.ways.map(w => [w.id, w.title]);
      const node = h(
        'div',
        {class: 'part'},
        h('select', {class: 'inp', name: 'way', 'aria-label': 'Способ прокладки'}, options(ways, part.way)),
        h('input', {class: 'inp', name: 'length', value: typed(part.length_m), 'aria-label': 'Длина участка, м', inputmode: 'decimal'}),
        h('input', {
          class: 'inp',
          name: 'diameter',
          value: typed(part.diameter_mm),
          'aria-label': 'Диаметр трубы, мм',
          inputmode: 'numeric',
        }),
        h('input', {class: 'inp', name: 'note', value: part.note, maxlength: 100, 'aria-label': 'Примечание'}),
        remove,
      );
      const pipe = () => ($('[name=diameter]', node).disabled = !state.catalog.ways.find(w => w.id === $('select', node).value).pipe);
      $('select', node).addEventListener('change', pipe);
      pipe();
      parts.append(node);
      place(anchor);
    };
    const head = h(
      'div',
      {class: 'part head'},
      ['Способ', 'Длина, м', 'Ø, мм', 'Примечание', ''].map(x => h('span', {}, x)),
    );
    const everywhere = h(
      'label',
      {class: 'chkl'},
      h('input', {type: 'checkbox', name: 'all'}),
      'Те же способы и диаметры у всех линий этого щита',
    );
    show(
      anchor,
      `Прокладка: ${line.name}`,
      [head, parts, h('p', {class: 'note'}, 'Допустимый ток берётся по худшему участку.'), line.route.length === 1 && everywhere],
      (values, form) => {
        const route = [...parts.children].map(node => {
          const [way, length, diameter, note] = ['way', 'length', 'diameter', 'note'].map(name => $(`[name=${name}]`, node));
          return {
            way: way.value,
            length_m: parse(length.value),
            diameter_mm: diameter.disabled ? null : parse(diameter.value),
            note: note.value.trim(),
          };
        });
        if (route.some(x => typeof x.length_m !== 'number' || x.diameter_mm === undefined)) return 'Длина и диаметр — числа.';
        return change(() => {
          lineOf(line.id).route = route;
          if (!$('[name=all]', form)?.checked || route.length > 1) return;
          for (const other of ownerOf(line.id).lines) {
            if (other.route.length === 1) other.route = [{...route[0], length_m: other.route[0].length_m}];
          }
        });
      },
      [button('Добавить участок', () => add())],
    );
    line.route.forEach(add);
    $('.part:not(.head) [name=length]', parts)?.select();
  },

  load(line, anchor) {
    const {load, fixed} = line;
    const inFloor = ownerOf(line.id).floors.length > 0;
    const flats = load?.kind === 'flats';
    const now = state.result?.lines[line.id];
    const reset = () => {
      closeFloat();
      change(() => (lineOf(line.id).fixed = null));
    };
    const body = [
      load && !inFloor && input('qty', flats ? 'Квартир' : 'Количество', load.qty),
      load && !flats && input('unit', 'Мощность одного, кВт', load.unit_kw),
      flats && row('Плиты', h('select', {class: 'inp', name: 'stove'}, options(Object.entries(STOVES), load.stove))),
      inFloor && h('p', {class: 'note'}, 'Нагрузка квартиры — по табл. 7.1 СП 256. Другую задают для всего стояка.'),
      !inFloor &&
        h(
          'fieldset',
          {},
          h('legend', {}, 'Задать расчётную нагрузку вместо посчитанной'),
          input('p', 'Рр, кВт', fixed?.p_kw, {placeholder: typed(now?.p && Math.round(now.p * 100) / 100)}),
          input('cos', 'cos φ', fixed?.cos ?? (now ? Math.round(now.cos * 100) / 100 : 0.9)),
          text('reason', 'Причина', fixed?.reason ?? '', {placeholder: 'например, задание ОВ'}),
        ),
    ];
    show(anchor, line.board_id ? `Нагрузка: ${boardOf(line.board_id).name}` : line.name, body, values => save(values), [
      fixed && button('Вернуть расчёт', reset),
    ]);

    function save(values) {
      const [qty, unit, p, cos] = ['qty', 'unit', 'p', 'cos'].map(name => (name in values ? parse(values[name]) : null));
      if ([qty, unit, p, cos].includes(undefined)) return 'Проверьте числа.';
      if (p !== null && (p <= 0 || cos === null || cos <= 0 || cos > 1)) return 'Рр больше нуля, cos φ от 0 до 1.';
      if (p !== null && !values.reason.trim()) return 'Укажите причину: она попадёт в отчёт.';
      return change(() => {
        const target = lineOf(line.id);
        if (qty !== null) target.load.qty = qty;
        if (unit !== null) target.load.unit_kw = unit;
        if (values.stove) target.load.stove = values.stove;
        target.fixed = p === null ? null : {p_kw: p, cos, reason: values.reason.trim()};
      });
    }
  },

  device: (line, anchor) => offers(line, anchor, 'devices'),
  cable: (line, anchor) => offers(line, anchor, 'cables'),
};

/** Список вариантов: подходящие сразу, остальные — с указанием, чем нарушена норма, и с причиной инженера. */
async function offers(line, anchor, kind) {
  const devices = kind === 'devices';
  const manual = devices ? line.device_a : line.cable_mm2 || line.brand;
  const answer = await call('offers', {project: state.project, line_id: line.id});
  if (lineOf(line.id) !== line) return; // пока считали, линию удалили или отменили правку
  const list = answer[kind];
  const good = list.filter(x => !x.problems.length || x.current);
  const other = list.filter(x => !good.includes(x));
  const pick = (offer, reason) => {
    closeFloat();
    setChoice(
      line.id,
      devices ? {device_a: offer.rated} : {cable_mm2: offer.mm2, brand: line.build === 'busbar' ? null : offer.brand},
      reason,
    );
  };
  const item = offer => {
    const node = h(
      'button',
      {class: `offer ${offer.current ? 'on' : ''}`, type: 'button'},
      h('b', {}, offer.title),
      h('span', {}, offer.current ? 'сейчас' : offer.note && `кабель ${offer.note}`),
      offer.problems.length > 0 && h('small', {}, `Не выполнено: ${reasons(offer)}`),
    );
    node.addEventListener('click', () => (offer.problems.length ? explain(offer) : pick(offer, CHOSEN)));
    return node;
  };
  const auto = h(
    'button',
    {class: `offer ${manual ? '' : 'on'}`, type: 'button'},
    h('b', {}, 'Автоматически'),
    h('span', {}, 'подбирает программа'),
  );
  auto.addEventListener('click', () => {
    closeFloat();
    if (manual) resetChoice(line.id, kind);
  });
  const title = `${devices ? 'Автомат' : 'Кабель'}: ${line.board_id ? boardOf(line.board_id).name : line.name}`;
  const body = h(
    'div',
    {class: 'ed offers'},
    h('div', {class: 'mt'}, title),
    auto,
    good.map(item),
    other.length > 0 && h('details', {open: !good.length}, h('summary', {}, `Не подходят: ${other.length}`), other.map(item)),
    !devices && h('p', {class: 'note'}, 'Других марок в списке нет? Включите их в окне «Подобрать кабели и автоматы…».'),
  );
  $('details', body)?.addEventListener('toggle', () => place(anchor));
  openFloat(anchor, 'edit', body);

  function explain(offer) {
    const warning = h('p', {class: 'note bad'}, `Не выполнено: ${reasons(offer)}. Проверка покажет ошибку.`);
    show(anchor, offer.title, [warning, text('reason', 'Причина замены', '')], ({reason}) => {
      if (!reason.trim()) return 'Укажите причину: она попадёт в отчёт.';
      return setChoice(
        line.id,
        devices ? {device_a: offer.rated} : {cable_mm2: offer.mm2, brand: line.build === 'busbar' ? null : offer.brand},
        reason.trim(),
      );
    });
  }
}

export function openEditor(field, id, anchor) {
  const line = lineOf(id);
  if (line) return EDITORS[field](line, anchor);
  return undefined;
}

export const routeText = line =>
  line.route.length === 1 ? wayTitle(line.route[0]) : line.route.map(x => `${wayTitle(x)} ${num(x.length_m, 1)} м`).join('; ');
