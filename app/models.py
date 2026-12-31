from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = 'users'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(32), nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sessions: Mapped[list[RefreshSession]] = relationship(back_populates='user')
    kundali: Mapped[Kundali | None] = relationship(back_populates='user', uselist=False)


class RefreshSession(Base):
    __tablename__ = 'refresh_sessions'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship(back_populates='sessions')


class Collection(Base):
    __tablename__ = 'collections'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    title: Mapped[str] = mapped_column(String(80))
    sort: Mapped[int] = mapped_column(Integer, default=0)

    companions: Mapped[list[Companion]] = relationship(back_populates='collection')


class Companion(Base):
    __tablename__ = 'companions'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    collection_id: Mapped[str | None] = mapped_column(ForeignKey('collections.id'), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    bio: Mapped[str] = mapped_column(Text, default='')
    interests: Mapped[list] = mapped_column(JSON, default=list)
    speaking_style: Mapped[str] = mapped_column(String(240), default='')
    image_url: Mapped[str] = mapped_column(String(500), default='')
    suggestions: Mapped[list] = mapped_column(JSON, default=list)
    opening_message: Mapped[str] = mapped_column(Text, default='')
    system_prompt: Mapped[str] = mapped_column(Text, default='')
    gender: Mapped[str] = mapped_column(String(16), default='')
    age: Mapped[int] = mapped_column(Integer, default=40)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    collection: Mapped[Collection | None] = relationship(back_populates='companions')


class Conversation(Base):
    __tablename__ = 'conversations'
    __table_args__ = (UniqueConstraint('user_id', 'companion_id'),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    companion_id: Mapped[str] = mapped_column(ForeignKey('companions.id'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    companion: Mapped[Companion] = relationship()
    messages: Mapped[list[Message]] = relationship(back_populates='conversation')


class Message(Base):
    __tablename__ = 'messages'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey('conversations.id'), index=True)
    author: Mapped[str] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text)
    liked: Mapped[bool] = mapped_column(Boolean, default=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates='messages')


class Kundali(Base):
    __tablename__ = 'kundali'

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), unique=True)
    status: Mapped[str] = mapped_column(String(20), default='incomplete')
    provider: Mapped[str] = mapped_column(String(40), default='')
    place: Mapped[str] = mapped_column(String(120), default='')
    birth_time: Mapped[str] = mapped_column(String(16), default='')
    time_unknown: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str] = mapped_column(Text, default='')
    summary: Mapped[str] = mapped_column(Text, default='')
    chart: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates='kundali')


# The tables below hold no foreign keys to messages, so clearing a chat keeps its usage count.
class Answer(Base):
    """One row per user message that got a generated reply. This is what the monthly limit counts."""

    __tablename__ = 'answers'

    user_message_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    assistant_message_id: Mapped[str] = mapped_column(String(36))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Purchase(Base):
    """Latest verified state of one App Store subscription."""

    __tablename__ = 'purchases'

    original_transaction_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    transaction_id: Mapped[str] = mapped_column(String(64))
    product_id: Mapped[str] = mapped_column(String(120))
    environment: Mapped[str] = mapped_column(String(20), default='')
    purchased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_renew: Mapped[bool] = mapped_column(Boolean, default=True)
    renewal_signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SocialIdentity(Base):
    __tablename__ = 'social_identities'
    __table_args__ = (UniqueConstraint('provider', 'subject'),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(16))
    subject: Mapped[str] = mapped_column(String(255))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PasswordReset(Base):
    __tablename__ = 'password_resets'

    user_id: Mapped[str] = mapped_column(ForeignKey('users.id'), primary_key=True)
    code_hash: Mapped[str] = mapped_column(String(64), default='')
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_count: Mapped[int] = mapped_column(Integer, default=0)
