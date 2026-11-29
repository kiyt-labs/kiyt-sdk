"""Verify security behavior specific to the Python runtime."""

import pickle
import socket
import time
import unittest
from unittest.mock import patch

from kiyt import ClientError, KIYT


class Security(unittest.TestCase):
    def test_deadline_includes_dns(self):
        def slow_resolver(*args, **kwargs):
            time.sleep(0.75)
            raise socket.gaierror("local resolver fixture")

        client = KIYT(api_key="python-security-fixture", timeout=0.05)
        with patch("socket.getaddrinfo", side_effect=slow_resolver):
            started = time.monotonic()
            with self.assertRaises(ClientError) as caught:
                client.auth.check()
            self.assertEqual(caught.exception.code, "timeout")
            self.assertLess(time.monotonic() - started, 0.5)

    def test_client_cannot_be_pickled(self):
        client = KIYT(api_key="python-security-fixture")
        with self.assertRaises(TypeError):
            pickle.dumps(client)


if __name__ == "__main__":
    unittest.main(verbosity=2)
