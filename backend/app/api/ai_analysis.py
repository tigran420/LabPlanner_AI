
import re
from pathlib import Path

from bson import ObjectId

from fastapi import APIRouter, HTTPException, Request

from app.core.config import settings
from app.core.object_id import parse_object_id
from app.core.lab_detector import detect_lab_sections

from app.core.ai_service import (
    analyze_laboratory,
    AIConfigurationError,
    AIRateLimitError,
    AIConnectionFailure,
    AIProviderError
)


router = APIRouter()

BASE_DIR = Path(__file__).resolve().parents[2]
UPLOAD_DIR = BASE_DIR / "storage" / "materials"


PAGE_PATTERN = re.compile(
    r"^---\s*СТРАНИЦА\s+(\d+)\s*---$",
    re.MULTILINE | re.IGNORECASE
)

BLOCK_PATTERN = re.compile(
    r"^---\s*БЛОК\s+(\d+)\s*:.*---$",
    re.MULTILINE | re.IGNORECASE
)


def extract_source_range(
    text: str,
    location_type: str,
    start: int,
    end: int,
    max_chars: int
):
    """
    Извлекает только нужные страницы PDF
    или блоки DOCX из исходного текста.

    Возвращает текст, использованные номера
    и флаг усечения.
    """

    if location_type == "page":
        pattern = PAGE_PATTERN

    elif location_type == "block":
        pattern = BLOCK_PATTERN

    else:
        raise ValueError("Неизвестный тип источника.")

    matches = list(pattern.finditer(text))

    if not matches:
        raise ValueError(
            "В тексте не найдены маркеры страниц или блоков."
        )

    selected_units = []

    for index, match in enumerate(matches):
        location_number = int(match.group(1))

        if not start <= location_number <= end:
            continue

        content_start = match.end()

        content_end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        )

        body = text[content_start:content_end].strip()

        selected_units.append(
            (
                location_number,
                f"{match.group(0)}\n{body}"
            )
        )

    if not selected_units:
        raise ValueError(
            "Не удалось извлечь текст заданного диапазона."
        )

    parts = []
    included_locations = []
    current_size = 0
    truncated = False

    for location_number, unit_text in selected_units:

        if current_size + len(unit_text) > max_chars:
            remaining = max_chars - current_size

            if remaining > 100:
                parts.append(unit_text[:remaining])
                included_locations.append(location_number)

            truncated = True
            break

        parts.append(unit_text)
        included_locations.append(location_number)
        current_size += len(unit_text)

    return (
        "\n\n".join(parts),
        included_locations,
        truncated
    )


@router.post(
    "/students/{student_id}/subjects/{subject_id}"
    "/materials/{material_id}/labs/{lab_number}/ai-analysis"
)
async def analyze_lab_with_ai(
    student_id: str,
    subject_id: str,
    material_id: str,
    lab_number: int,
    request: Request
):
    """
    Анализирует одну лабораторную с помощью GroqCloud.

    Результат является предварительным.
    Автоматического сохранения в MongoDB нет.
    """

    if lab_number < 1:
        raise HTTPException(
            status_code=400,
            detail="Номер лабораторной должен быть положительным."
        )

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

    # Проверяем принадлежность дисциплины студенту.
    subject = await db.subjects.find_one({
        "_id": subject_oid,
        "student_id": student_oid
    })

    if subject is None:
        raise HTTPException(
            status_code=404,
            detail="Дисциплина не найдена."
        )

    # Проверяем принадлежность документа.
    material = await db.materials.find_one({
        "_id": material_oid,
        "student_id": student_oid,
        "subject_id": subject_oid
    })

    if material is None:
        raise HTTPException(
            status_code=404,
            detail="Методичка не найдена."
        )

    if material.get("extraction_status") != "completed":
        raise HTTPException(
            status_code=422,
            detail="Текст методички ещё не готов."
        )

    # Находим нужный раздел обычным парсером.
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
            detail="Некорректный путь к тексту методички."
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
            detail="Не удалось прочитать методичку."
        ) from error

    draft_result = detect_lab_sections(
        extracted_text,
        str(material_oid)
    )

    draft = next(
        (
            item for item in draft_result["labs"]
            if item["lab_number"] == lab_number
        ),
        None
    )

    if draft is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Лабораторная №{lab_number} "
                "не найдена в структуре документа."
            )
        )

    source = draft["source_material"]

    try:
        source_text, included_locations, truncated = (
            extract_source_range(
                text=extracted_text,
                location_type=source["location_type"],
                start=source["start"],
                end=source["end"],
                max_chars=settings.ai_max_input_chars
            )
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error

    try:
        ai_result = await analyze_laboratory(
            extracted_text=source_text,
            lab_number=lab_number,
            preliminary_title=draft["title"],
            preliminary_goal=draft["goal"],
            location_type=source["location_type"]
        )

    except AIConfigurationError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error)
        ) from error

    except AIRateLimitError as error:
        raise HTTPException(
            status_code=429,
            detail=str(error)
        ) from error

    except AIConnectionFailure as error:
        raise HTTPException(
            status_code=503,
            detail=str(error)
        ) from error

    except AIProviderError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error)
        ) from error

    # Проверяем, что ИИ не сослался на страницы
    # или блоки вне переданного диапазона.
    analysis = ai_result["analysis"]

    requested_locations = set(included_locations)

    returned_locations = set(
        analysis["evidence_locations"]
    )

    invalid_locations = sorted(
        returned_locations - requested_locations
    )

    analysis["evidence_locations"] = sorted(
        returned_locations & requested_locations
    )

    return {
        "status": "needs_review",
        "material_id": str(material_oid),
        "filename": material["filename"],
        "lab_number": lab_number,

        "preliminary_detection": {
            "title": draft["title"],
            "goal": draft["goal"]
        },

        "source": {
            "location_type": source["location_type"],
            "start": source["start"],
            "end": source["end"],
            "sent_locations": included_locations
        },

        "input_characters": len(source_text),
        "input_truncated": truncated,

        "ai_model": ai_result["model"],
        "usage": ai_result["usage"],

        "analysis": analysis,

        "source_validation": {
            "invalid_locations_removed": invalid_locations
        },

        "message": (
            "ИИ подготовил предварительный анализ. "
            "Проверь результат перед подтверждением. "
            "В MongoDB ничего не сохранено."
        )
    }

