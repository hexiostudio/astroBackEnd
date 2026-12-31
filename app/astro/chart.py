"""Local sidereal birth chart.

This is an approximate Lahiri chart for chat context. Unknown birth time
omits lagna instead of inventing noon.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

from .report import build_report, navamsa_sign
from .signs import degree_in_sign, nakshatra_from_longitude, sign_from_longitude

INDIA_CITIES = {
    'mumbai': (19.0760, 72.8777),
    'delhi': (28.6139, 77.2090),
    'new delhi': (28.6139, 77.2090),
    'pune': (18.5204, 73.8567),
    'ahmedabad': (23.0225, 72.5714),
    'jaipur': (26.9124, 75.7873),
    'bangalore': (12.9716, 77.5946),
    'bengaluru': (12.9716, 77.5946),
    'kolkata': (22.5726, 88.3639),
    'noida': (28.5355, 77.3910),
    'chennai': (13.0827, 80.2707),
    'hyderabad': (17.3850, 78.4867),
    'lucknow': (26.8467, 80.9462),
    'indore': (22.7196, 75.8577),
    'surat': (21.1702, 72.8311),
    'chandigarh': (30.7333, 76.7794),
}

PLANETS = ('Sun', 'Moon', 'Mars', 'Mercury', 'Jupiter', 'Venus', 'Saturn', 'Rahu', 'Ketu')


def coords_for_place(place: str) -> tuple[float, float, float]:
    key = place.strip().lower()
    if key in INDIA_CITIES:
        lat, lon = INDIA_CITIES[key]
        return lat, lon, 5.5
    return 28.6139, 77.2090, 5.5


def lahiri_ayanamsa(year: int) -> float:
    return 23.853 + (year - 2000) * 0.01396


def julian_day(dt: datetime) -> float:
    utc = dt.astimezone(timezone.utc)
    year, month = utc.year, utc.month
    day = utc.day + (utc.hour + utc.minute / 60 + utc.second / 3600) / 24
    if month <= 2:
        year -= 1
        month += 12
    a = year // 100
    b = 2 - a + a // 4
    return int(365.25 * (year + 4716)) + int(30.6001 * (month + 1)) + day + b - 1524.5


def _norm(lon: float) -> float:
    return lon % 360


def sun_longitude(jd: float) -> float:
    t = (jd - 2451545.0) / 36525
    mean = _norm(280.46646 + 36000.76983 * t)
    anomaly = math.radians(_norm(357.52911 + 35999.05029 * t))
    center = 1.914602 * math.sin(anomaly) + 0.019993 * math.sin(2 * anomaly)
    return _norm(mean + center)


def moon_longitude(jd: float) -> float:
    t = (jd - 2451545.0) / 36525
    mean = _norm(218.316 + 481267.881 * t)
    anomaly = math.radians(_norm(134.963 + 477198.867 * t))
    elong = math.radians(_norm(297.850 + 445267.111 * t))
    return _norm(mean + 6.289 * math.sin(anomaly) - 1.274 * math.sin(2 * elong - anomaly))


def _mean_planet(jd: float, epoch_lon: float, daily: float) -> float:
    return _norm(epoch_lon + daily * (jd - 2451545.0))


def planet_longitudes(jd: float) -> dict[str, float]:
    sun = sun_longitude(jd)
    moon = moon_longitude(jd)
    rahu = _mean_planet(jd, 125.0445, -0.05295)
    return {
        'Sun': sun,
        'Moon': moon,
        'Mars': _mean_planet(jd, 355.453, 0.52403),
        'Mercury': _mean_planet(jd, 252.251, 4.09233),
        'Jupiter': _mean_planet(jd, 34.351, 0.08309),
        'Venus': _mean_planet(jd, 181.979, 1.60213),
        'Saturn': _mean_planet(jd, 50.077, 0.03346),
        'Rahu': rahu,
        'Ketu': _norm(rahu + 180),
    }


def ascendant(jd: float, lat: float, lon: float) -> float:
    t = (jd - 2451545.0) / 36525
    gmst = _norm(280.46061837 + 360.98564736629 * (jd - 2451545.0) + 0.000387933 * t * t)
    lst = math.radians(_norm(gmst + lon))
    eps = math.radians(23.439291 - 0.0130042 * t)
    phi = math.radians(lat)
    y = -math.cos(lst)
    x = math.sin(lst) * math.cos(eps) + math.tan(phi) * math.sin(eps)
    return _norm(math.degrees(math.atan2(y, x)) + 180)


def _point(lon: float, house: int | None) -> dict:
    nak, pada = nakshatra_from_longitude(lon)
    return {
        'sign': sign_from_longitude(lon),
        'degree': degree_in_sign(lon),
        'house': house,
        'nakshatra': nak,
        'pada': pada,
        'retrograde': False,
        'longitude': round(lon, 4),
    }


def build_chart(dob: date, place: str, birth_time: str, time_unknown: bool) -> dict:
    lat, lon, tz = coords_for_place(place)
    if time_unknown or not birth_time:
        local = datetime(dob.year, dob.month, dob.day, 12, 0, tzinfo=timezone(timedelta(hours=tz)))
    else:
        hour, minute = (int(part) for part in birth_time.split(':'))
        local = datetime(dob.year, dob.month, dob.day, hour, minute, tzinfo=timezone(timedelta(hours=tz)))
    jd = julian_day(local)
    ayan = lahiri_ayanamsa(dob.year)
    tropical = planet_longitudes(jd)
    sidereal = {name: _norm(value - ayan) for name, value in tropical.items()}
    lagna = None
    lagna_lon = None
    if not time_unknown and birth_time:
        lagna_lon = _norm(ascendant(jd, lat, lon) - ayan)
        lagna = _point(lagna_lon, 1)
    later = {name: _norm(value - ayan) for name, value in planet_longitudes(jd + 1).items()}
    planets = []
    for name in PLANETS:
        house = None
        if lagna_lon is not None:
            house = int((_norm(sidereal[name] - lagna_lon)) // 30) + 1
        point = _point(sidereal[name], house)
        point['name'] = name
        motion = (later[name] - sidereal[name] + 180) % 360 - 180
        point['retrograde'] = motion < 0
        planets.append(point)
    navamsa = navamsa_sign(lagna_lon) if lagna_lon is not None else ''
    return {
        'lagna': lagna,
        'planets': planets,
        'navamsa_lagna': navamsa,
        'latitude': lat,
        'longitude': lon,
        'timezone_hours': tz,
        'ayanamsa': round(ayan, 4),
        'approximate': True,
    }


def kundali_summary(chart: dict, *, dob: date, place: str, birth_time: str, time_unknown: bool) -> str:
    planets = {item['name']: item for item in chart.get('planets') or []}
    moon = planets.get('Moon') or {}
    sun = planets.get('Sun') or {}
    lagna = chart.get('lagna') or {}
    where = chart.get('resolved_place') or place
    coords = ''
    if chart.get('latitude') is not None and chart.get('longitude') is not None:
        tz = chart.get('timezone_hours')
        tz_bit = f', timezone {tz}' if tz is not None else ''
        coords = f' ({chart["latitude"]}, {chart["longitude"]}{tz_bit})'
    lines = [
        f'Birth: {dob.isoformat()} at {where}{coords}.',
        f'Sun sign (sidereal): {sun.get("sign", "")}.',
        f'Moon sign: {moon.get("sign", "")}, nakshatra {moon.get("nakshatra", "")}.',
    ]
    if time_unknown or not birth_time:
        lines.append('Birth time is unknown, so lagna and houses are omitted. The reading is approximate.')
    elif lagna:
        lines.append(f'Lagna: {lagna.get("sign", "")} {lagna.get("degree", "")} deg.')
    if chart.get('navamsa_lagna'):
        lines.append(f'Navamsa lagna: {chart["navamsa_lagna"]}.')
    lines.append('This chart is for reflection, not a guaranteed outcome.')
    return ' '.join(lines)


def chat_chart_context(chart: dict) -> str:
    """Calculated graha, rashi, and house lines for chat. Uses stored houses only."""
    if chart.get('status') != 'ready':
        return ''
    lines = []
    if chart.get('summary'):
        lines.append(chart['summary'])
    if chart.get('time_unknown') or not chart.get('birth_time'):
        lines.append('Birth time is unknown. Do not invent lagna or houses.')
    lagna = chart.get('lagna') or {}
    if lagna.get('sign'):
        degree = lagna.get('degree')
        degree_bit = f' {degree} deg' if degree is not None else ''
        lines.append(f'Lagna: {lagna.get("sign")}{degree_bit}, house 1.')
    for planet in chart.get('planets') or []:
        name = planet.get('name') or ''
        if not name:
            continue
        bits = [planet.get('sign') or 'sign unknown']
        if planet.get('house') is not None:
            bits.append(f'house {planet["house"]}')
        if planet.get('degree') is not None:
            bits.append(f'{planet["degree"]} deg')
        if planet.get('nakshatra'):
            pada = planet.get('pada')
            nak = f'{planet["nakshatra"]} pada {pada}' if pada is not None else planet['nakshatra']
            bits.append(nak)
        if planet.get('retrograde'):
            bits.append('retrograde')
        lines.append(f'{name}: {", ".join(bits)}.')
    navamsa = chart.get('navamsa') or {}
    nav_lagna = navamsa.get('lagna') or {}
    if nav_lagna.get('sign'):
        lines.append(f'Navamsa lagna: {nav_lagna.get("sign")}, house 1.')
        for planet in navamsa.get('planets') or []:
            name = planet.get('name') or ''
            if not name or not planet.get('sign'):
                continue
            house_bit = f', house {planet["house"]}' if planet.get('house') is not None else ''
            lines.append(f'Navamsa {name}: {planet.get("sign")}{house_bit}.')
    elif chart.get('navamsa_lagna'):
        lines.append(f'Navamsa lagna: {chart["navamsa_lagna"]}.')
    dasha = chart.get('dasha') or {}
    if dasha.get('current_maha'):
        antar = dasha.get('current_antar') or ''
        lines.append(f'Current dasha: {dasha["current_maha"]}' + (f' / {antar}' if antar else '') + '.')
    lines.append('These graha placements and houses are calculated. Do not invent a rashi, house, or degree.')
    return '\n'.join(lines)


def _public_point(point: dict | None) -> dict | None:
    if not isinstance(point, dict) or not point.get('sign'):
        return None
    return {
        'sign': point.get('sign') or '',
        'degree': point.get('degree'),
        'house': point.get('house'),
        'nakshatra': point.get('nakshatra') or '',
        'pada': point.get('pada'),
        'retrograde': bool(point.get('retrograde')),
        'longitude': point.get('longitude'),
    }


def chart_payload(row, dob=None) -> dict:
    empty_report = {
        'navamsa': {'lagna': None, 'planets': []},
        'planet_table': [],
        'dasha': None,
        'karak': [],
        'avastha': [],
    }
    location = {
        'latitude': None,
        'longitude': None,
        'timezone_hours': None,
        'timezone_name': '',
        'resolved_place': '',
    }
    if row is None:
        return {
            'status': 'missing', 'provider': '', 'place': '', 'birth_time': '', 'time_unknown': False,
            'error': '', 'summary': '', 'lagna': None, 'planets': [], 'navamsa_lagna': '',
            **location,
            **empty_report,
        }
    chart = row.chart if isinstance(row.chart, dict) else {}
    stored_provider = row.provider in {'navamsha', 'astrologics'} and bool(chart.get('planets'))
    if row.status == 'ready' and dob and row.place and not stored_provider:
        chart = build_chart(dob, row.place, row.birth_time or '', bool(row.time_unknown))
    planets = []
    for planet in chart.get('planets') or []:
        public = _public_point(planet) or {}
        public['name'] = planet.get('name') or ''
        planets.append(public)
    public_lagna = _public_point(chart.get('lagna') if isinstance(chart.get('lagna'), dict) else None)
    report = empty_report
    navamsa_lagna = chart.get('navamsa_lagna') or ''
    if stored_provider and chart.get('planet_table'):
        report = {
            'navamsa': _public_navamsa(chart.get('navamsa')),
            'planet_table': chart.get('planet_table') or [],
            'dasha': chart.get('dasha'),
            'karak': chart.get('karak') or [],
            'avastha': chart.get('avastha') or [],
        }
        navamsa_lagna = ((chart.get('navamsa') or {}).get('lagna') or {}).get('sign') or navamsa_lagna
    elif row.status == 'ready' and planets:
        report = build_report(chart, dob=dob, birth_time=row.birth_time or '', time_unknown=bool(row.time_unknown))
        navamsa_lagna = report.get('navamsa_lagna') or navamsa_lagna
    return {
        'status': row.status,
        'provider': row.provider or '',
        'place': row.place or '',
        'birth_time': row.birth_time or '',
        'time_unknown': bool(row.time_unknown),
        'error': row.error or '',
        'summary': row.summary or '',
        'lagna': public_lagna,
        'planets': planets,
        'navamsa_lagna': navamsa_lagna,
        'latitude': chart.get('latitude'),
        'longitude': chart.get('longitude'),
        'timezone_hours': chart.get('timezone_hours'),
        'timezone_name': chart.get('timezone_name') or '',
        'resolved_place': chart.get('resolved_place') or row.place or '',
        'navamsa': report.get('navamsa') or empty_report['navamsa'],
        'planet_table': report.get('planet_table') or [],
        'dasha': report.get('dasha'),
        'karak': report.get('karak') or [],
        'avastha': report.get('avastha') or [],
    }


def _public_navamsa(raw) -> dict:
    data = raw if isinstance(raw, dict) else {}
    planets = []
    for planet in data.get('planets') or []:
        public = _public_point(planet) or {}
        public['name'] = planet.get('name') or ''
        planets.append(public)
    return {
        'lagna': _public_point(data.get('lagna') if isinstance(data.get('lagna'), dict) else None),
        'planets': planets,
    }
