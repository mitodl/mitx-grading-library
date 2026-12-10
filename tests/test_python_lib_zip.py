"""
Tests for scripts/python_lib_zip.py, which builds the release python_lib.zip
and updates the library inside a course's python_lib.zip
"""

import json
import zipfile

import pytest

from mitxgraders.version import __version__
from tests.helpers import zip_bytes
from tests.test_zip import REPO_ROOT, load_python_lib_zip_script

python_lib_zip = load_python_lib_zip_script()


def make_zip(path, files):
    path.write_bytes(zip_bytes(files))
    return path


def test_build_has_the_library_at_the_top_level_and_nothing_else(tmp_path):
    names = python_lib_zip.build(tmp_path / "python_lib.zip", REPO_ROOT)
    assert {name.split("/", 1)[0] for name in names} == {"mitxgraders", "voluptuous"}
    assert "mitxgraders/LICENSE" in names
    assert "mitxgraders/plugins/template.py" in names
    assert not [name for name in names if "__pycache__" in name or name.endswith(".pyc")]
    with zipfile.ZipFile(tmp_path / "python_lib.zip") as archive:
        assert archive.namelist() == names


def test_build_is_reproducible(tmp_path):
    python_lib_zip.build(tmp_path / "a.zip", REPO_ROOT)
    python_lib_zip.build(tmp_path / "b.zip", REPO_ROOT)
    assert (tmp_path / "a.zip").read_bytes() == (tmp_path / "b.zip").read_bytes()


OLD_VERSION = '__version__ = "2.2.0"\n'
# Files of an older release that the current one doesn't have
OLD_LIBRARY = {
    "mitxgraders/version.py": OLD_VERSION,
    "mitxgraders/removed_since.py": "",
    "mitxgraders/plugins/integralgrader.py": "# a plugin of an older release\n",
    "mitxgraders/helpers/calc/mathfuncs.py": "import numpy as np\ni = np.complex(0, 1)\n",
    "voluptuous/old.py": "",
}


@pytest.fixture
def release(tmp_path):
    path = tmp_path / "release.zip"
    python_lib_zip.build(path, REPO_ROOT)
    return path


@pytest.fixture
def known(release):
    """What known.json would have: every file of the release, plus OLD_LIBRARY's"""
    hashes = {}
    with zipfile.ZipFile(release) as archive:
        for name in archive.namelist():
            hashes.setdefault(name, []).append(python_lib_zip.library_hash(archive.read(name)))
    for name, text in OLD_LIBRARY.items():
        hashes.setdefault(name, []).append(python_lib_zip.library_hash(text.encode()))
    return hashes


def test_update_keeps_the_course_modules_and_replaces_the_library(tmp_path, release, known):
    course = make_zip(tmp_path / "course.zip", {
        **OLD_LIBRARY,
        # The same file with Windows line endings isn't an edit
        "mitxgraders/helpers/calc/mathfuncs.py": OLD_LIBRARY["mitxgraders/helpers/calc/mathfuncs.py"].replace(
            "\n", "\r\n"),
        "mitxgraders/plugins/defaults.py": "# the course's own plugin\n",
        "mitxgraders/plugins/__init__.pyc": "",
        "mitxgraders/plugins/.DS_Store": "",
        "sigfigs.py": "SIGFIGS = 3\n",
        "grader_lib/__init__.py": "",
        # A namespace package: on Python 3.11/3.12 zipimport needs the
        # directory entry to find it
        "nslib/": "",
        "nslib/helpers.py": "",
        # macOS Finder's Compress adds these
        "__MACOSX/mitxgraders/._version.py": "",
    })

    result = python_lib_zip.update(course, release, tmp_path / "updated.zip", known)

    assert (result.old_version, result.new_version) == ("2.2.0", __version__)
    assert result.kept == ["grader_lib", "nslib", "sigfigs.py", "mitxgraders/plugins/defaults.py"]
    assert result.replaced == []
    assert result.copies == []
    with zipfile.ZipFile(tmp_path / "updated.zip") as updated, zipfile.ZipFile(release) as built:
        names = set(updated.namelist())
        # The older release's files, its plugin among them, are gone
        assert names == set(built.namelist()) | {
            "sigfigs.py", "grader_lib/__init__.py", "nslib/", "nslib/helpers.py",
            "mitxgraders/plugins/defaults.py",
        }
        assert updated.read("sigfigs.py") == b"SIGFIGS = 3\n"
        assert updated.read("mitxgraders/plugins/defaults.py") == b"# the course's own plugin\n"
        assert updated.read("mitxgraders/version.py") == built.read("mitxgraders/version.py")


