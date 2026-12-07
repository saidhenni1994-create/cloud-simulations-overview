import os
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from ops import HealthHandler, summarize


class OperationsTests(unittest.TestCase):
    def test_group_errors_without_leaking_payload(self):
        result = summarize(['{"status":503,"upstream":"inventory","token":"synthetic"}',
                            '{"status":200,"upstream":"inventory"}', "invalid", "null"])
        self.assertEqual(result, {"requests": 2, "statuses": {503: 1, 200: 1},
                                  "upstream_errors": {"inventory": 1}, "invalid_records": 2})

    def test_readiness_failure_leaves_liveness_healthy(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with patch.dict(os.environ, {"SIMULATE_DEPENDENCY_FAILURE": "1"}):
                    connection = HTTPConnection(*server.server_address, timeout=3)
                    for route, status in [("/livez", 200), ("/readyz", 503), ("/missing", 404)]:
                        connection.request("GET", route)
                        response = connection.getresponse()
                        self.assertEqual(response.status, status)
                        response.read()
                    connection.close()
            finally:
                server.shutdown()
                thread.join()
