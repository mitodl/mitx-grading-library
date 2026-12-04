# Upgrading a Course

Each course run keeps its own copy of `python_lib.zip` and `MJxPrep.js` in its static assets (Files & Uploads in Studio), so a new release only reaches learners once those copies are replaced, course run by course run. Copying or rerunning a course copies its assets too, so update the course you rerun from as well.

## Which version is a course running?

`MJxPrep.js` logs a line to the browser's developer console on any page with a problem that loads it:

```
MITx Grading Library (MJxPrep.js 3.1.0): Updated AsciiMath renderer definitions (MathJax 4.1.2)
```

The version is also available in the console as `window.MJxPrep.version`. Copies from before version 3.1.0 log `MITx Grading Library: Updated AsciiMath renderer definitions` with no version; those copies stop answer previews from working on MathJax 4.

For `python_lib.zip`, open the zip and read `mitxgraders/version.py`, or set `debug=True` on a grader and submit an answer: the debug output starts with `MITx Grading Library Version 3.1.0`.

## Where to download

Each [GitHub release](https://github.com/mitodl/mitx-grading-library/releases) has these files attached:

* `python_lib.zip`: the grading library, with `mitxgraders/` and `voluptuous/` at the top level
* `MJxPrep.js`: the AsciiMath renderer definitions and preprocessor
* `python_lib_zip.py`: a script that updates the library inside a `python_lib.zip` that also holds a course's own modules (see below)
* `known.json`: the hashes of every version of the library's files, which `python_lib_zip.py` uses to tell a course's edits from the library

The latest release's files are always at:

* [https://github.com/mitodl/mitx-grading-library/releases/latest/download/python_lib.zip](https://github.com/mitodl/mitx-grading-library/releases/latest/download/python_lib.zip)
* [https://github.com/mitodl/mitx-grading-library/releases/latest/download/MJxPrep.js](https://github.com/mitodl/mitx-grading-library/releases/latest/download/MJxPrep.js)
* [https://github.com/mitodl/mitx-grading-library/releases/latest/download/python_lib_zip.py](https://github.com/mitodl/mitx-grading-library/releases/latest/download/python_lib_zip.py)
* [https://github.com/mitodl/mitx-grading-library/releases/latest/download/known.json](https://github.com/mitodl/mitx-grading-library/releases/latest/download/known.json)

## Updating MJxPrep.js

Upload the new `MJxPrep.js` to the course's static assets under the same name, replacing the old one.

If your course's copy was edited (different options, extra symbols, or code in `customPreReplacements`/`customPostReplacements`), move those changes into a separate `MJxPrepCustom.js` first, as described in [Customizing for a Course](grading_math/renderer.md#customizing-for-a-course). Otherwise uploading the new file drops them.

## Updating python_lib.zip

If your course's `python_lib.zip` only contains the library's own `mitxgraders/` and `voluptuous/`, with no files edited or added (plugins included), upload the new `python_lib.zip` under the same name, replacing the old one.

Otherwise, download `python_lib.zip`, `python_lib_zip.py` and `known.json` from the release into the same folder as your course's zip (renamed, e.g. to `course_python_lib.zip`), and run:

```
python3 python_lib_zip.py update course_python_lib.zip --release python_lib.zip
```

This writes `python_lib.updated.zip`, with `mitxgraders/` and `voluptuous/` replaced by the release's and everything else from your course's zip kept as is, including any [plugins](plugins.md) you added to `mitxgraders/plugins/`. Files from an older release that this one doesn't have, including its plugins, are dropped. It prints the old and new library versions and what it kept. It needs Python 3 and nothing else. Rename `python_lib.updated.zip` to `python_lib.zip` and upload it.

`known.json` has the hash of every version of each library file, so the script can tell a file someone edited from one of an older release. If your zip has edited library files, or files added outside `mitxgraders/plugins/`, the script lists them and stops without writing anything, since updating would drop them. Move those changes into a plugin file of your own, or, if the release already has what they were for (e.g. a fix for a newer numpy), run it again with `--replace-edited` to drop them.

If one of your course's own folders holds another copy of the library (e.g. `python_lib/mitxgraders/` beside the top-level `mitxgraders/`), the script keeps it as is and warns about it: problems that import from that copy keep getting its version. If the library is only inside a folder, the script stops and points you at [How to Zip Correctly](index.md#how-to-zip-correctly).

## Updating every course run on an Open edX instance

Platform operators can update many course runs at once with [`scripts/course_assets.py`](https://github.com/mitodl/mitx-grading-library/blob/master/scripts/course_assets.py), which runs inside a Studio (CMS) container. `inventory` writes a CSV for each active or upcoming run, plus the newest run of each template course, with its `MJxPrep.js` (stock, meaning it matches a version this repository has had, customized, or absent) and `python_lib.zip` (library version, any extra modules, any edited library files, and any other copy of the library among the extra modules). A zip with edited library files is listed as `library-edited`, not `library-only`, so replacing every `library-only` zip doesn't drop anyone's edits; update those with `python_lib_zip.py update` instead. `replace` then swaps the file only in runs whose current copy has a hash you allow, e.g. every run the inventory lists as stock, saves each copy it replaces, and reports what it changed. Run it with `--dry-run` first. The script's docstring has the full steps.

Some course teams edit their course in git and import it into Studio from there (with [edx-sysadmin](https://github.com/mitodl/edx-sysadmin)), so the next import puts the old file back. The inventory's `git_import` column names the repository and branch each run was last imported from, and `git_repo` the repository Studio exports it to. `git-replace` runs on a workstation with push access: it makes the same allowlisted change to `static/<filename>` (e.g. `static/MJxPrep.js`) in those repositories, commits it, and pushes it to a branch, optionally opening a pull request into the import branch.
