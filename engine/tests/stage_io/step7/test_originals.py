import pytest

from mdflow.originals import candidates


def row(*, name="original.txt", member=(), outcome="complete", reason="direct", selected=True):
    return {
        "mode": "run", "outcome": outcome, "reason": reason, "selected": selected,
        "source": {
            "path": "/input/" + name, "organizationPath": "Inbox-key/sub/" + name,
            "originalSha256": "a" * 64, "archiveChain": member, "sha256": "b" * 64,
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
