import json
import unittest

from scenarios import DATA, ROOT, observe


class QualityTest(unittest.TestCase):
    def test_frozen_scenarios(self):
        sample = json.loads((DATA / "sample.json").read_text())
        expected = json.loads((DATA / "reference.json").read_text())
        self.assertCountEqual([unit["id"] for unit in sample], expected)
        for identifier, observed in observe(ROOT, sample):
            with self.subTest(unit=identifier):
                self.assertEqual(observed, expected[identifier])
