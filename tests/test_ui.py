"""Окно программы в настоящем браузере. Запуск: EOM_UI_TESTS=1 pytest tests/test_ui.py"""

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest
from openpyxl import Workbook

pytestmark = pytest.mark.skipif(not os.environ.get("EOM_UI_TESTS"), reason="нужен браузер: EOM_UI_TESTS=1")


@pytest.fixture(scope="module")
def url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, "-m", "eom_engine", "--http", str(port)])
    address = f"http://127.0.0.1:{port}/"
    for _ in range(100):
        try:
            urllib.request.urlopen(address, timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    yield address
    server.terminate()
    server.wait(10)


@pytest.fixture
def page(url):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        tab = browser.new_context(viewport={"width": 1500, "height": 950}).new_page()
        problems: list[str] = []
        tab.on("pageerror", lambda e: problems.append(str(e)))
        tab.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        tab.goto(url)
        tab.wait_for_selector("#view svg")
        yield tab
        assert not problems
        browser.close()


def row(page, name):
    return page.locator("#page tr", has_text=name).first


def open_board(page, name):
    page.locator("#nav button[data-board]", has_text=name).first.click()
    page.wait_for_function("name => document.querySelector('.name')?.value === name", arg=name)


def test_tree_shows_nested_boards(page):
    assert "Щитов 12, ступеней 3" in page.inner_text("#page")
    assert page.locator("#view .hit[data-kind=board]").count() == 12
    assert page.locator("#view .hit[data-kind=section]").count() == 2


def test_edit_recalculates_and_keeps_the_cursor(page):
    open_board(page, "ЩС-ИТП")
    before = page.locator("#page tr[data-pick]").nth(0).inner_text()
    field = page.locator("#page tr[data-pick]").nth(0).get_by_label("Мощность одного, кВт")
    field.fill("7,5")
    page.wait_for_function("t => document.querySelector('#page tr[data-pick]').innerText !== t", arg=before)
    field = page.locator("#page tr[data-pick]").nth(0).get_by_label("Мощность одного, кВт")
    assert field.input_value() == "7,5"
    assert field.evaluate("e => e === document.activeElement")
    page.keyboard.press("Control+z")
    page.wait_for_function("() => document.querySelector('#undo').disabled")


def test_bad_value_is_explained_and_does_not_break_the_screen(page):
    open_board(page, "ЩС-ИТП")
    page.locator("#page tr[data-pick]").nth(0).get_by_label("Длина, м").fill("99999")
    page.wait_for_selector("#problem:not([hidden])")
    assert "длина: не больше 5000" in page.inner_text("#problem")
    page.keyboard.press("Control+z")
    page.wait_for_selector("#problem", state="hidden")


def test_move_board_by_drag_and_undo(page):
    page.get_by_text("Только щиты").first.click()  # всё дерево на экране, прокрутка не мешает
    source = page.locator("tr[data-drop=light]")
    source.drag_to(page.locator("tr[data-drop=odn]"))
    page.wait_for_function("() => document.querySelector('#toast').textContent.includes('ЩС-ОДН')")
    page.locator("tr[data-drop=light]").click()
    assert "ВРУ › ЩС-ОДН" in page.inner_text("#side")


def test_board_cannot_feed_itself(page):
    page.locator("tr[data-drop=shop]").click()
    values = page.locator("#side select[data-move] option").evaluate_all("o => o.map(x => x.value)")
    assert "shop" not in values
    assert "light" not in values
    assert "floor1" not in values  # этажный щит питает только квартиры
    assert "odn" in values


def cell(page, line, field):
    return page.locator(f"#view .hit[data-kind=cell][data-id='{line}'][data-field={field}]")


def lines_of(page, board):
    """Идентификаторы линий щита в порядке схемы."""
    page.wait_for_function("b => document.querySelector('#sheetTitle').textContent.includes(b)", arg=board)
    return page.locator("#view .hit[data-kind=line]").evaluate_all("x => x.map(e => e.dataset.id)")


def toasted(page, text):
    page.wait_for_function("t => document.querySelector('#toast').textContent.includes(t)", arg=text)


def test_length_is_typed_on_the_scheme_and_tab_goes_on(page):
    open_board(page, "ЩО")
    first, second = lines_of(page, "ЩО")[:2]
    cell(page, first, "length").click()
    page.keyboard.type("33,5")
    page.keyboard.press("Tab")
    page.keyboard.type("44")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('33,5')")
    lengths = page.locator("#page tr[data-pick]").get_by_label("Длина, м").evaluate_all("x => x.map(e => e.value)")
    assert lengths[:2] == ["33,5", "44"]
    assert second != first


def test_load_is_overridden_on_the_scheme_and_returned(page):
    cell(page, "f_shop", "device").wait_for()
    page.locator("#view .hit[data-kind=board][data-id=shop]").click(button="right")
    page.get_by_role("menuitem", name="Задать нагрузку…").click()
    page.get_by_label("Рр, кВт").fill("30")
    page.keyboard.press("Enter")
    toasted(page, "причину")
    page.get_by_label("Причина").fill("задание арендатора")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('#side').innerText.includes('Задано: 30 кВт')")
    page.locator("#side [data-edit=load]").click()
    page.get_by_text("Вернуть расчёт").click()
    page.wait_for_function("() => !document.querySelector('#side').innerText.includes('Задано')")


def test_suitable_cable_is_one_click_and_unsuitable_needs_a_reason(page):
    open_board(page, "ЩО")
    line = lines_of(page, "ЩО")[0]
    cell(page, line, "cable").click()
    page.locator(".offers > .offer", has_text="3×4").click()
    page.wait_for_function("() => document.querySelector('#side').innerText.includes('ВВГнг(А)-LS 3×4')")
    page.locator("#nav button[data-page=tree]").click()
    cell(page, "f_shop", "cable").click()
    page.locator(".offers summary").click()
    page.locator(".offers details .offer").first.click()
    page.get_by_text("Применить").click()
    toasted(page, "причину")
    page.get_by_label("Причина замены").first.fill("есть на складе")
    page.locator("#float").get_by_text("Применить").click()
    page.wait_for_function("() => document.querySelector('#side').innerText.includes('есть на складе')")
    page.get_by_text("Вернуть автоматический подбор").click()
    page.wait_for_function("() => !document.querySelector('#side').innerText.includes('есть на складе')")


def test_route_is_written_by_parts(page):
    open_board(page, "ЩО")
    line = lines_of(page, "ЩО")[0]
    cell(page, line, "route").click()
    page.get_by_text("Добавить участок").click()
    part = page.locator("#float .parts .part").nth(1)
    part.get_by_label("Способ прокладки").select_option(label="труба ПНД")
    part.get_by_label("Длина участка, м").fill("12")
    part.get_by_label("Диаметр трубы, мм").fill("25")
    page.locator("#float").get_by_text("Применить").click()
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ПНД')")
    assert "Ø25" in page.inner_text("#side")


def test_brands_are_asked_before_selection(page):
    page.locator("#page [data-act=autoSelect]").click()
    for name in ("ВВГнг(А)-LS", "АсВВГнг(А)-LS"):
        page.get_by_label(f"{name}: Питающие линии", exact=True).uncheck()
    assert page.locator("#dialog .btn.pri").is_disabled()
    page.get_by_label("ППГнг(А)-HF: Питающие линии").check()
    page.locator("#dialog").get_by_label("Решения, принятые вручную").select_option("all")
    page.locator("#dialog").get_by_role("button", name="Подобрать").click()
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ППГнг(А)-HF')")
    assert "АсВВГ" not in page.inner_text("#view")


def test_menu_enters_copies_and_removes(page):
    def menu(board, item):
        page.locator(f"#view .hit[data-kind=board][data-id={board}]").click(button="right")
        page.get_by_role("menuitem", name=item, exact=True).click()

    menu("vent", "Копировать")
    menu("shop", "Вставить сюда")
    toasted(page, "ЩВ-2: добавлено в ЩСКП")
    page.wait_for_function("() => document.querySelectorAll('#view .hit[data-kind=board]').length === 13")
    menu("vent", "Удалить щит")
    page.locator("#dialog").get_by_role("button", name="Удалить").click()
    page.wait_for_function("() => document.querySelectorAll('#view .hit[data-kind=board]').length === 12")
    menu("shop", "Войти в щит")
    page.wait_for_function("() => document.querySelector('.name').value === 'ЩСКП'")
    page.keyboard.press("Control+z")
    page.keyboard.press("Control+z")
    page.wait_for_function("() => document.querySelector('#undo').disabled")


def centre(page, selector):
    box = page.locator(selector).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_board_is_dragged_on_the_scheme(page):
    page.locator("#modes [data-mode=scheme]").click()
    page.wait_for_timeout(200)
    page.mouse.move(*centre(page, "#view .hit[data-kind=board][data-id=light]"))
    page.mouse.down()
    page.mouse.move(*centre(page, "#view .hit[data-kind=board][data-id=itp]"), steps=5)
    assert page.locator(".ghost").inner_text() == "ЩО"
    page.mouse.up()
    toasted(page, "Питание теперь от ЩС-ИТП")
    page.wait_for_timeout(400)
    page.mouse.move(*centre(page, "#view .hit[data-kind=board][data-id=itp]"))
    page.mouse.down()
    page.mouse.move(*centre(page, "#view .hit[data-kind=section][data-id='2']"), steps=5)
    page.mouse.up()
    toasted(page, "ВРУ, секция 2")


def test_double_click_enters_the_board(page):
    page.locator("#view .hit[data-kind=board][data-id=vent]").dblclick()
    page.wait_for_function("() => document.querySelector('.name')?.value === 'ЩВ'")


def test_floor_boards_are_made_by_the_form(page):
    page.locator("#page [data-act=floors]").click()
    dialog = page.locator("#dialog")
    dialog.get_by_label("Последний жилой этаж").fill("")
    page.wait_for_function("() => document.querySelector('.answer').textContent === 'Заполните числа.'")
    assert dialog.locator(".btn.pri").is_disabled()
    dialog.get_by_label("Последний жилой этаж").fill("13")
    dialog.get_by_label("Щитов на этаже").fill("2")
    page.wait_for_function("() => document.querySelector('.answer').textContent.includes('Квартир 96, № 1–96')")
    assert "ЩЭ2.1 … ЩЭ13.2" in dialog.inner_text()
    dialog.get_by_role("button", name="Создать щиты и схемы").click()
    toasted(page, "Создано этажных щитов: 24")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('Таблица фазировки квартир')")
    assert "Этажные щиты стояка: 6" in page.inner_text("#page")
    assert page.locator("#problem").is_hidden()


def test_edit_window_renames_and_moves(page):
    page.locator("#nav button[data-board=vent]").click(button="right")
    page.get_by_role("menuitem", name="Изменить…").click()
    dialog = page.locator("#dialog")
    dialog.get_by_label("Обозначение щита").fill("ЩВ-1")
    dialog.get_by_label("Питается от").select_option(label="\u00a0\u00a0ЩСКП")
    dialog.get_by_role("button", name="Применить").click()
    toasted(page, "Питание теперь от ЩСКП")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ЩВ-1')")


def test_project_text_is_never_markup(page):
    open_board(page, "ЩО")
    page.locator("#page tr[data-pick]").nth(0).get_by_label("Потребитель").fill("<img src=x onerror=alert(1)>")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('<img')")
    assert page.locator("#page img, #view img").count() == 0


def test_every_page_opens(page):
    for name in ("project", "loads", "faults", "selectivity", "checks", "journal", "spec", "release"):
        page.locator(f"#nav button[data-page={name}]").click()
        assert page.locator("#page h1").count() == 1


def test_save_and_export(page, tmp_path):
    page.keyboard.press("Control+s")
    page.get_by_label("Куда сохранить, полный путь .eom").fill(str(tmp_path / "Дом.eom"))
    page.get_by_text("Готово").click()
    page.wait_for_function("() => document.querySelector('#toast').textContent === 'Проект сохранён'")
    page.locator("#nav button[data-page=release]").click()
    page.locator("[data-release=final]").click()
    page.get_by_label("Папка для комплекта, полный путь").fill(str(tmp_path))
    page.get_by_text("Готово").click()
    page.wait_for_function("() => document.querySelector('#dialog').innerText.includes('Комплект записан')")
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".docx", ".dxf", ".eom", ".pdf", ".pdf", ".xlsx"]


