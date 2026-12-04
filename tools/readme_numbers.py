#!/usr/bin/env python3
"""Writes live GitHub numbers into the project blocks of README.md.

Per project it sets `stars`, `last_push` (calendar days since the last push, Berlin time),
the version inside `State::Shipping`/`State::OnHold` (latest release) or `State::PublicBeta`
(newest build tag merged into the default branch, v1.0-12 -> "1.0 (12)"), and the alt text
of the project's badge. Nothing else is touched. If a block does not look as expected, it
stops before writing anything.
"""

import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
OWNER = "Rockykln"
TZ = ZoneInfo("Europe/Berlin")
# Project name in README.md -> repository
REPOS = {
    "LocSim": "locsim",
    "Refrain": "refrain",
    "podctl": "podctl",
    "nettools": "nettools",
    "mxagent": "mxagent",
    "clientctl": "clientctl",
}

DATA = re.compile(r"^// DATA:BEGIN\n(.*?)^// DATA:END$", re.M | re.S)
ARRAY = re.compile(r"^pub const PORTFOLIO: \[Project; (\d+)\] = \[$", re.M)
BLOCK = re.compile(r'^    Project \{\n        name: "([^"\n]+)",\n((?:        .*\n)+?)    \},$', re.M)
STATE = re.compile(r'^(        state: State::)(?:(Shipping|PublicBeta|OnHold)\("([^"\n]*)"\)|(InDevelopment)),$', re.M)
STARS = re.compile(r"^(        stars: )(\d+),$", re.M)
LAST_PUSH = re.compile(r"^(        last_push: Days\()(\d+)\),$", re.M)
BUILD_TAG = re.compile(r"^v(\d+(?:\.\d+)*)-(\d+)$")


class FormatError(Exception):
    pass


def alt_pattern(slug):
    return re.compile(r'(<img src="https://raw\.githubusercontent\.com/Rockykln/rockykln/output/badge-'
                      + re.escape(slug) + r'\.svg" alt=")([^"\n]*)(")')


def state_label(kind, version):
    """What the badge and its alt text say about the state."""
    return {"Shipping": version, "OnHold": version, "PublicBeta": f"public beta {version}",
            "InDevelopment": "in development"}[kind]


def alt_text(name, kind, version, stars):
    return f"{name} — {state_label(kind, version)}, {stars} star{'' if stars == 1 else 's'}"


def one(pattern, body, what, name):
    found = list(pattern.finditer(body))
    if len(found) != 1:
        raise FormatError(f"{name}: expected one {what} line, found {len(found)}")
    return found[0]


def blocks(text):
    """The project blocks between DATA:BEGIN and DATA:END, checked against REPOS."""
    data = DATA.findall(text)
    if len(data) != 1:
        raise FormatError(f"expected one DATA:BEGIN/DATA:END section, found {len(data)}")
    start = text.index("// DATA:BEGIN\n") + len("// DATA:BEGIN\n")
    found = list(BLOCK.finditer(text, start, start + len(data[0])))
    if data[0].count("    Project {") != len(found):
        raise FormatError("a project block in the DATA section does not have the expected layout")
    size = ARRAY.findall(data[0])
    if size != [str(len(found))]:
        raise FormatError(f"PORTFOLIO is declared as {size} projects, the section has {len(found)}")
    names = [m.group(1) for m in found]
    if sorted(names) != sorted(REPOS):
        raise FormatError(f"projects in README.md {names} do not match REPOS {list(REPOS)}")
    return found


def parse(text):
    """Name, repository, state, version, stars and last_push of every project, in README order."""
    projects = []
    for block in blocks(text):
        name, body = block.group(1), block.group(2)
        state = one(STATE, body, "state", name)
        projects.append({
            "name": name,
            "slug": REPOS[name],
            "kind": state.group(2) or state.group(4),
            "version": state.group(3),
            "stars": int(one(STARS, body, "stars", name).group(2)),
            "days": int(one(LAST_PUSH, body, "last_push", name).group(2)),
            "alt": one(alt_pattern(REPOS[name]), text, "badge alt text", name).group(2),
        })
    return projects


def days_since(pushed_at, today):
    pushed = dt.datetime.fromisoformat(pushed_at.replace("Z", "+00:00")).astimezone(TZ).date()
    return max(0, (today - pushed).days)


