"""Regression tests for LabPlanner AI source-grounded analysis helpers."""

import unittest

from app.core.ai_service import (
    LabAIAnalysis,
    _detect_explicit_artifact_dependencies,
    _detect_numbered_task_count,
    _detect_self_reference_warnings,
    _extract_explicit_required_knowledge,
    _extract_numbered_task_segments,
    _reconcile_task_structure,
    _strip_variant_table_for_alignment,
)


LAB5_SOURCE = """
--- СТРАНИЦА 39 ---
5.3. Порядок выполнения работы

1. Создать кнопку.
2. Создать переменную и пустой массив.
В цикле заполнить массив значениями.
3. Создать процедуру на основе фрагмента программы к лабораторной работе № 5.
4. Выбрать алгоритмы сортировки по таблице 3.

--- СТРАНИЦА 40 ---
40
Таблица 3
Варианты заданий к лабораторной работе №5
1 1). Пузырьковая; 2). Быстрая.
2 1). Отбором; 2). Шелла.

Процедуры сортировки должны размещаться до основной процедуры.
5. Создать процедуру перестановки элементов по фрагменту программы к лабораторной работе №5.
6. Создать вторую процедуру на основе фрагмента программы к лабораторной работе №5.

--- СТРАНИЦА 41 ---
41
7. Выполнить сортировку первым алгоритмом.
8. Вернуть массив в исходное состояние.
9. Повторить сортировку вторым алгоритмом.
10. Подготовить массив к среднему случаю.
11. Выполнить сортировку.
12. Повторить пункты 10, 11 для второй процедуры сортировки.
13. Создать генератор случайных чисел.
14. Очистить массив и заполнить его случайными числами.
15. Упорядочить массив первым алгоритмом.
16. Повторить пункты 14, 15 для второй процедуры сортировки.
Сохранить файл с тестом программы для отчёта.

5.5. Контрольные вопросы
1. Вопрос, который не должен быть заданием.
"""

LAB6_SOURCE = """
--- СТРАНИЦА 43 ---
6.3. Порядок выполнения работы
1. Создать кнопку.
2. Вывести массив с помощью процедуры, созданной при выполнении работы № 5.
3. Создать функции поиска.

--- СТРАНИЦА 44 ---
44
4. Выполнить сортировку с помощью про-\nцедуры, созданной при выполнении работы № 5.
5. Выполнить двоичный поиск.

6.4. Контрольные вопросы
"""


class TaskStructureTests(unittest.TestCase):
    def test_detects_contiguous_task_count_and_page_spanning_tasks(self):
        self.assertEqual(_detect_numbered_task_count(LAB5_SOURCE, "page"), 16)
        tasks = _extract_numbered_task_segments(LAB5_SOURCE, "page")
        self.assertEqual(len(tasks), 16)
        self.assertEqual(tasks[3][2], [39, 40])

    def test_merges_split_task_and_attaches_final_instruction(self):
        model_tasks = [
            "Создать кнопку.",
            "Создать переменную и пустой массив.",
            "В цикле заполнить массив значениями.",
            "Создать процедуру на основе фрагмента программы к лабораторной работе № 5.",
            "Выбрать алгоритмы сортировки по таблице 3.",
            "Создать процедуру перестановки элементов по фрагменту программы к лабораторной работе №5.",
            "Создать вторую процедуру на основе фрагмента программы к лабораторной работе №5.",
            "Выполнить сортировку первым алгоритмом.",
            "Вернуть массив в исходное состояние.",
            "Повторить сортировку вторым алгоритмом.",
            "Подготовить массив к среднему случаю.",
            "Выполнить сортировку.",
            "Повторить пункты для второй процедуры сортировки.",
            "Создать генератор случайных чисел.",
            "Очистить массив и заполнить его случайными числами.",
            "Упорядочить массив первым алгоритмом.",
            "Повторить пункты для второй процедуры сортировки.",
            "Сохранить файл с тестом программы для отчёта.",
        ]
        analysis = LabAIAnalysis(
            recognized_title="Лабораторная №5",
            goal="Цель",
            summary="Краткое описание",
            tasks=model_tasks,
            topics=["Массивы", "Сортировка", "Сортировка"],
            tools=["1С:Предприятие"],
            required_knowledge=[],
            dependencies=[],
            evidence_locations=[39, 40, 41],
            uncertainties=[],
        )

        _reconcile_task_structure(analysis, LAB5_SOURCE, "page")

        self.assertEqual(len(analysis.tasks), 16)
        self.assertIn("В цикле", analysis.tasks[1])
        self.assertIn("10, 11", analysis.tasks[11])
        self.assertIn("14, 15", analysis.tasks[15])
        self.assertIn("Сохранить файл", analysis.tasks[15])
        self.assertTrue(analysis.uncertainties)

    def test_variant_table_values_are_not_used_as_task_content(self):
        source_tasks = _extract_numbered_task_segments(LAB5_SOURCE, "page")
        task_four = _strip_variant_table_for_alignment(source_tasks[3][1])
        self.assertNotIn("Пузырьковая", task_four)
        self.assertNotIn("Шелла", task_four)
        self.assertIn("Процедуры сортировки должны размещаться", task_four)

    def test_self_reference_is_warning_not_dependency(self):
        dependencies, _ = _detect_explicit_artifact_dependencies(
            LAB5_SOURCE, lab_number=5, location_type="page"
        )
        warnings = _detect_self_reference_warnings(
            LAB5_SOURCE, lab_number=5, location_type="page"
        )
        self.assertEqual(dependencies, [])
        self.assertTrue(warnings)
        self.assertIn("самоссылка", warnings[0])

    def test_previous_lab_artifact_is_detected_on_both_pages(self):
        dependencies, warnings = _detect_explicit_artifact_dependencies(
            LAB6_SOURCE, lab_number=6, location_type="page"
        )
        self.assertFalse(warnings)
        self.assertEqual(len(dependencies), 1)
        self.assertEqual(dependencies[0].lab_number, 5)
        self.assertEqual(dependencies[0].dependency_type, "uses_artifact")
        self.assertEqual(dependencies[0].evidence_locations, [43, 44])

    def test_required_knowledge_comes_only_from_explicit_repetition_topics(self):
        preparation = """
        5.2. Подготовка к работе
        По литературе повторить темы «Массивы», «Сортировка».
        Разработать процедуры в соответствии с заданием.
        5.3. Порядок выполнения работы
        """
        self.assertEqual(
            _extract_explicit_required_knowledge(preparation),
            ["Массивы", "Сортировка"],
        )

    def test_warns_when_source_uses_unrecognized_numbering(self):
        source = """
        Порядок выполнения работы
        1) Первый пункт.
        2) Второй пункт.
        Контрольные вопросы
        """
        analysis = LabAIAnalysis(
            recognized_title="Лабораторная",
            goal="Цель",
            summary="Описание",
            tasks=["Первый пункт", "Второй пункт"],
            topics=[],
            tools=[],
            required_knowledge=[],
            dependencies=[],
            evidence_locations=[],
            uncertainties=[],
        )
        _reconcile_task_structure(analysis, source, "page")
        self.assertTrue(any("не удалось надёжно определить" in item.casefold() for item in analysis.uncertainties))


if __name__ == "__main__":
    unittest.main(verbosity=2)