def test_foreign_page_cannot_command_the_engine(url):
    request = urllib.request.Request(  # noqa: S310
        url + "rpc", b"{}", {"Content-Type": "application/json", "Origin": "http://evil.example"}
    )
    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(request, timeout=5)  # noqa: S310
    assert caught.value.code == 403


def test_loads_come_from_excel(page, tmp_path):
    book = Workbook()
    book.active.append(["Позиция", "Наименование", "Щит", "Вид нагрузки", "Количество", "Мощность одного, кВт", "Фаз"])
    book.active.append(["В7", "Вентилятор В7", "ЩВ", "Насос, вентилятор", 1, "1,1", 3])
    book.active.append(["В8", "Вентилятор В8", "ЩВ-9", "Насос, вентилятор", 1, 2, 3])
    book.save(tmp_path / "ОВ.xlsx")
    page.locator("#page [data-act=importLoads]").click()
    page.get_by_text("Выбрать файл…").click()
    page.get_by_label("Полный путь к таблице .xlsx").fill(str(tmp_path / "ОВ.xlsx"))
    page.get_by_text("Готово").click()
    page.wait_for_function("() => document.querySelector('#dialog').innerText.includes('Новых 1')")
    assert "«ЩВ-9» нет в проекте" in page.inner_text("#dialog")
    page.get_by_text("Создать недостающие щиты").click()
    page.wait_for_function("() => document.querySelector('#dialog').innerText.includes('Новых 2')")
    page.locator("#dialog").get_by_role("button", name="Загрузить").click()
    toasted(page, "Загружено линий: 2")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ЩВ-9')")
    assert page.locator("#problem").is_hidden()


