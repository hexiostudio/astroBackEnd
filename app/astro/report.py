"""Kundli tables derived from sidereal longitudes.

Navamsa, dignity, Vimshottari dasha, karakas, and avasthas are calculated
from the stored chart so an older saved Kundli still opens as a full report.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .signs import NAKSHATRAS, SIGNS, degree_in_sign, nakshatra_from_longitude, sign_from_longitude

LORDS = {
    'Aries': 'Mars',
    'Taurus': 'Venus',
    'Gemini': 'Mercury',
    'Cancer': 'Moon',
    'Leo': 'Sun',
    'Virgo': 'Mercury',
    'Libra': 'Venus',
    'Scorpio': 'Mars',
    'Sagittarius': 'Jupiter',
    'Capricorn': 'Saturn',
    'Aquarius': 'Saturn',
    'Pisces': 'Jupiter',
}

FRIENDS = {
    'Sun': {'Moon', 'Mars', 'Jupiter'},
    'Moon': {'Sun', 'Mercury'},
    'Mars': {'Sun', 'Moon', 'Jupiter'},
    'Mercury': {'Sun', 'Venus'},
    'Jupiter': {'Sun', 'Moon', 'Mars'},
    'Venus': {'Mercury', 'Saturn'},
    'Saturn': {'Mercury', 'Venus'},
    'Rahu': {'Mercury', 'Venus', 'Saturn'},
    'Ketu': {'Mars', 'Venus', 'Saturn'},
}

ENEMIES = {
    'Sun': {'Venus', 'Saturn'},
    'Moon': set(),
    'Mars': {'Mercury'},
    'Mercury': {'Moon'},
    'Jupiter': {'Mercury', 'Venus'},
    'Venus': {'Sun', 'Moon'},
    'Saturn': {'Sun', 'Moon', 'Mars'},
    'Rahu': {'Sun', 'Moon', 'Mars'},
    'Ketu': {'Sun', 'Moon'},
}

OWN = {
    'Sun': {'Leo'},
    'Moon': {'Cancer'},
    'Mars': {'Aries', 'Scorpio'},
    'Mercury': {'Gemini', 'Virgo'},
    'Jupiter': {'Sagittarius', 'Pisces'},
    'Venus': {'Taurus', 'Libra'},
    'Saturn': {'Capricorn', 'Aquarius'},
    'Rahu': {'Aquarius'},
    'Ketu': {'Scorpio'},
}

EXALT = {
    'Sun': ('Aries', 10),
    'Moon': ('Taurus', 3),
    'Mars': ('Capricorn', 28),
    'Mercury': ('Virgo', 15),
    'Jupiter': ('Cancer', 5),
    'Venus': ('Pisces', 27),
    'Saturn': ('Libra', 20),
    'Rahu': ('Taurus', 20),
    'Ketu': ('Scorpio', 20),
}

DEBIL = {
    'Sun': 'Libra',
    'Moon': 'Scorpio',
    'Mars': 'Cancer',
    'Mercury': 'Pisces',
    'Jupiter': 'Capricorn',
    'Venus': 'Virgo',
    'Saturn': 'Aries',
    'Rahu': 'Scorpio',
    'Ketu': 'Taurus',
}

MOOL = {
    'Sun': ('Leo', 0, 20),
    'Moon': ('Taurus', 4, 20),
    'Mars': ('Aries', 0, 12),
    'Mercury': ('Virgo', 16, 20),
    'Jupiter': ('Sagittarius', 0, 10),
    'Venus': ('Libra', 0, 15),
    'Saturn': ('Aquarius', 0, 20),
}

COMBUST_ORB = {
    'Moon': 12,
    'Mars': 17,
    'Mercury': 14,
    'Jupiter': 11,
    'Venus': 10,
    'Saturn': 15,
}

DASHA_LORDS = ('Ketu', 'Venus', 'Sun', 'Moon', 'Mars', 'Rahu', 'Jupiter', 'Saturn', 'Mercury')
DASHA_YEARS = {
    'Ketu': 7,
    'Venus': 20,
    'Sun': 6,
    'Moon': 10,
    'Mars': 7,
    'Rahu': 18,
    'Jupiter': 16,
    'Saturn': 19,
    'Mercury': 17,
}

CHARA_ORDER = ('Sun', 'Moon', 'Mars', 'Mercury', 'Jupiter', 'Venus', 'Saturn')
KARAK_ROWS = (
    ('Atma', 'Sun'),
    ('Amatya', 'Mercury'),
    ('Bhratri', 'Mars'),
    ('Matri', 'Moon'),
    ('Putra', 'Jupiter'),
    ('Gnati', 'Mars'),
    ('Dara', 'Venus'),
)

YEAR_DAYS = 365.25


def _norm(lon: float) -> float:
    return lon % 360


def _sep(a: float, b: float) -> float:
    gap = abs(_norm(a) - _norm(b))
    return min(gap, 360 - gap)


def sign_index(name: str) -> int:
    try:
        return SIGNS.index(name)
    except ValueError:
        return 0


def navamsa_sign(lon: float) -> str:
    return SIGNS[int(_norm(lon) * 9 / 30) % 12]


def navamsa_point(lon: float, lagna_sign: str | None) -> dict:
    sign = navamsa_sign(lon)
    house = None
    if lagna_sign:
        house = (sign_index(sign) - sign_index(lagna_sign)) % 12 + 1
    nak, pada = nakshatra_from_longitude(lon)
    return {
        'sign': sign,
        'degree': degree_in_sign(lon),
        'house': house,
        'nakshatra': nak,
        'pada': pada,
        'longitude': round(_norm(lon), 4),
    }


def relation_to_sign(planet: str, sign: str) -> str:
    lord = LORDS.get(sign, '')
    if not lord:
        return ''
    if planet == lord or sign in OWN.get(planet, set()):
        return 'Own'
    if lord in FRIENDS.get(planet, set()):
        return 'Friend'
    if lord in ENEMIES.get(planet, set()):
        return 'Enemy'
    return 'Neutral'


def is_exalted(planet: str, sign: str) -> bool:
    return EXALT.get(planet, ('', 0))[0] == sign


def is_debilitated(planet: str, sign: str) -> bool:
    return DEBIL.get(planet) == sign


def is_own(planet: str, sign: str) -> bool:
    return sign in OWN.get(planet, set())


def is_mool(planet: str, sign: str, degree: float) -> bool:
    row = MOOL.get(planet)
    if not row:
        return False
    return sign == row[0] and row[1] <= degree < row[2]


def is_combust(planet: str, lon: float, sun_lon: float | None, retrograde: bool) -> bool:
    if planet in {'Sun', 'Rahu', 'Ketu'} or sun_lon is None:
        return False
    orb = COMBUST_ORB.get(planet)
    if orb is None:
        return False
    if planet == 'Mercury' and retrograde:
        orb = 12
    if planet == 'Venus' and retrograde:
        orb = 8
    return _sep(lon, sun_lon) <= orb


def baladi(sign: str, degree: float) -> str:
    odd = sign_index(sign) % 2 == 0
    slot = min(int(degree // 6), 4)
    names = ('Bala', 'Kumara', 'Yuva', 'Vriddha', 'Mrita')
    if odd:
        return names[slot]
    return names[4 - slot]


def jagrat(planet: str, sign: str, degree: float) -> str:
    if is_exalted(planet, sign) or is_own(planet, sign) or is_mool(planet, sign, degree):
        return 'Jagrat'
    if is_debilitated(planet, sign) or relation_to_sign(planet, sign) == 'Enemy':
        return 'Sushupti'
    return 'Swapna'


def deeptadi(planet: str, sign: str, degree: float, combust: bool) -> str:
    if is_debilitated(planet, sign):
        return 'Kopa'
    if combust:
        return 'Vikala'
    if is_exalted(planet, sign):
        return 'Deepta'
    if is_own(planet, sign) or is_mool(planet, sign, degree):
        return 'Swastha'
    rel = relation_to_sign(planet, sign)
    if rel == 'Friend':
        return 'Mudita'
    if rel == 'Neutral':
        return 'Shanta'
    if rel == 'Enemy':
        return 'Dukhita'
    return 'Deena'


def _add_years(start: datetime, years: float) -> datetime:
    return start + timedelta(days=years * YEAR_DAYS)


def vimshottari(moon_lon: float, birth: datetime, today: date | None = None) -> dict:
    span = 360 / 27
    nak_index = int(_norm(moon_lon) / span)
    lord = DASHA_LORDS[nak_index % 9]
    elapsed = (_norm(moon_lon) % span) / span
    balance = (1 - elapsed) * DASHA_YEARS[lord]
    start_index = DASHA_LORDS.index(lord)
    cursor = birth
    periods = []
    first = True
    for step in range(9):
        maha = DASHA_LORDS[(start_index + step) % 9]
        years = balance if first else DASHA_YEARS[maha]
        first = False
        end = _add_years(cursor, years)
        periods.append({
            'lord': maha,
            'start': cursor.date().isoformat(),
            'end': end.date().isoformat(),
            'years': round(years, 2),
        })
        cursor = end
    # Continue the cycle so the running dasha is always inside the list.
    while cursor.date() < (today or date.today()) + timedelta(days=1) and len(periods) < 18:
        maha = DASHA_LORDS[(start_index + len(periods)) % 9]
        years = DASHA_YEARS[maha]
        end = _add_years(cursor, years)
        periods.append({
            'lord': maha,
            'start': cursor.date().isoformat(),
            'end': end.date().isoformat(),
            'years': round(years, 2),
        })
        cursor = end
    now = today or date.today()
    current_maha = next((row for row in periods if row['start'] <= now.isoformat() < row['end']), periods[-1])
    antar = _antardasha(current_maha, now)
    return {
        'birth_lord': lord,
        'nakshatra': NAKSHATRAS[nak_index],
        'balance_years': round(balance, 2),
        'current_maha': current_maha['lord'],
        'current_antar': antar,
        'mahadasha': periods,
    }


def _antardasha(maha: dict, today: date) -> str:
    start = datetime.fromisoformat(maha['start'])
    lord = maha['lord']
    years = float(maha['years'])
    index = DASHA_LORDS.index(lord)
    cursor = start
    for step in range(9):
        antar = DASHA_LORDS[(index + step) % 9]
        length = years * DASHA_YEARS[antar] / 120
        end = _add_years(cursor, length)
        if cursor.date() <= today < end.date() or step == 8:
            return antar
        cursor = end
    return lord


def chara_karakas(planets: list[dict]) -> dict[str, str]:
    ranked = []
    for planet in planets:
        name = planet.get('name') or ''
        if name not in CHARA_ORDER:
            continue
        ranked.append((float(planet.get('degree') or 0), -CHARA_ORDER.index(name), name))
    ranked.sort(reverse=True)
    names = [row[2] for row in ranked]
    roles = [row[0] for row in KARAK_ROWS]
    return {roles[index]: names[index] for index in range(min(len(roles), len(names)))}


def build_report(chart: dict, *, dob: date | None, birth_time: str, time_unknown: bool) -> dict:
    planets = list(chart.get('planets') or [])
    lagna = chart.get('lagna') if isinstance(chart.get('lagna'), dict) else None
    sun = next((item for item in planets if item.get('name') == 'Sun'), None)
    sun_lon = float(sun['longitude']) if sun and sun.get('longitude') is not None else None
    lagna_lon = float(lagna['longitude']) if lagna and lagna.get('longitude') is not None else None
    nav_lagna_sign = navamsa_sign(lagna_lon) if lagna_lon is not None else None
    navamsa_lagna = navamsa_point(lagna_lon, nav_lagna_sign) if lagna_lon is not None else None
    if navamsa_lagna:
        navamsa_lagna['house'] = 1
        navamsa_lagna['retrograde'] = False
    navamsa_planets = []
    planet_table = []
    avastha = []
    if lagna and lagna.get('sign'):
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
        name = planet.get('name') or ''
        lon = float(planet.get('longitude') or 0)
        sign = planet.get('sign') or sign_from_longitude(lon)
        degree = float(planet.get('degree') if planet.get('degree') is not None else degree_in_sign(lon))
        retro = bool(planet.get('retrograde'))
        combust = is_combust(name, lon, sun_lon, retro)
        nav = navamsa_point(lon, nav_lagna_sign)
        nav['name'] = name
        nav['retrograde'] = retro
        navamsa_planets.append(nav)
        planet_table.append({
            'planet': name,
            'combust': combust,
            'retrograde': retro,
            'rashi': sign,
            'longitude': round(lon, 4),
            'nakshatra': planet.get('nakshatra') or '',
            'pada': planet.get('pada'),
            'relation': relation_to_sign(name, sign),
        })
        avastha.append({
            'planet': name,
            'jagrat': jagrat(name, sign, degree),
            'baladi': baladi(sign, degree),
            'deeptadi': deeptadi(name, sign, degree, combust),
        })
    moon = next((item for item in planets if item.get('name') == 'Moon'), None)
    dasha = None
    if dob and moon and moon.get('longitude') is not None:
        hour, minute = 12, 0
        if birth_time and not time_unknown and ':' in birth_time:
            hour, minute = (int(part) for part in birth_time.split(':')[:2])
        birth = datetime(dob.year, dob.month, dob.day, hour, minute)
        dasha = vimshottari(float(moon['longitude']), birth)
    chara = chara_karakas(planets)
    karak = [{'karak': role, 'sthir': sthir, 'chara': chara.get(role, '')} for role, sthir in KARAK_ROWS]
    return {
        'navamsa': {'lagna': navamsa_lagna, 'planets': navamsa_planets},
        'navamsa_lagna': nav_lagna_sign or chart.get('navamsa_lagna') or '',
        'planet_table': planet_table,
        'dasha': dasha,
        'karak': karak,
        'avastha': avastha,
    }
