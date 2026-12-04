# Report Sample Retention and Commit Identity

Date: 2026-12-04
Status: Approved by the repository owner in the task chat.

## Intent

Keep the repository's `reports-sample/` directory bounded to the 15 newest archived Markdown health reports, and make the author/committer identity of archive-maintenance commits configurable without changing the workflow's authentication principal.

## Current behavior

`.github/workflows/health.yml` publishes releases, then calls `scripts/archive_report.py`. The script creates a single-file commit through GitHub's REST Contents API using the workflow's `GITHUB_TOKEN`. It does not call `git commit`, so runner Git configuration is not involved. Existing archive commits identify `github-actions[bot]` as author and `GitHub` as committer.

The Contents API accepts explicit `author` and `committer` objects with `name` and `email`. The current publish job already has `contents: write`.

## Approaches

1. **Extend the existing Contents API flow (selected).** Create the report, list matching files, and sequentially delete files older than the newest 15 through the same Contents API. Supply optional author/committer metadata from paired repository secrets. This preserves the existing credential boundary and avoids a second Git checkout/push path.
2. **Switch the publish job to Git checkout, `git rm`, and `git commit`.** Rejected because it would introduce a persisted write credential / push path and change a workflow deliberately designed around the Contents API.
3. **Build a Git Database API tree/commit transaction.** Rejected as unnecessary complexity for a directory currently containing one sample and a steady-state maximum of 15; Contents API operations can be performed serially.

## Goals

- Keep at most 15 files matching `reports-sample/health-<run-id>-<attempt>.md` in the default branch's current tree.
- Sort using numeric run ID, then numeric attempt; retain the 15 newest.
- Archive first, then list and delete old files serially. A retry of an identical existing report must still run retention cleanup.
- Use `REPORT_COMMIT_USER_NAME` and `REPORT_COMMIT_USER_EMAIL` as an optional pair. If both are absent/empty, preserve the existing GitHub Actions identity. If only one is present, fail before making API mutations. If both are present, set both API `author` and `committer` fields to that identity for archive and deletion commits.
- Store the approved repository Actions secret values as `dfbro` and `191857745+dfbro@users.noreply.github.com`.
- Keep `GITHUB_TOKEN` as the API authentication mechanism and keep the existing `contents: write` permission.

## Non-goals and boundaries

- Do not delete GitHub Releases or change Actions artifact retention.
- Do not rewrite or purge Git history; deleted paths remain in prior commits.
- Do not change collection jobs, target credentials, release publication, or the health schedule.
- Do not add a PAT or make the checkout token persist.

## Failure behavior

- Validate the author/committer secret pair before any API mutation.
- Perform Contents API create and delete operations serially; do not issue them in parallel.
- Ignore directory entries that do not match the report filename convention.
- Surface unexpected API failures rather than claiming retention succeeded. If an identical report already exists, still run cleanup so a prior interrupted cleanup can recover on retry.

## Accepted identity

Use the GitHub no-reply identity already attributed to account `dfbro` in repository history:
- Name: `dfbro`
- Email: `191857745+dfbro@users.noreply.github.com`

The workflow token remains the actor authenticating the REST request; these fields control commit metadata, not token permissions or authorization.
