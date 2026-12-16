from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.object_id import parse_object_id


router = APIRouter()


class SemesterCreate(BaseModel):
    """Данные для создания учебного периода без календарного расписания."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    remaining_lessons: int = Field(ge=0, le=500)


class SemesterUpdate(BaseModel):
    """Изменение количества оставшихся занятий."""

    remaining_lessons: int = Field(ge=0, le=500)


def serialize_semester(semester: dict) -> dict:
    """Преобразует документ MongoDB в ответ API.

    Старые документы, созданные до удаления расписания, остаются читаемыми.
    Для них remaining_lessons будет None, пока пользователь не задаст число.
    Старые поля start_date, total_weeks и schedule не используются.
    """

    return {
        "id": str(semester["_id"]),
        "student_id": str(semester["student_id"]),
        "name": semester["name"],
        "remaining_lessons": semester.get("remaining_lessons"),
        "created_at": semester.get("created_at"),
        "updated_at": semester.get("updated_at"),
    }


@router.post(
    "/students/{student_id}/semesters",
    status_code=status.HTTP_201_CREATED,
)
async def create_semester(
    student_id: str,
    data: SemesterCreate,
    request: Request,
):
    db = request.app.state.db
    student_oid = parse_object_id(student_id, "student_id")

    student = await db.students.find_one({"_id": student_oid})
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Студент не найден",
        )

    now = datetime.now(timezone.utc)
    semester = {
        "student_id": student_oid,
        "name": data.name,
        "remaining_lessons": data.remaining_lessons,
        "created_at": now,
        "updated_at": now,
    }

    result = await db.semesters.insert_one(semester)
    semester["_id"] = result.inserted_id

    return serialize_semester(semester)


@router.get("/students/{student_id}/semesters")
async def get_semesters(student_id: str, request: Request):
    db = request.app.state.db
    student_oid = parse_object_id(student_id, "student_id")

    student = await db.students.find_one({"_id": student_oid})
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Студент не найден",
        )

    cursor = (
        db.semesters
        .find({"student_id": student_oid})
        .sort("created_at", 1)
    )

    semesters = []
    async for semester in cursor:
        semesters.append(serialize_semester(semester))

    return semesters


@router.patch("/students/{student_id}/semesters/{semester_id}")
async def update_semester(
    student_id: str,
    semester_id: str,
    data: SemesterUpdate,
    request: Request,
):
    db = request.app.state.db
    student_oid = parse_object_id(student_id, "student_id")
    semester_oid = parse_object_id(semester_id, "semester_id")

    student = await db.students.find_one({"_id": student_oid})
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Студент не найден",
        )

    now = datetime.now(timezone.utc)
    result = await db.semesters.update_one(
        {
            "_id": semester_oid,
            "student_id": student_oid,
        },
        {
            "$set": {
                "remaining_lessons": data.remaining_lessons,
                "updated_at": now,
            }
        },
    )

    if result.matched_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Семестр не найден",
        )

    semester = await db.semesters.find_one({
        "_id": semester_oid,
        "student_id": student_oid,
    })

    return serialize_semester(semester)
