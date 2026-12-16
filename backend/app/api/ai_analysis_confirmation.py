from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.ai_service import LabAIAnalysis
from app.core.object_id import parse_object_id


router = APIRouter()


class AIUsageInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)


class AIAnalysisConfirmationRequest(BaseModel):
    """Полный проверенный студентом результат ИИ-анализа."""

    model_config = ConfigDict(extra="forbid")

    analysis: LabAIAnalysis
    model: str = Field(default="unknown", min_length=1, max_length=120)
    usage: AIUsageInput | None = None


async def _get_context(
    db: Any,
    student_id: str,
    subject_id: str,
    lab_number: int,
):
    student_oid = parse_object_id(student_id, "student_id")
    subject_oid = parse_object_id(subject_id, "subject_id")

    student = await db.students.find_one({"_id": student_oid})
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Студент не найден.",
        )

    subject = await db.subjects.find_one({
        "_id": subject_oid,
        "student_id": student_oid,
    })
    if subject is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Дисциплина не найдена.",
        )

    lab = await db.labs.find_one({
        "student_id": student_oid,
        "subject_id": subject_oid,
        "lab_number": lab_number,
    })
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Лабораторная работа не найдена.",
        )

    return student_oid, subject_oid, lab


@router.post(
    "/students/{student_id}/subjects/{subject_id}/materials/{material_id}"
    "/labs/{lab_number}/ai-analysis/confirm",
    status_code=status.HTTP_200_OK,
)
async def confirm_ai_analysis(
    student_id: str,
    subject_id: str,
    material_id: str,
    lab_number: int,
    data: AIAnalysisConfirmationRequest,
    request: Request,
):
    """Сохраняет отредактированный и подтверждённый студентом AI-анализ."""
    db = request.app.state.db
    student_oid, subject_oid, lab = await _get_context(
        db, student_id, subject_id, lab_number
    )
    material_oid = parse_object_id(material_id, "material_id")

    material = await db.materials.find_one({
        "_id": material_oid,
        "student_id": student_oid,
        "subject_id": subject_oid,
    })
    if material is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Материал не найден в выбранной дисциплине.",
        )

    source_materials = lab.get("source_materials", [])
    has_source = any(
        str(source.get("material_id")) == str(material_oid)
        for source in source_materials
        if isinstance(source, dict)
    )
    if not has_source:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Выбранный материал не является источником этой лабораторной.",
        )

    analysis = data.analysis.model_dump(mode="json")
    now = datetime.now(timezone.utc)
    saved_analysis = {
        "status": "confirmed",
        "analysis": analysis,
        "model": data.model,
        "usage": data.usage.model_dump() if data.usage else None,
        "source_material_id": material_oid,
        "confirmed_at": now,
    }

    # Keep the searchable/core lab fields synchronized with the confirmed analysis.
    # Existing plan positions and student progress are intentionally untouched.
    update = {
        "ai_analysis": saved_analysis,
        "title": analysis["recognized_title"],
        "goal": analysis["goal"],
        "summary": analysis["summary"],
        "tasks": analysis["tasks"],
        "topics": analysis["topics"],
        "tools": analysis["tools"],
        "required_knowledge": analysis["required_knowledge"],
        "dependencies": analysis["dependencies"],
        "updated_at": now,
    }

    await db.labs.update_one(
        {
            "_id": lab["_id"],
            "student_id": student_oid,
            "subject_id": subject_oid,
        },
        {"$set": update},
    )

    return {
        "status": "confirmed",
        "lab_id": str(lab["_id"]),
        "lab_number": lab_number,
        "model": data.model,
        "usage": data.usage.model_dump() if data.usage else None,
        "analysis": analysis,
        "confirmed_at": now,
    }


@router.get(
    "/students/{student_id}/subjects/{subject_id}"
    "/labs/{lab_number}/ai-analysis",
    status_code=status.HTTP_200_OK,
)
async def get_confirmed_ai_analysis(
    student_id: str,
    subject_id: str,
    lab_number: int,
    request: Request,
):
    """Возвращает ранее подтверждённый анализ без повторного обращения к ИИ."""
    db = request.app.state.db
    _student_oid, _subject_oid, lab = await _get_context(
        db, student_id, subject_id, lab_number
    )

    saved = lab.get("ai_analysis")
    if not isinstance(saved, dict) or saved.get("status") != "confirmed":
        # Absence of a confirmed analysis is a normal state for a newly
        # confirmed laboratory, not a missing-resource error. Return 200 so
        # the frontend can quietly show the analysis as not yet completed.
        return {
            "status": "not_analyzed",
            "lab_id": str(lab["_id"]),
            "lab_number": lab_number,
            "analysis": None,
            "model": None,
            "usage": None,
            "source_material_id": None,
            "confirmed_at": None,
        }

    source_material_id = saved.get("source_material_id")
    return {
        "status": "confirmed",
        "lab_id": str(lab["_id"]),
        "lab_number": lab_number,
        "analysis": saved.get("analysis", {}),
        "model": saved.get("model", "unknown"),
        "usage": saved.get("usage"),
        "source_material_id": str(source_material_id) if source_material_id else None,
        "confirmed_at": saved.get("confirmed_at"),
    }
