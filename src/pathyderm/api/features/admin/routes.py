from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.db.orm import Chat, Document, Thread, User, get_db

router = APIRouter(prefix="/admin", tags=["Admin"], dependencies=[Depends(get_current_active_user)])


@router.delete("/database")
async def clear_database(
    target: str = "all",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """
    Clear database content.
    target: 'chats', 'documents', or 'all'
    """
    try:
        deleted_counts = {}

        # Clear chats and threads
        if target in ["chats", "all"]:
            # Delete all chats for user
            chats_deleted = db.query(Chat).filter(Chat.user_id == current_user.id).delete()
            # Delete all threads for user
            threads_deleted = db.query(Thread).filter(Thread.user_id == current_user.id).delete()
            deleted_counts["chats"] = chats_deleted
            deleted_counts["threads"] = threads_deleted

        # Clear documents
        if target in ["documents", "all"]:
            # Delete all documents for user
            docs_deleted = db.query(Document).filter(Document.user_id == current_user.id).delete()
            deleted_counts["documents"] = docs_deleted

            # Note: We are not deleting the actual files from disk here to be safe,
            # but in a production env we might want to.
            # For now, we just remove the DB records.

        db.commit()
        return {
            "success": True,
            "message": "Database cleared successfully",
            "deleted": deleted_counts,
        }

    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error clearing database: {e!s}") from e
