# Handoff for the 2.2.0 release candidate

The strict workflow requires Core 0.3.12 and protocol 2. See [the implementation specification](../strict-markdown/PRE_TDD_SPEC_EN.md) for classification and partial-export rules.

FX-71 was re-recorded from the candidate engine on Core 0.3.12. Historical 2.0 release evidence below belongs to the earlier candidate.

Release rule (R35, owner decision): 2.0.0 ships at `SCORE 99/100 (automated 93/93, manual 6/7); MAN-04 deferred: post-release (R35)`; the owner supplies MAN-04 after publication (`trace.py score --post-release`). argon's earlier 89/100 HOLD in [FINAL_argon_acceptance.md](review/FINAL_argon_acceptance.md) predates R35 and is superseded.

Round 9 (merged): R37 Keep OCR pending, R38 cache at `~/.mdflow/cache` outside the vault, security review C1-C4 (C1 absolute-PATH program lookup, C2 command template secret refusal, C3 README disclosure that the version check starts exiftool/soffice, C4 absolute-path `--sensitive` matching), deferred cancel, `W_EXIFTOOL_UNUSABLE`, UI/UX polish; see [CHANGELOG](../../CHANGELOG.md).

2.0.0 is released (release run 42886235630, evidence run 42885992301, SCORE 99/100). Still open ([90_ACCEPTANCE.md](90_ACCEPTANCE.md) §7), owner only: MAN-04 (`python tools/man04_kit.py`, see [MANUAL_REVIEW_GUIDE.md](MANUAL_REVIEW_GUIDE.md)) and REQ-PKG-19/21 external evidence. MAN-01 access record: [MAN01_access_record.md](review/MAN01_access_record.md).

History: round reviews and fix reports (R3..R33, M1..M8, including M3_ENGINE_FIXES.md) are archived in [review/INDEX.md](review/INDEX.md) with commit-pinned links.

Collaboration record (requirements, design index, process, progress, results, next steps): [COLLAB.md](COLLAB.md).

## Agent context (moved from assistant memory, 2026-12-03)

- Current release is 2.2.0 (Latest); strict workflow uses Core 0.3.12 and protocol 2. See [PRE_TDD_SPEC_EN.md](../strict-markdown/PRE_TDD_SPEC_EN.md) and [90_ACCEPTANCE.md](90_ACCEPTANCE.md).
- Owner-only open items: complete MAN-04 against the intended current release (confirm target before rehearsal), and gather REQ-PKG-19/21 external evidence. Existing owner status is recorded above and in the acceptance doc.
- Release evidence freezes dependency/reference bytes per run. Re-resolve `reference-requirements.txt` and `NOTICE.txt` at each freeze; only the final release run's frozen bytes are authoritative.
- For changes to `engine/src`, re-record FX-71 with `python -I tools/record_protocol.py --engine-src engine/src`.
- Windows peer workflow: use `D:/Engram2/_sys/data/temp/gc_venv/Scripts/python.exe` explicitly; bare `python` may wait for approval. Check `pip show peerhub` before installs; do not downgrade an installed newer version.
- Peer tests: run `<gc_venv python> D:/Engram2/_sys/tools/devbin/pt.py [--src DIR]... [--tmp DIR] -- <pytest args>` instead of env-prefixed pytest. Peers read and write only inside their `-w` worktree, so evidence files go under `<worktree>/build/` (gitignored); the lead does commits and pushes.
- Line endings: the repo is LF via `.gitattributes` (golden, fixtures and fx71 are `-text`); check `git ls-files --eol` before byte-level EOL work.
- Peer review quirks: headless ag may deny file reads, so provide relevant text inline and start a new stream after `ask_denied_empty`; keep prompts under ~20 KB. Do not run peerhub from the repo cwd because it can create `.peerhub/core.db` there; set `PEERHUB_DB` to an external workspace path.
- Git Bash `tar` interprets `D:` as a remote host; use `C:\Windows\System32\tar.exe` for Windows drive paths.
