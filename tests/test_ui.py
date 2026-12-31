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
def url(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "eom_engine", "--http", str(port)], env={**os.environ, "XDG_DATA_HOME": str(tmp_path_factory.mktemp("data"))}
    )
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
    page.locator("#tabs [data-tab=boards]").click()
    page.locator("#nav button[data-board]", has_text=name).first.click()
    page.wait_for_function("name => document.querySelector('.name')?.value === name", arg=name)


SECTIONS = {
    "object": ("project", "bonds"),
    "boards": ("tree",),
    "calc": ("loads", "faults", "selectivity"),
    "checks": ("checks",),
    "papers": ("release", "journal", "spec", "compare"),
}


def go(page, name):
    """Открыть страницу: раздел сверху, затем страница слева."""
    section = next(key for key, pages in SECTIONS.items() if name in pages)
    page.locator(f"#tabs [data-tab={section}]").click()
    if name != "checks":
        page.locator(f"#nav button[data-page={name}]").click()


def unfold(page, title):
    """Раскрыть раздел карточки линии или свойства щита."""
    section = page.locator("details[data-section]", has_text=title).first
    if section.get_attribute("open") is None:
        section.locator("summary").click()
        section.locator(".inside").wait_for()


def file_menu(page, item):
    page.locator("#file").click()
    page.get_by_role("menuitem", name=item).first.click()


def board_menu(page, item):
    page.locator("#page [data-act=boardMenu]").click()
    page.get_by_role("menuitem", name=item).click()


def test_tree_shows_nested_boards(page):
    assert "Щитов 12, ступеней 3" in page.inner_text("#page")
    assert page.locator("#view .hit[data-kind=board]").count() == 12
    assert page.locator("#view .hit[data-kind=section]").count() == 2


def test_edit_recalculates_and_keeps_the_cursor(page):
    open_board(page, "ЩС-ИТП")
    page.get_by_text("Все графы").click()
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
    assert page.inner_text(".fault") == "не больше 5000. В расчёте осталось: 12"
    assert page.locator("#problem").is_hidden()
    assert page.locator("#undo").is_disabled()  # в проект неверное значение не попало
    page.keyboard.press("Escape")
    assert page.locator(".fault").count() == 0
    assert page.locator("#page tr[data-pick]").nth(0).get_by_label("Длина, м").input_value() == "12"


def test_move_board_by_drag_and_undo(page):
    page.get_by_text("Только щиты").first.click()  # всё дерево на экране, прокрутка не мешает
    source = page.locator("tr[data-drop=light]")
    source.drag_to(page.locator("tr[data-drop=odn]"))
    page.wait_for_function("() => document.querySelector('#toast').textContent.includes('ЩС-ОДН')")
    page.locator("tr[data-drop=light]").click()
    assert "ЩС-ОДН, QF10" in page.inner_text("#side")


def test_board_cannot_feed_itself(page):
    page.locator("tr[data-drop=shop]").click()
    unfold(page, "Линия")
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
    unfold(page, "Нагрузка")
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
    go(page, "tree")
    cell(page, "f_shop", "cable").click()
    page.locator(".offers summary").click()
    page.locator(".offers details .offer").first.click()
    page.get_by_text("Применить").click()
    toasted(page, "причину")
    page.get_by_label("Причина замены").first.fill("есть на складе")
    page.locator("#float").get_by_text("Применить").click()
    page.wait_for_function("() => document.querySelector('#side [aria-label=\"Причина замены\"]')?.value === 'есть на складе'")
    page.get_by_text("Вернуть автоматический подбор").click()
    page.wait_for_function("() => !document.querySelector('#side [aria-label=\"Причина замены\"]')")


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
        go(page, name)
        assert page.locator("#page h1").count() == 1


def test_save_and_export(page, tmp_path):
    page.keyboard.press("Control+s")
    page.get_by_label("Куда сохранить, полный путь .eom").fill(str(tmp_path / "Дом.eom"))
    page.get_by_text("Готово").click()
    page.wait_for_function("() => document.querySelector('#toast').textContent === 'Проект сохранён'")
    go(page, "release")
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
    unfold(page, "Свойства щита")
    page.get_by_label("Назначение").select_option("fire")
    page.wait_for_function("() => document.querySelector('#nav .b.e') !== null")
    go(page, "checks")
    assert "Посторонняя нагрузка на ПЭСПЗ" in page.inner_text("#page")


