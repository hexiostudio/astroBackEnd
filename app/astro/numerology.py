LETTER = {
    **{ch: n for n, group in enumerate(['aij', 'bks', 'clt', 'dmu', 'env', 'fow', 'gpx', 'hqy', 'rz'], start=1) for ch in group},
}


def reduce_number(value: int) -> int:
    while value > 9 and value not in (11, 22, 33):
        value = sum(int(digit) for digit in str(value))
    return value


def life_path(iso_date: str) -> dict:
    digits = [int(ch) for ch in iso_date if ch.isdigit()]
    total = sum(digits)
    return {'life_path': reduce_number(total), 'raw': total}


def name_number(name: str) -> dict:
    total = sum(LETTER.get(ch, 0) for ch in name.lower() if ch.isalpha())
    return {'name_number': reduce_number(total) if total else 0, 'raw': total}


def personal_year(iso_date: str, year: int) -> int:
    month_day = iso_date[5:].replace('-', '')
    return reduce_number(sum(int(ch) for ch in month_day + str(year)))
