#!/usr/bin/env python3
"""Draws the README badges into dist/ from live GitHub numbers. Touches nothing else.

Projects get their state (latest release, or the newest LocSim build merged into main) and their
stars; the projects I contribute to get the number of my merged pull requests. README.md only
links to the badges, so it never needs to change for a number.

    GH_TOKEN=... python3 tools/badges_update.py
    python3 tools/badges_update.py --numbers numbers.json   (offline, for testing)
"""

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import badges  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OWNER = "Rockykln"
BUILD_TAG = re.compile(r"^v(\d+(?:\.\d+)*)-(\d+)$")

# slug: (name, kind, badge colour, logo). kind: release | beta (TestFlight build tags) | hold
PROJECTS = {
    "locsim": ("LocSim", "beta", "#F05138", "swift"),
    "refrain": ("Refrain", "release", "#3776AB", "python"),
    "podctl": ("podctl", "release", "#dea584", "rust"),
    "nettools": ("nettools", "release", "#3178C6", "typescript"),
    "mxagent": ("mxagent", "release", "#3178C6", "typescript"),
}
# slug: (name, repository, role). With a role the badge shows only the role, in its own colour,
# and no count of pull requests.
CONTRIB = {
    "cachyos-welcome": ("CachyOS Welcome", "CachyOS/CachyOS-Welcome", None),
    "equicord": ("Equicord", "Equicord/Equicord", None),
    "badgemaxxer": ("BadgeMaxxer", "ItzMeShadow999/BadgeMaxxer", "maintainer"),
}
CONTRIB_COLOR = "#2ea44f"
# Static link buttons: slug: (text, colour, logo in assets/icons)
LINKS = {
    "kofi": ("Ko-fi", "#FF6433", "kofi"),
    "paypal": ("PayPal", "#002991", "paypal"),
    "sparkedhost": ("Hosting by SparkedHost", "#3d444d", "sparkedhost"),
    "instantgaming": ("Games from Instant Gaming", "#3d444d", "instantgaming"),
}
ROLE_COLOR = "#8250df"


def api(token, url, payload=None):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-badges",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def released_build(token, slug, branch, tags):
    """Newest vX.Y-N tag already merged into the default branch, as "X.Y (N)"."""
    builds = sorted(((tuple(map(int, m.group(1).split("."))), int(m.group(2)), t)
                     for t in tags if (m := BUILD_TAG.match(t))), reverse=True)
    for version, build, tag in builds:
        url = (f"https://api.github.com/repos/{OWNER}/{slug}/compare/"
               f"{urllib.parse.quote(tag, safe='')}...{urllib.parse.quote(branch, safe='')}")
        if api(token, url)["status"] in ("ahead", "identical"):
            return f"{'.'.join(map(str, version))} ({build})"
    return None


def fetch(token):
    fields = """stargazerCount latestRelease { tagName } defaultBranchRef { name }
        refs(refPrefix: "refs/tags/", first: 50, orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) { nodes { name } }"""
    query = "query {" + "".join(
        f' r_{slug}: repository(owner: "{OWNER}", name: "{slug}") {{ {fields} }}' for slug in PROJECTS) + " }"
    body = api(token, "https://api.github.com/graphql", {"query": query})
    if body.get("errors"):
        sys.exit(f"GraphQL error: {body['errors']}")
    live = {"projects": {}, "contrib": {}}
    for slug, (_, kind, _, _) in PROJECTS.items():
        repo = body["data"][f"r_{slug}"]
        version = (repo["latestRelease"] or {}).get("tagName")
        if kind == "beta":
            version = released_build(token, slug, repo["defaultBranchRef"]["name"],
                                     [t["name"] for t in repo["refs"]["nodes"]])
        live["projects"][slug] = {"stars": repo["stargazerCount"], "version": version}
    for slug, (_, repo, role) in CONTRIB.items():
        if role:
            continue
        q = urllib.parse.quote(f"repo:{repo} author:{OWNER} is:pr is:merged")
        live["contrib"][slug] = {"merged": api(token, f"https://api.github.com/search/issues?q={q}&per_page=1")["total_count"]}
    return live


def state(kind, version):
    if not version:
        return "in development"
    return {"release": version, "beta": f"beta {version}", "hold": f"on hold {version}"}[kind]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--numbers", type=Path, help="JSON with the numbers instead of asking GitHub")
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    args = ap.parse_args()
    if args.numbers:
        live = json.loads(args.numbers.read_text())
    else:
        token = os.environ.get("GH_TOKEN")
        if not token:
            sys.exit("GH_TOKEN missing")
        live = fetch(token)

    args.out.mkdir(parents=True, exist_ok=True)
    icons = ROOT / "assets/icons"
    for slug, (name, kind, color, logo) in PROJECTS.items():
        n = live["projects"][slug]
        message = f"{state(kind, n['version'])} · ★{n['stars']}"
        (args.out / f"badge-{slug}.svg").write_text(badges.badge(name, message, color, icons, logo))
        print(f"{slug}: {message}", file=sys.stderr)
    for slug, (name, _, role) in CONTRIB.items():
        if role:
            message = role
        else:
            merged = live["contrib"][slug]["merged"]
            message = f"{merged} pull request{'' if merged == 1 else 's'} merged"
        (args.out / f"badge-{slug}.svg").write_text(
            badges.badge(name, message, ROLE_COLOR if role else CONTRIB_COLOR))
        print(f"{slug}: {message}", file=sys.stderr)
    for slug, (text, color, logo) in LINKS.items():
        (args.out / f"link-{slug}.svg").write_text(badges.button(text, color, icons, logo))
    print(f"{len(PROJECTS) + len(CONTRIB) + len(LINKS)} badges written to {args.out}")


if __name__ == "__main__":
    main()
