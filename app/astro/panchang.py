from datetime import date, datetime, timedelta, timezone

from .chart import julian_day, lahiri_ayanamsa, moon_longitude, sun_longitude
from .signs import nakshatra_from_longitude, sign_from_longitude

TITHIS = [
    'Pratipada', 'Dwitiya', 'Tritiya', 'Chaturthi', 'Panchami', 'Shashthi', 'Saptami',
    'Ashtami', 'Navami', 'Dashami', 'Ekadashi', 'Dwadashi', 'Trayodashi', 'Chaturdashi', 'Purnima',
    'Pratipada', 'Dwitiya', 'Tritiya', 'Chaturthi', 'Panchami', 'Shashthi', 'Saptami',
    'Ashtami', 'Navami', 'Dashami', 'Ekadashi', 'Dwadashi', 'Trayodashi', 'Chaturdashi', 'Amavasya',
]
YOGAS = [
    'Vishkumbha', 'Priti', 'Ayushman', 'Saubhagya', 'Shobhana', 'Atiganda', 'Sukarma',
    'Dhriti', 'Shula', 'Ganda', 'Vriddhi', 'Dhruva', 'Vyaghata', 'Harshana', 'Vajra',
    'Siddhi', 'Vyatipata', 'Variyana', 'Parigha', 'Shiva', 'Siddha', 'Sadhya',
    'Shubha', 'Shukla', 'Brahma', 'Indra', 'Vaidhriti',
]
KARANAS = ['Bava', 'Balava', 'Kaulava', 'Taitila', 'Gara', 'Vanija', 'Vishti']
VARAS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']


def today_panchang(when: date | None = None, tz_hours: float = 5.5) -> dict:
    day = when or datetime.now(timezone(timedelta(hours=tz_hours))).date()
    local = datetime(day.year, day.month, day.day, 6, 0, tzinfo=timezone(timedelta(hours=tz_hours)))
    jd = julian_day(local)
    ayan = lahiri_ayanamsa(day.year)
    sun = (sun_longitude(jd) - ayan) % 360
    moon = (moon_longitude(jd) - ayan) % 360
    elong = (moon - sun) % 360
    tithi_index = int(elong / 12)
    yoga_index = int(((sun + moon) % 360) / (360 / 27))
    karana_index = int(elong / 6) % 7
    nak, pada = nakshatra_from_longitude(moon)
    paksha = 'Shukla' if tithi_index < 15 else 'Krishna'
    return {
        'date': day.isoformat(),
        'vara': VARAS[(day.weekday() + 1) % 7],
        'tithi': TITHIS[tithi_index],
        'paksha': paksha,
        'nakshatra': nak,
        'pada': pada,
        'yoga': YOGAS[yoga_index],
        'karana': KARANAS[karana_index],
        'sun_sign': sign_from_longitude(sun),
        'moon_sign': sign_from_longitude(moon),
        'approximate': True,
    }