def test_fire_panel_mark_is_checked(page):
    open_board(page, "ЩСКП")
    page.get_by_label("Назначение").select_option("fire")
    page.wait_for_function("() => document.querySelector('#nav .b.e') !== null")
    page.locator("#nav button[data-page=checks]").click()
    assert "Посторонняя нагрузка на ПЭСПЗ" in page.inner_text("#page")


def test_flat_panel_opens_and_is_edited(page):
    open_board(page, "ЩК")
    assert "квартир: 64" in page.inner_text("#page")
    page.locator("#page [data-act=addLine]").click()
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('Новая группа')")
    page.locator("#page [data-act=removeBoard]").click()
    toasted(page, "ЩК удалён")
    page.wait_for_function("() => !document.querySelector('#nav').innerText.includes('ЩК\\n')")
    assert page.locator("#problem").is_hidden()


def test_busbar_is_chosen_for_a_riser(page):
    page.locator("#view .hit[data-kind=board][data-id=floor1]").click()
    page.locator("#side").get_by_label("Чем выполнена").select_option("busbar")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ШМА 5')")
    page.locator("#side [data-edit=cable]").click()
    page.locator(".offers .offer", has_text="400 А").click()
    page.wait_for_function("() => document.querySelector('#side').innerText.includes('ШМА 5 400 А')")


