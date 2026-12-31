// Связь с модулем расчёта и окнами системы. В установленной программе — Tauri, при разработке — локальный сервер.
import {ask, h} from './dom.js';

const tauri = window.__TAURI__;
let number = 0;

export class Refusal extends Error {
  constructor(answer) {
    super(answer.error);
    this.kind = answer.kind;
  }
}

export async function call(cmd, args = {}) {
  const request = JSON.stringify({id: ++number, cmd, args});
  const answer = tauri ? JSON.parse(await tauri.core.invoke('engine', {request})) : await post(request);
  if (!answer.ok) throw new Refusal(answer);
  return answer.result;
}

async function post(body) {
  const response = await fetch('/rpc', {method: 'POST', headers: {'Content-Type': 'application/json'}, body});
  if (!response.ok) throw new Error(`Модуль расчёта не ответил: ${response.status}`);
  return response.json();
}

const FILTER = [{name: 'Проект ЭОМ', extensions: ['eom']}];

export const pickFile = () => (tauri ? tauri.dialog.open({filters: FILTER, multiple: false}) : typed('Полный путь к проекту .eom'));

const PLAN = [{name: 'Чертёж DXF', extensions: ['dxf']}];

export const pickPlan = () => (tauri ? tauri.dialog.open({filters: PLAN, multiple: false}) : typed('Полный путь к плану .dxf'));

const TABLE = [{name: 'Таблица Excel', extensions: ['xlsx']}];

export const pickTable = () => (tauri ? tauri.dialog.open({filters: TABLE, multiple: false}) : typed('Полный путь к таблице .xlsx'));

export const pickTarget = name =>
  tauri ? tauri.dialog.save({filters: FILTER, defaultPath: `${name}.eom`}) : typed('Куда сохранить, полный путь .eom');

export const pickFolder = () => (tauri ? tauri.dialog.open({directory: true, multiple: false}) : typed('Папка для комплекта, полный путь'));

async function typed(title) {
  const field = h('input', {class: 'inp', name: 'path', 'aria-label': title});
  const {choice, fields} = await ask(title, field, [
    ['', 'Отмена'],
    ['ok', 'Готово', true],
  ]);
  return choice ? String(fields.get('path')).trim() || null : null;
}

export const canReveal = Boolean(tauri);
export const reveal = path => tauri.core.invoke('reveal', {path});

/** Спросить перед закрытием окна, если есть несохранённые изменения. */
export function guardClose(mayClose) {
  if (!tauri) return;
  const current = tauri.window.getCurrentWindow();
  current.onCloseRequested(async event => {
    event.preventDefault();
    if (await mayClose()) await current.destroy();
  });
}
