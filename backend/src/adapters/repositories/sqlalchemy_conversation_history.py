from sqlalchemy import select
from sqlalchemy.orm import Session

from src.application.document_access_service import DocumentAccessService
from src.db.chat_evidence_models import ChatEvidenceAssessmentRecord
from src.db.chat_conversation_models import ChatConversationRecord, ChatConversationTurnRecord
from src.db.models import ChatThreadRecord
from src.ports.conversation_history import ConversationHistoryPort, ConversationTurn


class SQLAlchemyConversationHistoryAdapter(ConversationHistoryPort):
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_recent_turns(self, *, conversation_id: str, user_id: int, limit: int = 8) -> list[ConversationTurn]:
        if not 1 <= limit <= 8: raise ValueError("limit must be between 1 and 8")

        statement = (
            select(
                ChatThreadRecord.question,
                ChatThreadRecord.answer,
                ChatEvidenceAssessmentRecord.citations,
            )
            .join(
                ChatConversationTurnRecord,
                ChatConversationTurnRecord.chat_id == ChatThreadRecord.chat_id,
            )
            .join(
                ChatConversationRecord,
                ChatConversationRecord.conversation_id == ChatConversationTurnRecord.conversation_id,
            )
            .outerjoin(
                ChatEvidenceAssessmentRecord,
                ChatEvidenceAssessmentRecord.chat_id == ChatThreadRecord.chat_id,
            )
            .where(
                ChatConversationRecord.conversation_id == conversation_id,
                ChatConversationRecord.user_id == user_id,
            )
            .order_by(ChatConversationTurnRecord.id.desc())
            .limit(limit)
        )

        rows = self._db.execute(statement).all()

        readable_document_ids = DocumentAccessService.readable_citation_document_ids(
            self._db,
            user_id,
            [
                citation
                for _, _, citations in rows
                for citation in (citations or [])
            ],
        )

        return [
            ConversationTurn(question=question, answer=answer)
            for question, answer, citations in reversed(rows)
            if DocumentAccessService.citations_are_readable(
                citations or [], readable_document_ids
            )
        ]
