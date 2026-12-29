// Перенос щитов и линий мышью: строки таблицы и дерево слева — средствами браузера, структурная схема — своими.
import {moveLine} from './actions.js';
import {$, h} from './dom.js';
import {feeders, root, state} from './state.js';

let dragged = null;

const dropPlace = event => event.target.closest?.('[data-drop]');
const clear = () => document.querySelectorAll('.over').forEach(x => x.classList.remove('over'));
const finish = place => {
  const {drop, section} = place.dataset;
  moveLine(dragged, drop, section && Number(section));
};

document.addEventListener('dragstart', event => {
  const row = event.target.closest?.('[data-drag]');
  if (!row) return;
  dragged = row.dataset.drag;
  event.dataTransfer.setData('text/plain', dragged); // с пустыми данными Chromium перетаскивание не начинает
  event.dataTransfer.effectAllowed = 'move';
});
document.addEventListener('dragover', event => {
  const place = dragged && dropPlace(event);
  clear();
  if (!place) return;
  event.preventDefault();
  place.classList.add('over');
});
document.addEventListener('drop', event => {
  const place = dragged && dropPlace(event);
  if (!place) return;
  event.preventDefault();
  finish(place);
  dragged = null;
});
document.addEventListener('dragend', () => {
  dragged = null;
  clear();
});

// --- на структурной схеме -------------------------------------------------------------------------------------------

const START = 6; // пикселей: меньше — это щелчок
let grab = null;

const boardUnder = event => document.elementFromPoint(event.clientX, event.clientY)?.closest('#view .hit');
const target = event => {
  const hit = boardUnder(event);
  if (hit?.dataset.kind === 'board' && hit.dataset.id !== grab.board) return {node: hit, drop: hit.dataset.id};
  if (hit?.dataset.kind === 'section') return {node: hit, drop: root().id, section: Number(hit.dataset.id)};
  return null;
};
const release = () => {
  grab?.ghost?.remove();
  grab = null;
  document.body.classList.remove('dragging');
  clear();
};

document.addEventListener('pointerdown', event => {
  const hit = event.button === 0 && state.page === 'tree' && event.target.closest?.('#view .hit[data-kind=board]');
  if (!hit || hit.dataset.id === root().id) return;
  grab = {board: hit.dataset.id, x: event.clientX, y: event.clientY, ghost: null};
});
document.addEventListener('pointermove', event => {
  if (!grab) return;
  if (!grab.ghost) {
    if (Math.hypot(event.clientX - grab.x, event.clientY - grab.y) < START) return;
    grab.ghost = h('div', {class: 'ghost'}, state.project.boards.find(b => b.id === grab.board).name);
    document.body.append(grab.ghost);
    document.body.classList.add('dragging');
  }
  grab.ghost.style.left = `${event.clientX + 12}px`;
  grab.ghost.style.top = `${event.clientY + 12}px`;
  clear();
  target(event)?.node.classList.add('over');
});
document.addEventListener('pointerup', event => {
  if (!grab?.ghost) return release();
  const place = target(event);
  const line = feeders().get(grab.board)?.line;
  release();
  $('#view').addEventListener('click', stop, {capture: true, once: true}); // отпускание кнопки — ещё не щелчок по щиту
  setTimeout(() => $('#view').removeEventListener('click', stop, {capture: true}));
  if (place && line) moveLine(line.id, place.drop, place.section);
  return undefined;
});
document.addEventListener('pointercancel', release);
document.addEventListener('keydown', event => event.key === 'Escape' && release());

const stop = event => event.stopPropagation();
