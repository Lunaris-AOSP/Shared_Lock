#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Lunaris AOSP
# SPDX-License-Identifier: Apache-2.0

import argparse
import datetime
import hashlib
import io
import json
import re
import shutil
import sys
import unicodedata
import zipfile
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
MB = 1024 * 1024

SCHEMA = 1
FORMATS = {
    "lockscreen": ("lockscreen.json", "org.lunaris.lockstyles.lockscreen", 2, MB),
    "clock": ("clock.json", "org.lunaris.clockmaker", 1, 128 * 1024),
}
WALLPAPERS = ("COLOUR", "PETALS", "EMOJI", "KALEIDOSCOPE", "PHOTO", "SHUFFLE", "PAPER", "WEB")
PHOTO_WALLPAPERS = ("KALEIDOSCOPE", "PHOTO", "SHUFFLE")
SYSTEM_FONTS = ("sans-serif", "sans-serif-condensed", "sans-serif-light", "serif", "monospace")
ELEMENT_KINDS = ("TIME", "DATE", "WEATHER", "TEXT", "IMAGE", "QUICKLOOK")

MAX_DESIGN_BYTES = 10 * MB
MAX_UNPACKED_BYTES = 64 * MB
MAX_PREVIEW_BYTES = 512 * 1024
MAX_ELEMENTS = 16
MAX_DESIGN_JSON = 65536
MAX_PHOTOS = 30
MAX_IMAGE_PIXELS = 64 * MB
MAX_NAME = 40
MAX_DESCRIPTION = 200
CLOCK_FACE = 103
PREVIEW_WIDTH = 540
PREVIEW_RATIO = (0.40, 0.65)
MAX_BYTES = {"FONT": 10 * MB, "IMAGE": 20 * MB, "PHOTO": 32 * MB, "SUBJECT": 32 * MB}

UUID = r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
ASSET_PATH = re.compile(r"assets/[0-9]{1,3}\.(ttf|otf|img|json|jpg|png|webp|gif)")
REFERENCES = {
    "FONT": re.compile(r"import:[a-f0-9-]{36}\.(ttf|otf)|bundled:[A-Za-z0-9_-]+"),
    "IMAGE": re.compile(UUID + r"\.(img|json)"),
    "PHOTO": re.compile(r"[A-Za-z0-9_-]{1,64}\.jpg"),
    "SUBJECT": re.compile(r"subject\.(png|webp|gif)"),
}
IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "GIF", "BMP")
SUBJECT_FORMATS = {"png": "PNG", "webp": "WEBP", "gif": "GIF"}
META_KEYS = {"name", "author", "description", "category", "tags", "added", "featured"}
PRIVATE_PATH = re.compile(r"(/data/|/storage/|/sdcard|content://|file://)", re.IGNORECASE)


class DesignError(Exception):
    pass


def need(condition, message):
    if not condition:
        raise DesignError(message)


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def load_json(data, what):
    try:
        return json.loads(data)
    except (ValueError, RecursionError) as error:
        raise DesignError(f"{what} is not valid JSON: {error}") from None


def open_image(data, what, formats=IMAGE_FORMATS):
    try:
        with Image.open(io.BytesIO(data), formats=formats) as image:
            need(image.width * image.height <= MAX_IMAGE_PIXELS, f"{what} is too large")
            image.load()
            return image.copy(), image.format, bool(image.getexif())
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise DesignError(f"{what} is not a valid image: {error}") from None


def clock_styles(manifest, kind):
    if kind == "clock":
        return [manifest["clock"]]
    screen = manifest["lock_screen"]
    styles = [screen.get("clock") or {}]
    dynamic = screen.get("dynamic_clock")
    if isinstance(dynamic, dict):
        styles += [dynamic[key] for key in ("small", "large") if isinstance(dynamic.get(key), dict)]
    return styles


