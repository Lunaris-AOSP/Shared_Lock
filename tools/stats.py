#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Lunaris AOSP
# SPDX-License-Identifier: Apache-2.0

"""Count downloads and stars with GitHub release assets.

Every design has one tiny asset in each counter release. LockStyles fetches the
asset to count an event, and GitHub keeps the total. Never delete or replace an
asset: its count is lost.
"""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

import gallery

SCHEMA = 1
COUNTERS = {
    "counter-downloads": "Downloads",
    "counter-stars": "Stars",
    "counter-unstars": "Removed stars",
}
NOTES = "Used by LockStyles to count. Do not delete this release or its files, the totals would be lost."
UPLOAD_BATCH = 50


def gh(*args):
    return subprocess.run(("gh", *args), check=True, stdout=subprocess.PIPE, text=True).stdout


def rows(path, query):
    return [line.split("\t") for line in gh("api", "--paginate", path, "--jq", query).splitlines()]


def upload(tag, names):
    with tempfile.TemporaryDirectory() as folder:
        files = []
        for name in names:
            file = Path(folder, name)
            file.write_text("1\n")
            files.append(str(file))
        for start in range(0, len(files), UPLOAD_BATCH):
            gh("release", "upload", tag, *files[start:start + UPLOAD_BATCH])


def count(repo, ids):
    releases = dict(rows(f"repos/{repo}/releases?per_page=100", ".[] | [.tag_name, .id] | @tsv"))
    totals = {}
    for tag, title in COUNTERS.items():
        counts = {}
        if tag in releases:
            counts = {name: int(total) for name, total in rows(
                f"repos/{repo}/releases/{releases[tag]}/assets?per_page=100",
                ".[] | [.name, .download_count] | @tsv")}
        else:
            gh("release", "create", tag, "--title", title, "--notes", NOTES, "--latest=false")
        upload(tag, [name for name in ids if name not in counts])
        totals[tag] = counts
    return {name: {
        "downloads": totals["counter-downloads"].get(name, 0),
        "stars": max(0, totals["counter-stars"].get(name, 0) - totals["counter-unstars"].get(name, 0)),
    } for name in ids}


def main():
    parser = argparse.ArgumentParser(description="Write the downloads and stars of every design")
    parser.add_argument("--root", type=Path, default=gallery.ROOT, help=argparse.SUPPRESS)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    index = json.loads((args.root / "index.json").read_text("utf-8"))
    designs = count(os.environ["GH_REPO"], [design["id"] for design in index["designs"]])
    args.output.write_text(json.dumps({"schema": SCHEMA, "designs": designs}, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