def test_update_keeps_compiled_and_subpackage_course_plugins(tmp_path, release, known):
    course = make_zip(tmp_path / "course.zip", {
        **OLD_LIBRARY,
        # Shipped without its source
        "mitxgraders/plugins/compiled.pyc": "bytecode",
        # Bytecode of a library plugin, bytecode an older release's zip had, and a cache, are noise
        "mitxgraders/plugins/integralgrader.pyc": "",
        "mitxgraders/plugins/released.pyc": "released",
        "mitxgraders/plugins/__pycache__/defaults.cpython-311.pyc": "",
        # A subpackage without __init__.py, which zipimport finds through its directory entry
        "mitxgraders/plugins/nsplugin/": "",
        "mitxgraders/plugins/nsplugin/helpers.py": "",
    })
    known = {**known, "mitxgraders/plugins/released.pyc": [python_lib_zip.library_hash(b"released")]}

    result = python_lib_zip.update(course, release, tmp_path / "updated.zip", known)

    plugins = [
        "mitxgraders/plugins/compiled.pyc",
        "mitxgraders/plugins/nsplugin/",
        "mitxgraders/plugins/nsplugin/helpers.py",
    ]
    assert result.kept == plugins
    assert result.replaced == []
    with zipfile.ZipFile(tmp_path / "updated.zip") as updated, zipfile.ZipFile(release) as built:
        assert set(updated.namelist()) == set(built.namelist()) | set(plugins)
        assert updated.read("mitxgraders/plugins/compiled.pyc") == b"bytecode"


@pytest.mark.parametrize("name, expected", [
    ("mitxgraders/plugins/compiled.pyc", True),
    ("mitxgraders/plugins/nsplugin/", True),
    # A library plugin subpackage's directory entry
    ("mitxgraders/plugins/libpkg/", False),
    ("mitxgraders/helpers/course_helper.py", False),
])
def test_is_course_plugin(name, expected):
    known = {"mitxgraders/plugins/libpkg/__init__.py": ["hash"]}
    assert python_lib_zip.is_course_plugin(name, known) is expected


def test_the_plugins_folder_is_not_a_course_plugin():
    # Even when no library file is under it
    assert python_lib_zip.is_course_plugin("mitxgraders/plugins/", {}) is False


EDITED = {
    "mitxgraders/version.py": OLD_VERSION,
    "mitxgraders/helpers/calc/mathfuncs.py": "import numpy as np\ni = complex(0, 1)\n",
    "mitxgraders/plugins/template.py": "# edited copy of a library plugin\n",
    "mitxgraders/helpers/course_helper.py": "",
}
EDITED_FILES = [
    "mitxgraders/helpers/calc/mathfuncs.py",
    "mitxgraders/helpers/course_helper.py",
    "mitxgraders/plugins/template.py",
]


def test_update_refuses_to_drop_edits_to_the_library(tmp_path, release, known):
    course = make_zip(tmp_path / "course.zip", EDITED)
    with pytest.raises(ValueError, match="edited or added library files") as error:
        python_lib_zip.update(course, release, tmp_path / "updated.zip", known)
    for name in EDITED_FILES:
        assert name in str(error.value)
    assert not (tmp_path / "updated.zip").exists()


def test_update_replaces_edits_to_the_library_when_asked(tmp_path, release, known):
    course = make_zip(tmp_path / "course.zip", EDITED)
    result = python_lib_zip.update(course, release, tmp_path / "updated.zip", known, replace_edited=True)
    assert result.replaced == EDITED_FILES
    with zipfile.ZipFile(tmp_path / "updated.zip") as updated, zipfile.ZipFile(release) as built:
        assert updated.namelist() == built.namelist()


