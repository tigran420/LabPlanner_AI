from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import httpx
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.core.object_id import parse_object_id


router = APIRouter()


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class LabProgressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    completed: bool


# ---------------------------------------------------------------------------
# Ollama response schema
# ---------------------------------------------------------------------------

PLAN_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ordered_lab_ids": {
            "type": "array",
            "items": {"type": "string"},
        },
        "relations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "from_lab_id": {"type": "string"},
                    "to_lab_id": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["from_lab_id", "to_lab_id", "reason"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["ordered_lab_ids", "relations", "summary"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_student_and_semester(db, student_id: str, semester_id: str):
    student_oid = parse_object_id(student_id, "student_id")
    semester_oid = parse_object_id(semester_id, "semester_id")

    student = await db.students.find_one({"_id": student_oid})
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Студент не найден.",
        )

    semester = await db.semesters.find_one({
        "_id": semester_oid,
        "student_id": student_oid,
    })
    if semester is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Учебный период не найден.",
        )

    return student_oid, semester_oid, semester


def _baseline_labs(labs: list[dict], subject_names: dict[ObjectId, str]) -> list[dict]:
    """Stable baseline: group by subject and preserve its original lab order."""
    return sorted(
        labs,
        key=lambda lab: (
            subject_names.get(lab.get("subject_id"), "").casefold(),
            lab.get("sequence_index", lab.get("lab_number", 0)),
            lab.get("lab_number", 0),
            str(lab["_id"]),
        ),
    )


def _enforce_subject_order(labs: list[dict], preferred_ids: list[str]) -> list[dict]:
    """Apply the AI preference while preserving sequence_index inside each subject."""
    by_id = {str(lab["_id"]): lab for lab in labs}
    baseline_ids = [str(lab["_id"]) for lab in labs]
    baseline_rank = {lab_id: index for index, lab_id in enumerate(baseline_ids)}
    preferred_rank = {lab_id: index for index, lab_id in enumerate(preferred_ids)}

    groups: dict[str, list[dict]] = {}
    for lab in labs:
        groups.setdefault(str(lab.get("subject_id")), []).append(lab)

    outgoing: dict[str, set[str]] = {lab_id: set() for lab_id in baseline_ids}
    indegree: dict[str, int] = {lab_id: 0 for lab_id in baseline_ids}

    for group in groups.values():
        group.sort(key=lambda item: (
            item.get("sequence_index", item.get("lab_number", 0)),
            item.get("lab_number", 0),
            str(item["_id"]),
        ))
        for previous, following in zip(group, group[1:]):
            previous_id = str(previous["_id"])
            following_id = str(following["_id"])
            if following_id not in outgoing[previous_id]:
                outgoing[previous_id].add(following_id)
                indegree[following_id] += 1

    result_ids: list[str] = []
    available = [lab_id for lab_id in baseline_ids if indegree[lab_id] == 0]

    while available:
        available.sort(key=lambda lab_id: (
            preferred_rank.get(lab_id, len(preferred_rank) + baseline_rank[lab_id]),
            baseline_rank[lab_id],
        ))
        current = available.pop(0)
        result_ids.append(current)

        for next_id in outgoing[current]:
            indegree[next_id] -= 1
            if indegree[next_id] == 0:
                available.append(next_id)

    # The per-subject constraints are simple chains, so a cycle should not occur.
    # Retain a safe baseline instead of returning a partial order if data is malformed.
    if len(result_ids) != len(baseline_ids):
        return [by_id[lab_id] for lab_id in baseline_ids]

    return [by_id[lab_id] for lab_id in result_ids]


def _parse_model_json(content: str) -> dict[str, Any]:
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Модель вернула ответ не в формате JSON.")
        value = json.loads(cleaned[start:end + 1])

    if not isinstance(value, dict):
        raise ValueError("Ответ модели должен быть JSON-объектом.")
    return value


def _bounded_strings(values: Any, *, max_items: int, max_chars: int) -> list[str]:
    """Return a compact, de-duplicated list of strings for the planning prompt."""
    if not isinstance(values, list):
        return []

    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, str):
            continue
        cleaned = " ".join(value.split()).strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned[:max_chars])
        if len(result) >= max_items:
            break
    return result