def check_design(style):
    fonts, images = set(), set()
    need(isinstance(style, dict), "a clock is not an object")
    font = style.get("font")
    if isinstance(font, str) and font:
        fonts.add(font)
    design = style.get("design")
    if design is None:
        return fonts, images
    need(isinstance(design, dict), "the clock design is not an object")
    need(len(json.dumps(design, ensure_ascii=False, separators=(",", ":"))) <= MAX_DESIGN_JSON,
         "the clock design is too large")
    need(design.get("version", 1) in (1, 2), "the clock design needs a newer app version")
    elements = design.get("elements")
    need(isinstance(elements, list) and len(elements) <= MAX_ELEMENTS, "the clock design has too many elements")
    for element in elements:
        need(isinstance(element, dict), "a clock element is not an object")
        need(element.get("kind") in ELEMENT_KINDS, f"unknown clock element {element.get('kind')!r}")
        fonts.add(element.get("font") or "sans-serif")
        if element.get("image"):
            images.add(element["image"])
    ids = [element.get("id") for element in elements]
    need(len(set(ids)) == len(ids), "clock elements share an id")
    return fonts, images


def check_asset(asset, data):
    kind, name = asset["kind"], f"{asset['path']} ({asset['name']})"
    extension = asset["path"].rsplit(".", 1)[-1]
    if kind == "FONT":
        need(extension in ("ttf", "otf"), f"{name} has the wrong file type")
        need(data[:4] in (b"\0\1\0\0", b"OTTO"), f"{name} is not a TrueType or OpenType font")
    elif kind == "IMAGE":
        need(asset["reference"].endswith("." + extension), f"{name} has the wrong file type")
        if extension == "json":
            load_json(data, name)
        else:
            _, _, metadata = open_image(data, name)
            need(not metadata, f"{name} contains EXIF metadata")
    elif kind == "PHOTO":
        need(extension == "jpg", f"{name} has the wrong file type")
        _, _, metadata = open_image(data, name, ["JPEG"])
        need(not metadata, f"{name} contains EXIF metadata")
    else:
        need(asset["reference"] == f"subject.{extension}", f"{name} has the wrong file type")
        _, _, metadata = open_image(data, name, [SUBJECT_FORMATS[extension]])
        need(not metadata, f"{name} contains EXIF metadata")


def read_archive(path):
    size = path.stat().st_size
    need(0 < size <= MAX_DESIGN_BYTES, f"the design is larger than {MAX_DESIGN_BYTES // MB} MB")
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as error:
        raise DesignError(f"the design is not a zip file: {error}") from None
    with archive:
        entries = sorted(archive.infolist(), key=lambda entry: entry.header_offset)
        need(entries and entries[0].header_offset == 0, "the design is not a clean zip file")
        names = [entry.filename for entry in entries]
        need(len(set(names)) == len(names), "the design contains duplicate files")
        kind = next((key for key, value in FORMATS.items() if value[0] == names[0]), None)
        need(kind is not None, "the first file is not a LockStyles manifest")
        manifest_name, form, version, limit = FORMATS[kind]
        for entry in entries:
            need(not entry.flag_bits & 1, f"{entry.filename} is encrypted")
            need(entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                 f"{entry.filename} uses an unsupported compression")
        need(sum(entry.file_size for entry in entries) <= MAX_UNPACKED_BYTES, "the design is too large when unpacked")
        need(0 < entries[0].file_size <= limit, "the manifest is too large")

        def read(entry):
            try:
                return archive.read(entry)
            except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
                raise DesignError(f"{entry.filename} is damaged: {error}") from None

        manifest = load_json(read(entries[0]), manifest_name)
        need(isinstance(manifest, dict) and manifest.get("format") == form, "the manifest has an unknown format")
        need(is_int(manifest.get("version")) and 1 <= manifest["version"] <= version,
             "the design was made with a newer app version than this repository supports")
        need(isinstance(manifest.get("clock" if kind == "clock" else "lock_screen"), dict),
             "the manifest has no design")
        assets = manifest.get("assets")
        need(isinstance(assets, list), "the manifest has no asset list")
        allowed = ("FONT", "IMAGE") if kind == "clock" else tuple(REFERENCES)
        for asset in assets:
            need(isinstance(asset, dict) and asset.get("kind") in allowed, "the manifest has an unknown asset")
            need(all(isinstance(asset.get(key), str) for key in ("reference", "name", "path")),
                 "an asset is missing its details")
            need(ASSET_PATH.fullmatch(asset["path"]), f"bad asset path {asset['path']!r}")
            need(1 <= len(asset["name"]) <= 60, f"bad asset name {asset['name']!r}")
            need(REFERENCES[asset["kind"]].fullmatch(asset["reference"]), f"bad asset reference {asset['reference']!r}")
        paths = [asset["path"] for asset in assets]
        keys = [(asset["kind"], asset["reference"]) for asset in assets]
        need(len(set(paths)) == len(paths) and len(set(keys)) == len(keys), "the manifest lists an asset twice")
        need(sorted(names[1:]) == sorted(paths), "the files do not match the manifest")
        by_path = dict(zip(names, entries))
        contents = {}
        for asset in assets:
            entry = by_path[asset["path"]]
            need(0 < entry.file_size <= MAX_BYTES[asset["kind"]], f"{asset['path']} is empty or too large")
            contents[asset["path"]] = read(entry)
            check_asset(asset, contents[asset["path"]])
        check_manifest(manifest, kind, assets)
        return kind, manifest, contents


