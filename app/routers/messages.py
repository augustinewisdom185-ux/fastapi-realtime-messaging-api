from datetime import datetime, timezone
from uuid import UUID

from cachetools import TTLCache
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_ws_user
from app.database import get_db
from app.models import Conversation, Message, User
from app.schemas import ConversationOut, MessageCreate, MessageOut
from app.websocket_manager import manager

router = APIRouter(prefix="/messages", tags=["Messages"])
limiter = Limiter(key_func=get_remote_address)

# TTL Cache for fast conversation/inbox lookups (expires in 15 seconds)
inbox_cache = TTLCache(maxsize=500, ttl=15)


def get_or_create_conversation(
    db: Session, sender_id: UUID, receiver_id: UUID
) -> Conversation:
    # Always order UUIDs consistently so (A, B) and (B, A) share the exact same room
    u1, u2 = sorted([sender_id, receiver_id], key=str)
    conv = (
        db.query(Conversation)
        .filter(Conversation.user1_id == u1, Conversation.user2_id == u2)
        .first()
    )
    if not conv:
        conv = Conversation(user1_id=u1, user2_id=u2)
        db.add(conv)
        db.commit()
        db.refresh(conv)
    return conv


@router.post("/", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
@limiter.limit("30/minute")
async def send_message(
    request: Request,
    payload: MessageCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.receiver_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot send a message to yourself",
        )

    receiver = db.query(User).filter(User.id == payload.receiver_id).first()
    if not receiver:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Receiver user not found",
        )

    conversation = get_or_create_conversation(db, current_user.id, receiver.id)
    conversation.updated_at = datetime.now(timezone.utc)

    new_msg = Message(
        conversation_id=conversation.id,
        sender_id=current_user.id,
        receiver_id=receiver.id,
        content=payload.content,
    )
    db.add(new_msg)
    db.commit()
    db.refresh(new_msg)

    # Invalidate cached conversation lists for both sender and receiver
    inbox_cache.pop(f"convs_{current_user.id}", None)
    inbox_cache.pop(f"convs_{receiver.id}", None)

    # Push real-time notification via WebSocket if receiver is online
    await manager.send_to_user(
        receiver.id,
        {
            "event": "new_message",
            "id": str(new_msg.id),
            "conversation_id": str(new_msg.conversation_id),
            "sender_id": str(new_msg.sender_id),
            "content": new_msg.content,
            "created_at": new_msg.created_at.isoformat(),
        },
    )

    return new_msg


@router.get("/conversations", response_model=list[ConversationOut])
def list_my_conversations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cache_key = f"convs_{current_user.id}"
    if cache_key in inbox_cache:
        return inbox_cache[cache_key]

    convs = (
        db.query(Conversation)
        .filter(
            or_(
                Conversation.user1_id == current_user.id,
                Conversation.user2_id == current_user.id,
            )
        )
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    inbox_cache[cache_key] = convs
    return convs


@router.get("/conversations/{conversation_id}", response_model=list[MessageOut])
def get_conversation_messages(
    conversation_id: UUID,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # IDOR Protection: Ensure logged-in user belongs to this conversation
    if current_user.id not in (conv.user1_id, conv.user2_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view this conversation",
        )

    offset = (page - 1) * limit
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id, Message.is_deleted.is_(False))
        .order_by(Message.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return messages


@router.patch("/{message_id}/read", response_model=MessageOut)
def mark_message_as_read(
    message_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    msg = db.query(Message).filter(Message.id == message_id).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")

    if msg.receiver_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the receiver can mark a message as read",
        )

    msg.is_read = True
    db.commit()
    db.refresh(msg)
    return msg


@router.delete("/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_message(
    message_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    msg = db.query(Message).filter(Message.id == message_id).first()
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")

    if msg.sender_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the sender can delete this message",
        )

    msg.is_deleted = True
    db.commit()
    return None


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    user: User | None = Depends(get_ws_user),
):
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await manager.connect(user.id, websocket)
    try:
        while True:
            # Keep connection open and listen for client pings/messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(user.id, websocket)