def test_flat_panel_opens_and_is_edited(page):
    open_board(page, "ЩК")
    assert "квартир: 64" in page.inner_text("#page")
    page.locator("#page [data-act=addLine]").click()
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('Новая группа')")
    board_menu(page, "Удалить щит")
    toasted(page, "ЩК удалён")
    page.wait_for_function("() => !document.querySelector('#nav').innerText.includes('ЩК\\n')")
    assert page.locator("#problem").is_hidden()


def test_busbar_is_chosen_for_a_riser(page):
    page.locator("#view .hit[data-kind=board][data-id=floor1]").click()
    unfold(page, "Линия")
    page.locator("#side").get_by_label("Чем выполнена").select_option("busbar")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ШМА 5')")
    page.locator("#side .picks [data-edit=cable]").click()
    page.locator(".offers .offer", has_text="400 А").click()
    page.wait_for_function("() => document.querySelector('#side').innerText.includes('ШМА 5 400 А')")


def test_own_positions_reach_the_specification(page):
    go(page, "spec")
    page.locator("[data-act=addExtra]").click()
    page.locator(".extras").get_by_label("Наименование").last.fill("Коробка ответвительная IP55")
    page.wait_for_function("() => document.querySelector('.wide').innerText.includes('Коробка ответвительная IP55')")


def test_office_settings_start_the_next_project(page):
    go(page, "project")
    page.get_by_label("Освещение не тоньше, мм²").select_option("2.5")
    page.get_by_text("Сохранить как настройки отдела").click()
    toasted(page, "Настройки отдела сохранены")
    file_menu(page, "Новый…")
    page.get_by_role("button", name="Не сохранять").click()
    page.get_by_role("button", name="Пустой").click()
    page.wait_for_function("() => document.querySelector('#title').textContent === 'Новый объект'")
    go(page, "project")
    assert page.get_by_label("Освещение не тоньше, мм²").input_value() == "2.5"


def test_levels_are_typed_line_by_line(page):
    go(page, "project")
    page.get_by_label("Этажи и отметки").fill("Подвал\nКровля\n")
    page.wait_for_timeout(400)
    assert page.locator("#problem").is_hidden()
    assert page.get_by_label("Этажи и отметки").input_value() == "Подвал\nКровля\n"


def test_selectivity_is_explained_and_shown_on_curves(page):
    open_board(page, "ЩС-ОДН")
    page.locator("#page tr[data-pick]").nth(5).click()
    page.wait_for_function("() => document.querySelector('#side').textContent.includes('Селективность при КЗ')")
    unfold(page, "Селективность при КЗ")
    assert "3P C20" in page.inner_text("#side")
    page.locator("#side [data-curves]").click()
    page.wait_for_selector("#dialog .curves svg")
    assert "Карта селективности. ЩС-ОДН, QF6" in page.inner_text("#dialog")
    page.keyboard.press("Escape")
    go(page, "project")
    page.get_by_label("Подбирать с селективностью при КЗ").check()
    go(page, "checks")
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
    go(page, "spec")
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


def find(page, text):
    page.keyboard.press("Control+k")
    page.get_by_label("Найти или сделать", exact=True).last.fill(text)


def test_palette_finds_boards_lines_pages_settings_and_commands(page):
    find(page, "подпитки")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('.name')?.value === 'ЩС-ИТП'")
    assert "Насос подпитки" in page.inner_text("#side h3")
    find(page, "журнал")
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.querySelector('#page h1')?.textContent === 'Кабельный журнал'")
    find(page, "разрешённая мощность")
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.dataset.path") == "info.allowed_kw"
    find(page, "нет такого")
    assert "Ничего не найдено" in page.inner_text(".finds")
    page.keyboard.press("Escape")
    find(page, "заготовки")
    page.keyboard.press("Enter")
    page.wait_for_selector("text=Насосная водоснабжения")


def test_bonding_page(page):
    go(page, "bonds")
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
    go(page, "compare")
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
    go(page, "project")
    page.get_by_text("Загрузить из Excel…").click()
    give_path(page, tmp_path / "a.xlsx")
    page.get_by_role("button", name="Загрузить", exact=True).click()
    page.wait_for_selector("input[name=series][value='АВ-Т']")
    while page.locator("input[name=series]:checked").count():
        page.locator("input[name=series]:checked").first.uncheck()
    page.locator("input[name=series][value='АВ-Т']").check()
    page.locator("select[name=rcbo]").select_option("Д-Т")
    page.get_by_role("button", name="Подобрать", exact=True).click()
    go(page, "spec")
    page.wait_for_function("() => ['АВ-Т', 'Д-Т', 'Завод Т'].every(x => document.querySelector('#page').textContent.includes(x))")