def test_own_positions_reach_the_specification(page):
    page.locator("#nav button[data-page=spec]").click()
    page.locator("[data-act=addExtra]").click()
    page.locator(".extras").get_by_label("Наименование").last.fill("Коробка ответвительная IP55")
    page.wait_for_function("() => document.querySelector('.wide').innerText.includes('Коробка ответвительная IP55')")


def test_office_settings_start_the_next_project(page):
    page.locator("#nav button[data-page=project]").click()
    page.get_by_label("Освещение не тоньше, мм²").select_option("2.5")
    page.get_by_text("Сохранить как настройки отдела").click()
    toasted(page, "Настройки отдела сохранены")
    page.locator("[data-act=new]").click()
    page.get_by_role("button", name="Не сохранять").click()
    page.get_by_role("button", name="Пустой").click()
    page.wait_for_function("() => document.querySelector('#title').textContent === 'Новый объект'")
    page.locator("#nav button[data-page=project]").click()
    assert page.get_by_label("Освещение не тоньше, мм²").input_value() == "2.5"


def test_levels_are_typed_line_by_line(page):
    page.locator("#nav button[data-page=project]").click()
    page.get_by_label("Этажи и отметки").fill("Подвал\nКровля\n")
    page.wait_for_timeout(400)
    assert page.locator("#problem").is_hidden()
    assert page.get_by_label("Этажи и отметки").input_value() == "Подвал\nКровля\n"


