#!/usr/bin/env python3
"""Redraws the badges in dist/ from the numbers in README.md. Touches nothing else.

Run tools/readme_numbers.py first to bring those numbers up to date.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import badges
import profile_tests
import readme_numbers

ROOT = Path(__file__).resolve().parent.parent
# Repository -> badge colour and logo
STYLE = {
    "locsim": ("#F05138", "swift"),
    "refrain": ("#3776AB", "python"),
    "podctl": ("#dea584", "rust"),
    "nettools": ("#3178C6", "typescript"),
    "mxagent": ("#3178C6", "typescript"),
    "clientctl": ("#3776AB", "python"),
}


def main():
    try:
        projects = readme_numbers.parse(readme_numbers.README.read_text())
    except readme_numbers.FormatError as e:
        sys.exit(f"README.md: {e}")
    missing = {p["slug"] for p in projects} - set(STYLE)
    if missing:
        sys.exit(f"no badge style for {sorted(missing)}")
    out = ROOT / "dist"
    out.mkdir(parents=True, exist_ok=True)
    for p in projects:
        color, logo = STYLE[p["slug"]]
        message = f"{readme_numbers.state_label(p['kind'], p['version'])} · ★{p['stars']}"
        (out / f"badge-{p['slug']}.svg").write_text(
            badges.badge(p["name"], message, color, ROOT / "assets/icons", logo))
    ok, count, _ = profile_tests.run()
    (out / "badge-tests.svg").write_text(badges.badge(
        "profile tests", f"{count} passed" if ok else "failing",
        "#4c1" if ok else "#e05d44", ROOT / "assets/icons", "githubactions"))
    print(f"{len(projects) + 1} badges written to {out}")


if __name__ == "__main__":
    main()