def check_manifest(manifest, kind, assets):
    def references(name):
        return {asset["reference"] for asset in assets if asset["kind"] == name}

    fonts, images = set(), set()
    for style in clock_styles(manifest, kind):
        more_fonts, more_images = check_design(style)
        fonts |= more_fonts
        images |= more_images
    fonts -= set(SYSTEM_FONTS)
    need(references("FONT") == fonts, "a font is missing or not used: "
         + ", ".join(sorted(references("FONT") ^ fonts)))
    need(references("IMAGE") == images, "a clock image is missing or not used: "
         + ", ".join(sorted(references("IMAGE") ^ images)))
    need(not PRIVATE_PATH.search(json.dumps(manifest, ensure_ascii=False)), "the manifest contains a device path")
    if kind == "clock":
        clock = manifest["clock"]
        need(clock.get("face") == CLOCK_FACE and isinstance(clock.get("tuning"), dict), "this is not a Clock Maker clock")
        need((clock.get("design") or {}).get("elements"), "the clock has no elements")
        return
    screen = manifest["lock_screen"]
    wallpaper = screen.get("wallpaper")
    need(isinstance(wallpaper, dict) and wallpaper.get("kind") in WALLPAPERS, "the wallpaper type is unknown")
    photos = wallpaper.get("photos") or []
    need(isinstance(photos, list) and all(isinstance(photo, str) for photo in photos), "the photo list is not valid")
    need(len(set(photos)) <= MAX_PHOTOS and set(photos) == references("PHOTO"), "a wallpaper photo is missing or not used")
    need(photos or wallpaper["kind"] not in PHOTO_WALLPAPERS, "the wallpaper has no photos")
    subject = screen.get("depth_subject")
    subject = {subject.get("reference")} if isinstance(subject, dict) else set()
    need(references("SUBJECT") == subject, "the depth subject is missing or not used")