def test_selectivity_is_explained_and_shown_on_curves(page):
    open_board(page, "ЩС-ОДН")
    page.locator("#page tr[data-pick]").nth(5).click()
    page.wait_for_function("() => document.querySelector('#side').textContent.includes('Селективность при КЗ')")
    assert "3P C20" in page.inner_text("#side")
    page.locator("#side [data-curves]").click()
    page.wait_for_selector("#dialog .curves svg")
    assert "Карта селективности. ЩС-ОДН, QF6" in page.inner_text("#dialog")
    page.keyboard.press("Escape")
    page.locator("#nav button[data-page=project]").click()
    page.get_by_label("Подбирать с селективностью при КЗ").check()
    page.locator("#nav button[data-page=checks]").click()
    page.wait_for_function("() => !document.querySelector('#page').textContent.includes('ВРУQF')")
    page.wait_for_function("() => !document.querySelector('#page').textContent.includes('Помогает «Подбирать')")


# --- 0.5 -------------------------------------------------------------------------------------------------------------


def insert(page, title):
    page.locator("#insert").click()
    page.locator(".palette button", has_text=title).first.click()


def marks(page):
    return page.locator("#view .hit[data-kind=mark]")


def test_symbol_is_inserted_moved_named_and_removed(page):
    open_board(page, "ЩО")
    first = lines_of(page, "ЩО")[0]
    insert(page, "Трансформатор тока")
    page.locator(f"#view .hit[data-kind=line][data-id='{first}']").click(position={"x": 12, "y": 60}, force=True)
    page.wait_for_function("() => document.querySelectorAll('#view .hit[data-kind=mark]').length === 1")
    assert "Привязан к линии" in page.inner_text("#side")
    page.get_by_label("Наименование").fill("Трансформатор тока 50/5")
    before = page.get_by_label("X", exact=True).input_value()
    box = marks(page).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] + 40, steps=4)
    page.mouse.up()
    page.wait_for_function("x => document.querySelector('#side [aria-label=X]').value !== x", arg=before)
    page.locator("#nav button[data-page=spec]").click()
    page.wait_for_function("() => document.querySelector('#page').textContent.includes('Трансформатор тока 50/5')")
    open_board(page, "ЩО")
    page.wait_for_function("() => document.querySelectorAll('#view .hit[data-kind=mark]').length === 1")
    marks(page).click()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Delete")
    page.wait_for_function("() => document.querySelectorAll('#view .hit[data-kind=mark]').length === 0")
    page.keyboard.press("Control+z")
    page.wait_for_function("() => document.querySelectorAll('#view .hit[data-kind=mark]').length === 1")


def test_frame_is_drawn_with_the_mouse_and_escape_cancels(page):
    insert(page, "Рамка пунктиром")
    page.keyboard.press("Escape")
    assert page.locator("#view.placing").count() == 0
    insert(page, "Рамка пунктиром")
    box = page.locator("#view svg").bounding_box()
    page.mouse.move(box["x"] + 200, box["y"] + 60)
    page.mouse.down()
    page.mouse.move(box["x"] + 320, box["y"] + 120, steps=4)
    page.mouse.up()
    page.wait_for_function("() => document.querySelectorAll('#view .hit[data-kind=mark]').length === 1")
    assert page.get_by_label("Пунктир").is_checked()
    size = [int(page.get_by_label(name).input_value()) for name in ("Начало, X", "Конец, X", "Начало, Y", "Конец, Y")]
    assert size[1] > size[0]
    assert size[3] < size[2]


