
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
import re

from bson import ObjectId

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.object_id import parse_object_id
from app.core.lab_detector import detect_lab_sections


router = APIRouter()

BASE_DIR = Path(__file__).resolve().parents[2]
UPLOAD_DIR = BASE_DIR / "storage" / "materials"


# ---------------------------------------------------------
# Модели запросов
# ---------------------------------------------------------

class SourceMaterialInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    material_id: str
    location_type: Literal["page", "block"]
    start: int = Field(ge=1)
    end: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_range(self):
        if self.end < self.start:
            raise ValueError(
                "Конец источника не может быть раньше начала."
            )
        return self


class GoalSourceInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    material_id: str
    location_type: Literal["page", "block"]
    index: int = Field(ge=1)


class LabDraftInput(BaseModel):
    model_config = ConfigDict(
        extra="ignore",
        str_strip_whitespace=True
    )

    lab_number: int = Field(ge=1, le=100)
    title: str = Field(min_length=1, max_length=500)
    goal: str = Field(default="", max_length=10000)

    topics: list[str] = Field(
        default_factory=list,
        max_length=50
    )

    tools: list[str] = Field(
        default_factory=list,
        max_length=50
    )

    selected: bool = False

    source_material: SourceMaterialInput
    goal_source: GoalSourceInput | None = None


class LabConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    labs: list[LabDraftInput] = Field(
        min_length=1,
        max_length=100
    )

    @model_validator(mode="after")
    def check_unique_numbers(self):
        numbers = [
            lab.lab_number
            for lab in self.labs
        ]

        if len(numbers) != len(set(numbers)):
            raise ValueError(
                "Номера лабораторных работ должны быть уникальными."
            )

        return self


# ---------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------

def normalize_title(value: str) -> str:
    """Нормализует название для сравнения."""

    return re.sub(
        r"[\W_]+",
        "",
        value.casefold()
    )


def serialize_lab(lab: dict) -> dict:
    """Подготавливает MongoDB-документ для JSON-ответа."""

    source_materials = []

    for source in lab.get("source_materials", []):
        source_materials.append({
            "material_id": str(source["material_id"]),
            "location_type": source["location_type"],
            "start": source["start"],
            "end": source["end"]
        })

    goal_sources = []

    for source in lab.get("goal_sources", []):
        goal_sources.append({
            "material_id": str(source["material_id"]),
            "location_type": source["location_type"],
            "index": source["index"]
        })

    return {
        "id": str(lab["_id"]),
        "student_id": str(lab["student_id"]),
        "semester_id": str(lab["semester_id"]),
        "subject_id": str(lab["subject_id"]),

        "lab_number": lab["lab_number"],
        "sequence_index": lab["sequence_index"],

        "title": lab["title"],
        "goal": lab.get("goal", ""),

        "topics": lab.get("topics", []),
        "tools": lab.get("tools", []),

        "source_materials": source_materials,
        "goal_sources": goal_sources,

        "selected": lab.get("selected", False),
        "review_status": lab.get("review_status", "confirmed"),

        "ai_position": lab.get("ai_position"),
        "student_position": lab.get("student_position"),

        "ai_week": lab.get("ai_week"),
        "planned_week": lab.get("planned_week"),

        "status": lab.get("status", "not_started"),
        "completed_at": lab.get("completed_at")
    }


async def get_material_context(
    db,
    student_oid: ObjectId,
    subject_oid: ObjectId,
    material_oid: ObjectId
):
    """Проверяет существование дисциплины и материала."""

    subject = await db.subjects.find_one({
        "_id": subject_oid,
        "student_id": student_oid
    })

    if subject is None:
        raise HTTPException(
            status_code=404,
            detail="Дисциплина не найдена."
        )

    material = await db.materials.find_one({
        "_id": material_oid,
        "student_id": student_oid,
        "subject_id": subject_oid
    })

    if material is None:
        raise HTTPException(
            status_code=404,
            detail="Материал не найден."
        )

    return subject, material


# ---------------------------------------------------------
# Предварительное распознавание
# ---------------------------------------------------------

