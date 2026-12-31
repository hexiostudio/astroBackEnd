"""Resolve a birth place to the coordinates Navamsha requires.

The Navamsha chart API does not accept a city name. It needs latitude,
longitude, and a timezone offset in hours.
"""
from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


class PlaceError(Exception):
    pass


def search_places(query: str, limit: int = 6) -> list[dict]:
    text = query.strip()
    if len(text) < 2:
        return []
    rows = _geocode(text, limit)
    if not rows and ',' in text:
        rows = _geocode(text.split(',', 1)[0], limit)
    return rows


def resolve_place(place: str, when: datetime) -> dict:
    rows = search_places(place, limit=1)
    if not rows:
        raise PlaceError(f'Could not find the birth place "{place.strip()}". Pick a city from the list.')
    chosen = rows[0]
    return {
        **chosen,
        'timezone_hours': timezone_hours(chosen['timezone'], chosen['latitude'], chosen['longitude'], when),
    }


def location_from_payload(data: dict, place: str, when: datetime) -> dict:
    lat = data.get('latitude')
    lon = data.get('longitude')
    if lat is None or lon is None or lat == '' or lon == '':
        return resolve_place(place, when)
    try:
        latitude = float(lat)
        longitude = float(lon)
    except (TypeError, ValueError) as exc:
        raise PlaceError('Birth place coordinates are invalid.') from exc
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise PlaceError('Birth place coordinates are invalid.')
    tz_name = str(data.get('timezone_name') or '').strip()
    hours = data.get('timezone_hours', data.get('timezone'))
    if isinstance(hours, str) and hours.strip() and not _is_number(hours):
        tz_name = tz_name or hours.strip()
        hours = None
    if hours is None or hours == '':
        timezone_hours_value = timezone_hours(tz_name or 'Asia/Kolkata', latitude, longitude, when)
    else:
        try:
            timezone_hours_value = float(hours)
        except (TypeError, ValueError) as exc:
            raise PlaceError('Birth timezone is invalid.') from exc
        if not -14 <= timezone_hours_value <= 14:
            raise PlaceError('Birth timezone is invalid.')
    return {
        'label': place.strip(),
        'latitude': latitude,
        'longitude': longitude,
        'timezone': tz_name,
        'timezone_hours': round(timezone_hours_value, 2),
    }


def timezone_hours(name: str, latitude: float, longitude: float, when: datetime) -> float:
    zone_name = (name or '').strip()
    if zone_name:
        try:
            offset = when.replace(tzinfo=ZoneInfo(zone_name)).utcoffset()
            if offset is not None:
                return round(offset.total_seconds() / 3600, 2)
        except Exception:
            pass
    archive = _archive_offset(latitude, longitude, when)
    if archive is not None:
        return archive
    if zone_name in {'Asia/Kolkata', 'Asia/Calcutta'}:
        return 5.5
    raise PlaceError('Could not resolve the timezone for that birth place.')


def _geocode(text: str, limit: int) -> list[dict]:
    params = urlencode({'name': text, 'count': limit, 'language': 'en', 'format': 'json'})
    payload = _get_json(f'https://geocoding-api.open-meteo.com/v1/search?{params}')
    rows = []
    for item in payload.get('results') or []:
        label = _label(item)
        if not label or item.get('latitude') is None or item.get('longitude') is None:
            continue
        rows.append({
            'label': label,
            'latitude': float(item['latitude']),
            'longitude': float(item['longitude']),
            'timezone': item.get('timezone') or '',
        })
    return rows


def _archive_offset(latitude: float, longitude: float, when: datetime) -> float | None:
    params = urlencode({
        'latitude': f'{latitude:.4f}',
        'longitude': f'{longitude:.4f}',
        'start_date': when.date().isoformat(),
        'end_date': when.date().isoformat(),
        'hourly': 'temperature_2m',
        'timezone': 'auto',
    })
    try:
        payload = _get_json(f'https://archive-api.open-meteo.com/v1/archive?{params}')
    except PlaceError:
        return None
    seconds = payload.get('utc_offset_seconds')
    if seconds is None:
        return None
    return round(float(seconds) / 3600, 2)


def _get_json(url: str) -> dict:
    request = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'AstroShuklaJi/1.0'})
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode())
    except Exception as exc:
        raise PlaceError('Could not look up that birth place.') from exc
    if not isinstance(payload, dict):
        raise PlaceError('Could not look up that birth place.')
    return payload


def _label(item: dict) -> str:
    bits = [item.get('name'), item.get('admin1'), item.get('country')]
    return ', '.join(str(bit) for bit in bits if bit)


def _is_number(value: str) -> bool:
    try:
        float(value)
    except ValueError:
        return False
    return True
