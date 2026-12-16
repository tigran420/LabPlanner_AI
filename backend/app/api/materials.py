
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from bson import ObjectId

from fastapi import (
    APIRouter,
    File,
    HTTPException,
    Request,
    UploadFile,
    status
)

from pymongo.errors import PyMongoError

from app.core.object_id import parse_object_id
from app.core.document_parser import extract_document


router = APIRouter()

MAX_FILE_SIZE = 20 * 1024 * 1024

BASE_DIR = Path(__file__).resolve().parents[2]
UPLOAD_DIR = BASE_DIR / "storage" / "materials"


def serialize_material(material: dict) -> dict:
    return {
        "id": str(material["_id"]),
        "student_id": str(material["student_id"]),
        "subject_id": str(material["subject_id"]),
        "filename": material["filename"],
        "file_type": material["file_type"],
        "file_size": material["file_size"],
        "uploaded_at": material["uploaded_at"],
        "processing_status": material["processing_status"],
        "extraction_status": material["extraction_status"],
        "page_count": material["page_count"],
        "character_count": material["character_count"],
        "text_preview": material["text_preview"]
    }


@router.post(
    "/students/{student_id}/subjects/{subject_id}/materials",
    status_code=status.HTTP_201_CREATED
)
async def upload_material(
    student_id: str,
    subject_id: str,
    request: Request,
    file: UploadFile = File(...)
):
    """
    Загружает PDF или DOCX к выбранной дисциплине.
    Сохраняет файл и извлекает текст.
    """

    db = request.app.state.db

    student_oid = parse_object_id(student_id, "student_id")
    subject_oid = parse_object_id(subject_id, "subject_id")

    subject = await db.subjects.find_one({
        "_id": subject_oid,
        "student_id": student_oid
    })

    if subject is None:
        raise HTTPException(
            status_code=404,
            detail="Дисциплина не найдена."
        )

    original_filename = (
        (file.filename or "")
        .replace("\\", "/")
        .rsplit("/", 1)[-1]
        .strip()
    )

    if not original_filename:
        raise HTTPException(
            status_code=400,
            detail="Не указано имя файла."
        )

    extension = Path(original_filename).suffix.lower()

    if extension not in {".pdf", ".docx"}:
        raise HTTPException(
            status_code=415,
            detail="Поддерживаются только файлы PDF и DOCX."
        )

    content = await file.read(MAX_FILE_SIZE + 1)

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Загружен пустой файл."
        )

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Размер файла превышает 20 МБ."
        )

    if extension == ".pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Содержимое файла не соответствует формату PDF."
        )

    if extension == ".docx" and not content.startswith(b"PK"):
        raise HTTPException(
            status_code=400,
            detail="Содержимое файла не соответствует формату DOCX."
        )

    file_type = extension.lstrip(".")

    try:
        extracted_text, page_count, has_text = extract_document(
            content,
            file_type
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error

    unique_name = uuid4().hex

    stored_filename = f"{unique_name}{extension}"
    text_filename = f"{unique_name}.txt"

    subject_directory = (
        UPLOAD_DIR
        / str(student_oid)
        / str(subject_oid)
    )

    subject_directory.mkdir(
        parents=True,
        exist_ok=True
    )

    stored_path = subject_directory / stored_filename
    text_path = subject_directory / text_filename

    relative_storage_path = stored_path.relative_to(
        BASE_DIR
    ).as_posix()

    relative_text_path = text_path.relative_to(
        BASE_DIR
    ).as_posix()

    # Сначала сохраняем исходный документ и извлечённый текст.
    try:
        stored_path.write_bytes(content)

        text_path.write_text(
            extracted_text,
            encoding="utf-8"
        )

    except OSError as error:
        stored_path.unlink(missing_ok=True)
        text_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=500,
            detail="Не удалось сохранить файлы на сервере."
        ) from error

    # Создаём ID заранее.
    # Это позволит проверить результат записи при сбое соединения.
    material = {
        "_id": ObjectId(),

        "student_id": student_oid,
        "subject_id": subject_oid,

        "filename": original_filename,
        "stored_filename": stored_filename,
        "file_type": file_type,
        "mime_type": file.content_type,

        "file_size": len(content),

        "storage_path": relative_storage_path,
        "extracted_text_path": relative_text_path,

        "uploaded_at": datetime.now(timezone.utc),

        "processing_status": "uploaded",

        "extraction_status": (
            "completed"
            if has_text
            else (
                "needs_ocr"
                if file_type == "pdf"
                else "empty"
            )
        ),

        "page_count": page_count,
        "character_count": len(extracted_text),
        "text_preview": extracted_text[:500]
    }

    try:
        await db.materials.insert_one(material)

    except PyMongoError as error:

        # Проверяем, могла ли запись сохраниться,
        # несмотря на прерывание соединения.
        try:
            saved_material = await db.materials.find_one({
                "_id": material["_id"]
            })

        except PyMongoError as check_error:
            raise HTTPException(
                status_code=503,
                detail=(
                    "Не удалось подтвердить сохранение материала. "
                    "Файлы оставлены на сервере."
                )
            ) from check_error

        if saved_material is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    "MongoDB не подтвердила сохранение материала. "
                    "Файлы оставлены на сервере."
                )
            ) from error

        material = saved_material

    return serialize_material(material)


@router.get(
    "/students/{student_id}/subjects/{subject_id}/materials"
)
async def get_materials(
    student_id: str,
    subject_id: str,
    request: Request
):
    """
    Возвращает список материалов дисциплины.
    """

    db = request.app.state.db

    student_oid = parse_object_id(student_id, "student_id")
    subject_oid = parse_object_id(subject_id, "subject_id")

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
        db.materials
        .find({
            "student_id": student_oid,
            "subject_id": subject_oid
        })
        .sort("uploaded_at", 1)
    )

    materials = []

    async for material in cursor:
        materials.append(
            serialize_material(material)
        )

    return materials


@router.get(
    "/students/{student_id}/subjects/{subject_id}/materials/{material_id}/text"
)
async def get_material_text(
    student_id: str,
    subject_id: str,
    material_id: str,
    request: Request
):
    """
    Возвращает полный извлечённый текст методички.
    """

    db = request.app.state.db

    student_oid = parse_object_id(student_id, "student_id")
    subject_oid = parse_object_id(subject_id, "subject_id")
    material_oid = parse_object_id(material_id, "material_id")

    # Проверяем владельца дисциплины.
    subject = await db.subjects.find_one({
        "_id": subject_oid,
        "student_id": student_oid
    })

    if subject is None:
        raise HTTPException(
            status_code=404,
            detail="Дисциплина не найдена."
        )

    # Проверяем принадлежность материала дисциплине и студенту.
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

    # Проверяем путь к TXT-файлу.
    try:
        relative_path = Path(
            material["extracted_text_path"]
        )

        text_path = (
            BASE_DIR / relative_path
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
            detail="Не удалось прочитать текст материала."
        ) from error

    return {
        "material_id": str(material["_id"]),
        "filename": material["filename"],
        "file_type": material["file_type"],
        "page_count": material["page_count"],
        "character_count": len(extracted_text),
        "text": extracted_text
    }

