# Shell implementation inputs for the 2.1 candidate

Codex primary implemented the strict workflow on the maintained 2.0.2 baseline at b9cc63551e79e8ee0038fbadcdadd610f3206a65. The behavioral inputs were the product owner's instructions and the [English specification](PRE_TDD_SPEC_EN.md). The Obsidian integration used the current v2 TypeScript shell, its mock and contract tests, and the public Obsidian API types installed by the project. The engine integration used the maintained Flow and Core sources, their test fixtures, and the versioned CLI and Python interfaces.

I did not consult v1 plugin implementation files, v1 styles or v1 tests to implement the 2.1 shell. Checking project history, release metadata, attribution notices and the 2.0.2 README served the compatibility and licensing review. The earlier v2 clean-room access record is at [MAN01_access_record.md](../renewal/review/MAN01_access_record.md). This declaration covers my work on the 2.1 change. The independent reviewer records their own findings separately.

Implementer identity: codex-primary/codex/GPT-6.

## Shell input declaration for the 2.2 review and release preparation

I used the maintained Flow v2 shell and tests after the layout and original-transfer changes, the owner's workflow requirements, the maintained Flow and Core implementations, and the TypeScript types from the project's pinned Obsidian package. The inputs for the review corrections included the package's English and Korean labels and findings from the independent language, privacy and clean-room reviews. I reviewed the integrated v2 file history for PRs #29 and #30 and the repository's existing MIT notice. I did not consult retired v1 implementation files, styles or tests for these corrections or the release preparation.

This declaration covers the review corrections and release preparation. The independent reviewer still verifies the exact release candidate and its inherited changes.

Implementer identity: codex-primary/codex/GPT-6.
