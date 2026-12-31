SIGNS = [
    'Aries', 'Taurus', 'Gemini', 'Cancer', 'Leo', 'Virgo',
    'Libra', 'Scorpio', 'Sagittarius', 'Capricorn', 'Aquarius', 'Pisces',
]

NAKSHATRAS = [
    'Ashwini', 'Bharani', 'Krittika', 'Rohini', 'Mrigashira', 'Ardra',
    'Punarvasu', 'Pushya', 'Ashlesha', 'Magha', 'Purva Phalguni', 'Uttara Phalguni',
    'Hasta', 'Chitra', 'Swati', 'Vishakha', 'Anuradha', 'Jyeshtha',
    'Mula', 'Purva Ashadha', 'Uttara Ashadha', 'Shravana', 'Dhanishta', 'Shatabhisha',
    'Purva Bhadrapada', 'Uttara Bhadrapada', 'Revati',
]

# Tropical western cuts; Vedic sun sign uses sidereal longitude instead.
WESTERN_CUTS = [
    (1, 20, 9), (2, 19, 10), (3, 21, 11), (4, 20, 0), (5, 21, 1), (6, 21, 2),
    (7, 23, 3), (8, 23, 4), (9, 23, 5), (10, 23, 6), (11, 22, 7), (12, 22, 8),
]


def sign_from_longitude(lon: float) -> str:
    return SIGNS[int(lon % 360) // 30]


def degree_in_sign(lon: float) -> float:
    return round(lon % 30, 2)


def nakshatra_from_longitude(lon: float) -> tuple[str, int]:
    span = 360 / 27
    index = int((lon % 360) / span)
    pada = int(((lon % span) / (span / 4))) + 1
    return NAKSHATRAS[index], min(pada, 4)


def sign_from_date(iso_date: str) -> str:
    year, month, day = (int(part) for part in iso_date.split('-'))
    del year
    row = WESTERN_CUTS[month - 1]
    index = row[2] if day >= row[1] else (row[2] - 1) % 12
    return SIGNS[index]