def _confirmed_analysis_for_planning(lab: dict) -> dict[str, Any] | None:
    """Use only the student's confirmed AI analysis, never a temporary preview."""
    saved = lab.get("ai_analysis")
    if not isinstance(saved, dict) or saved.get("status") != "confirmed":
        return None

    analysis = saved.get("analysis")
    if not isinstance(analysis, dict):
        return None

    dependencies: list[dict[str, Any]] = []
    raw_dependencies = analysis.get("dependencies", [])
    if isinstance(raw_dependencies, list):
        for item in raw_dependencies[:5]:
            if not isinstance(item, dict):
                continue
            try:
                lab_number = int(item.get("lab_number"))
            except (TypeError, ValueError):
                continue
            if lab_number < 1:
                continue
            dependencies.append({
                "lab_number": lab_number,
                "dependency_type": str(item.get("dependency_type", ""))[:40],
                "reason": str(item.get("reason", ""))[:180],
                "evidence_quote": str(item.get("evidence_quote", ""))[:180],
            })

    return {
        "summary": str(analysis.get("summary", ""))[:420],
        "tasks": _bounded_strings(analysis.get("tasks"), max_items=8, max_chars=180),
        "topics": _bounded_strings(analysis.get("topics"), max_items=10, max_chars=90),
        "tools": _bounded_strings(analysis.get("tools"), max_items=6, max_chars=80),
        "required_knowledge": _bounded_strings(
            analysis.get("required_knowledge"), max_items=6, max_chars=100
        ),
        "dependencies": dependencies,
    }


def _prepare_model_input(labs: list[dict], subject_names: dict[ObjectId, str]) -> list[dict]:
    """Build compact model context; enrich only labs with a confirmed AI analysis."""
    prepared = []
    for lab in labs:
        item = {
            "id": str(lab["_id"]),
            "subject": subject_names.get(lab.get("subject_id"), "Неизвестная дисциплина"),
            "subject_id": str(lab.get("subject_id", "")),
            "sequence_index": lab.get("sequence_index", lab.get("lab_number", 0)),
            "lab_number": lab.get("lab_number"),
            "title": str(lab.get("title", ""))[:250],
            "goal": str(lab.get("goal", ""))[:700],
            "topics": _bounded_strings(lab.get("topics", []), max_items=12, max_chars=100),
        }
        confirmed_analysis = _confirmed_analysis_for_planning(lab)
        if confirmed_analysis is not None:
            item["confirmed_ai_analysis"] = confirmed_analysis
        else:
            item["confirmed_ai_analysis"] = None
        prepared.append(item)
    return prepared


async def _ask_ollama_for_plan(
    labs: list[dict],
    subject_names: dict[ObjectId, str],
) -> tuple[dict[str, Any], str]:
    base_url = settings.ollama_base_url.rstrip("/")
    endpoint = f"{base_url}/api/chat"
    model_input = _prepare_model_input(labs, subject_names)

    system_prompt = (
        "Ты помогаешь студенту составить понятную последовательность лабораторных работ. "
        "Используй только переданные данные из методических материалов и подтверждённых "
        "студентом ИИ-анализов. Не выдумывай навыки, содержание или связи. "
        "Если confirmed_ai_analysis равно null, опирайся только на название, цель и темы. "
        "Если confirmed_ai_analysis заполнен, используй его summary, tasks, topics, tools и "
        "required_knowledge как более подробное описание работы. "
        "Сохраняй исходный порядок лабораторных внутри каждой дисциплины: если у дисциплины "
        "есть работы 1, 2 и 3, нельзя поставить 2 раньше 1 или 3 раньше 2. "
        "Явные зависимости внутри одной дисциплины не нужно превращать в междисциплинарные "
        "связи: порядок внутри дисциплины всё равно фиксирован. "
        "Между разными дисциплинами можно рекомендовать порядок по полезности предварительных "
        "знаний и навыков. Добавляй связь только если из подтверждённых анализов достаточно "
        "ясно, что одна работа формирует конкретное знание или навык, который пригодится в другой. "
        "Связи являются рекомендациями, а не обязательными зависимостями. "
        "Пиши коротко и понятно по-русски. Верни только JSON."
    )
    user_prompt = (
        "Составь рекомендуемый порядок для всех переданных лабораторных. "
        "В ordered_lab_ids перечисли каждый id ровно один раз. "
        "В relations укажи только понятные междисциплинарные связи: from_lab_id — работа, "
        "которая формирует конкретное полезное знание или навык; to_lab_id — работа, где "
        "этот навык применяется; reason — коротко объясни связь, опираясь на данные анализов. "
        "Не создавай связи между работами одной дисциплины. Не считай совпадение общих слов "
        "достаточным основанием для связи. Если доказуемой связи нет, верни пустой список. "
        "В summary дай краткое объяснение общего принципа порядка и упомяни, какие знания "
        "или умения помогли определить последовательность.\n\n"
        "Лабораторные:\n" + json.dumps(model_input, ensure_ascii=False)
    )

    payload = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "format": PLAN_RESPONSE_SCHEMA,
        "think": False,
        "stream": False,
        "keep_alive": "5m",
        "options": {
            "temperature": 0.2,
            "num_ctx": 8192,
            "num_predict": 2048,
        },
    }

    timeout = httpx.Timeout(
        timeout=settings.ollama_timeout_seconds,
        connect=10.0,
    )

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(endpoint, json=payload)

    response.raise_for_status()
    response_data = response.json()
    message = response_data.get("message")
    if not isinstance(message, dict):
        raise ValueError("Ollama не вернул объект message.")

    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Ollama вернул пустой ответ.")

    return _parse_model_json(content), str(response_data.get("model", settings.ollama_model))