@router.get(
    "/students/{student_id}/subjects/{subject_id}"
    "/materials/{material_id}/lab-drafts"
)
async def preview_lab_drafts(
    student_id: str,
    subject_id: str,
    material_id: str,
    request: Request
):
    """
    Выполняет предварительное распознавание лабораторных.
    Результат не сохраняется в коллекцию labs.
    """

    db = request.app.state.db

    student_oid = parse_object_id(
        student_id,
        "student_id"
    )

    subject_oid = parse_object_id(
        subject_id,
        "subject_id"
    )

    material_oid = parse_object_id(
        material_id,
        "material_id"
    )

    subject, material = await get_material_context(
        db,
        student_oid,
        subject_oid,
        material_oid
    )

    if material.get("extraction_status") != "completed":
        raise HTTPException(
            status_code=422,
            detail="Текст документа ещё не готов."
        )

    try:
        text_path = (
            BASE_DIR / material["extracted_text_path"]
        ).resolve()

        text_path.relative_to(
            UPLOAD_DIR.resolve()
        )

    except (KeyError, TypeError, ValueError):
        raise HTTPException(
            status_code=500,
            detail="Некорректный путь к тексту материала."
        )

    if not text_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Файл извлечённого текста не найден."
        )

    try:
        extracted_text = text_path.read_text(
            encoding="utf-8"
        )

    except OSError as error:
        raise HTTPException(
            status_code=500,
            detail="Не удалось прочитать текст документа."
        ) from error

    if not extracted_text.strip():
        raise HTTPException(
            status_code=422,
            detail="Извлечённый текст документа пуст."
        )

    result = detect_lab_sections(
        extracted_text,
        str(material_oid)
    )

    return {
        "material_id": str(material_oid),
        "filename": material["filename"],
        "file_type": material["file_type"],
        "page_count": material.get("page_count"),
        **result
    }


# ---------------------------------------------------------
# Подтверждение и сохранение лабораторных
# ---------------------------------------------------------

