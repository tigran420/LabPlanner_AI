# LabPlanner AI — этап 5: подтверждение и сохранение ИИ-анализа

В этом пакете:

- `backend/app/api/ai_analysis_confirmation.py` — новые маршруты подтверждения и чтения сохранённого анализа.
- `backend/app/main.py` — полный `main.py` с подключением нового роутера. Остальные существующие роутеры сохранены.
- `frontend/labplanner_frontend/` — полный frontend на основе этапа 4 с редактором AI-анализа и кнопкой подтверждения.

## Установка на Ubuntu VM

Скачайте архив и перенесите его в `~/LabPlanner_AI/`. В архиве файлы уже разложены относительно корня проекта: сначала сделайте резервную копию `main.py`, затем распакуйте архив в папку проекта.

```bash
cd ~/LabPlanner_AI

# Резервная копия backend entrypoint
cp backend/app/main.py backend/app/main.py.stage4.bak

# Распаковать backend-изменения и frontend
unzip -o LabPlanner_AI_stage5.zip

# Обновить frontend, сохранив существующий .env
cp -a frontend/labplanner_frontend/. frontend/
```

Новый backend-файл должен находиться по пути `backend/app/api/ai_analysis_confirmation.py`, а обновлённый entrypoint — `backend/app/main.py`.

Перезапустите FastAPI в терминале backend (остановите старый процесс сочетанием Ctrl+C):

```bash
cd ~/LabPlanner_AI/backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8001
```

Frontend запустите во втором терминале:

```bash
cd ~/LabPlanner_AI/frontend
npm run dev
```

Существующий `.env` frontend не заменять: в нём находятся ID тестового студента и семестра. `npm install` повторно запускать не нужно, если зависимости уже установлены на предыдущих этапах.

## Новые API-маршруты

- `POST /api/students/{student_id}/subjects/{subject_id}/materials/{material_id}/labs/{lab_number}/ai-analysis/confirm`
  - JSON body: `{ "analysis": { ...полный LabAIAnalysis... }, "model": "qwen3.5:4b", "usage": { ... } }`
  - Сохраняет вложенный `ai_analysis` со статусом `confirmed`, временем подтверждения, моделью и usage.
  - Синхронизирует основные поля лабораторной (`title`, `goal`, `topics`, `tools`) и записывает `summary`, `tasks`, `required_knowledge`, `dependencies`.
  - Не меняет `ai_position`, `student_position`, `status` и `completed_at`.

- `GET /api/students/{student_id}/subjects/{subject_id}/labs/{lab_number}/ai-analysis`
  - Возвращает подтверждённый анализ из MongoDB.
  - Если анализа ещё нет, вернёт HTTP 404.

Существующий маршрут генерации ИИ-анализа не заменяется. Он продолжает возвращать предварительный результат; frontend отдельно отправляет отредактированную версию в маршрут `/confirm`.

## Примечание

MongoDB не требует миграции: `ai_analysis` добавляется как вложенное поле существующего документа `labs`. Старые лабораторные без этого поля остаются совместимыми.