def test_update_reports_other_copies_of_the_library(tmp_path, release, known):
    course = make_zip(tmp_path / "course.zip", {
        "mitxgraders/version.py": OLD_VERSION,
        # A copy inside a course folder, beside the top-level one
        "python_lib/mitxgraders/version.py": OLD_VERSION,
        "python_lib/mitxgraders/baseclasses.py": "",
        # The library's layout before it was mitxgraders
        "graders/graders.py": "",
        "graders/validatorfuncs.py": "",
        # Part of a copy
        "extra/mitxgraders/helpers/calc.py": "",
        # Not a copy: a course package that happens to have a version.py
        "grader_lib/version.py": "",
    })
    result = python_lib_zip.update(course, release, tmp_path / "updated.zip", known)
    assert result.copies == ["extra/mitxgraders/", "graders/", "python_lib/mitxgraders/"]
    assert result.kept == ["extra", "grader_lib", "graders", "python_lib"]
    with zipfile.ZipFile(tmp_path / "updated.zip") as updated:
        assert updated.read("python_lib/mitxgraders/version.py") == OLD_VERSION.encode()


def test_update_rejects_a_zip_of_the_folder_instead_of_its_contents(tmp_path, release, known):
    course = make_zip(tmp_path / "course.zip", {"python_lib/mitxgraders/__init__.py": ""})
    with pytest.raises(ValueError, match="zip the folder's contents, not the folder"):
        python_lib_zip.update(course, release, tmp_path / "updated.zip", known)
    assert not (tmp_path / "updated.zip").exists()


@pytest.mark.parametrize("path", ["mitxgraders/version.py", "mitxgraders/plugins/template.py"])
def test_update_needs_known_hashes_for_the_release(tmp_path, release, known, path):
    # A release plugin missing from known.json would pass for a course plugin,
    # and the release's copy would replace a course plugin of the same name
    del known[path]
    course = make_zip(tmp_path / "course.zip", {"sigfigs.py": "", path: "# the course's own\n"})
    with pytest.raises(ValueError, match="use the known.json from the same release"):
        python_lib_zip.update(course, release, tmp_path / "updated.zip", known)


def test_update_cli(tmp_path, release, known, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    release.rename(tmp_path / "python_lib.zip")
    make_zip(tmp_path / "course.zip", {**EDITED, "python_lib/mitxgraders/version.py": "",
                                       "python_lib/mitxgraders/baseclasses.py": ""})
    with pytest.raises(SystemExit):
        python_lib_zip.main(["update", "course.zip"])
    assert "download known.json" in capsys.readouterr().err

    (tmp_path / "known.json").write_text(json.dumps({"MJxPrep.js": {}}))
    assert python_lib_zip.main(["update", "course.zip"]) == 1
    assert "has no python_lib.zip hashes" in capsys.readouterr().err

    (tmp_path / "known.json").write_text(json.dumps({"MJxPrep.js": {}, "python_lib.zip": known}))
    assert python_lib_zip.main(["update", "course.zip"]) == 1
    assert "pass --replace-edited" in capsys.readouterr().err
    assert not (tmp_path / "python_lib.updated.zip").exists()

    assert python_lib_zip.main(["update", "course.zip", "--replace-edited"]) == 0
    err = capsys.readouterr().err
    for name in EDITED_FILES:
        assert f"dropped the course's edited {name}" in err
    assert "python_lib/mitxgraders/ holds another copy of the library" in err


def test_update_cli_refuses_to_overwrite_an_input(tmp_path, monkeypatch, capsys):
    release = tmp_path / "python_lib.zip"
    python_lib_zip.build(release, REPO_ROOT)
    make_zip(tmp_path / "course.zip", {"sigfigs.py": ""})
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        python_lib_zip.main(["update", "course.zip", "-o", "course.zip"])
    assert "--output must be a new file" in capsys.readouterr().err