def rewrite(text, live, today):
    """README text with the live numbers in place. live: slug -> stars, pushed_at, release, beta."""
    current = {p["name"]: p for p in parse(text)}
    want = {}
    out, pos = [], 0
    for block in blocks(text):
        name, body = block.group(1), block.group(2)
        slug, p = REPOS[name], current[name]
        if slug not in live:
            raise FormatError(f"{name}: no numbers for {slug}")
        n = live[slug]
        version = p["version"]
        if p["kind"] in ("Shipping", "OnHold"):
            version = n.get("release")
            if not version:
                raise FormatError(f"{name}: README says State::{p['kind']}, but {slug} has no release")
        elif p["kind"] == "PublicBeta":
            version = n.get("beta")
            if not version:
                raise FormatError(f"{name}: README says State::PublicBeta, but {slug} has no build tag on its default branch")
        stars, days = int(n["stars"]), days_since(n["pushed_at"], today)
        want[name] = {**p, "version": version, "stars": stars, "days": days,
                      "alt": alt_text(name, p["kind"], version, stars)}
        if version is not None:
            body = STATE.sub(lambda m: f'{m.group(1)}{m.group(2)}("{version}"),', body)
        body = STARS.sub(lambda m: f"{m.group(1)}{stars},", body)
        body = LAST_PUSH.sub(lambda m: f"{m.group(1)}{days}),", body)
        out += [text[pos:block.start(2)], body]
        pos = block.end(2)
    out.append(text[pos:])
    new = "".join(out)
    for name, w in want.items():
        new = alt_pattern(w["slug"]).sub(lambda m: m.group(1) + w["alt"] + m.group(3), new)
    # Read it back: every field has to come out as intended, and nothing else may differ.
    got = {p["name"]: p for p in parse(new)}
    if got != want:
        raise FormatError(f"read-back mismatch: {got} != {want}")
    if skeleton(new) != skeleton(text):
        raise FormatError("the rewrite changed more than the numbers")
    return new


def skeleton(text):
    """The text with every field this script writes blanked out."""
    text = STATE.sub(lambda m: m.group(1) + (m.group(2) or m.group(4)), text)
    text = STARS.sub(lambda m: m.group(1), text)
    text = LAST_PUSH.sub(lambda m: m.group(1), text)
    for slug in REPOS.values():
        text = alt_pattern(slug).sub(lambda m: m.group(1) + m.group(3), text)
    return text


def api(token, url, payload=None):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-badges",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def fetch(token, beta_slugs=()):
    """Live numbers per repository. The beta build is looked up only for beta_slugs."""
    fields = """stargazerCount pushedAt latestRelease { tagName } defaultBranchRef { name }
        refs(refPrefix: "refs/tags/", first: 50, orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) { nodes { name } }"""
    query = "query {" + "".join(
        f' r_{slug}: repository(owner: "{OWNER}", name: "{slug}") {{ {fields} }}' for slug in REPOS.values()) + " }"
    body = api(token, "https://api.github.com/graphql", {"query": query})
    if body.get("errors"):
        sys.exit(f"GraphQL error: {body['errors']}")
    live = {}
    for slug in REPOS.values():
        repo = body["data"][f"r_{slug}"]
        live[slug] = {"stars": repo["stargazerCount"], "pushed_at": repo["pushedAt"],
                      "release": (repo["latestRelease"] or {}).get("tagName"), "beta": None}
        if slug in beta_slugs:
            live[slug]["beta"] = released_build(token, slug, repo["defaultBranchRef"]["name"],
                                                [t["name"] for t in repo["refs"]["nodes"]])
    return live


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


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--readme", type=Path, default=README)
    ap.add_argument("--numbers", type=Path, help="JSON with the numbers per repository instead of asking GitHub")
    ap.add_argument("--today", type=dt.date.fromisoformat, help="day to count last_push from (default: today in Berlin)")
    ap.add_argument("--dry-run", action="store_true", help="print the diff, do not write")
    args = ap.parse_args()

    text = args.readme.read_text()
    try:
        projects = parse(text)
        if args.numbers:
            live = json.loads(args.numbers.read_text())
        else:
            token = os.environ.get("GH_TOKEN")
            if not token:
                sys.exit("GH_TOKEN missing")
            live = fetch(token, {p["slug"] for p in projects if p["kind"] == "PublicBeta"})
        today = args.today or dt.datetime.now(TZ).date()
        new = rewrite(text, live, today)
    except FormatError as e:
        sys.exit(f"{args.readme.name} not changed: {e}")

    for slug, n in live.items():
        print(f"{slug}: {n['stars']} stars, pushed {n['pushed_at']}, release {n.get('release')}, beta {n.get('beta')}",
              file=sys.stderr)
    if new == text:
        print(f"{args.readme.name}: numbers unchanged")
        return
    sys.stdout.writelines(difflib.unified_diff(text.splitlines(True), new.splitlines(True),
                                               f"a/{args.readme.name}", f"b/{args.readme.name}", n=0))
    if not args.dry_run:
        args.readme.write_text(new)


if __name__ == "__main__":
    main()
