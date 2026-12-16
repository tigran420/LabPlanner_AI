from fastapi import APIRouter, HTTPException, Request
from pymongo.errors import PyMongoError

router = APIRouter()


@router.get("/health")
async def health_check(request: Request):
    try:
        await request.app.state.mongo_client.admin.command("ping")

        return {
            "status": "ok",
            "database": "connected"
        }

    except PyMongoError as error:
        raise HTTPException(
            status_code=503,
            detail="MongoDB connection failed"
        ) from error