def _validated_relations(
    model_relations: Any,
    labs: list[dict],
    ordered_labs: list[dict],
) -> list[dict]:
    if not isinstance(model_relations, list):
        return []

    by_id = {str(lab["_id"]): lab for lab in labs}
    position = {str(lab["_id"]): index for index, lab in enumerate(ordered_labs, start=1)}
    result = []
    seen: set[tuple[str, str]] = set()

    for item in model_relations:
        if not isinstance(item, dict):
            continue

        source_id = str(item.get("from_lab_id", ""))
        target_id = str(item.get("to_lab_id", ""))
        reason = str(item.get("reason", "")).strip()

        if source_id not in by_id or target_id not in by_id:
            continue
        if source_id == target_id or not reason:
            continue
        if by_id[source_id].get("subject_id") == by_id[target_id].get("subject_id"):
            continue
        if position[source_id] >= position[target_id]:
            continue

        identity = (source_id, target_id)
        if identity in seen:
            continue
        seen.add(identity)

        result.append({
            "first_lab_id": by_id[source_id]["_id"],
            "second_lab_id": by_id[target_id]["_id"],
            "first_subject_id": by_id[source_id].get("subject_id"),
            "second_subject_id": by_id[target_id].get("subject_id"),
            "relation_type": "recommended_learning_link",
            "reason": reason[:500],
        })

        if len(result) >= 100:
            break

    return result


def _serialize_plan_lab(lab: dict, subject_names: dict[ObjectId, str]) -> dict:
    return {
        "id": str(lab["_id"]),
        "subject_id": str(lab["subject_id"]),
        "subject_name": subject_names.get(lab.get("subject_id"), "Неизвестная дисциплина"),
        "lab_number": lab.get("lab_number"),
        "sequence_index": lab.get("sequence_index"),
        "title": lab.get("title", "Без названия"),
        "goal": lab.get("goal", ""),
        "topics": lab.get("topics", []),
        "status": lab.get("status", "not_started"),
        "completed": lab.get("status") == "completed",
        "ai_position": lab.get("ai_position"),
        "student_position": lab.get("student_position"),
        "completed_at": lab.get("completed_at"),
    }


async def _load_semester_labs(db, student_oid: ObjectId, semester_oid: ObjectId):
    cursor = db.labs.find({
        "student_id": student_oid,
        "semester_id": semester_oid,
    })
    labs = [lab async for lab in cursor]

    subject_cursor = db.subjects.find({
        "student_id": student_oid,
        "semester_id": semester_oid,
    })
    subjects = [subject async for subject in subject_cursor]
    subject_names = {
        subject["_id"]: subject.get("short_name") or subject.get("official_name", "Неизвестная дисциплина")
        for subject in subjects
    }
    return labs, subject_names


def _capacity_warning(remaining_labs: int, remaining_lessons: int | None) -> dict:
    if remaining_lessons is None:
        return {
            "show": False,
            "message": "Укажите количество оставшихся занятий, чтобы оценить нагрузку.",
        }
    if remaining_labs > remaining_lessons:
        return {
            "show": True,
            "message": (
                f"Осталось {remaining_labs} лабораторных и {remaining_lessons} занятий. "
                "Возможно, потребуется выполнить несколько лабораторных за одно занятие."
            ),
        }
    return {"show": False, "message": "Количество лабораторных соответствует числу оставшихся занятий."}


# ---------------------------------------------------------------------------
# API: generate and retrieve the current study plan
# ---------------------------------------------------------------------------

