from collections.abc import Generator
import boto3
from ollama import Client

from src.core.config import settings

from src.adapters.llm.ollama import OllamaAdapter
from src.adapters.embedding.ollama import OllamaEmbeddingAdapter
from src.adapters.llm.openai_compatible import OpenAICompatibleAdapter
from src.adapters.embedding.cloudflare import CloudflareEmbeddingAdapter
from src.adapters.storage.local import LocalObjectStorageAdapter
from src.adapters.storage.r2 import R2ObjectStorageAdapter

from src.application.rag_service import RAGService
from src.application.document_ingestion_service import DocumentIngestionService
from src.application.docs_upload import DocumentUploadInspector
from src.application.document_extraction_service import DocumentExtractionService
from src.application.document_parser import DocumentParserRegistry
from src.application.document_normalization_service import DocumentNormalizationService
from src.application.document_normalizer import DocumentNormalizer
from src.application.document_chunker import DocumentChunker
from src.application.document_chunker_service import DocumentChunkingService
from src.application.document_embedding_service import DocumentEmbeddingService
from src.application.document_retrieval_service import DocumentRetrievalService
from src.application.evidence_ranking_service import EvidenceRankingService
from src.application.evidence_retrieval_service import EvidenceRetrievalService
from src.application.evidence_service import EvidenceService
from src.ports.external_retrieval import ExternalRetrievalPort

from src.db.session import get_db

from src.ports.object_storage import ObjectStoragePort
from src.ports.embedding import EmbeddingPort

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session
from src.core.security import get_session_user_id, verify_session_token
from src.db.models import User

from pinecone import Pinecone

from src.adapters.vector_store.pinecone import PineconeVectorStoreAdapter
from src.application.document_embedding_service import DocumentEmbeddingService
from src.application.document_vector_indexing_service import DocumentVectorIndexingService
from src.ports.embedding import EmbeddingPort
from src.ports.vector_store import VectorStorePort

from src.application.assistant_service import AssistantService
from src.ports.llm import LLMPort

from src.adapters.repositories.sqlalchemy_conversation_history import SQLAlchemyConversationHistoryAdapter
from src.adapters.repositories.sqlalchemy_course import SQLAlchemyCourseRepositoryAdapter
from src.ports.conversation_history import ConversationHistoryPort
from src.ports.course_repository import CourseRepositoryPort

import httpx
from src.adapters.external_retrieval.searxng import SearXNGExternalRetrievalAdapter


def get_course_repository(db: Session = Depends(get_db)) -> CourseRepositoryPort:
    return SQLAlchemyCourseRepositoryAdapter(db)


def get_conversation_history_repository(db: Session = Depends(get_db)) -> ConversationHistoryPort:
    return SQLAlchemyConversationHistoryAdapter(db)


