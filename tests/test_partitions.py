import unittest

from gridcrosswalk.partitions import family, partition


class PartitionTests(unittest.TestCase):
    def test_related_schedules_stay_together(self):
        self.assertEqual(family("f1_income_stmnt"), family("f1_incm_stmnt_2"))
        self.assertEqual(family("f1_plant_2009"), family("f1_plant_2010"))

    def test_duplicate_test_rows_are_quarantined(self):
        schedules = [{"id": str(i), "schedule": f"schedule_{i}", "normalized": str(i)} for i in range(50)]
        original = partition(schedules)
        test = next(row for row in schedules if original[row["id"]]["partition"] == "test")
        dev = next(row for row in schedules if original[row["id"]]["partition"] == "development")
        test["normalized"] = dev["normalized"]
        result = partition(schedules)
        self.assertEqual(result, partition(list(reversed(schedules))))
        self.assertEqual(result[test["id"]]["reason"], "exact_overlap")
        dev["normalized"] = "one two three four five six seven eight nine ten"
        test["normalized"] = dev["normalized"] + " eleven"
        self.assertEqual(partition(schedules)[test["id"]]["reason"], "near_overlap")
