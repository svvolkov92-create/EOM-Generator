"""Проверка собранного модуля: python desktop/smoke_engine.py путь/к/eom-engine(.exe)"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")  # консоль Windows по умолчанию не UTF-8
process = subprocess.Popen([sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def ask(cmd, **args):
    process.stdin.write((json.dumps({"id": 1, "cmd": cmd, "args": args}) + "\n").encode())
    process.stdin.flush()
    return json.loads(process.stdout.readline())


def call(cmd, **args):
    answer = ask(cmd, **args)
    assert answer["ok"], answer
    return answer["result"]


print("Ядро", call("ping")["version"])
project = call("example")
result = call("calculate", project=project)
assert not [i for i in result["issues"] if i["level"] == "error"]
assert call("sheet", sheet_id="tree")["svg"].startswith("<svg")
assert call("catalog")["symbols"]
assert call("curves", line_id=project["boards"][0]["lines"][0]["id"])["svg"].startswith("<svg")
assert call("offers", project=project, line_id=project["boards"][0]["lines"][0]["id"])["cables"]
assert call("floors", project=project, form={"parent_id": project["boards"][0]["id"], "replace_flats": True})["names"]
assert len(call("templates")) >= 8
made = call("starter", project=project, form={"floors": 12, "lifts": 2, "shop": True})["project"]
assert not [i for i in call("calculate", project=made, keep=False)["issues"] if i["level"] == "error"]
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "Проверка.eom")
    call("save", project=project, path=path)
    assert call("open", path=path) == project
    written = call("export", project=project, folder=folder, kinds=["dxf", "pdf", "xlsx", "docx", "curves"])["files"]
    assert len(written) == 5
    assert all(Path(f).stat().st_size > 1000 for f in written)
    template = call("import_template", project=project, folder=folder)["path"]
    assert call("import_loads", project=project, path=template, source="ОВ")["rows"] == []
    assert call("catalog_load", project=project, path=call("catalog_template", folder=folder)["path"])["rows"] == []
    assert call("compare", project=project, path=path)["rows"] == []
    assert call("copies", path=path) == []
    part = call("export", project=project, folder=folder, kinds=["pdf"], sheets=["tree"])["files"]
    assert part[0].endswith("Схемы, лист 2.pdf")
    layers = call("plan_template", project=project, folder=folder)["path"]
    assert "нет линий на слоях" in ask("plan_read", project=project, path=layers)["error"]  # чертёж прочитан, трасс в нём ещё нет
process.stdin.close()
assert process.wait(timeout=10) == 0
print("Модуль работает: расчёт, схемы, документы")
