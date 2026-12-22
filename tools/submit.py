#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Lunaris AOSP
# SPDX-License-Identifier: Apache-2.0

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import gallery
from gallery import MB, DesignError, need

REJECTED = 3
DOWNLOAD_ATTEMPTS = 3
MAX_SCREENSHOT_BYTES = 20 * MB
UPLOADS = r"https://github\.com/user-attachments/"
FILE_NAME = r"files/\d+/[\w.%~+-]+\."
DESIGN_URL = re.compile(UPLOADS + FILE_NAME + r"zip(?![\w.%~+-])", re.ASCII | re.IGNORECASE)
SCREENSHOT_URL = re.compile(UPLOADS + r"(?:assets/" + gallery.UUID + "|" + FILE_NAME + r"(?:png|jpe?g|webp)(?![\w.%~+-]))",
                            re.ASCII | re.IGNORECASE)


def parse_form(body):
    fields, lines = {}, None
    for line in body.splitlines():
        if line.startswith("### "):
            lines = fields.setdefault(line[4:].strip(), [])
        elif lines is not None:
            lines.append(line)
    return {title: "\n".join(lines).strip() for title, lines in fields.items()}


def read_submission(body):
    form = parse_form(body)

    def field(title):
        need(form.get(title), f"the form has no answer for \"{title}\"")
        return form[title]

    files = field("Files")
    designs = list(dict.fromkeys(DESIGN_URL.findall(files)))
    screenshots = SCREENSHOT_URL.findall(files)
    need(len(designs) == 1, "attach exactly one .zip saved from LockStyles")
    need(screenshots, "attach a screenshot of your lock screen")
    confirmed = field("Please confirm").lower()
    need(confirmed.count("- [x]") >= 2 and "- [ ]" not in confirmed, "tick both boxes under \"Please confirm\"")
    return {
        "name": " ".join(field("Design name").split()),
        "author": " ".join(field("Your name as it should appear in the app").split()),
        "category": field("Category"),
        "design": designs[0],
        "screenshot": screenshots[0],
    }


def download(url, target, limit, what):
    if target.is_file():
        return target.read_bytes()
    request = urllib.request.Request(url, headers={"User-Agent": "Shared_Lock"})
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                size = response.length
                data = response.read(limit + 1)
            need(len(data) <= limit, f"{what} is larger than {limit // MB} MB")
            if size is None or len(data) == size:
                target.write_bytes(data)
                return data
        except OSError as error:
            need(getattr(error, "code", None) != 404, f"{what} could not be downloaded, attach it again")
        time.sleep(attempt * 2)
    raise RuntimeError(f"{what} could not be downloaded")


def choose_id(root, name, number):
    identifier = gallery.slug(name)[:50].strip("-")
    if not identifier:
        return f"design-{number}"
    return f"{identifier}-{number}" if (root / "designs" / identifier).exists() else identifier


def submit(root, issue, files):
    submission = read_submission(issue["body"])
    files.mkdir(parents=True, exist_ok=True)
    design, screenshot = files / "design.zip", files / "screenshot"
    data = download(submission["design"], design, gallery.MAX_DESIGN_BYTES, "the design")
    for file in root.glob("designs/*/design.*.zip"):
        need(gallery.sha256(file.read_bytes()) != gallery.sha256(data),
             f"this design is already in the gallery as {file.parent.name}")
    download(submission["screenshot"], screenshot, MAX_SCREENSHOT_BYTES, "the screenshot")
    added = gallery.add(root, argparse.Namespace(
        design=design, screenshot=screenshot, name=submission["name"], author=submission["author"],
        category=submission["category"], description="", tag=[],
        id=choose_id(root, submission["name"], issue["number"])))
    _, errors = gallery.build(root)
    if errors:
        raise RuntimeError("; ".join(errors))
    return added.name


def main():
    parser = argparse.ArgumentParser(description="Add the design from a Share a design issue")
    parser.add_argument("--root", type=Path, default=gallery.ROOT, help=argparse.SUPPRESS)
    parser.add_argument("issue", type=Path, help="JSON file with the number and body of the issue")
    parser.add_argument("files", type=Path, help="folder that keeps the downloads between attempts")
    args = parser.parse_args()
    try:
        print(submit(args.root, json.loads(args.issue.read_text("utf-8")), args.files))
    except DesignError as error:
        print(" ".join(str(error).replace("`", "'").split())[:500])
        return REJECTED
    return 0


if __name__ == "__main__":
    sys.exit(main())
