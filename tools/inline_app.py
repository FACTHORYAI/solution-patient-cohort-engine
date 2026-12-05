"""Write the page the platform serves for the app: the entry with its stylesheets and scripts
written in. Dev tooling for the browser tests; the platform does this at publish.

    uv run python tools/inline_app.py out.html
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tests"))

import formatcheck  # noqa: E402


def main(argv: list[str]) -> int:
    with (REPO / "facthory.toml").open("rb") as handle:
        entry = tomllib.load(handle)["app"]["entry"]
    page = formatcheck.inline_app(entry, REPO)
    if len(argv) > 1:
        Path(argv[1]).write_text(page, encoding="utf-8")
        print(f"{argv[1]}: {len(page.encode('utf-8'))} bytes")
    else:
        sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
