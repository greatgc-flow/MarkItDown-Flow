"""Select originals from a completed strict conversion for local organization."""

import json
from collections import defaultdict
from pathlib import Path


MODES = ("move-complete", "move-ocr", "copy-ocr", "move-pending")


def candidates(rows, mode):
    groups = defaultdict(list)
    for row in rows:
        source = row.get("source", {})
        if source.get("path"):
            groups[source["path"]].append(row)
    for group in groups.values():
        eligible = [row for row in group if row.get("mode") == "run"
                    and row["source"].get("organizationPath") and row["source"].get("originalSha256")]
        if not eligible:
            continue
        source = eligible[0]["source"]
        if any(row["source"]["originalSha256"] != source["originalSha256"] for row in eligible):
            continue
        picked = [row for row in eligible if row.get("selected", True)]
        item = dict(source=source["path"], relative=source["organizationPath"], sha256=source["originalSha256"])
        archive_rows = any(row["source"].get("archiveChain") for row in group)
        if mode == "move-complete":
            if archive_rows:
                chains = {tuple(row["source"].get("archiveChain") or ()) for row in group}
                if () in chains or len(chains) != len(group) or any(
                    row["source"].get("archiveMemberCount") != len(group) for row in group
                ):
                    continue
            if len(picked) == len(group) and all(
                row["outcome"] == "complete" and row.get("output") and row.get("outputSha256")
                for row in group
            ):
                yield dict(item, notes=[
                    {"path": row["output"], "sha256": row["outputSha256"]} for row in group
                ])
            continue
        if not archive_rows:
            row = eligible[0]
            if picked and ((mode == "move-pending" and row["outcome"] in {"excluded", "failed"})
                           or (row["outcome"] == "excluded" and row["reason"] == "ocr_required")):
                yield item
            continue
        for row in picked:
            member = row["source"]
            if row["reason"] == "ocr_required" and row["outcome"] == "excluded" and member.get("archiveChain"):
                yield dict(item, relative="/".join([item["relative"], *member["archiveChain"]]),
                           member=member["archiveChain"], member_sha256=member["sha256"])


def action(args, emit):
    try:
        from markitdown.source_organization import MAX_MANIFEST_BYTES, organize_originals
    except ModuleNotFoundError as error:
        if error.name != "markitdown.source_organization":
            raise
        emit({"kind": "summary", "status": "upgrade_core"})
        return 2
    with args.input_list.open("rb") as handle:
        raw = handle.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("The selection exceeds the maximum supported size.")
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("Expected an array of conversion records.")
    result = organize_originals(
        list(candidates(rows, args.mode)), args.destination,
        move=args.mode != "copy-ocr", expected_plan=args.apply, journal_dir=args.journal_dir,
    )
    transfers = result.pop("rows")
    for row in transfers:
        emit({"kind": "transfer", **{
            field: row[field] for field in ("relative", "target", "operation", "status", "recovery_path") if field in row
        }})
    emit({"kind": "summary", **result})
    failed = result["status"] == "applied" and any(
        row["status"] not in {"moved", "copied", "already_present"} for row in transfers
    )
    return 2 if failed or result["status"] == "plan_changed" else 0
