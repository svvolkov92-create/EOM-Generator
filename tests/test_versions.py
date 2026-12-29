import json
import re
import tomllib
from pathlib import Path

from eom_core import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_the_same_everywhere():
    package = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    crate = tomllib.loads((ROOT / "desktop/src-tauri/Cargo.toml").read_text(encoding="utf-8"))["package"]["version"]
    window = json.loads((ROOT / "desktop/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))["version"]
    assert {package, crate, window} == {__version__}


def test_repository_has_no_customer_data():
    """Репозиторий открытый: фамилии, адреса и шифры объектов в него не попадают."""
    pattern = re.compile(r"\b\d{2}-\d{2}-\d{2}-\d-ЭОМ|\d{2}\.\d{2}\.\d{2}-Р\.\d+|ул\. [А-Я]")
    names = [
        p for folder in ("eom_core", "eom_docs", "eom_engine", "tests", "desktop/ui") for p in (ROOT / folder).rglob("*") if p.suffix in {".py", ".json", ".js"}
    ]
    assert not [p.name for p in names if pattern.search(p.read_text(encoding="utf-8")) and p != Path(__file__)]