@router.post(
    "/students/{student_id}/semesters/{semester_id}/study-plan/generate",
    status_code=status.HTTP_200_OK,
)
async def generate_study_plan(
    student_id: str,
    semester_id: str,
    request: Request,
):
    db = request.app.state.db
    student_oid, semester_oid, semester = await _get_student_and_semester(
        db, student_id, semester_id
    )

    labs, subject_names = await _load_semester_labs(db, student_oid, semester_oid)
    if not labs:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="В этом учебном периоде пока нет подтверждённых лабораторных работ.",
        )

    baseline = _baseline_labs(labs, subject_names)
    baseline_ids = [str(lab["_id"]) for lab in baseline]
    generation_mode = "ai"
    warnings: list[str] = []
    model_name = settings.ollama_model
    summary = "Последовательность построена с сохранением порядка лабораторных внутри каждой дисциплины."
    model_result: dict[str, Any] = {}

    try:
        model_result, model_name = await _ask_ollama_for_plan(baseline, subject_names)
        preferred_ids = model_result.get("ordered_lab_ids")
        if (
            not isinstance(preferred_ids, list)
            or len(preferred_ids) != len(baseline_ids)
            or len(set(str(value) for value in preferred_ids)) != len(baseline_ids)
            or set(str(value) for value in preferred_ids) != set(baseline_ids)
        ):
            raise ValueError("Модель вернула неполную или повторяющуюся последовательность лабораторных.")

        preferred_ids = [str(value) for value in preferred_ids]
        ordered_labs = _enforce_subject_order(baseline, preferred_ids)
        summary = str(model_result.get("summary", "")).strip()[:1200] or summary

    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, json.JSONDecodeError) as error:
        generation_mode = "fallback"
        ordered_labs = baseline
        model_result = {"relations": []}
        warnings.append(
            "Не удалось получить корректную рекомендацию от ИИ. "
            "Показан базовый порядок с сохранением последовательности внутри дисциплин. "
            f"Причина: {str(error)[:250]}"
        )
        summary = "Показан базовый порядок лабораторных по дисциплинам. Для междисциплинарных рекомендаций повторите генерацию позже."

    ordered_ids = [str(lab["_id"]) for lab in ordered_labs]
    relations = _validated_relations(
        model_result.get("relations", []),
        labs,
        ordered_labs,
    ) if generation_mode == "ai" else []

    now = datetime.now(timezone.utc)

    # Store the new AI ordering. Student progress and actual order are untouched.
    for position, lab in enumerate(ordered_labs, start=1):
        await db.labs.update_one(
            {"_id": lab["_id"], "student_id": student_oid, "semester_id": semester_oid},
            {"$set": {"ai_position": position, "updated_at": now}},
        )

    # Replace only relations involving labs in this semester; no plan history is kept.
    lab_oids = [lab["_id"] for lab in labs]
    await db.lab_relations.delete_many({
        "$or": [
            {"first_lab_id": {"$in": lab_oids}},
            {"second_lab_id": {"$in": lab_oids}},
        ]
    })

    if relations:
        relation_documents = [
            {
                **relation,
                "student_id": student_oid,
                "semester_id": semester_oid,
                "created_at": now,
            }
            for relation in relations
        ]
        await db.lab_relations.insert_many(relation_documents)

    confirmed_analysis_count = sum(
        1 for lab in labs if _confirmed_analysis_for_planning(lab) is not None
    )
    analysis_coverage = {
        "total_labs": len(labs),
        "confirmed_analyses": confirmed_analysis_count,
        "labs_without_confirmed_analysis": len(labs) - confirmed_analysis_count,
    }

    plan_document = {
        "generated_at": now,
        "model": model_name,
        "generation_mode": generation_mode,
        "lab_count": len(ordered_labs),
        "analysis_coverage": analysis_coverage,
        "summary": summary,
        "warnings": warnings,
    }
    await db.semesters.update_one(
        {"_id": semester_oid, "student_id": student_oid},
        {
            "$set": {
                "study_plan": plan_document,
                "updated_at": now,
            }
        },
    )

    remaining_labs = sum(1 for lab in labs if lab.get("status") != "completed")
    return {
        "status": "ready",
        "semester_id": str(semester_oid),
        "generation_mode": generation_mode,
        "plan": plan_document,
        "recommended_plan": [
            _serialize_plan_lab(lab, subject_names) | {"ai_position": index}
            for index, lab in enumerate(ordered_labs, start=1)
        ],
        "relations": [
            {
                "from_lab_id": str(item["first_lab_id"]),
                "to_lab_id": str(item["second_lab_id"]),
                "reason": item["reason"],
            }
            for item in relations
        ],
        "remaining_labs_count": remaining_labs,
        "analysis_coverage": analysis_coverage,
        "remaining_lessons": semester.get("remaining_lessons"),
        "capacity_warning": _capacity_warning(remaining_labs, semester.get("remaining_lessons")),
    }


