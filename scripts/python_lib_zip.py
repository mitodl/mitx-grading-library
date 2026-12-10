"""Build python_lib.zip, or update the library inside a course's python_lib.zip.

Course teams run this with plain ``python3`` (no packages to install), so it
only uses the standard library.

Update a course's zip that also holds its own modules, with python_lib.zip and
known.json from the same release in the current folder::

    python3 python_lib_zip.py update course_python_lib.zip --release python_lib.zip

known.json has the hash of every version of each library file, so ``update``
can tell a course's edits to the library from an older release, and refuses to
drop them unless asked to with ``--replace-edited``.

Build the release zip from a checkout of this repository::

    python3 scripts/python_lib_zip.py build
"""

# Keeps annotations like "str | None" unevaluated, for course teams on Python < 3.10
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import NamedTuple

LIBRARY_PACKAGES = ("mitxgraders", "voluptuous")
# Where course teams add their own plugins (docs/plugins.md)
PLUGINS_DIR = "mitxgraders/plugins/"
SKIPPED_NAMES = {"__pycache__", ".DS_Store"}
SKIPPED_SUFFIXES = {".pyc"}
# Fixed timestamp so building the same source twice gives the same bytes
ZIP_DATE_TIME = (1980, 1, 1, 0, 0, 0)
VERSION_PATTERN = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
# Pairs of files only the library's top folder has: since 1.0, and in its
# first layout (graders/, mid-2017)
LIBRARY_SIGNATURES = (("version.py", "baseclasses.py"), ("graders.py", "validatorfuncs.py"))


def _library_files(repo_root):
    """Yield (path on disk, name in zip) for the library, in sorted order."""
    for package in LIBRARY_PACKAGES:
        for path in sorted((repo_root / package).rglob("*")):
            relative = path.relative_to(repo_root)
            if (
                path.is_file()
                and not SKIPPED_NAMES.intersection(relative.parts)
                and path.suffix not in SKIPPED_SUFFIXES
            ):
                yield path, relative.as_posix()
    # Distributed with the library, as the old makezip.sh did
    yield repo_root / "LICENSE", "mitxgraders/LICENSE"


def build(output, repo_root):
    """Write python_lib.zip with mitxgraders and voluptuous at the top level.

    :param output: path of the zip file to write
    :param repo_root: root of a mitx-grading-library checkout
    :returns: the names written to the zip
    :rtype: list[str]
    """
    names = []
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, name in sorted(_library_files(repo_root), key=lambda item: item[1]):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
            names.append(name)
    return names


def _top_level(name):
    return name.split("/", 1)[0]


def _library_version(archive):
    try:
        text = archive.read("mitxgraders/version.py").decode("utf-8")
    except KeyError:
        return None
    match = VERSION_PATTERN.search(text)
    return match.group(1) if match else None


def _is_macos_metadata(name):
    # macOS Finder's Compress adds these resource-fork copies of every file
    return name.startswith("__MACOSX/")


def _is_noise(name):
    path = PurePosixPath(name)
    return _is_macos_metadata(name) or bool(SKIPPED_NAMES.intersection(path.parts)) or path.suffix in SKIPPED_SUFFIXES


def library_hash(data):
    """sha256 of a library file, the same for CRLF and LF line endings (Python reads both alike)"""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def is_course_plugin(name, known):
    """Whether a zip entry is a plugin the course added: one in mitxgraders/plugins/
    that no version of the library had (see plugins.md). That includes a
    plugin's ``.pyc`` outside ``__pycache__`` (e.g. one shipped without its
    source) unless it compiles a library file, and the directory entry of a
    plugin subpackage, which zipimport needs to find a subpackage without
    ``__init__.py``."""
    if (
        not name.startswith(PLUGINS_DIR)
        or name == PLUGINS_DIR
        or SKIPPED_NAMES.intersection(PurePosixPath(name).parts)
    ):
        return False
    if name.endswith("/"):
        return not any(path.startswith(name) for path in known)
    if name.endswith(".pyc") and name[:-1] in known:
        # Bytecode of a library plugin's source is noise
        return False
    return name not in known


