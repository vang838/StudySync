from fastapi import APIRouter

from src.api.v1.auth import router as auth_router
from src.api.v1.flashcards import router as flashcards_router
from src.api.v1.chat import router as chat_router
from src.api.v1.courses import router as courses_router
from src.api.v1.documents import router as documents_router
from src.api.v1.document_ingestion import router as document_ingestion_router
from src.api.v1.document_versions import router as document_versions_router
from src.api.v1.health import router as health_router
from src.api.v1.professor_reviews import router as professor_reviews_router
from src.api.v1.sources import router as sources_router
from src.api.v1.study_tasks import router as study_tasks_router
from src.api.v1.users import router as users_router
from src.api.v1.forum import router as forum_router
from src.api.v1.notifications import router as notifications_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(courses_router)
api_router.include_router(users_router)
api_router.include_router(documents_router)
api_router.include_router(document_ingestion_router)
api_router.include_router(document_versions_router)
api_router.include_router(chat_router)
api_router.include_router(sources_router)
api_router.include_router(professor_reviews_router)
api_router.include_router(flashcards_router)
api_router.include_router(study_tasks_router)
api_router.include_router(forum_router)
api_router.include_router(notifications_router)
