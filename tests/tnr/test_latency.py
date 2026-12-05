import os
import unittest

from latency import compare


@unittest.skipUnless(os.environ.get("TNR_LATENCE") == "1", "latency on demand")
class LatencyTest(unittest.TestCase):
    def test_latency_against_baseline(self):
        compare()
