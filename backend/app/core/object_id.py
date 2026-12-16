from bson import ObjectId
from fastapi import HTTPException


def parse_object_id(value: str, field_name: str = "id") -> ObjectId:
    """
    Преобразует строковый ID в MongoDB ObjectId.
    Возвращает HTTP 400, если формат ID неверный.
    """
    if not ObjectId.is_valid(value):
        raise HTTPException(
            status_code=400,
            detail=f"Некорректный формат {field_name}"
        )

    return ObjectId(value)
