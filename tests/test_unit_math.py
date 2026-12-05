"""Dimensional checks on representative engineering calculations."""
import unittest

from unit_math import UnitError, calculate


class UnitMathTests(unittest.TestCase):
    def test_bearing_pressure_with_mixed_units_and_source_trail(self):
        result = calculate("force / area", {
            "force": {"value": 10, "unit": "kN", "source": "loads.csv row 4"},
            "area": {"value": 2, "unit": "m^2", "source": "plan S2"},
        }, "kPa")
        self.assertAlmostEqual(result["value"], 5)
        self.assertEqual(result["sources"]["area"], "plan S2")

    def test_electric_power_and_pressure_conversion(self):
        self.assertAlmostEqual(calculate("v * current", {
            "v": {"value": 230, "unit": "V"},
            "current": {"value": 10, "unit": "A"},
        }, "kW")["value"], 2.3)
        self.assertAlmostEqual(calculate("pressure", {
            "pressure": {"value": 1, "unit": "psi"},
        }, "kPa")["value"], 6.894757293168)

    def test_wrong_dimension_and_unsafe_syntax_fail(self):
        values = {"load": {"value": 10, "unit": "kN"},
                  "span": {"value": 3, "unit": "m"}}
        with self.assertRaisesRegex(UnitError, "unlike dimensions"):
            calculate("load + span", values, "N")
        with self.assertRaisesRegex(UnitError, "incompatible"):
            calculate("load", values, "m")
        with self.assertRaisesRegex(UnitError, "unsupported"):
            calculate("__import__('os').system('id')", values, "1")


if __name__ == "__main__":
    unittest.main()
