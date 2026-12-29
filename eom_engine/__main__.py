"""python -m eom_engine              — обмен с программой: по одной строке JSON через stdin и stdout
python -m eom_engine --http 8765  — разработка интерфейса в браузере, только 127.0.0.1"""

from __future__ import annotations

import json
import sys

from .core import Engine

MAX_REQUEST = 32 * 1024 * 1024


def serve_stdio() -> None:
    engine = Engine()
    while raw := sys.stdin.buffer.readline(MAX_REQUEST):
        if not raw.strip():
            continue
        try:
            request = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            response: dict[str, object] = {"id": None, "ok": False, "kind": "protocol", "error": "Запрос не разобран."}
        else:
            response = engine.handle(request)
        sys.stdout.write(json.dumps(response, ensure_ascii=True, allow_nan=False) + "\n")
        sys.stdout.flush()


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--http":
        from .devserver import serve

        serve(int(sys.argv[2]))
    else:
        serve_stdio()


if __name__ == "__main__":
    main()
