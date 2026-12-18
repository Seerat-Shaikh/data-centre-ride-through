"""Test event boundaries without running ANDES."""
import unittest

import numpy as np

from analyze_results import fault_mask, recovery_rows


class RecoveryTests(unittest.TestCase):
    def test_interruption_and_next_recovery(self):
        # Samples exactly at clearance and at the next fault are both excluded.
        t = np.array([0.25, 0.5, 0.75, 1.0, 1.25, 1.50, 1.75])
        cmd = np.array([100, 80, 98.98, 100, 100, 99, 100])
        faults = np.array([[0., 0.25], [1., 0.25]])
        first, last = recovery_rows(t, cmd, 100, faults)
        self.assertEqual(first[:2], (1, None))
        self.assertAlmostEqual(first[2], 98.98)
        self.assertEqual(last, (2, 0.25, 100.0))

    def test_end_without_recovery(self):
        t = np.array([1.0, 1.5, 2.0])
        cmd = np.array([200, 120, 180])
        record, = recovery_rows(t, cmd, 200, np.array([[1.0, 0.25]]))
        self.assertEqual(record, (1, None, 90.0))

    def test_empty_window(self):
        record, = recovery_rows(np.array([1.0]), np.array([0.0]), 200, np.array([[1., 0.1]]))
        self.assertIsNone(record[1])
        self.assertTrue(np.isnan(record[2]))

    def test_voltage_exclusion(self):
        times = np.array([0.9, 1.0, 1.25, 1.30, 1.301])
        mask = fault_mask(times, np.array([[1., 0.25]]))
        np.testing.assert_array_equal(mask, [False, True, True, True, False])


if __name__ == "__main__":
    unittest.main()
