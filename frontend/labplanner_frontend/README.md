# LabPlanner AI Frontend — stage 3

React + Vite frontend for the LabPlanner AI FastAPI backend.

## What is included

- Study plan: recommended sequence, completion progress, actual execution order, remaining-lessons warning.
- Subjects: list and create disciplines (official and optional short names).
- Materials: upload PDF/DOCX files, list materials, view extracted text, preview detected lab drafts, edit titles/goals/source ranges, select labs, confirm them, and display saved labs.

The materials workflow uses the existing backend routes:

- `POST /api/students/{student_id}/subjects/{subject_id}/materials` with multipart field `file`.
- `GET /api/students/{student_id}/subjects/{subject_id}/materials`.
- `GET /api/students/{student_id}/subjects/{subject_id}/materials/{material_id}/text`.
- `GET /api/students/{student_id}/subjects/{subject_id}/materials/{material_id}/lab-drafts`.
- `POST /api/students/{student_id}/subjects/{subject_id}/materials/{material_id}/lab-drafts/confirm` with JSON body `{ "labs": [...] }`.
- `GET /api/students/{student_id}/subjects/{subject_id}/labs`.

## Setup on Ubuntu VM

From `~/LabPlanner_AI/` after copying and extracting this archive:

```bash
unzip -o LabPlanner_AI_frontend_stage3.zip
cp -a labplanner_frontend/. frontend/
cd frontend
cp .env.example .env   # only if .env does not already exist
npm install
npm run dev
```

Keep the existing `.env` file if it already contains the demo Student ID and Semester ID.

Open from Windows after forwarding host port `5173` to guest port `5173`:

`http://127.0.0.1:5173`

The Vite development server proxies `/api` requests to `http://127.0.0.1:8001` inside the VM.

## Materials workflow

1. Open **Материалы**.
2. Choose a discipline and select a `.pdf` or `.docx` file (up to 20 MB).
3. Upload the file. The backend extracts text and registers the material.
4. Select the material and click **Найти лабораторные**.
5. Review the detected lab numbers, titles, goals, and source page/block ranges. Uncheck any lab that should not be saved.
6. Click **Подтвердить выбранные**. Only checked drafts are sent to the backend.
7. The saved-labs list refreshes. Generate the study plan again from the **Учебный план** screen to include newly confirmed labs in the recommended order.

The current confirmation endpoint persists the base lab fields (number, title, goal, topics, tools, and source references). The detailed AI lab analysis is not saved by this endpoint and remains a separate backend task.

## Backend

The frontend does not modify the backend. It expects FastAPI at port `8001` and uses the existing route contracts.


## Этап 4 — предварительный ИИ-анализ лабораторных

В разделе «Материалы» у каждой сохранённой лабораторной появилась кнопка «ИИ-анализ». Она вызывает существующий backend-маршрут `POST .../labs/{lab_number}/ai-analysis` и отображает название, цель, краткое содержание, задания, темы, инструменты, необходимые знания, зависимости, предупреждения и страницы источника. Ответ отображается только как предварительный просмотр и не сохраняется в MongoDB. Сохранение подтверждённого AI-анализа будет отдельным следующим этапом, поскольку существующий маршрут подтверждения черновиков сохраняет только базовые поля лабораторной.
