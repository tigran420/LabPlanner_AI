from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.database.mongodb import create_mongo_client, initialize_database

from app.api.health import router as health_router
from app.api.students import router as students_router
from app.api.semesters import router as semesters_router
from app.api.subjects import router as subjects_router
from app.api.materials import router as materials_router
from app.api.lab_detection import router as lab_detection_router
from app.api.ai_analysis import router as ai_analysis_router
from app.api.ai_analysis_confirmation import router as ai_analysis_confirmation_router
from app.api.study_plan import router as study_plan_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = create_mongo_client(settings.mongo_uri)

    try:
        await client.admin.command("ping")

        database = client[settings.mongo_db_name]
        await initialize_database(database)

        app.state.mongo_client = client
        app.state.db = database

        print("MongoDB connected successfully")
        print(f"Database: {settings.mongo_db_name}")

        yield

    finally:
        await client.close()
        print("MongoDB connection closed")


app = FastAPI(
    title=settings.app_name,
    description="Интеллектуальная система планирования лабораторных работ",
    version="1.2.0",
    lifespan=lifespan,
)

app.include_router(health_router, prefix="/api", tags=["System"])
app.include_router(students_router, prefix="/api", tags=["Students"])
app.include_router(semesters_router, prefix="/api", tags=["Semesters"])
app.include_router(subjects_router, prefix="/api", tags=["Subjects"])
app.include_router(materials_router, prefix="/api", tags=["Materials"])
app.include_router(lab_detection_router, prefix="/api", tags=["Lab Detection"])
app.include_router(ai_analysis_router, prefix="/api", tags=["AI Analysis"])
app.include_router(ai_analysis_confirmation_router, prefix="/api", tags=["AI Analysis Confirmation"])
app.include_router(study_plan_router, prefix="/api", tags=["Study Plan"])


@app.get("/")
async def root():
    return {
        "message": "LabPlanner AI Backend is running",
        "docs": "/docs",
    }
