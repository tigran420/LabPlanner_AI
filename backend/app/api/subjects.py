from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.object_id import parse_object_id


router = APIRouter()


class SubjectCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    official_name: str = Field(min_length=1, max_length=150)
    short_name: str | None = Field(default=None, max_length=50)

    @field_validator("short_name")
    @classmethod
    def normalize_short_name(cls, value):
        if value is None:
            return None

        value = value.strip()
        return value if value else None


def serialize_subject(subject: dict) -> dict:
    return {
        "id": str(subject["_id"]),
        "student_id": str(subject["student_id"]),
        "semester_id": str(subject["semester_id"]),
        "official_name": subject["official_name"],
        "short_name": subject.get("short_name"),
        "created_at": subject["created_at"]
    }


@router.post(
    "/students/{student_id}/semesters/{semester_id}/subjects",
    status_code=status.HTTP_201_CREATED
)
async def create_subject(
    student_id: str,
    semester_id: str,
    data: SubjectCreate,
    request: Request
):
    db = request.app.state.db

    student_oid = parse_object_id(student_id, "student_id")
    semester_oid = parse_object_id(semester_id, "semester_id")

    # Проверяем студента.
    student = await db.students.find_one({"_id": student_oid})

    if student is None:
        raise HTTPException(
            status_code=404,
            detail="Студент не найден"
        )

    # Проверяем, что семестр принадлежит именно этому студенту.
    semester = await db.semesters.find_one({
        "_id": semester_oid,
        "student_id": student_oid
    })

    if semester is None:
        raise HTTPException(
            status_code=404,
            detail="Семестр не найден"
        )

    subject = {
        "student_id": student_oid,
        "semester_id": semester_oid,
        "official_name": data.official_name,
        "short_name": data.short_name,
        "created_at": datetime.now(timezone.utc)
    }

    result = await db.subjects.insert_one(subject)

    subject["_id"] = result.inserted_id

    return serialize_subject(subject)


@router.get(
    "/students/{student_id}/semesters/{semester_id}/subjects"
)
async def get_subjects(
    student_id: str,
    semester_id: str,
    request: Request
):
    db = request.app.state.db

    student_oid = parse_object_id(student_id, "student_id")
    semester_oid = parse_object_id(semester_id, "semester_id")

    # Проверяем, что семестр принадлежит студенту.
    semester = await db.semesters.find_one({
        "_id": semester_oid,
        "student_id": student_oid
    })

    if semester is None:
        raise HTTPException(
            status_code=404,
            detail="Семестр не найден"
        )

    cursor = (
        db.subjects
        .find({
            "student_id": student_oid,
            "semester_id": semester_oid
        })
        .sort("created_at", 1)
    )

    subjects = []

    async for subject in cursor:
        subjects.append(serialize_subject(subject))

    return subjects