def clean_text(value, limit, what, required=True):
    need(isinstance(value, str), f"{what} must be text")
    need(value == " ".join(value.split()), f"{what} has extra spaces or line breaks")
    need(value or not required, f"{what} is empty")
    need(len(value.encode("utf-16-le")) // 2 <= limit, f"{what} is longer than {limit} characters")
    need(not any(unicodedata.category(char) in ("Cc", "Cs", "Co") or char in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
                 for char in value), f"{what} contains control characters")
    return value


def load_categories(root):
    categories = load_json((root / "categories.json").read_text("utf-8"), "categories.json")
    for category in categories:
        need(ID.fullmatch(category["id"]), f"bad category id {category['id']!r}")
        clean_text(category["name"], MAX_NAME, "category name")
    need(len({category["id"] for category in categories}) == len(categories) <= 32, "categories.json has duplicates")
    return categories


def check_meta(meta, categories):
    need(isinstance(meta, dict), "meta.json is not an object")
    need(set(meta) <= META_KEYS, "meta.json has unknown keys: " + ", ".join(sorted(set(meta) - META_KEYS)))
    clean_text(meta.get("name"), MAX_NAME, "name")
    clean_text(meta.get("author"), MAX_NAME, "author")
    clean_text(meta.get("description", ""), MAX_DESCRIPTION, "description", required=False)
    need(meta.get("category") in {category["id"] for category in categories}, f"unknown category {meta.get('category')!r}")
    tags = meta.get("tags", [])
    need(isinstance(tags, list) and len(tags) <= 8 and len(set(map(str, tags))) == len(tags), "use at most 8 different tags")
    for tag in tags:
        clean_text(tag, 24, "tag")
    need(isinstance(meta.get("featured", False), bool), "featured must be true or false")
    added = meta.get("added")
    need(isinstance(added, str) and DATE.fullmatch(added), "added must be a date like 2026-12-31")
    try:
        datetime.date.fromisoformat(added)
    except ValueError:
        raise DesignError("added is not a real date") from None


def check_preview(path):
    data = path.read_bytes()
    need(0 < len(data) <= MAX_PREVIEW_BYTES, f"the preview is larger than {MAX_PREVIEW_BYTES // 1024} KB")
    image, _, metadata = open_image(data, "preview.webp", ["WEBP"])
    need(image.width == PREVIEW_WIDTH, f"the preview must be {PREVIEW_WIDTH} px wide")
    need(PREVIEW_RATIO[0] <= image.width / image.height <= PREVIEW_RATIO[1], "the preview must be a portrait screenshot")
    need(not metadata, "the preview contains EXIF metadata")
    return data


def load_entry(folder, categories):
    need(len(folder.name) <= 64 and ID.fullmatch(folder.name), "the folder name must use a-z, 0-9 and single dashes")
    names = {item.name for item in folder.iterdir()}
    files = names & {"design.lockscreen.zip", "design.clock.zip"}
    need(len(files) == 1, "add exactly one design.lockscreen.zip or design.clock.zip")
    file = files.pop()
    need(names == {file, "meta.json", "preview.webp"}, "the folder may only hold the design, meta.json and preview.webp")
    need(all((folder / name).is_file() and not (folder / name).is_symlink() for name in names), "the folder holds a link or folder")
    meta = load_json((folder / "meta.json").read_text("utf-8"), "meta.json")
    check_meta(meta, categories)
    kind, manifest, _ = read_archive(folder / file)
    need(file == f"design.{kind}.zip", f"rename {file} to design.{kind}.zip")
    preview = check_preview(folder / "preview.webp")
    data = (folder / file).read_bytes()
    return {
        "id": folder.name,
        "name": meta["name"],
        "author": meta["author"],
        "description": meta.get("description", ""),
        "category": meta["category"],
        "tags": meta.get("tags", []),
        "kind": kind,
        "format": manifest["version"],
        "size": len(data),
        "sha256": sha256(data),
        "preview_sha256": sha256(preview),
        "added": meta["added"],
        "featured": meta.get("featured", False),
    }


def load_designs(root):
    categories = load_categories(root)
    entries, errors, hashes = [], [], {}
    for folder in sorted((root / "designs").iterdir()):
        if folder.name == ".gitkeep":
            continue
        try:
            need(folder.is_dir() and not folder.is_symlink(), "only design folders belong here")
            entry = load_entry(folder, categories)
            need(entry["sha256"] not in hashes, f"this is a copy of {hashes.get(entry['sha256'])}")
            hashes[entry["sha256"]] = folder.name
            entries.append(entry)
        except (DesignError, OSError, UnicodeError) as error:
            errors.append(f"designs/{folder.name}: {error}")
    return categories, entries, errors


def render_index(categories, entries):
    return json.dumps({"schema": SCHEMA, "categories": categories, "designs": entries},
                      ensure_ascii=False, indent=2) + "\n"


def build(root):
    categories, entries, errors = load_designs(root)
    if errors:
        return None, errors
    text = render_index(categories, entries)
    path = root / "index.json"
    changed = not path.is_file() or path.read_text("utf-8") != text
    if changed:
        path.write_text(text, "utf-8")
    return (len(entries), changed), []


def make_preview(source, target):
    image, _, _ = open_image(source.read_bytes(), source.name)
    with Image.open(source, formats=IMAGE_FORMATS) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    ratio = image.width / image.height
    need(PREVIEW_RATIO[0] <= ratio <= PREVIEW_RATIO[1], "the screenshot must be a full portrait screenshot")
    image = image.resize((PREVIEW_WIDTH, round(PREVIEW_WIDTH / ratio)), Image.Resampling.LANCZOS)
    for quality in (88, 80, 70, 60, 45, 30):
        image.save(target, "WEBP", quality=quality, method=6)
        if target.stat().st_size <= MAX_PREVIEW_BYTES:
            return
    raise DesignError("the screenshot could not be made small enough")


def slug(name):
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text)[:64].strip("-")