def test_mark_disappears_with_its_line(page):
    open_board(page, "ЩО")
    first = lines_of(page, "ЩО")[0]
    insert(page, "Надпись")
    page.locator(f"#view .hit[data-kind=line][data-id='{first}']").click(position={"x": 12, "y": 60}, force=True)
    page.wait_for_function("() => document.activeElement?.getAttribute('aria-label') === 'Надпись'")
    page.keyboard.type("Щит 2")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('Щит 2')")
    page.locator("#page tr[data-pick]").nth(0).get_by_label("Удалить линию").click()
    page.wait_for_function("() => !document.querySelector('#view').textContent.includes('Щит 2')")


def paste(node, text):
    node.evaluate(
        """(node, text) => {
            node.focus?.();
            const data = new DataTransfer();
            data.setData('text/plain', text);
            node.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true}));
        }""",
        text,
    )


def values(page, label):
    return page.locator("#page tr[data-pick]").get_by_label(label, exact=True).evaluate_all("x => x.map(e => e.value)")


def test_block_of_cells_from_excel_is_pasted_from_the_cursor(page):
    open_board(page, "ЩО")
    count = page.locator("#page tr[data-pick]").count()
    last = page.locator("#page tr[data-pick]").nth(count - 1)
    paste(last.get_by_label("Потребитель"), "Первая\tРозетки\t3\t0,2\tВ\t12,5\nВторая\tнасос, вентилятор\t1\t1,5\tАВС\t30\r\n")
    toasted(page, "Вставлено строк: 2, из них новых линий: 1")
    page.wait_for_function("n => document.querySelectorAll('#page tr[data-pick]').length === n", arg=count + 1)
    assert values(page, "Потребитель")[-2:] == ["Первая", "Вторая"]
    assert values(page, "Вид нагрузки")[-2:] == ["socket", "motor"]
    assert values(page, "Длина, м")[-2:] == ["12,5", "30"]
    assert values(page, "Фаза")[-2:] == ["B", "ABC"]
    page.keyboard.press("Control+z")
    page.wait_for_function("n => document.querySelectorAll('#page tr[data-pick]').length === n", arg=count)


def test_bad_block_changes_nothing_and_single_value_is_ordinary_text(page):
    open_board(page, "ЩО")
    before = values(page, "Длина, м")
    field = page.locator("#page tr[data-pick]").nth(0).get_by_label("Длина, м")
    paste(field, "10\nмного\n")
    toasted(page, "Ничего не вставлено: строка 2, «Длина, м»: «много» — не число")
    assert values(page, "Длина, м") == before
    paste(page.locator("body"), "Новая\tРозетки\t2\t0,1")
    toasted(page, "из них новых линий: 1")


def test_value_is_repeated_from_above(page):
    open_board(page, "ЩО")
    page.locator("#page tr[data-pick]").nth(1).get_by_label("Длина, м").click()
    page.keyboard.press("Control+d")
    page.wait_for_function("() => { const v = [...document.querySelectorAll('#page [aria-label=\"Длина, м\"]')].map(x => x.value); return v[0] === v[1]; }")
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == "Длина, м"


def test_search_finds_boards_and_lines(page):
    page.get_by_label("Найти щит или линию").fill("итп")
    page.wait_for_selector("#nav button[data-goto]")
    page.locator("#nav button[data-goto]").first.click()
    page.wait_for_function("() => document.querySelector('.name')?.value === 'ЩС-ИТП'")
    page.get_by_label("Найти щит или линию").fill("нетакого")
    page.wait_for_selector("#nav .none")
    page.get_by_label("Найти щит или линию").fill("")
    page.wait_for_selector("#nav [data-drop]")