def test_lengths_from_the_plan(page, tmp_path):
    import ezdxf

    doc = ezdxf.new("R2013")
    doc.units = ezdxf.units.MM
    doc.modelspace().add_line((0, 0), (41000, 0), dxfattribs={"layer": "ЭОМ ЩО-1"})
    doc.saveas(tmp_path / "план.dxf")
    go(page, "journal")
    page.get_by_text("Длины линий с плана…").click()
    page.locator("#dialog input[name=extra]").fill("2,5")
    page.get_by_role("button", name="Выбрать план…").click()
    give_path(page, tmp_path / "план.dxf")
    page.get_by_role("button", name="Загрузить", exact=True).click()
    toasted(page, "Изменено длин: 1")
    open_board(page, "ЩО")
    assert values(page, "Длина, м")[0] == "43,5"


# --- 0.6 -------------------------------------------------------------------------------------------------------------


def names(page):
    return values(page, "Потребитель")


def rows(page):
    return page.locator("#page tr[data-pick]")


def test_scheme_place_and_borders_are_remembered(page):
    pane = page.locator("#pane")
    assert pane.bounding_box()["x"] > 600
    border = page.locator("#splitPane").bounding_box()
    page.mouse.move(border["x"] + 2, border["y"] + 300)
    page.mouse.down()
    page.mouse.move(border["x"] - 150, border["y"] + 300, steps=3)
    page.mouse.up()
    width = pane.bounding_box()["width"]
    page.reload()
    page.wait_for_selector("#view svg")
    assert abs(page.locator("#pane").bounding_box()["width"] - width) < 3
    page.locator("#modes [data-mode=bottom]").click()
    assert page.locator("#pane").bounding_box()["y"] > 400
    page.locator("#modes [data-mode=data]").click()
    assert page.locator("#pane").is_hidden()


def test_new_page_opens_from_the_top(page):
    go(page, "loads")
    page.locator("#page").evaluate("e => e.scrollTop = 500")
    go(page, "journal")
    assert page.locator("#page").evaluate("e => e.scrollTop") == 0


def test_number_and_name_stay_in_sight(page):
    open_board(page, "ЩС-ОДН")
    page.get_by_text("Все графы").click()
    before = rows(page).nth(0).get_by_label("Потребитель").bounding_box()["x"]
    page.locator(".grid").evaluate("e => e.scrollLeft = 400")
    assert page.locator(".grid").evaluate("e => e.scrollLeft") > 200
    assert rows(page).nth(0).get_by_label("Потребитель").bounding_box()["x"] == before


def test_marked_lines_are_edited_in_one_step(page):
    open_board(page, "ЩО")
    page.get_by_label("Отметить линию 1").click()
    page.get_by_label("Отметить линию 3").click(modifiers=["Shift"])
    assert "Отмечено: 3" in page.inner_text(".many")
    page.get_by_label("Длина, м для отмеченных").fill("17,5")
    page.get_by_label("Фаза для отмеченных").select_option("turn")
    page.locator("[data-act=applyMany]").click()
    toasted(page, "Изменено линий: 3")
    assert values(page, "Длина, м") == ["17,5", "17,5", "17,5", "26"]
    assert values(page, "Фаза")[:3] == ["A", "B", "C"]
    page.keyboard.press("Control+z")
    page.wait_for_function("() => document.querySelector('#undo').disabled")
    page.locator("[data-act=removeMany]").click()
    page.wait_for_function("() => document.querySelectorAll('#page tr[data-pick]').length === 1")


def test_keyboard_walks_over_the_table_like_in_excel(page):
    open_board(page, "ЩО")
    rows(page).nth(0).get_by_label("Количество").click()
    page.keyboard.press("Control+a")
    page.keyboard.type("15")
    page.keyboard.press("Enter")
    page.keyboard.type("16")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    assert page.evaluate("document.activeElement.dataset.path").endswith("load.unit_kw")
    page.keyboard.type("9")
    page.keyboard.press("Escape")
    assert values(page, "Количество")[:2] == ["15", "16"]
    assert values(page, "Мощность одного, кВт")[2] == "0,036"


