import uuid

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..astro.chart import chart_payload, chat_chart_context
from ..astro.gochar import birth_moon_sign, ensure_gochar, gochar_context
from ..astro.numerology import life_path, name_number
from ..db import get_db
from ..deps import current_user, require_product
from ..errors import ApiError
from ..models import Answer, Companion, Conversation, Kundali, Message, User
from ..openai_chat import CRISIS_REPLY, complete, is_crisis
from ..payloads import conversation_payload, message_payload
from ..usage import require_message_quota

router = APIRouter(prefix='/api/v1/products/{product}', tags=['chat'])


class StartBody(BaseModel):
    companion_id: str


class SendBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _conversation(db: Session, user: User, conversation_id: str) -> Conversation:
    row = (
        db.query(Conversation)
        .options(joinedload(Conversation.companion).joinedload(Companion.collection))
        .filter(Conversation.id == conversation_id, Conversation.user_id == user.id)
        .first()
    )
    if row is None:
        raise ApiError(404, 'not_found', 'Conversation not found.')
    return row


def _ensure_opening(db: Session, conversation: Conversation) -> None:
    exists = db.query(Message).filter(Message.conversation_id == conversation.id).first()
    if exists or not conversation.companion.opening_message:
        return
    db.add(Message(
        conversation_id=conversation.id,
        author='assistant',
        body=conversation.companion.opening_message,
    ))
    db.commit()


def _sent(user_message: Message, reply: Message) -> dict:
    return {'user_message': message_payload(user_message), 'assistant_message': message_payload(reply)}


def _message_for_key(db: Session, conversation: Conversation, key: str) -> Message | None:
    return (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id, Message.idempotency_key == key)
        .order_by(Message.created_at.asc())
        .first()
    )


def _reply_to(db: Session, message: Message) -> Message | None:
    answer = db.get(Answer, message.id)
    if answer:
        return db.get(Message, answer.assistant_message_id)
    # Crisis replies, and messages from before the answers table: the reply is the very next message.
    following = (
        db.query(Message)
        .filter(Message.conversation_id == message.conversation_id, Message.created_at > message.created_at)
        .order_by(Message.created_at.asc())
        .first()
    )
    return following if following and following.author == 'assistant' else None


def _system_prompt(db: Session, user: User, companion: Companion) -> str:
    parts = [companion.system_prompt or f'You are {companion.name}.']
    kundali = db.query(Kundali).filter(Kundali.user_id == user.id).first()
    chart = chart_payload(kundali, user.date_of_birth)
    chart_text = chat_chart_context(chart) if chart['status'] == 'ready' else ''
    if chart_text:
        parts.append('Stored birth chart for this person. Answer from these calculated placements only:\n' + chart_text)
        gochar = ensure_gochar(db, kundali, user.date_of_birth)
        gochar_text = gochar_context(gochar, birth_moon_sign(kundali.chart if kundali and isinstance(kundali.chart, dict) else {}))
        if gochar_text:
            parts.append('Current month gochar for this person:\n' + gochar_text)
        else:
            parts.append('Current gochar is not available. Do not invent the current month rashi or transit graha.')
    else:
        parts.append(
            'No calculated birth chart is stored. Do not invent lagna, houses, degrees, or nakshatras. '
            'Ask for date of birth, birth time, and place of birth before a chart reading.'
        )
    if user.date_of_birth:
        path = life_path(user.date_of_birth.isoformat())
        parts.append(f'Life path number from date of birth: {path["life_path"]}.')
    if user.display_name:
        parts.append(f'Name number: {name_number(user.display_name)["name_number"]}.')
    parts.append(
        'Speak as a pandit: calm, direct, and to the point. '
        'When the question is about the chart, life, work, money, home, or timing: '
        'name the birth Moon rashi, the current month rashi, and the current graha. '
        'Say which kind of pressure or problem this can bring. '
        'Then give a short boost: stay strong, this period can be faced. '
        'Do not lecture, list steps, or add extra explanation. '
        'Do not guarantee money, a job, or a fixed date.'
    )
    return '\n\n'.join(parts)