def test_bonding_page(page):
    page.locator("#nav button[data-page=bonds]").click()
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ГЗШ')")
    rows = page.locator("#page tbody tr").count()
    page.get_by_text("Обычный набор для жилого дома").click()
    toasted(page, "уже в таблице")
    page.get_by_text("Добавить строку").click()
    page.wait_for_function("n => document.querySelectorAll('#page tbody tr').length === n", arg=rows + 1)
    page.get_by_label("PE вводного кабеля").select_option("16")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('1×10')")
    for _ in range(rows + 1):
        page.get_by_label("Удалить строку").first.click()
    page.wait_for_function("() => !document.querySelector('#view svg') && document.querySelector('#insert').disabled")


def give_path(page, path):
    page.get_by_label("олный путь").fill(str(path))
    page.locator("#dialog .btn.pri").click()


def test_versions_are_compared(page, tmp_path):
    page.keyboard.press("Control+s")
    give_path(page, tmp_path / "Прежний.eom")
    toasted(page, "Проект сохранён")
    open_board(page, "ЩО")
    page.locator("#page tr[data-pick]").nth(0).get_by_label("Длина, м").fill("61")
    page.locator("#nav button[data-page=compare]").click()
    page.get_by_text("Выбрать прежний файл").click()
    give_path(page, tmp_path / "Прежний.eom")
    page.wait_for_function("() => document.querySelector('#page').textContent.includes('Листов к перевыпуску')")
    assert "ЩО, QF1." in page.inner_text("#page")
    page.keyboard.press("Control+z")
    page.wait_for_selector("text=После сравнения проект изменился")
    page.get_by_text("Обновить", exact=True).click()
    page.wait_for_selector("text=Различий нет")


def test_own_series_is_loaded_and_used(page, tmp_path):
    book = Workbook()
    book.active.append(["Серия", "Изготовитель", "Вид", "Номиналы, А", "Характеристики", "Отключающая способность, кА"])
    book.active.append(["АВ-Т", "Завод Т", "Модульный автомат", "6;10;16;20;25;32;40;50;63", "B;C;D", 10])
    book.active.append(["Д-Т", "Завод Т", "Дифавтомат", "10;16;25;32", "C", 10])
    book.save(tmp_path / "a.xlsx")
    page.locator("#nav button[data-page=project]").click()
    page.get_by_text("Загрузить из Excel…").click()
    give_path(page, tmp_path / "a.xlsx")
    page.get_by_role("button", name="Загрузить", exact=True).click()
    page.wait_for_selector("input[name=series][value='АВ-Т']")
    while page.locator("input[name=series]:checked").count():
        page.locator("input[name=series]:checked").first.uncheck()
    page.locator("input[name=series][value='АВ-Т']").check()
    page.locator("select[name=rcbo]").select_option("Д-Т")
    page.get_by_role("button", name="Подобрать", exact=True).click()
    page.locator("#nav button[data-page=spec]").click()
    page.wait_for_function("() => ['АВ-Т', 'Д-Т', 'Завод Т'].every(x => document.querySelector('#page').textContent.includes(x))")


def test_lengths_from_the_plan(page, tmp_path):
    import ezdxf

    doc = ezdxf.new("R2013")
    doc.units = ezdxf.units.MM
    doc.modelspace().add_line((0, 0), (41000, 0), dxfattribs={"layer": "ЭОМ ЩО-1"})
    doc.saveas(tmp_path / "план.dxf")
    page.locator("#nav button[data-page=journal]").click()
    page.get_by_text("Длины линий с плана…").click()
    page.locator("#dialog input[name=extra]").fill("2,5")
    page.get_by_role("button", name="Выбрать план…").click()
    give_path(page, tmp_path / "план.dxf")
    page.get_by_role("button", name="Загрузить", exact=True).click()
    toasted(page, "Изменено длин: 1")
    open_board(page, "ЩО")
    assert values(page, "Длина, м")[0] == "43,5"
