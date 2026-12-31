"""Build the files that AuroraRepo downloads, and the page about them.

The files are the script lists, scripts, archives and the update feed.

Usage: python .github/scripts/build_repo.py --output dist/pages [--base-url URL]

The base URL defaults to the address AuroraRepo/Repos.ini uses. Only files tracked by git are published.
"""

import argparse
import configparser
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote, unquote

from build_error import BuildError
from build_page import build_page

REPO_ROOT = Path(__file__).resolve().parents[2]
BROWSER_DIR = "AuroraRepo"
BROWSER_CONFIG = "Repos.ini"
UTILITY_DIR = "UtilityScripts"
CONTENT_DIRS = ("Filters", "Subtitles", "Sorts")
MAIN_SCRIPT = "main.lua"
UPDATE_NAME = "Update"
STEP_COUNT = 6

REQUIRED_CONTENT_KEYS = ("scriptTitle", "scriptAuthor")
REQUIRED_UTILITY_KEYS = ("scriptTitle", "scriptAuthor", "scriptVersion")
DESCRIPTION_KEY = "scriptDescription"

LUA_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", '"': '"', "'": "'", "\n": "\n"}
LUA_QUOTED = re.compile(r'"((?:\\.|[^"\\\n])*)"|\'((?:\\.|[^\'\\\n])*)\'', re.DOTALL)
LUA_LONG = re.compile(r"\[(=*)\[\n?(.*?)\]\1\]", re.DOTALL)
LUA_NUMBER = re.compile(r"\d+(?:\.\d+)?")
LUA_VALUE_END = re.compile(r"[ \t]*;?[ \t]*(?:--[^\n]*)?(?:\n|\Z)")
LUA_ESCAPE = re.compile(r"\\(\d{1,3}|.)", re.DOTALL)

# LZMA (not LZMA2) matches the archives AuroraRepo has always been given.
ARCHIVE_OPTIONS = ("-t7z", "-m0=lzma", "-mx=9")


def unescape_lua(text):
    def replace(match):
        code = match.group(1)
        if code.isdigit():
            return chr(int(code))
        if code not in LUA_ESCAPES:
            raise BuildError(f"unsupported escape sequence \\{code}")
        return LUA_ESCAPES[code]

    return LUA_ESCAPE.sub(replace, text)


def read_lua_value(source, key):
    """Return the plain string or number assigned to a global, or None when it is not assigned."""
    assignment = re.search(rf"^[ \t]*{key}[ \t]*=\s*", source, re.MULTILINE)
    if assignment is None:
        return None
    start = assignment.end()
    if match := LUA_QUOTED.match(source, start):
        value = unescape_lua(match.group(1) or match.group(2) or "")
    elif match := LUA_LONG.match(source, start):
        value = match.group(2)
    elif match := LUA_NUMBER.match(source, start):
        value = match.group(0)
    else:
        raise BuildError(f"{key} must be a plain string or number")
    if not LUA_VALUE_END.match(source, match.end()):
        raise BuildError(f"{key} must be a single plain string or number, without other code on the line")
    return value


def to_ini_value(value):
    """Keep a value on one line; AuroraRepo turns a literal \\n back into a line break."""
    return value.strip().replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n").replace("\t", " ")


def read_text(path):
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise BuildError(f"{path.name} is not valid UTF-8: {error}") from error


def require_keys(details, required):
    missing = [key for key in required if not details.get(key)]
    if missing:
        raise BuildError(f"missing {', '.join(missing)}")


def read_utility_details(script):
    source = read_text(script)
    details = {}
    for key in (*REQUIRED_UTILITY_KEYS, DESCRIPTION_KEY):
        value = read_lua_value(source, key)
        if value is not None:
            details[key] = to_ini_value(value)
    require_keys(details, REQUIRED_UTILITY_KEYS)
    return details


def read_content_details(ini):
    details = {}
    for line in read_text(ini).splitlines():
        key, separator, value = line.partition("=")
        key = key.strip()
        if separator and key in (*REQUIRED_CONTENT_KEYS, "scriptVersion", DESCRIPTION_KEY):
            details[key] = to_ini_value(value)
    require_keys(details, REQUIRED_CONTENT_KEYS)
    return details


def tracked_files(root):
    result = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True)
    return [Path(name) for name in result.stdout.decode("utf-8").split("\0") if name]


