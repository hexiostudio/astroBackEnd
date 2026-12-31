from datetime import date

from fastapi import APIRouter, Depends, Query

from ..astro.horoscope import daily_horoscope
from ..astro.numerology import life_path, name_number, personal_year
from ..astro.panchang import today_panchang
from ..astro.signs import SIGNS, sign_from_date
from ..deps import current_user, require_product
from ..errors import ApiError
from ..models import User

router = APIRouter(prefix='/api/v1/products/{product}', tags=['astro'])


@router.get('/signs')
def signs(product: str, _user: User = Depends(current_user)):
    require_product(product)
    return {'results': SIGNS}


@router.get('/horoscope/{sign}')
def horoscope(product: str, sign: str, day: str | None = Query(default=None), _user: User = Depends(current_user)):
    require_product(product)
    when = date.fromisoformat(day) if day else date.today()
    try:
        return daily_horoscope(sign, when)
    except ValueError as exc:
        raise ApiError(404, 'not_found', 'Unknown sign.') from exc


@router.get('/panchang')
def panchang(product: str, day: str | None = Query(default=None), _user: User = Depends(current_user)):
    require_product(product)
    when = date.fromisoformat(day) if day else None
    return today_panchang(when)


@router.get('/numerology')
def numerology(
    product: str,
    date_of_birth: str | None = Query(default=None),
    name: str | None = Query(default=None),
    user: User = Depends(current_user),
):
    require_product(product)
    dob = date_of_birth or (user.date_of_birth.isoformat() if user.date_of_birth else None)
    payload = {}
    if dob:
        payload.update(life_path(dob))
        payload['personal_year'] = personal_year(dob, date.today().year)
        payload['sun_sign'] = sign_from_date(dob)
    if name or user.display_name:
        payload.update(name_number(name or user.display_name or ''))
    if not payload:
        raise ApiError(422, 'validation_error', 'Share a date of birth or a name.')
    return payload