def test_typing_in_the_empty_row_makes_a_line(page):
    open_board(page, "ЩО")
    page.get_by_label("Новая линия").click()
    page.keyboard.type("Подсветка фасада")
    page.wait_for_function("() => document.querySelectorAll('#page tr[data-pick]').length === 5")
    assert names(page)[-1] == "Подсветка фасада"
    page.keyboard.press("Control+z")
    page.wait_for_function("() => document.querySelector('#undo').disabled")
    assert len(names(page)) == 4


def test_line_is_added_by_one_phrase(page):
    open_board(page, "ЩО")
    quick = page.get_by_label("Линия одной строкой")
    quick.fill("Розетки кухни 5×0,2 В 25 м")
    assert page.inner_text("#said") == "Розетки кухни · розетки · 5 × 0,2 кВт · фаза B · 25 м"
    quick.press("Enter")
    page.wait_for_function("() => document.querySelectorAll('#page tr[data-pick]').length === 5")
    last = [values(page, x)[-1] for x in ("Потребитель", "Вид нагрузки", "Количество", "Мощность одного, кВт", "Фаза", "Длина, м")]
    assert last == ["Розетки кухни", "socket", "5", "0,2", "B", "25"]
    quick.fill("Насос дренажный 750 Вт 3ф")
    assert page.inner_text("#said") == "Насос дренажный · насос, вентилятор · 1 × 0,75 кВт · фаза ABC · 20 м · программа взяла сама: длина"
    quick.fill("5×0,2 25 м")
    quick.press("Enter")
    toasted(page, "Начните с названия")


def test_board_from_a_template_and_own_template(page):
    page.locator("#nav [data-act=templates]").click()
    page.locator(".plate", has_text="Насосная водоснабжения").click()
    page.get_by_role("button", name="Добавить щит", exact=True).click()
    toasted(page, "ЩС-НС: добавлено в ВРУ")
    open_board(page, "ЩС-НС")
    board_menu(page, "Сохранить как заготовку…")
    page.locator("#dialog input[name=title]").fill("Моя насосная")
    page.get_by_role("button", name="Сохранить", exact=True).click()
    page.locator("#nav [data-act=templates]").click()
    page.locator(".plate", has_text="Моя насосная").click()
    page.locator("#dialog select[name=parent]").select_option("vru")
    page.get_by_role("button", name="Добавить щит", exact=True).click()
    page.wait_for_function("() => document.querySelector('#nav').textContent.includes('ЩС-НС-2')")
    assert page.locator("#problem").is_hidden()


def test_new_object_by_questions(page):
    file_menu(page, "Новый…")
    page.get_by_role("button", name="По вопросам").click()
    dialog = page.locator("#dialog")
    dialog.get_by_label("Этажей").fill("")
    page.wait_for_function("() => document.querySelector('.answer').textContent === 'Заполните числа.'")
    dialog.get_by_label("Этажей").fill("12")
    dialog.get_by_label("Лифтов").fill("2")
    dialog.get_by_label("Встроенные помещения").check()
    page.wait_for_function("() => document.querySelector('.answer').textContent.includes('44 квартиры')")
    dialog.get_by_role("button", name="Создать объект").click()
    page.wait_for_function("() => document.querySelector('#title').textContent === 'Жилой дом'")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('ЩСКП')")
    go(page, "checks")
    page.wait_for_selector("text=Типовые значения вместо задания")
    page.get_by_role("button", name="Все значения проверены").click()
    page.wait_for_selector("text=Типовые значения вместо задания", state="detached")


def sheet_scale(page):
    return page.locator("#view svg").evaluate("e => e.getBoundingClientRect().width")


def test_wheel_zooms_to_the_cursor_and_mouse_moves_the_sheet(page):
    open_board(page, "ЩО")
    line = lines_of(page, "ЩО")[1]
    whole = sheet_scale(page)
    selector = f"#view .hit[data-kind=line][data-id='{line}']"
    x, y = centre(page, selector)
    page.mouse.move(x, y)
    for _ in range(4):
        page.mouse.wheel(0, -200)
    page.wait_for_function("w => document.querySelector('#view svg').getBoundingClientRect().width > 3 * w", arg=whole)
    box = page.locator(selector).bounding_box()
    assert box["x"] <= x <= box["x"] + box["width"]
    assert page.locator("#map").is_visible()
    page.mouse.down()
    page.mouse.move(x - 120, y, steps=4)
    page.mouse.up()
    assert abs(page.locator(selector).bounding_box()["x"] - (box["x"] - 120)) < 3
    assert page.locator(".hit.on").count() == 0  # сдвиг листа — не щелчок
    page.get_by_role("button", name="Весь лист").click()
    assert abs(sheet_scale(page) - whole) < 1
    assert page.locator("#map").is_hidden()


