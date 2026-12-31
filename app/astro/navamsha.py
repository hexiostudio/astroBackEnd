"""Navamsha Vedic Astro API client.

Charts are requested with latitude, longitude, and timezone hours, matching
https://api.navamsha.in/docs.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..config import settings
from .report import KARAK_ROWS, deeptadi, jagrat, navamsa_point

PLANETS = ('Sun', 'Moon', 'Mars', 'Mercury', 'Jupiter', 'Venus', 'Saturn', 'Rahu', 'Ketu')
CHARA_KEYS = {
    'Atma': 'Atmakaraka',
    'Amatya': 'Amatyakaraka',
    'Bhratri': 'Bhratrikaraka',
    'Matri': 'Matrikaraka',
    'Putra': 'Putrakaraka',
    'Gnati': 'Gnatikaraka',
    'Dara': 'Darakaraka',
}
DIGNITY = {
    'UCCHA': 'Exalted',
    'NEECHA': 'Debilitated',
    'SWA': 'Own',
    'SWAKSHETRA': 'Own',
    'MOOLTRIKONA': 'Moolatrikona',
    'MITRA': 'Friend',
    'SAMA': 'Neutral',
    'SHATRU': 'Enemy',
}


class NavamshaError(Exception):
    pass


def _post(path: str, body: dict) -> dict:
    cfg = settings()
    if not cfg.navamsha_api_key:
        raise NavamshaError('Navamsha is not configured.')
    request = Request(
        f'{cfg.navamsha_api_url.rstrip("/")}{path}',
        data=json.dumps(body).encode(),
        method='POST',
        headers={
            'X-API-Key': cfg.navamsha_api_key,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        },
    )
    try:
        with urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode())
    except HTTPError as exc:
        raise NavamshaError(f'Navamsha returned {exc.code}.') from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise NavamshaError('Navamsha could not be reached.') from exc
    output = payload.get('output') if isinstance(payload, dict) else None
    if not isinstance(output, dict):
        raise NavamshaError('Navamsha returned an unexpected chart.')
    return output


def _retro(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {'true', '1', 'yes'}


def _point(raw: dict, name: str = '') -> dict:
    point = {
        'sign': raw.get('zodiac_sign_name') or raw.get('sign') or '',
        'degree': _round(raw.get('normDegree', raw.get('degree'))),
        'house': raw.get('house_number', raw.get('house')),
        'nakshatra': raw.get('nakshatra_name') or '',
        'pada': raw.get('nakshatra_pada'),
        'retrograde': _retro(raw.get('isRetro', raw.get('retrograde'))),
        'longitude': _round(raw.get('fullDegree', raw.get('longitude')), 4),
    }
    if name:
        point['name'] = name
    return point


def _round(value, digits: int = 2):
    if value is None or value == '':
        return None
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return None


def build_navamsha_chart(dob: date, birth_time: str, time_unknown: bool, location: dict) -> dict:
    hour, minute = 12, 0
    if birth_time and not time_unknown:
        hour, minute = (int(part) for part in birth_time.split(':')[:2])
    body = {
        'year': dob.year,
        'month': dob.month,
        'date': dob.day,
        'hours': hour,
        'minutes': minute,
        'seconds': 0,
        'latitude': location['latitude'],
        'longitude': location['longitude'],
        'timezone': location['timezone_hours'],
        'settings': {
            'ayanamsha': 'lahiri',
            'observation_point': 'topocentric',
            'node_type': 'mean',
            'language': 'en',
        },
    }
    paths = {
        'basic': '/api/v1/kundali/basic',
        'd9': '/api/v1/divisional/d9',
        'dasha': '/api/v1/dasha/vimshottari',
        'current': '/api/v1/dasha/current',
        'karakas': '/api/v1/jaimini/karakas',
        'combustion': '/api/v1/chart/combustion',
        'baladi': '/api/v1/chart/baladi-avastha',
        'relationships': '/api/v1/chart/relationships',
    }
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {name: pool.submit(_post, path, body) for name, path in paths.items()}
        data = {name: future.result() for name, future in futures.items()}

    basic = data['basic']
    asc = basic.get('ascendant') or {}
    lagna = None if time_unknown else _point(asc)
    planets = []
    for name in PLANETS:
        raw = (basic.get('planets') or {}).get(name) or {}
        point = _point(raw, name)
        if time_unknown:
            point['house'] = None
        planets.append(point)

    d9 = data['d9'].get('placements') or {}
    nav_lagna = None
    nav_sign = data['d9'].get('reference_sign') or ''
    if not time_unknown and lagna and lagna.get('longitude') is not None:
        nav_lagna = navamsa_point(float(lagna['longitude']), None)
        if nav_sign:
            nav_lagna['sign'] = nav_sign
        nav_lagna['house'] = 1
        nav_lagna['retrograde'] = False
        nav_sign = nav_lagna.get('sign') or nav_sign
    nav_planets = []
    for name in PLANETS:
        raw = d9.get(name) or {}
        natal = raw.get('longitude')
        point = navamsa_point(float(natal), nav_sign or None) if natal is not None else {}
        nav_planets.append({
            'name': name,
            'sign': raw.get('sign') or point.get('sign') or '',
            'degree': point.get('degree'),
            'house': None if time_unknown else raw.get('house'),
            'nakshatra': point.get('nakshatra') or '',
            'pada': point.get('pada'),
            'retrograde': False,
            'longitude': point.get('longitude', _round(natal, 4)),
        })

    dignity = {
        row.get('planet'): DIGNITY.get(str(row.get('dignity') or '').upper(), str(row.get('dignity') or '').title())
        for row in (data['relationships'].get('dignities') or [])
        if isinstance(row, dict)
    }
    combust = data['combustion']
    baladi = data['baladi']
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
        is_combust = bool((combust.get(name) or {}).get('is_combust'))
        relation = dignity.get(name, '')
        planet_table.append({
            'planet': name,
            'combust': is_combust,
            'retrograde': bool(planet.get('retrograde')),
            'rashi': planet.get('sign') or '',
            'longitude': planet.get('longitude'),
            'nakshatra': planet.get('nakshatra') or '',
            'pada': planet.get('pada'),
            'relation': relation,
        })
        sign = planet.get('sign') or ''
        degree = float(planet.get('degree') or 0)
        avastha.append({
            'planet': name,
            'jagrat': jagrat(name, sign, degree),
            'baladi': (baladi.get(name) or {}).get('avastha') or '',
            'deeptadi': deeptadi(name, sign, degree, is_combust),
        })

    dasha_raw = data['dasha']
    current = data['current']
    moon = next((item for item in planets if item['name'] == 'Moon'), {})
    mahadasha = []
    for row in dasha_raw.get('mahadashas') or []:
        start = str(row.get('start') or '')[:10]
        end = str(row.get('end') or '')[:10]
        years = round(float(row.get('duration_days') or 0) / 365.25, 2)
        mahadasha.append({'lord': row.get('lord') or '', 'start': start, 'end': end, 'years': years})
    balance = dasha_raw.get('balance') or {}
    dasha = {
        'birth_lord': balance.get('lord') or '',
        'nakshatra': moon.get('nakshatra') or '',
        'balance_years': round(float(balance.get('balance_years') or 0), 2),
        'current_maha': ((current.get('mahadasha') or {}).get('lord') or ''),
        'current_antar': ((current.get('antardasha') or {}).get('lord') or ''),
        'mahadasha': mahadasha,
    }
    chara = data['karakas'].get('karakas') or {}
    karak = []
    for role, sthir in KARAK_ROWS:
        chosen = chara.get(CHARA_KEYS[role]) or {}
        karak.append({'karak': role, 'sthir': sthir, 'chara': chosen.get('planet') or ''})

    return {
        'lagna': lagna,
        'planets': planets,
        'navamsa_lagna': (nav_lagna or {}).get('sign') or nav_sign,
        'navamsa': {'lagna': nav_lagna, 'planets': nav_planets},
        'planet_table': planet_table,
        'dasha': dasha,
        'karak': karak,
        'avastha': avastha,
        'latitude': location['latitude'],
        'longitude': location['longitude'],
        'timezone_hours': location['timezone_hours'],
        'timezone_name': location.get('timezone') or '',
        'resolved_place': location.get('label') or '',
    }
