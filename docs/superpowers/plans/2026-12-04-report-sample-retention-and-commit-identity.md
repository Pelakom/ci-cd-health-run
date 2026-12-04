# Report Sample Retention and Commit Identity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep at most 15 archived Markdown samples and attribute report archive/deletion commits to the approved GitHub identity through paired Actions secrets.

**Architecture:** Extend the existing `scripts/archive_report.py` Contents API writer. It creates the report, lists the sample directory, then deletes older matching reports one at a time. Optional name/email secrets populate both API author and committer metadata; the current GitHub Actions identity remains the fallback.

**Tech Stack:** Python 3 standard library, unittest, GitHub REST Contents API, GitHub Actions YAML, GitHub CLI.

**Spec:** `docs/superpowers/specs/2026-12-04-report-sample-retention-and-commit-identity.md`

## Global Constraints

- Retain exactly the 15 newest matching report files by numeric `(run_id, attempt)` ordering.
- Create/update and delete Contents API calls must be sequential, never parallel.
- Both identity secrets are optional as a pair; partial configuration must fail before API mutation.
- Keep the current `GITHUB_TOKEN` authentication and publish-job `contents: write` permission.
- Leave GitHub Releases, Actions artifacts, target credentials, and health schedules unchanged.
- Do not print secret values; set the approved pair in repository Actions secrets.

## Review Focus

1. **Numeric ordering:** run IDs such as 9 and 10 must sort numerically, not lexicographically; test retention with mixed digit lengths.
2. **Retry cleanup:** an identical report already present must not bypass retention; test an over-limit directory on the identical-report path.
3. **Partial identity:** name-only or email-only configuration must fail before any Contents API request; test both cases.
4. **Unrelated entries:** non-files or files outside the exact report naming convention must not be deleted; include unrelated entries in the listing fixture.
5. **API deletion behavior:** deletions must use the current file SHA and be sequential; test delete payloads and call ordering, and ensure API failures surface.

---

### Task 1: Add bounded retention and configurable Contents API commit metadata

**Files:**
- Modify: `scripts/archive_report.py`
- Test: `tests/test_archive_report.py`

**Interfaces:**
- Add `commit_identity(name: str | None, email: str | None) -> dict`: return empty metadata for both values absent, or paired `author` and `committer` objects; reject partial/blank identity.
- Add `prune_reports(repository: str, branch: str, token: str, api_url: str, identity: dict | None = None, retain: int = 15) -> list[str]`: return paths deleted, using numeric run ID/attempt sorting and sequential Contents API DELETE calls.
- Extend `archive(..., identity: dict | None = None) -> str`: pass identity metadata to the create request and always run pruning after creation or an identical existing report.

- [x] **Step 1: Write failing tests** for numeric keep-15 pruning, sequential delete payloads, retry cleanup for an identical report, matching-only filtering, paired identity metadata, rejection of partial identity, and API deletion errors.
- [x] **Step 2: Run the archive tests** with `python3 -m unittest discover -s tests -p 'test_archive_report.py' -v`. Expected: FAIL because retention and identity helpers are not implemented.
- [x] **Step 3: Implement** `commit_identity`, `prune_reports`, and the extended `archive` call in `scripts/archive_report.py`. Keep Contents API writes/deletes serial and preserve the string return value from `archive`.
- [x] **Step 4: Re-run archive tests.** Expected: all new and existing archive tests pass.
- [x] **Step 5: Run the full Python test suite.** Expected: `python3 -m unittest discover -s tests -v` exits 0.

### Task 2: Wire repository secrets, document behavior, configure GitHub, and verify the live workflow

**Files:**
- Modify: `.github/workflows/health.yml`
- Modify: `scripts/archive_report.py` (CLI environment integration, if not completed in Task 1)
- Modify: `README.md`

**Interfaces:**
- The publish step exposes `REPORT_COMMIT_USER_NAME` and `REPORT_COMMIT_USER_EMAIL` from same-named repository secrets.
- The CLI resolves the pair before calling `archive`, using the helper from Task 1.

- [x] **Step 1: Write a failing test** named `test_main_passes_secret_identity_to_archive` for a `main(env)` entry point; patch only the external `archive` call and assert that it receives the identity derived from the two environment values.
- [x] **Step 2: Run the targeted test** with `python3 -m unittest discover -s tests -p 'test_archive_report.py' -v`. Expected: FAIL because `main(env)` does not exist yet.
- [x] **Step 3: Implement `main(env=os.environ)`** to validate the secret pair before calling `archive`, then add the two secret references only to the publish job's archive step.
- [x] **Step 4: Update README** with the 15-file retention rule, the paired optional secret names, fallback behavior, and the fact that deletion removes files from the current tree but not historical Git objects or Releases.
- [x] **Step 5: Validate workflow YAML and run the full test suite.** Expected: YAML parses and `python3 -m unittest discover -s tests -v` exits 0.
- [x] **Step 6: Create the two repository Actions secrets** for `Pelakom/ci-cd-health-run` with the approved values, then verify only their names appear in `gh secret list`.
- [x] **Step 7: Review the diff and commit the implementation** on `main`.
- [x] **Step 8: Push `main` to `origin`.** Expected: remote branch advances without force-push.
- [x] **Step 9: Manually trigger `health.yml` using `gh workflow run health.yml --ref main`, wait for that exact run to finish, and inspect its jobs.
- [x] **Step 10: Verify** the archived commit has author and committer `dfbro <191857745+dfbro@users.noreply.github.com>`, the current `reports-sample/` directory contains no more than 15 matching files, and the run's report/release was published. Record any target-health failure separately from workflow/publishing success.

Verified: run `47348605419` (`workflow_dispatch`) completed successfully on `5b4efba`; all plan, target health, and publish jobs succeeded. The report commit was authored and committed as `dfbro <191857745+dfbro@users.noreply.github.com>`, the release was published with both assets, and `reports-sample/` contains two matching files (within the 15-file limit).

**Commit message:** `feat(actions): retain 15 reports and configure archive identity`