@router.post('/conversations')
def start_conversation(
    product: str,
    body: StartBody,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_product(product)
    companion = db.query(Companion).options(joinedload(Companion.collection)).filter(
        Companion.id == body.companion_id, Companion.active.is_(True),
    ).first()
    if companion is None:
        raise ApiError(404, 'not_found', 'Guide not found.')
    row = (
        db.query(Conversation)
        .options(joinedload(Conversation.companion))
        .filter(Conversation.user_id == user.id, Conversation.companion_id == companion.id)
        .first()
    )
    if row is None:
        row = Conversation(user_id=user.id, companion_id=companion.id)
        db.add(row)
        db.commit()
        db.refresh(row)
        row = (
            db.query(Conversation)
            .options(joinedload(Conversation.companion))
            .filter(Conversation.id == row.id)
            .first()
        )
    _ensure_opening(db, row)
    return conversation_payload(row)


@router.get('/conversations/{conversation_id}/messages')
def list_messages(
    product: str,
    conversation_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_product(product)
    conversation = _conversation(db, user, conversation_id)
    query = db.query(Message).filter(Message.conversation_id == conversation.id)
    if cursor:
        before = query.filter(Message.id == cursor).first()
        if before is None:
            raise ApiError(404, 'not_found', 'Message not found.')
        query = query.filter(or_(
            Message.created_at < before.created_at,
            and_(Message.created_at == before.created_at, Message.id < before.id),
        ))
    # Newest page first, shown oldest to newest. next_cursor loads the page before it.
    rows = query.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit + 1).all()
    page = rows[:limit][::-1]
    return {
        'results': [message_payload(row) for row in page],
        'next_cursor': page[0].id if len(rows) > limit else None,
    }


@router.get('/conversations/{conversation_id}/suggestions')
def suggestions(
    product: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_product(product)
    conversation = _conversation(db, user, conversation_id)
    return {'results': [{'text': text} for text in (conversation.companion.suggestions or [])]}


@router.post('/conversations/{conversation_id}/messages')
def send_message(
    product: str,
    conversation_id: str,
    body: SendBody,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    idempotency_key: str | None = Header(default=None, alias='Idempotency-Key'),
):
    require_product(product)
    conversation = _conversation(db, user, conversation_id)
    text = body.text.strip()
    if not text:
        raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'text': 'Enter a message.'})
    user_message = None
    if idempotency_key:
        user_message = _message_for_key(db, conversation, idempotency_key)
        reply = _reply_to(db, user_message) if user_message else None
        if reply:
            return _sent(user_message, reply)
    crisis = is_crisis(user_message.body if user_message else text)
    if not crisis:
        require_message_quota(db, user)
    if user_message is None:
        user_message = Message(conversation_id=conversation.id, author='user', body=text, idempotency_key=idempotency_key)
        if idempotency_key:
            # The same key always gives the same id, so two requests at once cannot store it twice.
            user_message.id = str(uuid.uuid5(uuid.UUID(conversation.id), idempotency_key))
        db.add(user_message)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ApiError(409, 'message_in_progress', 'This message is already being answered.') from exc
        db.refresh(user_message)
    if crisis:
        reply_text = CRISIS_REPLY
    else:
        history = (
            db.query(Message)
            .filter(Message.conversation_id == conversation.id, Message.id != user_message.id)
            .order_by(Message.created_at.desc())
            .limit(19)
            .all()
        )
        messages = [{'role': 'system', 'content': _system_prompt(db, user, conversation.companion)}]
        for item in [*reversed(history), user_message]:
            messages.append({'role': 'assistant' if item.author == 'assistant' else 'user', 'content': item.body})
        db.commit()  # do not hold a read transaction open while waiting for OpenAI
        reply_text = complete(messages)
    assistant = Message(conversation_id=conversation.id, author='assistant', body=reply_text)
    db.add(assistant)
    try:
        db.flush()
        if not crisis:
            db.add(Answer(user_message_id=user_message.id, assistant_message_id=assistant.id, user_id=user.id))
        db.commit()
    except IntegrityError:
        # A retry of the same message was answered first. Return that answer.
        db.rollback()
        user_message = _message_for_key(db, conversation, idempotency_key or '')
        reply = _reply_to(db, user_message) if user_message else None
        if reply is None:
            raise
        return _sent(user_message, reply)
    db.refresh(assistant)
    return _sent(user_message, assistant)


@router.put('/conversations/{conversation_id}/messages/{message_id}/like')
def like_message(
    product: str,
    conversation_id: str,
    message_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_product(product)
    conversation = _conversation(db, user, conversation_id)
    message = db.query(Message).filter(Message.id == message_id, Message.conversation_id == conversation.id).first()
    if message is None:
        raise ApiError(404, 'not_found', 'Message not found.')
    message.liked = not message.liked
    db.commit()
    db.refresh(message)
    return message_payload(message)


@router.post('/conversations/{conversation_id}/clear')
def clear_conversation(
    product: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_product(product)
    conversation = _conversation(db, user, conversation_id)
    db.query(Message).filter(Message.conversation_id == conversation.id).delete()
    db.commit()
    _ensure_opening(db, conversation)
    return conversation_payload(conversation)
