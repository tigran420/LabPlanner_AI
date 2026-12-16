import unittest

from app.api.study_plan import _prepare_model_input


class StudyPlanAIContextTests(unittest.TestCase):
    def test_includes_only_confirmed_ai_analysis(self):
        labs = [
            {
                "_id": "lab-confirmed",
                "subject_id": "subject-a",
                "lab_number": 1,
                "sequence_index": 1,
                "title": "Основы SQL",
                "goal": "Изучить SQL.",
                "topics": ["SQL"],
                "ai_analysis": {
                    "status": "confirmed",
                    "analysis": {
                        "summary": "Практика запросов к базе данных.",
                        "tasks": ["Создать таблицу", "Выполнить выборку"],
                        "topics": ["SELECT", "WHERE"],
                        "tools": ["MySQL"],
                        "required_knowledge": ["Основы реляционных БД"],
                        "dependencies": [
                            {
                                "lab_number": 1,
                                "dependency_type": "uses_artifact",
                                "reason": "Использует результат предыдущей работы.",
                                "evidence_quote": "использовать созданную таблицу",
                            }
                        ],
                    },
                },
            },
            {
                "_id": "lab-preview",
                "subject_id": "subject-b",
                "lab_number": 1,
                "sequence_index": 1,
                "title": "Предварительная работа",
                "goal": "Предварительная цель.",
                "topics": [],
                "ai_analysis": {
                    "status": "needs_review",
                    "analysis": {"summary": "Не должна попасть в контекст."},
                },
            },
        ]

        prepared = _prepare_model_input(labs, {})

        self.assertEqual(
            prepared[0]["confirmed_ai_analysis"]["summary"],
            "Практика запросов к базе данных.",
        )
        self.assertEqual(
            prepared[0]["confirmed_ai_analysis"]["tasks"],
            ["Создать таблицу", "Выполнить выборку"],
        )
        self.assertEqual(
            prepared[0]["confirmed_ai_analysis"]["dependencies"][0]["lab_number"],
            1,
        )
        self.assertIsNone(prepared[1]["confirmed_ai_analysis"])

    def test_missing_analysis_keeps_legacy_fields(self):
        prepared = _prepare_model_input(
            [
                {
                    "_id": "lab-legacy",
                    "subject_id": "subject-a",
                    "lab_number": 2,
                    "sequence_index": 2,
                    "title": "Лабораторная без ИИ-анализа",
                    "goal": "Старая цель.",
                    "topics": ["Python", "Алгоритмы"],
                }
            ],
            {},
        )

        self.assertEqual(prepared[0]["title"], "Лабораторная без ИИ-анализа")
        self.assertEqual(prepared[0]["goal"], "Старая цель.")
        self.assertEqual(prepared[0]["topics"], ["Python", "Алгоритмы"])
        self.assertIsNone(prepared[0]["confirmed_ai_analysis"])

    def test_context_lists_are_deduplicated_and_bounded(self):
        prepared = _prepare_model_input(
            [
                {
                    "_id": "lab-long",
                    "subject_id": "subject-a",
                    "lab_number": 1,
                    "sequence_index": 1,
                    "title": "Тема",
                    "goal": "Цель",
                    "ai_analysis": {
                        "status": "confirmed",
                        "analysis": {
                            "summary": "Описание",
                            "tasks": ["Задача", "Задача", " "],
                            "topics": ["SQL", "sql", "MySQL"],
                            "tools": [],
                            "required_knowledge": [],
                            "dependencies": [],
                        },
                    },
                }
            ],
            {},
        )

        analysis = prepared[0]["confirmed_ai_analysis"]
        self.assertEqual(analysis["tasks"], ["Задача"])
        self.assertEqual(analysis["topics"], ["SQL", "MySQL"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