def test_boards_are_coloured_only_on_screen(page):
    page.get_by_label("Цвет по").select_option("load")
    page.wait_for_function("() => document.querySelectorAll('#view .value').length === 12")
    assert "Расчётный ток" in page.inner_text("#legend")
    page.get_by_label("Цвет по").select_option("skew")
    page.wait_for_function("() => document.querySelector('#view .hit.lv3[data-id=shop]') !== null")
    page.get_by_label("Цвет по").select_option("")
    page.wait_for_function("() => document.querySelectorAll('#view .value').length === 0")


def test_card_shows_the_way_from_the_root_and_the_reason(page):
    open_board(page, "ЩВ")
    rows(page).nth(0).locator(".c0").click(position={"x": 45, "y": 10})
    way = page.locator(".way .stop b").all_inner_texts()
    assert way == ["ВРУ", "ЩС-ОДН", "ЩВ", "конец линии"]
    unfold(page, "Почему такой кабель")
    page.wait_for_selector(".ladder .on")
    assert "1,5 мм²" in page.locator(".ladder li").first.inner_text()
    assert page.locator(".ladder li.no").count() >= 1


def test_consequences_of_an_edit_are_shown(page):
    open_board(page, "ЩО")
    rows(page).nth(0).get_by_label("Длина, м").fill("120")
    page.wait_for_function("() => document.querySelector('#status').textContent.includes('изменила 1 кабель')")
    assert "ЩО, QF1: ВВГнг(А)-LS 3×1,5 → " in page.inner_text("#status")
    page.get_by_text("Подробно").click()
    assert "Принципиальная схема щита ЩО" in page.inner_text("#dialog")


def test_warning_is_fixed_in_place_or_accepted_with_a_reason(page):
    go(page, "checks")
    issue = page.locator("section.issue", has_text="региональный коэффициент")
    issue.get_by_label("kп.к").fill("1,5")
    issue.get_by_role("button", name="Записать").click()
    toasted(page, "Не записано: не больше 1")
    issue.get_by_label("kп.к").fill("0,8")
    issue.get_by_label("Откуда взят").fill("Региональные нормативы")
    issue.get_by_role("button", name="Записать").click()
    page.wait_for_selector("text=региональный коэффициент", state="detached")
    skew = page.locator("section.issue", has_text="Фазы загружены")
    skew.get_by_role("button", name="Принять…").first.click()
    page.get_by_role("button", name="Принять", exact=True).click()
    toasted(page, "Напишите причину")
    page.get_by_label("Причина").fill("нагрузку раскладывает арендатор")
    page.get_by_role("button", name="Принять", exact=True).click()
    page.wait_for_selector("text=Принято: нагрузку раскладывает арендатор")
    page.locator("#nav [data-issues=accepted]").click()
    assert page.locator(".place").count() == 1
    page.get_by_role("button", name="Вернуть").click()
    page.wait_for_selector("text=В этом отборе пусто")


def test_useless_phase_balancing_changes_nothing(page):
    go(page, "checks")
    page.get_by_role("button", name="Разложить фазы: ЩСКП").click()
    toasted(page, "лучше не разложить")
    assert page.locator("#undo").is_disabled()


def test_price_of_selectivity_is_known_before(page):
    go(page, "checks")
    page.get_by_role("button", name="Подобрать с селективностью…").click()
    page.wait_for_selector("text=Уйдут замечания")
    assert "автоматов" in page.inner_text("#dialog")
    page.get_by_role("button", name="Включить").click()
    page.wait_for_function("() => document.querySelector('#status').textContent.includes('автомат')")


def test_fields_that_do_not_agree_are_explained_and_taken_back(page):
    go(page, "project")
    page.get_by_label("Однофазный ток КЗ, кА").fill("60")
    page.wait_for_selector(".fault")
    assert "не может быть больше трёхфазного" in page.inner_text(".fault")
    assert page.locator("#problem").is_hidden()
    assert page.locator("#undo").is_disabled()
    page.get_by_label("Однофазный ток КЗ, кА").fill("4")
    page.wait_for_selector(".fault", state="detached")
    page.wait_for_function("() => !document.querySelector('#undo').disabled")


