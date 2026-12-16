from datetime import datetime, timezone

from fastapi import APIRouter, Request, status


router = APIRouter()


@router.post("/students", status_code=status.HTTP_201_CREATED)
async def create_student(request: Request):
    """
    Создаёт внутреннюю запись студента без личных данных.
    Временный endpoint для разработки и тестирования.
    """

    student = {
        "created_at": datetime.now(timezone.utc),
        "settings": {
            "quiz_offers_enabled": True
        }
    }

    result = await request.app.state.db.students.insert_one(student)

    return {
        "id": str(result.inserted_id),
        "created_at": student["created_at"]
    }