def get_current_user(
    studysync_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User:
    user = get_optional_current_user(studysync_session, db)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return user


def get_optional_current_user(
    studysync_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    user_id = get_session_user_id(studysync_session)

    if user_id is None:
        return None

    user = db.get(User, user_id)

    if user is None or not verify_session_token(studysync_session, user):
        return None

    return user


def get_embedding_port() -> Generator[EmbeddingPort, None, None]:
    """Create configured embedding provider."""
    if settings.embedding_provider == "ollama":
        with Client(host=settings.embedding_base_url, timeout=settings.embedding_timeout) as client:
            yield OllamaEmbeddingAdapter(
                client=client,
                model=settings.embedding_model,
                dimension=settings.embedding_dimension,
            )
        return

    if settings.embedding_provider == "cloudflare":
        if not settings.embedding_api_key.strip():
            raise RuntimeError("EMBEDDING_API_KEY is not configured.")

        base_url = settings.embedding_base_url.strip()
        if not base_url.startswith("https://"):
            raise RuntimeError("EMBEDDING_BASE_URL must use HTTPS.")

        with httpx.Client(
            base_url=f"{base_url.rstrip('/')}/",
            headers={"Authorization": f"Bearer {settings.embedding_api_key}"},
            timeout=settings.embedding_timeout,
        ) as client:
            yield CloudflareEmbeddingAdapter(
                client=client,
                model=settings.embedding_model,
                dimension=settings.embedding_dimension,
            )
        return

    raise RuntimeError(f"Unsupported embedding provider: {settings.embedding_provider}")


def get_object_storage() -> ObjectStoragePort:
    provider = settings.object_storage_provider.strip().lower()

    if provider == "local":
        return LocalObjectStorageAdapter(root_path=settings.local_object_storage_root)

    if provider != "r2":
        raise RuntimeError(f"Unsupported object storage provider: {settings.object_storage_provider}")

    if not settings.r2_endpoint_url:
        raise RuntimeError("R2_ENDPOINT_URL is not configured.")

    if not settings.r2_access_key_id:
        raise RuntimeError("R2_ACCESS_KEY_ID is not configured.")

    if not settings.r2_secret_access_key:
        raise RuntimeError("R2_SECRET_ACCESS_KEY is not configured.")

    if not settings.r2_bucket_name:
        raise RuntimeError("R2_BUCKET_NAME is not configured.")

    client = boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint_url,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        region_name="auto",
    )

    return R2ObjectStorageAdapter(client=client, bucket_name=settings.r2_bucket_name)


def get_document_upload_inspector() -> DocumentUploadInspector:
    return DocumentUploadInspector(max_size_bytes=settings.document_max_upload_bytes)


def get_document_ingestion_service(
    db: Session = Depends(get_db),
    storage: ObjectStoragePort = Depends(get_object_storage),
    inspector: DocumentUploadInspector = Depends(get_document_upload_inspector),
) -> DocumentIngestionService:
    return DocumentIngestionService(db=db, storage=storage, inspector=inspector)


def get_document_parser_registry() -> DocumentParserRegistry:
    return DocumentParserRegistry()


def get_document_extraction_service(
    db: Session = Depends(get_db),
    storage: ObjectStoragePort = Depends(get_object_storage),
    parser_registry: DocumentParserRegistry = Depends(get_document_parser_registry),
) -> DocumentExtractionService:
    return DocumentExtractionService(db=db, storage=storage, parser_registry=parser_registry)


def get_document_normalizer() -> DocumentNormalizer:
    return DocumentNormalizer()


def get_document_normalization_service(
    db: Session = Depends(get_db),
    extraction_service: DocumentExtractionService = Depends(get_document_extraction_service),
    normalizer: DocumentNormalizer = Depends(get_document_normalizer),
) -> DocumentNormalizationService:
    return DocumentNormalizationService(db=db, extraction_service=extraction_service, normalizer=normalizer)


def get_document_chunker() -> DocumentChunker:
    return DocumentChunker(
        max_words=settings.document_chunk_max_words,
        overlap_words=settings.document_chunk_overlap_words,
    )


def get_document_chunking_service(
    db: Session = Depends(get_db),
    normalization_service: DocumentNormalizationService = Depends(get_document_normalization_service),
    chunker: DocumentChunker = Depends(get_document_chunker),
) -> DocumentChunkingService:
    return DocumentChunkingService(db=db, normalization_service=normalization_service, chunker=chunker)


def get_document_embedding_service(
    db: Session = Depends(get_db),
    embedding_port: EmbeddingPort = Depends(get_embedding_port),
) -> DocumentEmbeddingService:
    return DocumentEmbeddingService(
        db=db,
        embedding_port=embedding_port,
        batch_size=settings.embedding_batch_size,
    )


def get_vector_store() -> VectorStorePort:
    if not settings.pinecone_api_key:
        raise RuntimeError("PINECONE_API_KEY is not configured.")

    if not settings.pinecone_index_name:
        raise RuntimeError("PINECONE_INDEX_NAME is not configured.")

    if not settings.pinecone_namespace:
        raise RuntimeError("PINECONE_NAMESPACE is not configured.")

    client = Pinecone(api_key=settings.pinecone_api_key)
    index = client.index(settings.pinecone_index_name)

    return PineconeVectorStoreAdapter(
        index=index,
        namespace=settings.pinecone_namespace,
        batch_size=settings.pinecone_batch_size,
    )


def get_document_vector_indexing_service(
    db: Session = Depends(get_db),
    embedding_service: DocumentEmbeddingService = Depends(get_document_embedding_service),
    vector_store: VectorStorePort = Depends(get_vector_store),
) -> DocumentVectorIndexingService:
    return DocumentVectorIndexingService(
        db=db,
        embedding_service=embedding_service,
        vector_store=vector_store,
    )


def get_document_retrieval_service(
    db: Session = Depends(get_db),
    embedding_port: EmbeddingPort = Depends(get_embedding_port),
    vector_store: VectorStorePort = Depends(get_vector_store),
    current_user: User = Depends(get_current_user),
) -> DocumentRetrievalService:
    return DocumentRetrievalService(
        db=db,
        embedding_port=embedding_port,
        vector_store=vector_store,
        user_id=current_user.user_id,
    )


def get_external_retrieval_port() -> Generator[ExternalRetrievalPort, None, None]:
    if settings.external_retrieval_provider != "searxng":
        raise RuntimeError(f"Unsupported external retrieval provider: {settings.external_retrieval_provider}")

    base_url = settings.external_retrieval_base_url.strip()
    if not base_url:
        raise RuntimeError("EXTERNAL_RETRIEVAL_BASE_URL is not configured.")

    with httpx.Client(base_url=f"{base_url.rstrip('/')}/", timeout=settings.external_retrieval_timeout) as client:
        yield SearXNGExternalRetrievalAdapter(client=client)


def get_llm_port() -> Generator[LLMPort, None, None]:
    if settings.ai_provider == "ollama":
        with Client(host=settings.ai_base_url, timeout=settings.ai_timeout) as client:
            yield OllamaAdapter(client=client, model=settings.ai_model)
        return

    if settings.ai_provider == "openai_compatible":
        if not settings.ai_api_key.strip():
            raise RuntimeError("AI_API_KEY is not configured.")

        base_url = settings.ai_base_url.strip()
        if not base_url.startswith("https://"):
            raise RuntimeError("AI_BASE_URL must use HTTPS for hosted inference.")

        with httpx.Client(
            base_url=f"{base_url.rstrip('/')}/",
            headers={"Authorization": f"Bearer {settings.ai_api_key}"},
            timeout=settings.ai_timeout,
        ) as client:
            yield OpenAICompatibleAdapter(client=client, model=settings.ai_model)
        return

    raise RuntimeError(f"Unsupported AI provider: {settings.ai_provider}")


def get_evidence_service() -> EvidenceService:
    return EvidenceService()


def get_evidence_ranking_service() -> EvidenceRankingService:
    return EvidenceRankingService()


def get_evidence_retrieval_service(
    document_retrieval: DocumentRetrievalService = Depends(get_document_retrieval_service),
    external_retrieval: ExternalRetrievalPort = Depends(get_external_retrieval_port),
    evidence_service: EvidenceService = Depends(get_evidence_service),
    ranking_service: EvidenceRankingService = Depends(get_evidence_ranking_service),
) -> EvidenceRetrievalService:
    return EvidenceRetrievalService(
        document_retrieval=document_retrieval,
        external_retrieval=external_retrieval,
        evidence_service=evidence_service,
        ranking_service=ranking_service,
    )


def get_rag_service(
    retrieval_service: EvidenceRetrievalService = Depends(get_evidence_retrieval_service),
    llm: LLMPort = Depends(get_llm_port),
) -> RAGService:
    return RAGService(retrieval_service=retrieval_service, llm=llm)


def get_assistant_service(
    llm: LLMPort = Depends(get_llm_port),
    rag_service: RAGService = Depends(get_rag_service),
    course_repository: CourseRepositoryPort = Depends(get_course_repository),
) -> AssistantService:
    return AssistantService(llm=llm, rag_service=rag_service, course_repository=course_repository)
