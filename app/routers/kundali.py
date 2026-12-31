from datetime import date, datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..astro.astrologics import AstrologicsError, build_astrologics_chart, resolve_astrologics_place
from ..astro.chart import build_chart, chart_payload, kundali_summary
from ..astro.navamsha import NavamshaError, build_navamsha_chart
from ..astro.place import PlaceError, location_from_payload
from ..config import settings
from ..db import get_db
from ..deps import current_user, require_product
from ..errors import ApiError
from ..models import Kundali, User, utcnow

router = APIRouter(prefix='/api/v1/products/{product}', tags=['kundali'])


def parse_birth_time(value: str) -> str:
    text = (value or '').strip()
    if not text:
        return ''
    parts = text.split(':')
    if len(parts) != 2:
        raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'birth_time': 'Use HH:MM.'})
    hour, minute = int(parts[0]), int(parts[1])
    if hour > 23 or minute > 59:
        raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'birth_time': 'Use HH:MM.'})
    return f'{hour:02d}:{minute:02d}'


def _birth_moment(dob: date, birth_time: str, time_unknown: bool) -> datetime:
    hour, minute = 12, 0
    if birth_time and not time_unknown:
        hour, minute = (int(part) for part in birth_time.split(':')[:2])
    return datetime(dob.year, dob.month, dob.day, hour, minute)


def save_chart(db: Session, user: User, data: dict) -> Kundali:
    place = str(data.get('place') or data.get('birth_place') or '').strip()[:120]
    time_unknown = bool(data.get('time_unknown'))
    birth_time = '' if time_unknown else parse_birth_time(str(data.get('birth_time') or ''))
    if data.get('date_of_birth'):
        try:
            dob = date.fromisoformat(str(data['date_of_birth']))
        except ValueError as exc:
            raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'date_of_birth': 'Use YYYY-MM-DD.'}) from exc
        user.date_of_birth = dob
    dob = user.date_of_birth
    row = db.query(Kundali).filter(Kundali.user_id == user.id).first()
    if row is None:
        row = Kundali(user_id=user.id)
        db.add(row)
    row.place = place
    row.birth_time = birth_time
    row.time_unknown = time_unknown or not birth_time
    row.updated_at = utcnow()
    if not dob or not place:
        row.status = 'incomplete'
        row.error = 'Date of birth and place of birth are required to calculate a Kundli.'
        row.summary = ''
        row.chart = {}
        db.commit()
        db.refresh(row)
        return row
    mode = (settings().kundali_mode or 'local').strip().lower()
    try:
        if mode == 'astrologics':
            location = resolve_astrologics_place(data, place)
            chart = build_astrologics_chart(dob, birth_time, row.time_unknown, location)
            row.place = (location.get('label') or place)[:120]
            row.provider = 'astrologics'
        elif mode == 'navamsha':
            location = location_from_payload(data, place, _birth_moment(dob, birth_time, row.time_unknown))
            chart = build_navamsha_chart(dob, birth_time, row.time_unknown, location)
            row.place = (location.get('label') or place)[:120]
            row.provider = 'navamsha'
        else:
            chart = build_chart(dob, place, birth_time, row.time_unknown)
            row.provider = 'local'
    except PlaceError as exc:
        raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'place': str(exc)}) from exc
    except AstrologicsError as exc:
        raise ApiError(422, 'validation_error', str(exc), {'place': str(exc)}) from exc
    except NavamshaError as exc:
        raise ApiError(502, 'chart_unavailable', str(exc)) from exc
    row.status = 'ready'
    row.error = ''
    row.chart = chart
    row.summary = kundali_summary(chart, dob=dob, place=row.place, birth_time=birth_time, time_unknown=row.time_unknown)
    db.add(user)
    db.commit()
    db.refresh(row)
    return row


@router.get('/kundali')
def get_kundali(product: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_product(product)
    row = db.query(Kundali).filter(Kundali.user_id == user.id).first()
    mode = (settings().kundali_mode or 'local').strip().lower()
    if (
        mode in {'navamsha', 'astrologics'}
        and row is not None
        and row.status == 'ready'
        and row.provider != mode
        and user.date_of_birth
        and row.place
    ):
        try:
            row = save_chart(db, user, {
                'place': row.place,
                'birth_time': row.birth_time,
                'time_unknown': row.time_unknown,
            })
        except ApiError:
            pass
    return chart_payload(row, user.date_of_birth)


@router.put('/kundali')
def put_kundali(product: str, body: dict, db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_product(product)
    if not str(body.get('place') or body.get('birth_place') or '').strip():
        raise ApiError(422, 'validation_error', 'Some fields are invalid.', {'place': 'Enter the place of birth.'})
    row = save_chart(db, user, body)
    return chart_payload(row, user.date_of_birth)
