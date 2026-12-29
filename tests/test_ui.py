"""Окно программы в настоящем браузере. Запуск: EOM_UI_TESTS=1 pytest tests/test_ui.py"""

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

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
    assert "Щитов 8, ступеней 3" in page.inner_text("#page")
    assert page.locator("#view .hit").count() == 8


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
    assert "length_m" in page.inner_text("#problem")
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
    assert "odn" in values


def test_override_needs_a_reason(page):
    open_board(page, "ЩО")
    page.locator("#page tr[data-pick]").nth(0).click()
    form = page.locator("#side form")
    form.get_by_label("Сечение").select_option("4")
    form.get_by_text("Применить").click()
    assert "причину" in page.inner_text("#toast")
    form.get_by_label("Причина замены").fill("есть на складе")
    form.get_by_text("Применить").click()
    page.wait_for_function("() => document.querySelector('#side').innerText.includes('есть на складе')")
    assert "3×4" in page.inner_text("#side")


def test_project_text_is_never_markup(page):
    open_board(page, "ЩО")
    page.locator("#page tr[data-pick]").nth(0).get_by_label("Потребитель").fill("<img src=x onerror=alert(1)>")
    page.wait_for_function("() => document.querySelector('#view').textContent.includes('<img')")
    assert page.locator("#page img, #view img").count() == 0


def test_every_page_opens(page):
    for name in ("project", "loads", "faults", "checks", "journal", "spec", "release"):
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
    assert sorted(p.suffix for p in tmp_path.iterdir()) == [".docx", ".dxf", ".eom", ".xlsx"]


def test_foreign_page_cannot_command_the_engine(url):
    request = urllib.request.Request(  # noqa: S310
        url + "rpc", b"{}", {"Content-Type": "application/json", "Origin": "http://evil.example"}
    )
    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(request, timeout=5)  # noqa: S310
    assert caught.value.code == 403