def find_main_script(root, folder, files):
    matches = [path for path in files if path.parent == folder and path.name.lower() == MAIN_SCRIPT]
    if len(matches) != 1:
        raise BuildError(f"expected exactly one Main.lua, found {len(matches)}")
    return root / matches[0]


def collect_utilities(root, files, errors):
    utilities = []
    inside = [path for path in files if path.parts[0] == UTILITY_DIR]
    for path in inside:
        if len(path.parts) == 2:
            errors.append(f"{path.as_posix()}: utility scripts need their own folder")
    for name in sorted({path.parts[1] for path in inside if len(path.parts) > 2}, key=str.lower):
        folder = Path(UTILITY_DIR, name)
        members = [path for path in inside if path.parts[1] == name]
        try:
            details = read_utility_details(find_main_script(root, folder, members))
        except BuildError as error:
            errors.append(f"{folder.as_posix()}: {error}")
            continue
        utilities.append((name, details, members))
    return utilities


def collect_content(root, files, kind, errors):
    entries = []
    inside = [path for path in files if path.parts[0] == kind]
    known = set(inside)
    for path in sorted(inside, key=lambda item: item.as_posix().lower()):
        if len(path.parts) != 2:
            errors.append(f"{path.as_posix()}: only files directly in {kind}/ can be published")
        elif path.suffix == ".lua":
            ini = path.with_suffix(".ini")
            if ini not in known:
                errors.append(f"{path.as_posix()}: missing {ini.name} with its title and author")
                continue
            try:
                entries.append((path, read_content_details(root / ini)))
            except BuildError as error:
                errors.append(f"{ini.as_posix()}: {error}")
        elif path.suffix != ".ini" or path.with_suffix(".lua") not in known:
            errors.append(f"{path.as_posix()}: has no matching .lua file")
    return entries


def read_browser_config(root):
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(read_text(root / BROWSER_DIR / BROWSER_CONFIG))
    return config


def configured_addresses(config):
    addresses = [config["Global"]["updateurl"]]
    addresses.extend(config[name]["iniurl"] for name in config.sections() if name != "Global")
    return addresses


def write_list(path, sections):
    lines = []
    for name, details in sections:
        lines.append(f"[{name}]")
        lines.extend(f"{key}={value}" for key, value in details.items())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def find_seven_zip():
    candidates = [shutil.which("7z"), shutil.which("7zz")]
    if "ProgramFiles" in os.environ:
        candidates.append(str(Path(os.environ["ProgramFiles"], "7-Zip", "7z.exe")))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise BuildError("7-Zip was not found; install it or add 7z to PATH")


def run_seven_zip(arguments, folder):
    result = subprocess.run(arguments, cwd=folder, capture_output=True)
    if result.returncode != 0:
        output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        raise BuildError(f"7-Zip failed with exit code {result.returncode}:\n{output}")


def relative_members(members, depth):
    """Strip the leading folders so that files sit at the archive root."""
    return [Path(*path.parts[depth:]) for path in members]


def pack(seven_zip, folder, names, archive):
    """Pack from a clean copy, so that the archive gets folder entries but no untracked files."""
    with tempfile.TemporaryDirectory() as temporary:
        for name in names:
            target = Path(temporary, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / name, target)
        run_seven_zip([seven_zip, "a", *ARCHIVE_OPTIONS, str(archive.resolve()), "."], temporary)


def check_archive(seven_zip, folder, names, archive):
    with tempfile.TemporaryDirectory() as temporary:
        run_seven_zip([seven_zip, "x", "-y", f"-o{temporary}", str(archive.resolve())], folder)
        extracted = {path.relative_to(temporary) for path in Path(temporary).rglob("*") if path.is_file()}
        if extracted != set(names):
            raise BuildError(f"{archive.name} does not contain the same files as {folder.name}")
        for name in names:
            if Path(temporary, name).read_bytes() != (folder / name).read_bytes():
                raise BuildError(f"{archive.name}: {name} differs from its source")


def check_addresses(output, base_url):
    """Every address in the generated lists must point to a file that was built."""
    count = 0
    for ini in sorted(output.glob("*.ini")):
        for line in ini.read_text(encoding="utf-8").splitlines():
            key, _, address = line.partition("=")
            if key not in ("luaurl", "zipurl"):
                continue
            if not address.startswith(base_url):
                raise BuildError(f"{ini.name}: {address} is not under {base_url}")
            if not (output / unquote(address.removeprefix(base_url))).is_file():
                raise BuildError(f"{ini.name}: nothing was built for {address}")
            count += 1
    return count