def add(root, args):
    categories = load_categories(root)
    identifier = args.id or slug(args.name)
    need(identifier and ID.fullmatch(identifier), "choose a folder name with --id")
    meta = {
        "name": args.name, "author": args.author, "description": args.description, "category": args.category,
        "tags": args.tag, "added": datetime.date.today().isoformat(), "featured": False,
    }
    check_meta(meta, categories)
    kind, _, _ = read_archive(args.design)
    folder = root / "designs" / identifier
    need(not folder.exists(), f"designs/{identifier} already exists")
    folder.mkdir(parents=True)
    try:
        shutil.copyfile(args.design, folder / f"design.{kind}.zip")
        make_preview(args.screenshot, folder / "preview.webp")
        (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", "utf-8")
        load_entry(folder, categories)
    except BaseException:
        shutil.rmtree(folder)
        raise
    return folder


def strings(value, path=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from strings(item, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from strings(item, f"{path}[{index}]")
    elif isinstance(value, str) and value:
        yield path, value


def review(root, identifier):
    need(ID.fullmatch(identifier), "bad design id")
    folder = root / "designs" / identifier
    need(folder.is_dir(), f"designs/{identifier} does not exist")
    entry = load_entry(folder, load_categories(root))
    _, manifest, contents = read_archive(folder / f"design.{entry['kind']}.zip")
    print(f"{entry['name']} by {entry['author']}  [{entry['kind']}, {entry['size'] / MB:.1f} MB]")
    print("\nText to read:")
    skip = re.compile(r"(^|[.\]])(id|kind|font|image|format|digitAlignment|imageFit|imageShape|timePart|hourFormat)$")
    shown = False
    for path, value in strings(manifest["clock" if entry["kind"] == "clock" else "lock_screen"]):
        if not skip.search(path):
            shown = True
            print(f"  {path}: {value!r}")
    if not shown:
        print("  none")
    print("\nFiles to look at:")
    for asset in manifest["assets"]:
        print(f"  {asset['path']}  {asset['kind'].lower()}  {asset['name']!r}  {len(contents[asset['path']]) / 1024:.0f} KB")
    if not manifest["assets"]:
        print("  none")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Manage the shared lock screen gallery")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest="command", required=True)
    adder = commands.add_parser("add", help="add a design exported from LockStyles")
    adder.add_argument("design", type=Path)
    adder.add_argument("screenshot", type=Path)
    adder.add_argument("--name", required=True)
    adder.add_argument("--author", required=True)
    adder.add_argument("--category", required=True)
    adder.add_argument("--description", default="")
    adder.add_argument("--tag", action="append", default=[])
    adder.add_argument("--id")
    commands.add_parser("check", help="check every design")
    commands.add_parser("build", help="check every design and write index.json")
    reviewer = commands.add_parser("review", help="show the text and files inside a design")
    reviewer.add_argument("id")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            print(f"Added {add(args.root, args).relative_to(args.root)}")
        elif args.command == "review":
            review(args.root, args.id)
        else:
            if args.command == "build":
                result, errors = build(args.root)
            else:
                _, entries, errors = load_designs(args.root)
                result = (len(entries), False)
            if errors:
                print("\n".join(errors), file=sys.stderr)
                return 1
            print(f"{result[0]} designs are valid" + (", index.json updated" if result[1] else ""))
    except (DesignError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