def course_plugins(names, known):
    """:returns: the plugin entries the course added, sorted; see :func:`is_course_plugin`
    :rtype: list[str]"""
    return sorted(name for name in names if is_course_plugin(name, known))


def library_edits(archive, known, allow_course_plugins=True):
    """Files in a zip's mitxgraders/ and voluptuous/ that match no version of the library.

    :param archive: an open zipfile.ZipFile
    :param known: library file path -> hashes of every version of it
        (``known.json``'s ``"python_lib.zip"``)
    :param allow_course_plugins: leave out the course's own plugins; False for a
        release zip, every file of which known.json must have
    :returns: the edited or added files, sorted
    :rtype: list[str]
    """
    return sorted(
        info.filename for info in archive.infolist()
        if not info.is_dir()
        and _top_level(info.filename) in LIBRARY_PACKAGES
        and not _is_noise(info.filename)
        and not (allow_course_plugins and is_course_plugin(info.filename, known))
        and library_hash(archive.read(info)) not in known.get(info.filename, ())
    )


def library_copies(names):
    """Folders besides the top-level mitxgraders/ that hold a copy of the library,
    e.g. python_lib/mitxgraders/, or graders/ from before the library was mitxgraders.

    :param names: the names in a zip
    :rtype: list[str]
    """
    names = {name for name in names if not _is_macos_metadata(name)}
    copies = set()
    for name in names:
        folder, _, filename = name.rpartition("/")
        for first, second in LIBRARY_SIGNATURES:
            if folder and filename == first and f"{folder}/{second}" in names:
                copies.add(f"{folder}/")
        # Any mitxgraders/ folder inside another, even a partial one
        if "/mitxgraders/" in name:
            copies.add(name[:name.index("/mitxgraders/") + len("/mitxgraders/")])
    copies.discard("mitxgraders/")
    return sorted(copies)


class UpdateResult(NamedTuple):
    old_version: str | None
    new_version: str | None
    # Top-level names, then the course's own plugin files
    kept: list[str]
    # The course's edits to library files, dropped for the release's files
    replaced: list[str]
    # Other copies of the library among the course's modules, left as they are
    copies: list[str]


def update(course_zip, release_zip, output, known, replace_edited=False):
    """Replace mitxgraders/ and voluptuous/ in a course's zip with a release's.

    Everything else in the course's zip (its own modules) is kept as is, and
    so are the course's own plugins in mitxgraders/plugins/ (see plugins.md).
    Library files of an older release, including its plugins, are dropped.
    macOS __MACOSX/ metadata is dropped.

    :param course_zip: the course's current python_lib.zip
    :param release_zip: python_lib.zip from a mitx-grading-library release
    :param output: path of the updated zip to write
    :param known: library file path -> hashes of every version of it, from
        the release's known.json
    :param replace_edited: drop the course's edits to library files instead
        of refusing to update
    :rtype: UpdateResult
    :raises ValueError: if either zip has the library inside a folder instead
        of at the top level, if known doesn't cover the release, or if the
        course edited library files and replace_edited is false
    """
    with zipfile.ZipFile(course_zip) as course, zipfile.ZipFile(release_zip) as release:
        for label, archive in (("course", course), ("release", release)):
            names = archive.namelist()
            nested = [
                name for name in names
                if "/mitxgraders/" in name
                and not name.startswith("mitxgraders/")
                and not _is_macos_metadata(name)
            ]
            # With the library also at the top level, a nested one is an extra
            # copy among the course's modules (reported in copies), not a zipping mistake
            if nested and (label == "release" or "mitxgraders/version.py" not in names):
                raise ValueError(
                    f"The {label} zip has mitxgraders inside a folder "
                    f"({nested[0]}). edX needs mitxgraders/ at the top level of "
                    "python_lib.zip: zip the folder's contents, not the folder. See "
                    "https://mitodl.github.io/mitx-grading-library/#how-to-zip-correctly"
                )
        old_version = _library_version(course)
        new_version = _library_version(release)
        if new_version is None:
            raise ValueError(f"{release_zip} has no mitxgraders/version.py; is it a release python_lib.zip?")
        if library_edits(release, known, allow_course_plugins=False):
            raise ValueError(
                f"known.json doesn't have every file of {release_zip} (mitxgraders {new_version}); "
                "use the known.json from the same release"
            )
        edits = library_edits(course, known)
        if edits and not replace_edited:
            raise ValueError(
                "The course's zip has edited or added library files, which updating would drop: "
                f"{', '.join(edits)}. Move those changes into a plugin file of your own "
                "(see plugins.md), or pass --replace-edited to drop them."
            )

        plugin_names = set(course_plugins(course.namelist(), known)) - set(release.namelist())
        course_modules = []
        plugins = []
        for info in course.infolist():
            name = info.filename
            if _is_macos_metadata(name):
                continue
            if _top_level(name) not in LIBRARY_PACKAGES:
                # Directory entries too: on Python 3.11/3.12, zipimport only
                # finds a package without __init__.py through its directory entry
                course_modules.append(info)
            elif name in plugin_names:
                plugins.append(info)

        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as updated:
            for source, infos in ((course, course_modules + plugins), (release, release.infolist())):
                for info in infos:
                    # writestr rewrites the ZipInfo's offsets for the new file
                    updated.writestr(copy.copy(info), source.read(info))
        kept_names = sorted({_top_level(info.filename) for info in course_modules})
        kept_names += sorted(info.filename for info in plugins)
        copies = library_copies(info.filename for info in course_modules)
        return UpdateResult(old_version, new_version, kept_names, edits, copies)


