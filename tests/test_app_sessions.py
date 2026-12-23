import importlib, os, sys, threading, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import app


def slow_respond(state, message):
    """Stand-in for app.respond: slow enough for two threads to overlap."""
    state['history'].append({'role': 'user', 'content': message})
    time.sleep(0.05)
    state['history'].append({'role': 'assistant', 'content': 'ok'})
    return {'reply': 'ok', 'lang': 'en'}


class SessionsTest(unittest.TestCase):
    def setUp(self):
        self.saved = {k: getattr(app, k, None) for k in
                      ('respond', 'RATE_MAX_PER_IP', 'RATE_MAX_GLOBAL', 'RATE_MAX_MESSAGES')}
        app.respond = slow_respond
        app.RATE.clear()
        app.SESSIONS.clear()
        app.SESSION_ORDER.clear()

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(app, k, v)
        app.RATE.clear()
        app.SESSIONS.clear()
        app.SESSION_ORDER.clear()

    def post(self, client, text='hello'):
        return client.post('/api/chat', json={'message': text})

    def test_cookieless_script_is_limited(self):
        app.RATE_MAX_PER_IP = 5
        codes = [self.post(app.app.test_client()).status_code for _ in range(6)]
        self.assertEqual(codes[:5], [200] * 5)
        self.assertEqual(codes[5], 429)

    def test_limited_request_creates_no_session(self):
        app.RATE_MAX_PER_IP = 5
        for _ in range(5):
            self.assertEqual(self.post(app.app.test_client()).status_code, 200)
        before = len(app.SESSIONS)
        client = app.app.test_client()
        resp = self.post(client)
        self.assertEqual(resp.status_code, 429)
        self.assertEqual(len(app.SESSIONS), before)
        self.assertNotIn('Set-Cookie', resp.headers)

    def test_refused_requests_do_not_starve_other_ips(self):
        app.RATE_MAX_PER_IP = 5
        app.RATE_MAX_GLOBAL = 10
        for _ in range(20):
            self.post(app.app.test_client())
        resp = app.app.test_client().post('/api/chat', json={'message': 'hello'},
                                          environ_base={'REMOTE_ADDR': '10.0.0.2'})
        self.assertEqual(resp.status_code, 200)

    def test_same_session_turns_serialized(self):
        client = app.app.test_client()
        self.assertEqual(self.post(client, 'first').status_code, 200)
        app.SESSIONS.clear()
        app.SESSION_ORDER.clear()
        # the cookie now carries a sid; both threads share it
        results = []

        def go(text):
            results.append(self.post(client, text).status_code)

        threads = [threading.Thread(target=go, args=(t,)) for t in ('a', 'b')]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, [200, 200])
        self.assertEqual(len(app.SESSIONS), 1)
        state = next(iter(app.SESSIONS.values()))
        self.assertEqual([h['role'] for h in state['history']],
                         ['user', 'assistant', 'user', 'assistant'])


class EnvOverrideTest(unittest.TestCase):
    def setUp(self):
        self.old_env = os.environ.get('RATE_MAX_PER_IP')

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop('RATE_MAX_PER_IP', None)
        else:
            os.environ['RATE_MAX_PER_IP'] = self.old_env
        importlib.reload(app)

    def test_per_ip_limit_env_override(self):
        os.environ['RATE_MAX_PER_IP'] = '1000'
        importlib.reload(app)
        self.assertEqual(app.RATE_MAX_PER_IP, 1000)
        app.respond = lambda state, message: {'reply': 'ok', 'lang': 'en'}
        codes = [self.post_cookieless() for _ in range(70)]
        self.assertEqual(codes, [200] * 70)

    def post_cookieless(self):
        return app.app.test_client().post('/api/chat', json={'message': 'hi'}).status_code


if __name__ == '__main__':
    unittest.main()