def test_faults_are_sifted_and_sorted(page):
    go(page, "faults")
    shown = page.locator("#page tbody tr")
    every = shown.count()
    page.locator("[data-only=low]").click()
    assert 0 < shown.count() < every
    page.locator("[data-sort=margin]").click()
    margins = [float(x.replace(",", ".")) for x in page.locator("#page tbody tr td:nth-child(12)").all_inner_texts()]
    assert margins == sorted(margins)
    page.locator("[data-sort=margin]").click()
    assert page.locator("th[aria-sort=descending]").count() == 1
    page.locator("[data-only='']").click()
    page.get_by_label("Найти линию").fill("итп насос")
    assert shown.count() == 4
    shown.first.click()
    page.wait_for_function("() => document.querySelector('.name')?.value === 'ЩС-ИТП'")


def test_only_chosen_and_changed_sheets_are_released(page, tmp_path):
    go(page, "release")
    page.wait_for_selector(".pic svg")
    page.locator("[data-pick-sheets=none]").click()
    assert page.locator("[data-release]").is_disabled()
    page.locator("[data-pick-sheets=all]").click()
    for name in ("xlsx", "curves", "docx", "dxf"):
        page.locator(f"[data-document={name}]").uncheck()
    page.locator("[data-release=final]").click()
    give_path_folder(page, tmp_path)
    open_board(page, "ЩО")
    rows(page).nth(0).get_by_label("Потребитель").fill("Зал")
    page.wait_for_function("() => document.querySelector('#status').textContent.includes('Листов к перевыпуску: 1')")
    go(page, "release")
    page.locator("[data-pick-sheets=changed]").click()
    assert "Листы: 1 из 17" in page.inner_text("#page")
    page.locator("[data-release=final]").click()
    give_path_folder(page, tmp_path)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["00-00-ЭОМ Схемы, лист 13.pdf", "00-00-ЭОМ Схемы.pdf"]


def give_path_folder(page, path):
    page.get_by_label("Папка для комплекта, полный путь").fill(str(path))
    page.get_by_text("Готово").click()
    page.wait_for_function("() => document.querySelector('#dialog').innerText.includes('Комплект записан')")
    page.get_by_text("Готово").click()


def test_recent_objects_and_previous_versions(page, tmp_path):
    page.keyboard.press("Control+s")
    give_path(page, tmp_path / "Дом.eom")
    toasted(page, "Проект сохранён")
    assert "Сохранено в" in page.inner_text("#subtitle")
    open_board(page, "ЩО")
    rows(page).nth(0).get_by_label("Потребитель").fill("Зал после правки")
    page.keyboard.press("Control+s")
    page.wait_for_function("() => !document.querySelector('#subtitle').classList.contains('dirty')")
    file_menu(page, "Прежние версии…")
    page.get_by_role("button", name="Открыть", exact=True).click()
    page.wait_for_function("() => document.querySelector('#toast').textContent.includes('Открыта версия от')")
    open_board(page, "ЩО")
    assert names(page)[0] == "Освещение торгового зала, ряд 1"
    file_menu(page, "Новый…")
    page.get_by_role("button", name="Не сохранять").click()
    page.get_by_role("button", name="Пустой").click()
    page.wait_for_function("() => document.querySelector('#title').textContent === 'Новый объект'")
    file_menu(page, "Многоквартирный жилой дом")
    page.wait_for_function("() => document.querySelector('#title').textContent.includes('Многоквартирный')")
    open_board(page, "ЩО")
    assert names(page)[0] == "Зал после правки"


def test_maker_is_chosen_by_one_button(page):
    find(page, "подобрать кабели")
    page.keyboard.press("Enter")
    page.locator(".whose").get_by_role("button", name="DKC").click()
    assert page.locator("#dialog [data-maker=IEK]:checked").count() == 0
    assert page.locator("#dialog select[name=rcbo]").input_value() == "MDR63N"
    page.locator("#dialog select[name=meters]").select_option("Энергомера")
    page.get_by_role("button", name="Подобрать", exact=True).click()
    toasted(page, "Подбор выполнен")
    go(page, "spec")
    page.wait_for_function("() => document.querySelector('#page').textContent.includes('MGS')")
    text = page.inner_text("#page")
    assert "MD63N-3P" in text
    assert "CE307" in text
    find(page, "подобрать кабели")
    page.keyboard.press("Enter")
    page.locator(".whose").get_by_role("button", name="IEK").click()
    page.get_by_role("button", name="Подобрать", exact=True).click()
    page.wait_for_function("() => !document.querySelector('#page').textContent.includes('MD63N')")