def read_known(path):
    """:returns: known.json's library file hashes
    :raises ValueError: if the file has none (an older known.json, or another file)"""
    known = json.loads(path.read_text())
    if "python_lib.zip" not in known:
        raise ValueError(f"{path} has no python_lib.zip hashes; download known.json from the release")
    return known["python_lib.zip"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    build_parser = commands.add_parser("build", help="build python_lib.zip from this repository")
    build_parser.add_argument("-o", "--output", type=Path, default=Path("python_lib.zip"))

    update_parser = commands.add_parser(
        "update", help="replace the library in a course's python_lib.zip, keeping the course's own modules"
    )
    update_parser.add_argument("course_zip", type=Path, help="the course's current python_lib.zip")
    update_parser.add_argument(
        "--release", type=Path, default=Path("python_lib.zip"),
        help="python_lib.zip downloaded from a mitx-grading-library release (default: %(default)s)",
    )
    update_parser.add_argument(
        "-o", "--output", type=Path, default=Path("python_lib.updated.zip"),
        help="where to write the updated zip (default: %(default)s)",
    )
    update_parser.add_argument(
        "--known", type=Path, default=Path("known.json"),
        help="known.json from the same release, the hashes of every version of the library (default: %(default)s)",
    )
    update_parser.add_argument(
        "--replace-edited", action="store_true",
        help="drop the course's edits to library files instead of stopping",
    )

    args = parser.parse_args(argv)
    if args.command == "build":
        names = build(args.output, Path(__file__).resolve().parent.parent)
        print(f"Wrote {args.output} ({len(names)} files)")
        return 0

    if args.output.resolve() in (args.course_zip.resolve(), args.release.resolve()):
        parser.error("--output must be a new file, not one of the input zips")
    if not args.known.exists():
        parser.error(
            f"{args.known} not found; download known.json from the same release as {args.release} into this folder"
        )
    try:
        result = update(args.course_zip, args.release, args.output, read_known(args.known), args.replace_edited)
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    print(f"Wrote {args.output}: mitxgraders {result.old_version or 'not present'} -> {result.new_version}")
    print("Kept from the course's zip: " + (", ".join(result.kept) if result.kept else "nothing else"))
    for name in result.replaced:
        print(f"warning: dropped the course's edited {name} for the release's library", file=sys.stderr)
    for folder in result.copies:
        print(
            f"warning: {folder} holds another copy of the library, which this doesn't update. "
            "Problems that import from it keep getting that copy.",
            file=sys.stderr,
        )
    print(f"Rename {args.output} to python_lib.zip and upload it to the course's Files & Uploads.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
