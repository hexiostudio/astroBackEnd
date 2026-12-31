from .models import Companion, Conversation, Message


def companion_payload(companion: Companion) -> dict:
    return {
        'id': companion.id,
        'kind': companion.kind,
        'collection': companion.collection.slug if companion.collection else None,
        'name': companion.name,
        'bio': companion.bio or '',
        'interests': companion.interests or [],
        'speaking_style': companion.speaking_style or '',
        'image_url': companion.image_url or '',
        'suggestions': companion.suggestions or [],
        'opening_message': companion.opening_message or '',
    }


def conversation_payload(conversation: Conversation) -> dict:
    return {
        'id': conversation.id,
        'companion': {'id': conversation.companion.id, 'name': conversation.companion.name},
    }


def message_payload(message: Message) -> dict:
    created = message.created_at.isoformat().replace('+00:00', 'Z') if message.created_at else ''
    return {
        'id': message.id,
        'conversation_id': message.conversation_id,
        'author': message.author,
        'body': message.body,
        'liked': bool(message.liked),
        'created_at': created,
    }
