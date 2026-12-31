from tests.conftest import HEADERS


def _register(client):
    response = client.post('/api/v1/auth/register', headers=HEADERS, json={
        'email': 'seeker@example.com',
        'password': 'LongUnique1',
        'display_name': 'Asha',
        'date_of_birth': '1996-08-14',
        'birth_place': 'Jaipur',
        'birth_time': '06:30',
        'time_unknown': False,
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_register_login_and_kundali(client):
    session = _register(client)
    auth = {**HEADERS, 'Authorization': f'Bearer {session["access_token"]}'}
    me = client.get('/api/v1/me', headers=auth)
    assert me.status_code == 200
    assert me.json()['email'] == 'seeker@example.com'
    chart = client.get('/api/v1/products/astroshuklaji/kundali', headers=auth)
    assert chart.status_code == 200
    body = chart.json()
    assert body['status'] == 'ready'
    assert body['lagna']['sign']
    assert len(body['planets']) == 9
    assert body['navamsa']['lagna']['sign']
    assert len(body['navamsa']['planets']) == 9
    assert body['planet_table'][0]['planet'] == 'Lagna'
    assert body['planet_table'][1]['rashi']
    assert body['dasha']['mahadasha']
    assert len(body['karak']) == 7
    assert body['avastha'][0]['jagrat']
    assert body['avastha'][0]['baladi']
    assert body['avastha'][0]['deeptadi']
    assert body['latitude'] is not None
    assert body['longitude'] is not None


def test_place_search(client, monkeypatch):
    monkeypatch.setattr('app.routers.places.search_places', lambda query, limit=6: [{
        'label': 'Udaipur, Rajasthan, India',
        'latitude': 24.58584,
        'longitude': 73.71346,
        'timezone': 'Asia/Kolkata',
    }] if query else [])
    response = client.get('/api/v1/places?q=Udaipur', headers=HEADERS)
    assert response.status_code == 200
    row = response.json()['results'][0]
    assert row['label'].startswith('Udaipur')
    assert row['latitude'] == 24.58584
    assert row['timezone'] == 'Asia/Kolkata'


def test_chat_chart_context_includes_graha_houses():
    from app.astro.chart import chat_chart_context

    text = chat_chart_context({
        'status': 'ready',
        'summary': 'Birth chart ready.',
        'birth_time': '06:30',
        'time_unknown': False,
        'lagna': {'sign': 'Capricorn', 'degree': 26.39},
        'planets': [
            {'name': 'Sun', 'sign': 'Aquarius', 'house': 2, 'degree': 28.19, 'nakshatra': 'Dhanishta', 'pada': 2, 'retrograde': False},
            {'name': 'Moon', 'sign': 'Cancer', 'house': 7, 'degree': 28.5, 'nakshatra': 'Ashlesha', 'pada': 4, 'retrograde': False},
        ],
        'navamsa': {'lagna': {'sign': 'Leo'}, 'planets': [{'name': 'Moon', 'sign': 'Scorpio', 'house': 4}]},
        'dasha': {'current_maha': 'Saturn', 'current_antar': 'Mercury'},
    })
    assert 'Sun: Aquarius, house 2' in text
    assert 'Moon: Cancer, house 7' in text
    assert 'Navamsa Moon: Scorpio, house 4' in text
    assert 'Do not invent' in text


def test_gochar_context_names_moon_month_and_graha():
    from app.astro.gochar import gochar_context

    text = gochar_context({
        'month_rashi': 'Sagittarius',
        'current_moon_rashi': 'Cancer',
        'current_moon_from_birth_moon': 7,
        'transits': [
            {'planet': 'Sun', 'sign': 'Sagittarius', 'house_from_moon': 6, 'natal_house': 12, 'retrograde': False, 'impact': 'favourable', 'description': ''},
            {'planet': 'Saturn', 'sign': 'Pisces', 'house_from_moon': 9, 'natal_house': 3, 'retrograde': True, 'impact': 'challenging', 'description': 'delays'},
        ],
    }, 'Capricorn')
    assert 'Birth Moon rashi: Capricorn.' in text
    assert 'Current month rashi (Sun): Sagittarius.' in text
    assert 'Current Moon rashi: Cancer' in text
    assert 'Saturn: Pisces' in text
    assert 'Do not invent' in text


def test_chat_with_guide(client):
    session = _register(client)
    auth = {**HEADERS, 'Authorization': f'Bearer {session["access_token"]}'}
    guides = client.get('/api/v1/products/astroshuklaji/companions?kind=astrologer', headers=auth)
    assert guides.status_code == 200
    guide = guides.json()['results'][0]
    started = client.post(
        '/api/v1/products/astroshuklaji/conversations',
        headers=auth,
        json={'companion_id': guide['id']},
    )
    assert started.status_code == 200
    conversation_id = started.json()['id']
    sent = client.post(
        f'/api/v1/products/astroshuklaji/conversations/{conversation_id}/messages',
        headers={**auth, 'Idempotency-Key': 'k1'},
        json={'text': 'Read my lagna'},
    )
    assert sent.status_code == 200, sent.text
    assert sent.json()['assistant_message']['body']
    listed = client.get(
        f'/api/v1/products/astroshuklaji/conversations/{conversation_id}/messages?limit=50',
        headers=auth,
    )
    assert listed.status_code == 200
    assert len(listed.json()['results']) >= 2


def test_astro_endpoints(client):
    session = _register(client)
    auth = {**HEADERS, 'Authorization': f'Bearer {session["access_token"]}'}
    horo = client.get('/api/v1/products/astroshuklaji/horoscope/Leo', headers=auth)
    assert horo.status_code == 200
    panchang = client.get('/api/v1/products/astroshuklaji/panchang', headers=auth)
    assert panchang.status_code == 200
    assert panchang.json()['tithi']
    numbers = client.get('/api/v1/products/astroshuklaji/numerology', headers=auth)
    assert numbers.status_code == 200
    assert 'life_path' in numbers.json()
