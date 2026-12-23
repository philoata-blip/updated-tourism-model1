import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class RetryWaitTest(unittest.TestCase):
    def setUp(self):
        import app
        self.retry_wait = app.retry_wait

    def test_numeric_header_is_used_as_seconds(self):
        self.assertEqual(self.retry_wait('3', 1), 3.0)

    def test_http_date_header_falls_back_to_backoff(self):
        self.assertEqual(self.retry_wait('Wed, 21 Oct 2026 07:28:00 GMT', 2), 6.0)

    def test_large_header_is_clamped_to_20(self):
        self.assertEqual(self.retry_wait('9999', 1), 20.0)

    def test_missing_header_uses_backoff(self):
        self.assertEqual(self.retry_wait(None, 1), 3.0)

    def test_negative_header_is_clamped_to_0(self):
        self.assertEqual(self.retry_wait('-5', 1), 0.0)


if __name__ == '__main__':
    unittest.main()
