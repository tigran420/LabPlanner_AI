import unittest

from app.api.study_plan import (
    _capacity_warning,
    _enforce_subject_order,
    _validated_relations,
)


class StudyPlanLogicTests(unittest.TestCase):
    def setUp(self):
        self.labs = [
            {
                "_id": "a1",
                "subject_id": "subject-a",
                "sequence_index": 1,
                "lab_number": 1,
                "title": "Массивы",
            },
            {
                "_id": "a2",
                "subject_id": "subject-a",
                "sequence_index": 2,
                "lab_number": 2,
                "title": "Сортировка",
            },
            {
                "_id": "b1",
                "subject_id": "subject-b",
                "sequence_index": 1,
                "lab_number": 1,
                "title": "Обработка данных",
            },
        ]

    def test_preserves_order_inside_each_subject(self):
        # The model prefers A2 first, but A1 must remain before A2.
        ordered = _enforce_subject_order(
            self.labs,
            ["a2", "b1", "a1"],
        )
        positions = {lab["_id"]: i for i, lab in enumerate(ordered)}
        self.assertLess(positions["a1"], positions["a2"])
        self.assertEqual(set(positions), {"a1", "a2", "b1"})

    def test_all_labs_appear_once(self):
        ordered = _enforce_subject_order(
            self.labs,
            ["b1", "a1", "a2"],
        )
        self.assertEqual(
            [lab["_id"] for lab in ordered],
            ["b1", "a1", "a2"],
        )

    def test_only_cross_subject_forward_relations_are_kept(self):
        ordered = [self.labs[0], self.labs[2], self.labs[1]]
        relations = _validated_relations(
            [
                {"from_lab_id": "a1", "to_lab_id": "b1", "reason": "Навык пригодится."},
                {"from_lab_id": "a1", "to_lab_id": "a2", "reason": "Та же дисциплина."},
                {"from_lab_id": "b1", "to_lab_id": "a1", "reason": "Обратный порядок."},
                {"from_lab_id": "missing", "to_lab_id": "b1", "reason": "Нет такой работы."},
            ],
            self.labs,
            ordered,
        )
        self.assertEqual(len(relations), 1)
        self.assertEqual(str(relations[0]["first_lab_id"]), "a1")
        self.assertEqual(str(relations[0]["second_lab_id"]), "b1")

    def test_capacity_warning_when_labs_exceed_lessons(self):
        warning = _capacity_warning(4, 3)
        self.assertTrue(warning["show"])
        self.assertIn("4", warning["message"])
        self.assertIn("3", warning["message"])

    def test_no_capacity_warning_when_enough_lessons(self):
        warning = _capacity_warning(3, 4)
        self.assertFalse(warning["show"])

    def test_missing_remaining_lessons_asks_user_to_set_value(self):
        warning = _capacity_warning(3, None)
        self.assertFalse(warning["show"])
        self.assertIn("Укажите", warning["message"])


if __name__ == "__main__":
    unittest.main()

