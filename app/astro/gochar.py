"""Current month gochar for chat: birth Moon, month rashi, and transiting graha."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from ..config import settings
from .astrologics import AstrologicsError, fetch_natal_transits
from .chart import julian_day, lahiri_ayanamsa, planet_longitudes
from .signs import SIGNS, sign_from_longitude

IST = timezone(timedelta(hours=5.5))
PLANETS = ('Sun', 'Moon', 'Mars', 'Mercury', 'Jupiter', 'Venus', 'Saturn', 'Rahu', 'Ketu')


def today_ist() -> date:
    return datetime.now(IST).date()


def birth_moon_sign(chart: dict) -> str:
    for planet in chart.get('planets') or []:
        if planet.get('name') == 'Moon' and planet.get('sign'):
            return planet['sign']
    return ''


def gochar_context(gochar: dict, moon_sign: str) -> str:
    if not gochar or not gochar.get('transits'):
        return ''
    lines = []
    if moon_sign:
        lines.append(f'Birth Moon rashi: {moon_sign}.')
    month_rashi = gochar.get('month_rashi') or ''
    current_moon = gochar.get('current_moon_rashi') or ''
    if month_rashi:
        lines.append(f'Current month rashi (Sun): {month_rashi}.')
    if current_moon:
        house = gochar.get('current_moon_from_birth_moon')
        house_bit = f', {house} from birth Moon' if house else ''
        lines.append(f'Current Moon rashi: {current_moon}{house_bit}.')
    lines.append('Current graha gochar:')
    for row in gochar.get('transits') or []:
        bits = [row.get('sign') or '']
        if row.get('house_from_moon') is not None:
            bits.append(f'{row["house_from_moon"]} from birth Moon')
        if row.get('natal_house') is not None:
            bits.append(f'natal house {row["natal_house"]}')
        if row.get('retrograde'):
            bits.append('retrograde')
        if row.get('impact'):
            bits.append(row['impact'])
        if row.get('description'):
            bits.append(row['description'])
        lines.append(f'{row.get("planet")}: {", ".join(bit for bit in bits if bit)}.')
    lines.append('Use only these calculated rashis and graha. Do not invent a transit.')
    return '\n'.join(lines)


def ensure_gochar(db: Session, row, dob: date | None) -> dict:
    if row is None or row.status != 'ready' or not dob:
        return {}
    chart = dict(row.chart or {})
    cached = chart.get('gochar') if isinstance(chart.get('gochar'), dict) else {}
    today = today_ist().isoformat()
    if cached.get('date') == today and cached.get('transits'):
        return cached
    moon_sign = birth_moon_sign(chart)
    mode = (settings().kundali_mode or 'local').strip().lower()
    try:
        if mode == 'astrologics' and row.provider == 'astrologics':
            gochar = _astrologics_gochar(row, dob, moon_sign)
        else:
            gochar = _local_gochar(moon_sign)
    except AstrologicsError:
        return cached if cached.get('transits') else {}
    chart['gochar'] = gochar
    row.chart = chart
    flag_modified(row, 'chart')
    db.commit()
    return gochar


def _astrologics_gochar(row, dob: date, moon_sign: str) -> dict:
    chart = row.chart if isinstance(row.chart, dict) else {}
    location = {
        'place_id': chart.get('place_id') or '',
        'latitude': chart.get('latitude'),
        'longitude': chart.get('longitude'),
        'timezone': chart.get('timezone_name') or '',
    }
    if not location['place_id'] and (location['latitude'] is None or location['longitude'] is None):
        raise AstrologicsError('Birth place coordinates are missing for gochar.')
    at = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    raw = fetch_natal_transits(dob, row.birth_time or '', bool(row.time_unknown), location, at)
    return _pack(raw.get('transits') or [], moon_sign, source='astrologics')


def _local_gochar(moon_sign: str) -> dict:
    now = datetime.now(IST)
    jd = julian_day(now)
    ayan = lahiri_ayanamsa(now.year)
    sidereal = {name: (value - ayan) % 360 for name, value in planet_longitudes(jd).items()}
    moon_index = SIGNS.index(moon_sign) if moon_sign in SIGNS else None
    rows = []
    for name in PLANETS:
        sign = sign_from_longitude(sidereal[name])
        house = None
        if moon_index is not None:
            house = (SIGNS.index(sign) - moon_index) % 12 + 1
        rows.append({
            'planet': name,
            'sign': sign,
            'house_from_moon': house,
            'natal_house': None,
            'retrograde': False,
            'impact': '',
            'description': '',
        })
    packed = _pack(rows, moon_sign, source='local')
    packed['approximate'] = True
    return packed


def _pack(rows: list[dict], moon_sign: str, *, source: str) -> dict:
    by_name = {row.get('planet'): row for row in rows}
    sun = by_name.get('Sun') or {}
    moon = by_name.get('Moon') or {}
    return {
        'date': today_ist().isoformat(),
        'source': source,
        'month_rashi': sun.get('sign') or '',
        'current_moon_rashi': moon.get('sign') or '',
        'current_moon_from_birth_moon': moon.get('house_from_moon'),
        'birth_moon_rashi': moon_sign,
        'transits': rows,
        'approximate': source == 'local',
    }
