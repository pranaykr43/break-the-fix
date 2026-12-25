"""Recordings are public, so they must be correct and hold nothing private."""

import json

import record
from pipeline.apps import health_center
from pipeline.workspace import Workspace


def test_a_patch_becomes_edits_that_give_the_same_code():
    broken, copy = Workspace(health_center("stranger-cancels")), Workspace(health_center("stranger-cancels"))
    try:
        file = "src/services/appointment-service.js"
        broken.replace_in_source(file, "&& !current.patientId)", "&& current.patientId !== actor.id)")
        broken.replace_in_source("src/errors.js", "class ConflictError", "// A clash.\nclass ConflictError")
        edits = record.edits_from(broken.diff() + "--- /dev/null\n+++ b/test/new.test.js\n@@ -0,0 +1 @@\n+test\n")
        assert [edit[0] for edit in edits] == ["src/errors.js", file]
        for edit in edits:
            copy.replace_in_source(*edit)
        assert copy.diff() == broken.diff()
    finally:
        broken.close()
        copy.close()


def test_a_failed_run_is_counted_but_does_not_replace_a_good_one(tmp_path):
    for grade in ("failed", "passed", "not run"):
        record.save({"id": "x", "hiddenTests": grade}, {"id": "x", "hiddenTests": grade}, tmp_path)
    assert json.loads((tmp_path / "x.json").read_text())["hiddenTests"] == "passed"
    assert [run["hiddenTests"] for run in json.loads((tmp_path / "runs.json").read_text())] == ["failed", "passed", "not run"]


def test_folder_names_of_this_computer_are_removed(tmp_path):
    text = r"at C:\Users\someone\AppData\Local\Temp\bug-pipeline-try-ab1\app\src\errors.js:3"
    record.save({"id": "x", "hiddenTests": "passed", "events": [{"what": text}]}, {}, tmp_path)
    assert json.loads((tmp_path / "x.json").read_text())["events"][0]["what"] == r"at src\errors.js:3"
