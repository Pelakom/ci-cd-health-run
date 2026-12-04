import base64
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
import archive_report


def error(code):
    exc = HTTPError('https://api.github.com/test', code, 'test', {}, None)
    exc.close()
    return exc


class ArchiveTests(unittest.TestCase):
    def invoke(self, root):
        path = root / 'health.md'
        path.write_text('# Health\n')
        return archive_report.archive(path, 'owner/repo', 'main', '123', '1', 'test-token', 'https://api.github.com')

    def report_entries(self, run_ids):
        return [
            {'type': 'file', 'name': f'health-{run_id}-1.md',
             'path': f'reports-sample/health-{run_id}-1.md', 'sha': f'sha-{run_id}'}
            for run_id in run_ids
        ]

    def test_prune_keeps_fifteen_newest_numeric_reports_and_deletes_oldest_serially(self):
        reports = self.report_entries(range(1, 19))
        reports.extend([
            {'type': 'file', 'name': 'notes.md', 'path': 'reports-sample/notes.md', 'sha': 'notes'},
            {'type': 'file', 'name': 'health-bad-1.md', 'path': 'reports-sample/health-bad-1.md', 'sha': 'bad'},
            {'type': 'dir', 'name': 'health-0-1.md', 'path': 'reports-sample/health-0-1.md', 'sha': 'dir'},
        ])
        calls = []

        def fake_request(method, url, token, payload=None):
            calls.append((method, url, payload))
            if method == 'GET':
                return reports
            if method == 'DELETE':
                return {'commit': {}}
            raise AssertionError(f'unexpected API method: {method}')

        with patch.object(archive_report, 'request', side_effect=fake_request):
            deleted = archive_report.prune_reports(
                'owner/repo', 'main', 'test-token', 'https://api.github.com')

        self.assertEqual(deleted, [
            'reports-sample/health-1-1.md',
            'reports-sample/health-2-1.md',
            'reports-sample/health-3-1.md',
        ])
        self.assertEqual([call[0] for call in calls], ['GET', 'DELETE', 'DELETE', 'DELETE'])
        self.assertEqual([call[2]['sha'] for call in calls[1:]], ['sha-1', 'sha-2', 'sha-3'])
        self.assertTrue(all(call[2]['branch'] == 'main' for call in calls[1:]))

    def test_prune_does_not_delete_when_fifteen_or_fewer_reports_exist(self):
        calls = []
        with patch.object(archive_report, 'request', side_effect=lambda *args: calls.append(args) or self.report_entries(range(1, 16))):
            deleted = archive_report.prune_reports(
                'owner/repo', 'main', 'test-token', 'https://api.github.com')
        self.assertEqual(deleted, [])
        self.assertEqual(len(calls), 1)

    def test_prune_surfaces_contents_api_delete_errors(self):
        reports = self.report_entries(range(1, 17))
        with patch.object(archive_report, 'request', side_effect=[reports, error(403)]) as req:
            with self.assertRaises(HTTPError) as caught:
                archive_report.prune_reports(
                    'owner/repo', 'main', 'test-token', 'https://api.github.com')
        self.assertEqual(caught.exception.code, 403)
        self.assertEqual(req.call_count, 2)

    def test_identical_archive_still_runs_retention_cleanup(self):
        reports = self.report_entries(range(1, 17))
        calls = []

        def fake_request(method, url, token, payload=None):
            calls.append((method, url, payload))
            if method == 'GET' and '/contents/reports-sample/health-123-1.md?' in url:
                return {'content': base64.b64encode(b'# Health\n').decode()}
            if method == 'GET':
                return reports
            if method == 'DELETE':
                return {'commit': {}}
            raise AssertionError(f'unexpected API method: {method}')

        with tempfile.TemporaryDirectory() as d, patch.object(archive_report, 'request', side_effect=fake_request):
            result = self.invoke(Path(d))

        self.assertEqual(result, 'reports-sample/health-123-1.md')
        self.assertEqual([call[0] for call in calls], ['GET', 'GET', 'DELETE'])
        self.assertEqual(calls[-1][2]['sha'], 'sha-1')

    def test_commit_identity_requires_a_complete_pair_and_sets_author_and_committer(self):
        expected_person = {
            'name': 'dfbro',
            'email': '191857745+dfbro@users.noreply.github.com',
        }
        self.assertEqual(archive_report.commit_identity(None, None), {})
        self.assertEqual(archive_report.commit_identity('dfbro', expected_person['email']), {
            'author': expected_person, 'committer': expected_person,
        })
        for name, email in [('dfbro', None), (None, expected_person['email']), (' ', expected_person['email']), ('dfbro', ' ')]:
            with self.subTest(name=name, email=email), self.assertRaises(ValueError):
                archive_report.commit_identity(name, email)

    def test_archive_applies_custom_identity_to_create_and_delete_commits(self):
        reports = self.report_entries(range(1, 17))
        identity = archive_report.commit_identity('dfbro', '191857745+dfbro@users.noreply.github.com')
        calls = []

        def fake_request(method, url, token, payload=None):
            calls.append((method, url, payload))
            if method == 'GET' and '/contents/reports-sample/health-123-1.md?' in url:
                raise error(404)
            if method == 'PUT':
                return {}
            if method == 'GET':
                return reports
            if method == 'DELETE':
                return {'commit': {}}
            raise AssertionError(f'unexpected API method: {method}')

        with tempfile.TemporaryDirectory() as d, patch.object(archive_report, 'request', side_effect=fake_request):
            result = self.invoke_with_identity(Path(d), identity)

        self.assertEqual(result, 'reports-sample/health-123-1.md')
        for method, _url, payload in calls:
            if method in ('PUT', 'DELETE'):
                self.assertEqual(payload['author'], identity['author'])
                self.assertEqual(payload['committer'], identity['committer'])

    def test_main_passes_secret_identity_to_archive(self):
        env = {
            'GITHUB_REPOSITORY': 'owner/repo',
            'REPORT_BRANCH': 'main',
            'GITHUB_RUN_ID': '123',
            'GITHUB_RUN_ATTEMPT': '2',
            'GH_TOKEN': 'test-token',
            'REPORT_COMMIT_USER_NAME': 'dfbro',
            'REPORT_COMMIT_USER_EMAIL': '191857745+dfbro@users.noreply.github.com',
        }
        expected_identity = archive_report.commit_identity(
            'dfbro', '191857745+dfbro@users.noreply.github.com')
        with patch.object(archive_report, 'archive', return_value='reports-sample/health-123-2.md') as archive:
            result = archive_report.main(env)
        self.assertEqual(result, 'reports-sample/health-123-2.md')
        self.assertEqual(archive.call_args.args[1:7], (
            'owner/repo', 'main', '123', '2', 'test-token', 'https://api.github.com'))
        self.assertEqual(archive.call_args.kwargs['identity'], expected_identity)

    def test_main_rejects_partial_secret_identity_before_archive(self):
        base_env = {
            'GITHUB_REPOSITORY': 'owner/repo',
            'REPORT_BRANCH': 'main',
            'GITHUB_RUN_ID': '123',
            'GITHUB_RUN_ATTEMPT': '1',
            'GH_TOKEN': 'test-token',
        }
        for extra in [
            {'REPORT_COMMIT_USER_NAME': 'dfbro'},
            {'REPORT_COMMIT_USER_EMAIL': '191857745+dfbro@users.noreply.github.com'},
        ]:
            with self.subTest(extra=extra), patch.object(archive_report, 'archive') as archive:
                with self.assertRaises(ValueError):
                    archive_report.main({**base_env, **extra})
                archive.assert_not_called()

    def test_create_single_file_without_overwrite(self):
        with tempfile.TemporaryDirectory() as d, patch.object(archive_report, 'request', side_effect=[error(404), {}, []]) as req:
            self.assertEqual(self.invoke(Path(d)), 'reports-sample/health-123-1.md')
            payload = req.call_args_list[1].args[3]
            self.assertEqual(payload['branch'], 'main')
            self.assertEqual(base64.b64decode(payload['content']), b'# Health\n')
            self.assertNotIn('sha', payload)

    def test_existing_identical_report_still_checks_retention(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
            archive_report, 'request',
            side_effect=[{'content': base64.b64encode(b'# Health\n').decode()}, []]) as req:
            self.invoke(Path(d))
            self.assertEqual(req.call_count, 2)

    def test_existing_different_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as d, patch.object(archive_report, 'request', return_value={'content': 'b3RoZXI='}) as req:
            with self.assertRaises(ValueError):
                self.invoke(Path(d))
            self.assertEqual(req.call_count, 1)

    def test_conflict_retries_and_permission_error_does_not(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
            archive_report, 'request', side_effect=[error(404), error(409), error(404), {}, []]) as req, patch.object(archive_report.time, 'sleep'):
            self.invoke(Path(d))
            self.assertEqual(req.call_count, 5)
        with tempfile.TemporaryDirectory() as d, patch.object(archive_report, 'request', side_effect=error(403)) as req:
            with self.assertRaises(HTTPError):
                self.invoke(Path(d))
            self.assertEqual(req.call_count, 1)

    def invoke_with_identity(self, root, identity):
        path = root / 'health.md'
        path.write_text('# Health\n')
        return archive_report.archive(
            path, 'owner/repo', 'main', '123', '1', 'test-token',
            'https://api.github.com', identity=identity)