@router.get("/students/{student_id}/semesters/{semester_id}/study-plan")
async def get_study_plan(
    student_id: str,
    semester_id: str,
    request: Request,
):
    db = request.app.state.db
    student_oid, semester_oid, semester = await _get_student_and_semester(
        db, student_id, semester_id
    )

    labs, subject_names = await _load_semester_labs(db, student_oid, semester_oid)
    plan = semester.get("study_plan")

    recommended_labs = sorted(
        [lab for lab in labs if lab.get("ai_position") is not None],
        key=lambda lab: lab.get("ai_position", 0),
    )
    actual_labs = sorted(
        [lab for lab in labs if lab.get("status") == "completed"],
        key=lambda lab: (
            lab.get("student_position") is None,
            lab.get("student_position") or 0,
            lab.get("completed_at") or datetime.max.replace(tzinfo=timezone.utc),
        ),
    )

    relation_cursor = db.lab_relations.find({
        "student_id": student_oid,
        "semester_id": semester_oid,
    })
    relations = []
    async for relation in relation_cursor:
        relations.append({
            "from_lab_id": str(relation["first_lab_id"]),
            "to_lab_id": str(relation["second_lab_id"]),
            "reason": relation.get("reason", ""),
        })

    total_count = len(labs)
    completed_count = len(actual_labs)
    remaining_labs = total_count - completed_count
    remaining_lessons = semester.get("remaining_lessons")

    return {
        "status": "ready" if plan else "not_generated",
        "semester_id": str(semester_oid),
        "plan": plan,
        "recommended_plan": [
            _serialize_plan_lab(lab, subject_names) for lab in recommended_labs
        ],
        "actual_order": [
            _serialize_plan_lab(lab, subject_names) for lab in actual_labs
        ],
        "progress": {
            "total_labs": total_count,
            "completed_labs": completed_count,
            "remaining_labs": remaining_labs,
        },
        "remaining_lessons": remaining_lessons,
        "capacity_warning": _capacity_warning(remaining_labs, remaining_lessons),
        "relations": relations,
    }


# ---------------------------------------------------------------------------
# API: actual execution tracking
# ---------------------------------------------------------------------------

@router.patch(
    "/students/{student_id}/semesters/{semester_id}/labs/{lab_id}/progress"
)
async def update_lab_progress(
    student_id: str,
    semester_id: str,
    lab_id: str,
    data: LabProgressUpdate,
    request: Request,
):
    db = request.app.state.db
    student_oid, semester_oid, _semester = await _get_student_and_semester(
        db, student_id, semester_id
    )
    lab_oid = parse_object_id(lab_id, "lab_id")

    lab = await db.labs.find_one({
        "_id": lab_oid,
        "student_id": student_oid,
        "semester_id": semester_oid,
    })
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Лабораторная работа не найдена в этом учебном периоде.",
        )

    now = datetime.now(timezone.utc)
    if data.completed:
        if lab.get("status") == "completed" and lab.get("student_position") is not None:
            return {
                "status": "completed",
                "lab_id": str(lab_oid),
                "student_position": lab["student_position"],
                "completed_at": lab.get("completed_at"),
            }

        max_position = 0
        cursor = db.labs.find({
            "student_id": student_oid,
            "semester_id": semester_oid,
            "status": "completed",
            "student_position": {"$ne": None},
        }).sort("student_position", -1).limit(1)
        async for completed_lab in cursor:
            max_position = int(completed_lab.get("student_position") or 0)
            break

        new_position = max_position + 1
        await db.labs.update_one(
            {"_id": lab_oid, "student_id": student_oid, "semester_id": semester_oid},
            {"$set": {
                "status": "completed",
                "completed_at": now,
                "student_position": new_position,
                "updated_at": now,
            }},
        )
        return {
            "status": "completed",
            "lab_id": str(lab_oid),
            "student_position": new_position,
            "completed_at": now,
        }

    await db.labs.update_one(
        {"_id": lab_oid, "student_id": student_oid, "semester_id": semester_oid},
        {"$set": {
            "status": "not_started",
            "completed_at": None,
            "student_position": None,
            "updated_at": now,
        }},
    )

    # Compact actual positions after unchecking a completed lab.
    completed_cursor = db.labs.find({
        "student_id": student_oid,
        "semester_id": semester_oid,
        "status": "completed",
    }).sort([
        ("student_position", 1),
        ("completed_at", 1),
    ])
    position = 1
    async for completed_lab in completed_cursor:
        if completed_lab.get("student_position") != position:
            await db.labs.update_one(
                {"_id": completed_lab["_id"]},
                {"$set": {"student_position": position, "updated_at": now}},
            )
        position += 1

    return {
        "status": "not_started",
        "lab_id": str(lab_oid),
        "student_position": None,
        "completed_at": None,
    }