@router.post(
    "/students/{student_id}/subjects/{subject_id}"
    "/materials/{material_id}/lab-drafts/confirm",
    status_code=status.HTTP_200_OK
)
async def confirm_lab_drafts(
    student_id: str,
    subject_id: str,
    material_id: str,
    data: LabConfirmationRequest,
    request: Request
):
    """
    Сохраняет подтверждённые студентом лабораторные.

    Можно предварительно исправить названия, цели,
    темы, инструменты и источники в JSON-запросе.
    """

    db = request.app.state.db

    student_oid = parse_object_id(
        student_id,
        "student_id"
    )

    subject_oid = parse_object_id(
        subject_id,
        "subject_id"
    )

    material_oid = parse_object_id(
        material_id,
        "material_id"
    )

    subject, material = await get_material_context(
        db,
        student_oid,
        subject_oid,
        material_oid
    )

    semester_oid = subject.get("semester_id")

    if not isinstance(semester_oid, ObjectId):
        raise HTTPException(
            status_code=400,
            detail="У дисциплины отсутствует корректный семестр."
        )

    if material.get("extraction_status") != "completed":
        raise HTTPException(
            status_code=422,
            detail="Нельзя подтвердить материал без извлечённого текста."
        )

    file_type = material.get("file_type")

    expected_location = (
        "page" if file_type == "pdf"
        else "block" if file_type == "docx"
        else None
    )

    if expected_location is None:
        raise HTTPException(
            status_code=415,
            detail="Неподдерживаемый тип материала."
        )

    # Сначала проверяем весь запрос.
    # До завершения проверки ничего не записываем.
    for item in data.labs:

        source = item.source_material

        source_material_oid = parse_object_id(
            source.material_id,
            "source_material.material_id"
        )

        if source_material_oid != material_oid:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Источник лабораторной должен соответствовать "
                    "материалу из адреса запроса."
                )
            )

        if source.location_type != expected_location:
            raise HTTPException(
                status_code=400,
                detail="Тип источника не соответствует формату документа."
            )

        if file_type == "pdf":
            page_count = material.get("page_count")

            if page_count is not None and source.end > page_count:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Лабораторная №{item.lab_number}: "
                        "номер страницы превышает размер документа."
                    )
                )

        if item.goal_source is not None:
            goal_material_oid = parse_object_id(
                item.goal_source.material_id,
                "goal_source.material_id"
            )

            if goal_material_oid != material_oid:
                raise HTTPException(
                    status_code=400,
                    detail="Источник цели не соответствует материалу."
                )

            if item.goal_source.location_type != expected_location:
                raise HTTPException(
                    status_code=400,
                    detail="Некорректный тип источника цели."
                )

    # Проверяем конфликты номеров с ранее сохранёнными работами.
    # Если работа уже есть из другого документа с другим названием,
    # не перезаписываем её автоматически.
    existing_labs = {}

    for item in data.labs:
        existing = await db.labs.find_one({
            "student_id": student_oid,
            "subject_id": subject_oid,
            "lab_number": item.lab_number
        })

        if existing is not None:
            existing_labs[item.lab_number] = existing

            same_material_exists = any(
                source.get("material_id") == material_oid
                for source in existing.get("source_materials", [])
            )

            if (
                not same_material_exists
                and normalize_title(existing["title"])
                != normalize_title(item.title)
            ):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Лабораторная №{item.lab_number} "
                        "уже существует с другим названием. "
                        "Нужно проверить совпадение работ из документов."
                    )
                )

    now = datetime.now(timezone.utc)

    created_count = 0
    updated_count = 0

    # Сохраняем или обновляем подтверждённые работы.
    for item in sorted(
        data.labs,
        key=lambda lab: lab.lab_number
    ):
        existing = existing_labs.get(item.lab_number, {})

        source = item.source_material

        source_ref = {
            "material_id": material_oid,
            "location_type": source.location_type,
            "start": source.start,
            "end": source.end
        }

        source_materials = list(
            existing.get("source_materials", [])
        )

        if source_ref not in source_materials:
            source_materials.append(source_ref)

        goal_sources = list(
            existing.get("goal_sources", [])
        )

        if item.goal_source is not None:
            goal_ref = {
                "material_id": material_oid,
                "location_type": item.goal_source.location_type,
                "index": item.goal_source.index
            }

            if goal_ref not in goal_sources:
                goal_sources.append(goal_ref)

        lab_document = {
            "student_id": student_oid,
            "semester_id": semester_oid,
            "subject_id": subject_oid,

            "lab_number": item.lab_number,
            "title": item.title,
            "goal": item.goal,

            "topics": item.topics,
            "tools": item.tools,

            "source_materials": source_materials,
            "goal_sources": goal_sources,

            "selected": item.selected,
            "review_status": "confirmed",

            "ai_position": existing.get("ai_position"),
            "student_position": existing.get("student_position"),

            "ai_week": existing.get("ai_week"),
            "planned_week": existing.get("planned_week"),

            "status": existing.get("status", "not_started"),
            "completed_at": existing.get("completed_at"),

            "updated_at": now
        }

        result = await db.labs.update_one(
            {
                "student_id": student_oid,
                "subject_id": subject_oid,
                "lab_number": item.lab_number
            },
            {
                "$set": lab_document,
                "$setOnInsert": {
                    "created_at": now
                }
            },
            upsert=True
        )

        if result.upserted_id is not None:
            created_count += 1
        else:
            updated_count += 1

    # Пересчитываем исходную последовательность работ
    # внутри дисциплины по номерам лабораторных.
    cursor = (
        db.labs
        .find({
            "student_id": student_oid,
            "subject_id": subject_oid
        })
        .sort("lab_number", 1)
    )

    sequence_index = 1

    async for lab in cursor:
        await db.labs.update_one(
            {"_id": lab["_id"]},
            {
                "$set": {
                    "sequence_index": sequence_index
                }
            }
        )

        sequence_index += 1

    # Возвращаем сохранённые работы.
    saved_cursor = (
        db.labs
        .find({
            "student_id": student_oid,
            "subject_id": subject_oid
        })
        .sort("sequence_index", 1)
    )

    saved_labs = []

    async for lab in saved_cursor:
        saved_labs.append(
            serialize_lab(lab)
        )

    return {
        "status": "confirmed",
        "created_count": created_count,
        "updated_count": updated_count,
        "saved_count": len(saved_labs),
        "message": (
            "Подтверждённые лабораторные сохранены."
        ),
        "labs": saved_labs
    }


# ---------------------------------------------------------
# Получение сохранённых лабораторных
# ---------------------------------------------------------

@router.get(
    "/students/{student_id}/subjects/{subject_id}/labs"
)
async def get_saved_labs(
    student_id: str,
    subject_id: str,
    request: Request
):
    """Возвращает подтверждённые лабораторные дисциплины."""

    db = request.app.state.db

    student_oid = parse_object_id(
        student_id,
        "student_id"
    )

    subject_oid = parse_object_id(
        subject_id,
        "subject_id"
    )

    subject = await db.subjects.find_one({
        "_id": subject_oid,
        "student_id": student_oid
    })

    if subject is None:
        raise HTTPException(
            status_code=404,
            detail="Дисциплина не найдена."
        )

    cursor = (
        db.labs
        .find({
            "student_id": student_oid,
            "subject_id": subject_oid
        })
        .sort("sequence_index", 1)
    )

    labs = []

    async for lab in cursor:
        labs.append(
            serialize_lab(lab)
        )

    return {
        "count": len(labs),
        "labs": labs
    }

