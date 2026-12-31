from datetime import date

from .signs import SIGNS

THEMES = {
    'Aries': 'A clean start. Finish one small task before noon.',
    'Taurus': 'Steady pace. Protect your time and keep a promise to yourself.',
    'Gemini': 'Conversations open a door. Write the idea down before it fades.',
    'Cancer': 'Home and rest matter. Answer one person with patience.',
    'Leo': 'Show your work without forcing the room. Warmth lands better than volume.',
    'Virgo': 'Order one corner of the day. Precision is enough.',
    'Libra': 'Balance a yes with a no. Fairness starts with your own calendar.',
    'Scorpio': 'Keep a private plan. Share only what is ready.',
    'Sagittarius': 'A wider view helps. Take the longer walk or the honest question.',
    'Capricorn': 'Build the next brick. Credit follows completed work.',
    'Aquarius': 'A new method is worth a try. Keep the useful part of the old one.',
    'Pisces': 'Listen before advising. Rest is part of the reading, not a delay.',
}


def daily_horoscope(sign: str, when: date | None = None) -> dict:
    name = sign.strip().title()
    if name not in SIGNS:
        raise ValueError('Unknown sign.')
    day = when or date.today()
    theme = THEMES[name]
    return {
        'sign': name,
        'date': day.isoformat(),
        'reading': f'{name} for {day.isoformat()}: {theme} Treat this as a theme, not a fixed result.',
    }