def build(root, output, base_url):
    started = time.monotonic()

    def report(message):
        print(f"[{time.monotonic() - started:5.1f}s] {message}", flush=True)

    report(f"Step 1/{STEP_COUNT}: reading script details")
    if output.exists() and any(output.iterdir()):
        raise BuildError(f"{output} is not empty; delete it or choose another folder")
    seven_zip = find_seven_zip()
    files = tracked_files(root)
    config = read_browser_config(root)
    if base_url is None:
        base_url = config["Global"]["updateurl"].rpartition("/")[0]
    base_url = base_url.rstrip("/") + "/"
    errors = []
    utilities = collect_utilities(root, files, errors)
    content = {kind: collect_content(root, files, kind, errors) for kind in CONTENT_DIRS}
    browser_files = [path for path in files if path.parts[0] == BROWSER_DIR]
    try:
        browser = read_utility_details(find_main_script(root, Path(BROWSER_DIR), browser_files))
        if not LUA_NUMBER.fullmatch(browser["scriptVersion"]):
            raise BuildError("scriptVersion must be a number, because AuroraRepo compares it to find updates")
    except BuildError as error:
        errors.append(f"{BROWSER_DIR}: {error}")
    if errors:
        raise BuildError("\n".join(errors))
    report(f"  {len(utilities)} utility scripts, {sum(map(len, content.values()))} content scripts")
    output.mkdir(parents=True, exist_ok=True)

    report(f"Step 2/{STEP_COUNT}: copying content scripts")
    for kind, entries in content.items():
        (output / kind).mkdir()
        sections = []
        for path, details in entries:
            shutil.copyfile(root / path, output / path)
            links = {"filename": path.name, "luaurl": base_url + quote(path.as_posix())}
            sections.append((path.name, links | details))
        write_list(output / f"{kind}.ini", sections)
        report(f"  {kind}: {len(entries)}")

    report(f"Step 3/{STEP_COUNT}: packing utility scripts")
    archives = []
    sections = []
    for index, (name, details, members) in enumerate(utilities, start=1):
        archive = output / f"{name}.7z"
        archives.append((root / UTILITY_DIR / name, relative_members(members, depth=2), archive))
        pack(seven_zip, *archives[-1])
        sections.append((name, details | {"zipurl": base_url + quote(archive.name), "path": name}))
        report(f"  {index}/{len(utilities)} {name}")
    write_list(output / f"{UTILITY_DIR}.ini", sections)

    report(f"Step 4/{STEP_COUNT}: packing {BROWSER_DIR}")
    archive = output / f"{UPDATE_NAME}.7z"
    if archive.exists():
        raise BuildError(f"{UTILITY_DIR}/{UPDATE_NAME}: this name is reserved for the {BROWSER_DIR} update")
    archives.append((root / BROWSER_DIR, relative_members(browser_files, depth=1), archive))
    pack(seven_zip, *archives[-1])
    write_list(output / f"{UPDATE_NAME}.ini", [(BROWSER_DIR, browser | {"zipurl": base_url + archive.name})])
    report(f"  version {browser['scriptVersion']}")

    report(f"Step 5/{STEP_COUNT}: writing the page")
    report(f"  {build_page(root, output, utilities, content)} scripts on it")

    report(f"Step 6/{STEP_COUNT}: checking the result")
    for folder, names, archive in archives:
        check_archive(seven_zip, folder, names, archive)
    report(f"  {len(archives)} archives match their sources")
    report(f"  {check_addresses(output, base_url)} addresses have a matching file")
    for address in configured_addresses(config):
        if not (output / address.rpartition("/")[2]).is_file():
            raise BuildError(f"{BROWSER_DIR}/{BROWSER_CONFIG}: nothing was built for {address}")
    report(f"Done: {output}, for {base_url}")


def main():
    parser = argparse.ArgumentParser(description="Build the files that AuroraRepo downloads.")
    parser.add_argument("--output", type=Path, required=True, help="new or empty folder to write to")
    parser.add_argument("--base-url", help=f"address the files are served from (default: from {BROWSER_CONFIG})")
    arguments = parser.parse_args()
    try:
        build(REPO_ROOT, arguments.output, arguments.base_url)
    except BuildError as error:
        print(f"Build failed:\n{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
