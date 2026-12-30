"""Temporary CI check for failure propagation and coverage retention."""

import unittest


class CIProbeTest(unittest.TestCase):
    def test_intentional_failure(self):
        self.fail("M5 intentional CI failure")
