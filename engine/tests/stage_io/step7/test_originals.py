from zipfile import ZipFile

import pytest

from mdflow import strict_workflow
from mdflow.originals import candidates


def row(*, name="original.txt", member=(), archive_count=2, outcome="complete", reason="direct", selected=True):
    return {
        "mode": "run", "outcome": outcome, "reason": reason, "selected": selected,
        "source": {
            "path": "/input/" + name, "organizationPath": "Inbox-key/sub/" + name,
            "originalSha256": "a" * 64, "archiveChain": member, "sha256": "b" * 64,
            "archiveMemberCount": archive_count if member else 0,
        },
        "output": "/output/notes/converted.md", "outputSha256": "c" * 64,
    }


@pytest.mark.req("REQ-CLS-05", "REQ-WRT-01")
@pytest.mark.cov("S0", "FM0")
def test_T_CLI_12_checked_completion_groups_every_member_before_moving_zip():
    archive = row(name="original.zip", member=("work/readable.txt",))
    unselected = row(name="original.zip", member=("work/other.txt",), selected=False)
    assert list(candidates([archive, unselected], "move-complete")) == []
    unselected["selected"] = True
    item, = candidates([archive, unselected], "move-complete")
    assert item["relative"] == "Inbox-key/sub/original.zip"
    assert len(item["notes"]) == 2


@pytest.mark.req("REQ-CLS-05", "REQ-WRT-01")
@pytest.mark.cov("S0", "FM0")
def test_T_CLI_14_missing_failed_or_duplicate_archive_members_block_move():
    complete = row(name="original.zip", member=("readable.txt",))
    assert list(candidates([complete], "move-complete")) == []
    assert list(candidates([complete, complete], "move-complete")) == []
    failed = row(name="original.zip", member=("unreadable.txt",), outcome="failed", reason="read_failed")
    del failed["mode"], failed["source"]["originalSha256"]
    assert list(candidates([complete, failed], "move-complete")) == []

    complete["source"]["archiveMemberCount"] = 1
    assert list(candidates([complete, failed], "move-complete")) == []
    del complete["source"]["archiveMemberCount"]
    assert list(candidates([complete], "move-complete")) == []


@pytest.mark.req("REQ-CLS-05", "REQ-WRT-01")
@pytest.mark.cov("S0", "FM0")
def test_T_CLI_15_strict_rows_keep_inventory_when_an_archive_member_is_missing_or_fails(tmp_path, monkeypatch):
    archive = tmp_path / "notes.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("readable.txt", "Complete text")
        zipped.writestr("unreadable.txt", "Simulate an I/O failure here")
    original_process = strict_workflow.process

    def process(data, sniff, *args):
        if sniff["path"].endswith("/unreadable.txt"):
            raise OSError("Simulated read failure")
        return original_process(data, sniff, *args)

    monkeypatch.setattr(strict_workflow, "process", process)
    for member, exit_code, outcomes in [(None, 2, {"complete", "failed"}), ("readable.txt", 0, {"complete"})]:
        events = []
        code = strict_workflow.run([str(archive)], mode="run", out=tmp_path / "output",
                                   emit=events.append, member=member)
        rows = [row for row in events if row["kind"] == "file"]
        assert code == exit_code
        assert {row["outcome"] for row in rows} == outcomes
        assert all(row["source"]["archiveMemberCount"] == 2 for row in rows)
        assert all(row["source"]["originalSha256"] for row in rows)
        assert list(candidates(rows, "move-complete")) == []
        assert archive.is_file()


@pytest.mark.req("REQ-CLS-05", "REQ-RPT-01")
@pytest.mark.cov("S0", "FM0")
def test_T_CLI_13_ocr_scope_preserves_archive_paths_and_excludes_other_reasons():
    archive = row(name="original.zip", member=("folder/nested.zip", "scan.pdf"),
                  outcome="excluded", reason="ocr_required")
    readable = row(name="original.zip", member=("readable.txt",))
    protected = row(name="private.pdf", outcome="excluded", reason="protected")
    partial = dict(row(name="preview.pdf", outcome="excluded", reason="ocr_required"), mode="extract-text")
    item, = candidates([archive, readable, protected, partial], "move-ocr")
    assert item["relative"] == "Inbox-key/sub/original.zip/folder/nested.zip/scan.pdf"
    assert item["member"] == ("folder/nested.zip", "scan.pdf")
    assert item["member_sha256"] == "b" * 64
    assert list(candidates([archive, readable], "move-complete")) == []
