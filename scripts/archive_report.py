#!/usr/bin/env python3
"""Commit one Markdown report through GitHub's Contents API."""
import base64
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

REPORTS_TO_KEEP = 15
REPORT_PATH = 'reports-sample'
REPORT_PATTERN = re.compile(r'^reports-sample/health-([0-9]+)-([0-9]+)\.md$')


def request(method, url, token, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=data, method=method, headers={
        'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
        'Content-Type': 'application/json', 'X-GitHub-Api-Version': '2022-11-28',
    })
    with urlopen(req, timeout=30) as response:
        return json.load(response)


def commit_identity(name, email):
    name = name.strip() if isinstance(name, str) else None
    email = email.strip() if isinstance(email, str) else None
    if not name and not email:
        return {}
    if not name or not email:
        raise ValueError('REPORT_COMMIT_USER_NAME and REPORT_COMMIT_USER_EMAIL must be set together')
    person = {'name': name, 'email': email}
    return {'author': person, 'committer': person}


def prune_reports(repository, branch, token, api_url, identity=None, retain=REPORTS_TO_KEEP):
    if retain < 1:
        raise ValueError('Report retention must be at least one')
    base = f"{api_url.rstrip('/')}/repos/{repository}/contents"
    listing = f'{base}/{REPORT_PATH}?ref={quote(branch, safe="")}'
    entries = request('GET', listing, token)
    if not isinstance(entries, list):
        raise ValueError('GitHub returned an invalid reports-sample directory listing')

    reports = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get('type') != 'file':
            continue
        path = entry.get('path', '')
        match = REPORT_PATTERN.fullmatch(path)
        if match:
            reports.append((int(match.group(1)), int(match.group(2)), path, entry.get('sha')))

    reports.sort(key=lambda report: (report[0], report[1]))
    old_reports = reports[:max(0, len(reports) - retain)]
    deleted = []
    for run_id, attempt, path, sha in old_reports:
        if not isinstance(sha, str) or not sha:
            raise ValueError(f'Missing blob SHA for old report: {path}')
        payload = {
            'message': f'Delete old health report {run_id}-{attempt}',
            'sha': sha,
            'branch': branch,
        }
        payload.update(identity or {})
        endpoint = f'{base}/{quote(path, safe="/")}'
        request('DELETE', endpoint, token, payload)
        deleted.append(path)
    return deleted


def archive(report, repository, branch, run_id, attempt, token, api_url, identity=None):
    if not re.fullmatch(r'[0-9]+', run_id) or not re.fullmatch(r'[0-9]+', attempt):
        raise ValueError('Run ID and attempt must be numeric')
    path = f'reports-sample/health-{run_id}-{attempt}.md'
    content = report.read_bytes()
    endpoint = f"{api_url.rstrip('/')}/repos/{repository}/contents/{path}"
    lookup = endpoint + '?ref=' + quote(branch, safe='')
    archived = False
    for retry in range(3):
        try:
            existing = request('GET', lookup, token)
        except HTTPError as exc:
            if exc.code != 404:
                raise
        else:
            if base64.b64decode(existing.get('content', '')) == content:
                archived = True
                break
            raise ValueError('Report path already exists with different content; refusing to overwrite')
        try:
            payload = {
                'message': f'Add health report {run_id}-{attempt}',
                'content': base64.b64encode(content).decode(), 'branch': branch,
            }
            payload.update(identity or {})
            request('PUT', endpoint, token, payload)
            archived = True
            break
        except HTTPError as exc:
            if exc.code not in (409, 422) or retry == 2:
                raise
            time.sleep(1)
    if not archived:
        raise RuntimeError('Unable to commit report')
    prune_reports(repository, branch, token, api_url, identity=identity)
    return path


def main(env=None):
    env = os.environ if env is None else env
    identity = commit_identity(
        env.get('REPORT_COMMIT_USER_NAME'), env.get('REPORT_COMMIT_USER_EMAIL'))
    return archive(
        Path('reports/health.md'), env['GITHUB_REPOSITORY'], env['REPORT_BRANCH'],
        env['GITHUB_RUN_ID'], env['GITHUB_RUN_ATTEMPT'], env['GH_TOKEN'],
        env.get('GITHUB_API_URL', 'https://api.github.com'), identity=identity)


if __name__ == '__main__':
    try:
        path = main()
        print(f'Committed report: {path}')
    except HTTPError as exc:
        raise SystemExit(f'Report commit failed (HTTP {exc.code}); check branch rules and contents: write permission') from None
