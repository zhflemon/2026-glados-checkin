import os
import unittest
from unittest import mock

import checkin


KOA_COOKIE = 'koa:sess=synthetic-legacy-session; koa:sess.sig=synthetic-legacy-signature'
GLD_COOKIE = 'gld:sess=synthetic-current-session; gld:sess.sig=synthetic-current-signature'


def response(payload, status=200):
    return mock.Mock(status_code=status, **{'json.return_value': payload})


class RailgunTests(unittest.TestCase):
    def setUp(self):
        for patch in (
            mock.patch.dict(os.environ, {'GLADOS_USER_AGENT': 'SyntheticBrowser/1.0'}, clear=True),
            mock.patch('requests.sessions.Session.request', side_effect=AssertionError('Live HTTP disabled')),
            mock.patch('checkin.log'),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_legacy_koa_cookie_prefers_railgun_and_current_cookie_keeps_glados(self):
        self.assertEqual(checkin.GLaDOS(KOA_COOKIE).domain, checkin.RAILGUN_DOMAIN)
        self.assertEqual(checkin.GLaDOS(GLD_COOKIE).domain, checkin.DOMAINS[0])

    @mock.patch('checkin.requests.post')
    @mock.patch('checkin.requests.get')
    @mock.patch('checkin.time.sleep')
    def test_railgun_direct_checkin_uses_token_only_without_challenge(self, sleep, get, post):
        post.return_value = response({'code': 0, 'points': 2, 'today': '2026-12-29'})

        result = checkin.GLaDOS(KOA_COOKIE).checkin()

        get.assert_not_called()
        sleep.assert_not_called()
        post.assert_called_once()
        self.assertEqual(post.call_args.args[0], checkin.RAILGUN_DOMAIN + '/api/user/checkin')
        self.assertEqual(post.call_args.kwargs['json'], {'token': 'railgun.info'})
        self.assertEqual(post.call_args.kwargs['headers']['Cookie'], KOA_COOKIE)
        self.assertEqual(result, post.return_value.json.return_value)
        self.assertTrue(checkin.is_normal_checkin_result(result))
        self.assertFalse(checkin.is_repeat_checkin_result(result))

    @mock.patch('checkin.requests.post')
    @mock.patch('checkin.requests.get')
    @mock.patch('checkin.time.sleep')
    def test_railgun_repeat_checkin_response_is_not_submission_unknown(self, sleep, get, post):
        post.return_value = response({
            'code': 1,
            'points': 0,
            'today': '2026-12-29',
            'checkedIn': True,
            'message': 'Already checked in today. Come back tomorrow.',
        })

        result, ok = checkin.checkin_with_retry(checkin.GLaDOS(KOA_COOKIE))

        self.assertTrue(ok)
        self.assertTrue(checkin.is_normal_checkin_result(result))
        self.assertTrue(checkin.is_repeat_checkin_result(result))
        post.assert_called_once()
        get.assert_not_called()
        sleep.assert_not_called()

    @mock.patch('checkin.requests.post')
    @mock.patch('checkin.requests.get')
    def test_railgun_exchange_uses_json_body(self, get, post):
        post.return_value = response({'code': 0, 'points': 0, 'history': []})

        result = checkin.GLaDOS(KOA_COOKIE).exchange('plan500')

        self.assertEqual(result, post.return_value.json.return_value)
        post.assert_called_once()
        self.assertEqual(post.call_args.args[0], checkin.RAILGUN_DOMAIN + '/api/user/exchange')
        self.assertEqual(post.call_args.kwargs['json'], {'planType': 'plan500'})
        self.assertNotIn('data', post.call_args.kwargs)

    @mock.patch('checkin.requests.get')
    def test_railgun_status_and_points_read_from_railgun(self, get):
        get.return_value = response({'code': 0, 'data': {'leftDays': 102}})

        client = checkin.GLaDOS(KOA_COOKIE)
        self.assertTrue(client.get_status())

        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], checkin.RAILGUN_DOMAIN + '/api/user/status')
        self.assertEqual(get.call_args.kwargs['headers']['Cookie'], KOA_COOKIE)
        self.assertEqual(client.left_days, '102')

    @mock.patch('checkin.requests.post')
    @mock.patch('checkin.requests.get')
    @mock.patch('checkin.time.sleep')
    def test_explicit_domains_override_cookie_hint(self, sleep, get, post):
        get.return_value = response({'code': -2, 'message': '没有权限'})
        with mock.patch.dict(os.environ, {'GLADOS_DOMAINS': 'https://glados.cloud'}):
            client = checkin.GLaDOS(KOA_COOKIE)
            self.assertEqual(client.domain, 'https://glados.cloud')
            result = client.checkin()

        self.assertEqual(result['code'], -2)
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], 'https://glados.cloud/api/user/checkin/challenge')
        post.assert_not_called()
        sleep.assert_not_called()

    def test_unknown_submission_still_guarded_on_railgun(self):
        for payload in (
            {'code': 4, 'reason': 'device-mismatch'},
            {'code': -2, 'message': '没有权限'},
            {'code': 0, 'http_status': 403},
        ):
            with self.subTest(payload=payload):
                self.assertFalse(checkin.is_normal_checkin_result(payload))

    def test_railgun_is_listed_in_supported_domains(self):
        self.assertIn(checkin.RAILGUN_DOMAIN, checkin.DOMAINS)
        self.assertIn(checkin.RAILGUN_DOMAIN, checkin.DIRECT_CHECKIN_DOMAINS)


if __name__ == '__main__':
    unittest.main()
