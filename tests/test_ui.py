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
