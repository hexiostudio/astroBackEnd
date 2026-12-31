"""AstroLogics kundli client.

Place comes from /v1/places/search. Charts use place_id or coordinates, and
timezone auto from that place and the birth date.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ..config import settings
from .report import KARAK_ROWS, baladi, deeptadi, is_combust, jagrat, navamsa_point
from .signs import NAKSHATRAS, SIGNS

PLANETS = ('Sun', 'Moon', 'Mars', 'Mercury', 'Jupiter', 'Venus', 'Saturn', 'Rahu', 'Ketu')
PLANET_IDS = {name.lower(): name for name in PLANETS}
ROLE_MAP = {
    'atmakaraka': 'Atma',
    'amatyakaraka': 'Amatya',
    'bhratrikaraka': 'Bhratri',
    'matrikaraka': 'Matri',
    'putrakaraka': 'Putra',
    'pitrikaraka': 'Putra',
    'gnatikaraka': 'Gnati',
    'darakaraka': 'Dara',
}
NAKSHATRA_IDS = {name.lower().replace(' ', '_'): name for name in NAKSHATRAS}


class AstrologicsError(Exception):
    pass


def search_astrologics_places(query: str, limit: int = 8) -> list[dict]:
    text = query.strip()
    if len(text) < 2:
        return []
    payload = _request('GET', f'/v1/places/search?{urlencode({"q": text, "limit": limit})}')
    rows = []
    for item in ((payload.get('data') or {}).get('results') or []):
        label = ', '.join(str(bit) for bit in (item.get('name'), item.get('state'), item.get('country')) if bit)
        if not label:
            continue
        rows.append({
            'place_id': item.get('place_id') or '',
            'label': label,
            'latitude': float(item['latitude']),
            'longitude': float(item['longitude']),
            'timezone': item.get('timezone') or '',
        })
    return rows


def resolve_astrologics_place(data: dict, place: str) -> dict:
    place_id = str(data.get('place_id') or '').strip()
    if place_id:
        payload = _request('GET', f'/v1/places/{place_id}')
        item = payload.get('data') or {}
        label = ', '.join(str(bit) for bit in (item.get('name'), item.get('state'), item.get('country')) if bit) or place
        return {
            'place_id': item.get('place_id') or place_id,
            'label': label,
            'latitude': float(item['latitude']),
            'longitude': float(item['longitude']),
            'timezone': item.get('timezone') or '',
        }
    lat, lon = data.get('latitude'), data.get('longitude')
    if lat is not None and lon is not None and lat != '' and lon != '':
        return {
            'place_id': '',
            'label': place,
            'latitude': float(lat),
            'longitude': float(lon),
            'timezone': str(data.get('timezone_name') or ''),
        }
    rows = search_astrologics_places(place, limit=6)
    if not rows:
        raise AstrologicsError(f'Could not find the birth place "{place.strip()}". Pick a city from the list.')
    if len(rows) > 1:
        exact = [row for row in rows if row['label'].lower() == place.strip().lower()]
        if len(exact) == 1:
            return exact[0]
        raise AstrologicsError('Several places match that name. Pick the birth city from the list.')
    return rows[0]


def build_astrologics_chart(dob: date, birth_time: str, time_unknown: bool, location: dict) -> dict:
    birth = _birth(dob, birth_time, time_unknown, location)
    options = {'ayanamsa': 'lahiri', 'view': 'full'}
    kundli = _request('POST', '/v1/kundli', {'birth': birth, 'options': options})
    data = kundli.get('data') or {}
    meta = kundli.get('meta') or {}
    lagna = None if time_unknown else _lagna(data.get('lagna') or {})
    planets = [_planet(item) for item in data.get('planets') or []]
    planets = _ordered(planets)
    d9 = {}
    dasha_raw = {}
    current = {}
    karakas = {}
    classical = {}
    if not time_unknown and birth_time:
        d9 = ((_request('POST', '/v1/kundli/divisional', {'birth': birth, 'vargas': ['D9'], 'options': options}).get('data') or {}).get('charts') or {}).get('D9') or {}
        dasha_raw = _request('POST', '/v1/dasha/vimshottari', {'birth': birth, 'options': options}).get('data') or {}
        current = _request('POST', '/v1/dasha/vimshottari/current', {'birth': birth, 'options': options}).get('data') or {}
        karakas = _request('POST', '/v1/kundli/chara-karakas', {'birth': birth, 'options': options}).get('data') or {}
        classical = _request('POST', '/v1/kundli/classical', {'birth': birth, 'options': options}).get('data') or {}
    else:
        dasha_raw = _request('POST', '/v1/dasha/vimshottari', {'birth': birth, 'options': options}).get('data') or {}
        current = _request('POST', '/v1/dasha/vimshottari/current', {'birth': birth, 'options': options}).get('data') or {}

    nav_sign = _sign_label(d9.get('lagna') or (data.get('divisional_lagnas') or {}).get('D9') or '')
    nav_lagna = None
    if lagna and lagna.get('longitude') is not None:
        nav_lagna = navamsa_point(float(lagna['longitude']), None)
        if nav_sign:
            nav_lagna['sign'] = nav_sign
        nav_lagna['house'] = 1
        nav_lagna['retrograde'] = False
        nav_sign = nav_lagna.get('sign') or nav_sign
    nav_planets = []
    d9_planets = d9.get('planets') if isinstance(d9.get('planets'), dict) else {}
    for planet in planets:
        sign = _sign_label(d9_planets.get(planet['name'].lower()) or '')
        house = None
        if nav_sign and sign:
            house = (SIGNS.index(sign) - SIGNS.index(nav_sign)) % 12 + 1
        point = {
            'name': planet['name'],
            'sign': sign,
            'degree': None,
            'house': None if time_unknown else house,
            'nakshatra': '',
            'pada': None,
            'retrograde': bool(planet.get('retrograde')),
            'longitude': None,
        }
        if planet.get('longitude') is not None:
            derived = navamsa_point(float(planet['longitude']), nav_sign or None)
            point['degree'] = derived.get('degree')
            point['nakshatra'] = derived.get('nakshatra') or ''
            point['pada'] = derived.get('pada')
            point['longitude'] = derived.get('longitude')
            if sign:
                point['sign'] = sign
        nav_planets.append(point)

    avastha_raw = classical.get('avastha') if isinstance(classical.get('avastha'), dict) else {}
    sun = next((item for item in planets if item['name'] == 'Sun'), None)
    sun_lon = float(sun['longitude']) if sun and sun.get('longitude') is not None else None
    planet_table = []
    avastha = []
    if lagna:
        planet_table.append({
            'planet': 'Lagna',
            'combust': False,
            'retrograde': False,
            'rashi': lagna.get('sign') or '',
            'longitude': lagna.get('longitude'),
            'nakshatra': lagna.get('nakshatra') or '',
            'pada': lagna.get('pada'),
            'relation': '',
        })
    for planet in planets:
        name = planet['name']
        raw = avastha_raw.get(name.lower()) or {}
        sign = planet.get('sign') or ''
        degree = float(planet.get('degree') or 0)
        combust = is_combust(name, float(planet.get('longitude') or 0), sun_lon, bool(planet.get('retrograde')))
        relation = _relation(raw.get('dignity') or '')
        planet_table.append({
            'planet': name,
            'combust': combust,
            'retrograde': bool(planet.get('retrograde')),
            'rashi': sign,
            'longitude': planet.get('longitude'),
            'nakshatra': planet.get('nakshatra') or '',
            'pada': planet.get('pada'),
            'relation': relation,
        })
        avastha.append({
            'planet': name,
            'jagrat': _short(raw.get('jagrat')) or jagrat(name, sign, degree),
            'baladi': _short(raw.get('baladi')) or baladi(sign, degree),
            'deeptadi': _short(raw.get('deeptadi')) or deeptadi(name, sign, degree, combust),
        })

    moon = next((item for item in planets if item['name'] == 'Moon'), {})
    periods = dasha_raw.get('periods') or []
    mahadasha = []
    for row in periods[:9]:
        start = str(row.get('start') or '')[:10]
        end = str(row.get('end') or '')[:10]
        years = _years(row.get('start'), row.get('end'))
        mahadasha.append({'lord': _planet_name(row.get('planet')), 'start': start, 'end': end, 'years': years})
    first = periods[0] if periods else {}
    dasha = {
        'birth_lord': _planet_name(first.get('planet')),
        'nakshatra': moon.get('nakshatra') or '',
        'balance_years': _years(first.get('start'), first.get('end')),
        'current_maha': _planet_name((current.get('mahadasha') or {}).get('planet')),
        'current_antar': _planet_name((current.get('antardasha') or {}).get('planet')),
        'mahadasha': mahadasha,
    }
    chara = {}
    for row in karakas.get('karakas') or []:
        role = ROLE_MAP.get(str(row.get('role') or '').lower())
        if role:
            chara[role] = _planet_name(row.get('planet'))
    sthira = {}
    for row in classical.get('sthira_karakas') or []:
        label = str(row.get('karaka') or '')
        role = label.split(' ', 1)[0]
        if role == 'Pitri':
            role = 'Putra'
        sthira[role] = _planet_name(row.get('planet'))
    karak = [{
        'karak': role,
        'sthir': sthira.get(role) or sthir,
        'chara': chara.get(role) or '',
    } for role, sthir in KARAK_ROWS]

    tz = meta.get('timezone_used') or {}
    return {
        'lagna': lagna,
        'planets': planets,
        'navamsa_lagna': nav_sign,
        'navamsa': {'lagna': nav_lagna, 'planets': nav_planets},
        'planet_table': planet_table,
        'dasha': dasha,
        'karak': karak,
        'avastha': avastha,
        'latitude': location.get('latitude'),
        'longitude': location.get('longitude'),
        'timezone_hours': _offset_hours(tz.get('utc_offset')),
        'timezone_name': tz.get('name') or location.get('timezone') or '',
        'resolved_place': location.get('label') or '',
        'place_id': location.get('place_id') or '',
    }


def fetch_natal_transits(dob: date, birth_time: str, time_unknown: bool, location: dict, at: str) -> dict:
    payload = _request('POST', '/v1/transits/natal', {
        'birth': _birth(dob, birth_time, time_unknown, location),
        'at': at,
        'options': {'ayanamsa': 'lahiri', 'node': 'true'},
    })
    data = payload.get('data') or {}
    rows = []
    for item in data.get('transits') or []:
        rows.append({
            'planet': _transit_planet(item.get('planet')),
            'sign': _sign_label(item.get('sign')),
            'house_from_moon': item.get('house_from_moon'),
            'natal_house': item.get('natal_house'),
            'retrograde': bool(item.get('retrograde')),
            'impact': item.get('impact') or '',
            'description': item.get('description') or '',
        })
    return {'at': data.get('at') or at, 'transits': rows}


def _transit_planet(value) -> str:
    key = str(value or '').strip().lower()
    if key.startswith('rahu'):
        return 'Rahu'
    if key.startswith('ketu'):
        return 'Ketu'
    return _planet_name(value)


def _birth(dob: date, birth_time: str, time_unknown: bool, location: dict) -> dict:
    birth = {'date': dob.isoformat(), 'timezone': 'auto'}
    if location.get('place_id'):
        birth['place'] = {'place_id': location['place_id']}
    else:
        birth['place'] = {'latitude': location['latitude'], 'longitude': location['longitude']}
    if time_unknown or not birth_time:
        birth['time_accuracy'] = 'unknown'
    else:
        birth['time'] = birth_time
        birth['time_accuracy'] = 'exact'
    return birth


def _request(method: str, path: str, body: dict | None = None) -> dict:
    cfg = settings()
    if not cfg.astrologics_api_key:
        raise AstrologicsError('AstroLogics is not configured.')
    last_error = None
    for attempt in range(3):
        request = Request(
            f'{cfg.astrologics_api_url.rstrip("/")}{path}',
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={
                'Authorization': f'Bearer {cfg.astrologics_api_key}',
                'Accept': 'application/json',
                'Content-Type': 'application/json',
            },
        )
        try:
            with urlopen(request, timeout=25) as response:
                payload = json.loads(response.read().decode())
            if not isinstance(payload, dict):
                raise AstrologicsError('AstroLogics returned an unexpected chart.')
            return payload
        except HTTPError as exc:
            detail = exc.read().decode('utf-8', 'replace')
            last_error = AstrologicsError(_error_message(exc.code, detail))
            if exc.code == 429 and attempt < 2:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise last_error from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise AstrologicsError('AstroLogics could not be reached.') from exc
    raise last_error or AstrologicsError('AstroLogics could not be reached.')


def _error_message(code: int, detail: str) -> str:
    try:
        payload = json.loads(detail)
        message = ((payload.get('error') or {}).get('message') or '').strip()
        if message:
            return message
    except json.JSONDecodeError:
        pass
    return f'AstroLogics returned {code}.'


def _lagna(raw: dict) -> dict | None:
    if not raw:
        return None
    sign = raw.get('sign_label') or _sign_label(raw.get('sign'))
    degree = raw.get('degree')
    longitude = None
    if sign in SIGNS and degree is not None:
        longitude = round(SIGNS.index(sign) * 30 + float(degree), 4)
    return {
        'sign': sign,
        'degree': None if degree is None else round(float(degree), 2),
        'house': 1,
        'nakshatra': raw.get('nakshatra_label') or _nakshatra(raw.get('nakshatra')),
        'pada': raw.get('pada'),
        'retrograde': False,
        'longitude': longitude,
    }


def _planet(raw: dict) -> dict:
    name = raw.get('label') or _planet_name(raw.get('id'))
    sign = _sign_label(raw.get('sign'))
    degree = raw.get('degree_in_sign', raw.get('degree'))
    return {
        'name': name,
        'sign': sign,
        'degree': None if degree is None else round(float(degree), 2),
        'house': raw.get('house'),
        'nakshatra': raw.get('nakshatra_label') or _nakshatra(raw.get('nakshatra')),
        'pada': raw.get('pada'),
        'retrograde': bool(raw.get('retrograde')),
        'longitude': None if raw.get('longitude') is None else round(float(raw['longitude']), 4),
    }


def _ordered(planets: list[dict]) -> list[dict]:
    by_name = {item.get('name'): item for item in planets}
    return [by_name[name] for name in PLANETS if name in by_name]


def _sign_label(value) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    titled = text[:1].upper() + text[1:].lower()
    return titled if titled in SIGNS else text


def _nakshatra(value) -> str:
    key = str(value or '').strip().lower()
    return NAKSHATRA_IDS.get(key) or str(value or '').replace('_', ' ').title()


def _planet_name(value) -> str:
    key = str(value or '').strip().lower()
    return PLANET_IDS.get(key) or str(value or '').title()


def _short(value) -> str:
    text = str(value or '').strip()
    return text.split(' ', 1)[0] if text else ''


def _relation(value: str) -> str:
    text = value.lower()
    if 'exalt' in text:
        return 'Exalted'
    if 'debil' in text:
        return 'Debilitated'
    if 'own' in text or 'mool' in text:
        return 'Own' if 'mool' not in text else 'Moolatrikona'
    if 'friend' in text:
        return 'Friend'
    if 'enemy' in text:
        return 'Enemy'
    if 'neutral' in text:
        return 'Neutral'
    return value


def _years(start, end) -> float:
    try:
        first = datetime.fromisoformat(str(start).replace('Z', '+00:00'))
        last = datetime.fromisoformat(str(end).replace('Z', '+00:00'))
    except ValueError:
        return 0
    return round((last - first).total_seconds() / (365.25 * 24 * 3600), 2)


def _offset_hours(value) -> float | None:
    text = str(value or '').strip()
    if not text:
        return None
    sign = -1 if text.startswith('-') else 1
    cleaned = text[1:] if text[:1] in '+-' else text
    if ':' not in cleaned:
        try:
            return sign * float(cleaned)
        except ValueError:
            return None
    hours, minutes = cleaned.split(':', 1)
    return round(sign * (int(hours) + int(minutes) / 60), 2)
