from fastapi import APIRouter, Depends, Query

from ..astro.astrologics import AstrologicsError, search_astrologics_places
from ..astro.place import PlaceError, search_places
from ..config import settings
from ..deps import require_client_app
from ..errors import ApiError

router = APIRouter(prefix='/api/v1', tags=['places'])


@router.get('/places')
def places(q: str = Query(default=''), _app: str = Depends(require_client_app)):
    try:
        if (settings().kundali_mode or '').strip().lower() == 'astrologics':
            return {'results': search_astrologics_places(q)}
        return {'results': search_places(q)}
    except (PlaceError, AstrologicsError) as exc:
        raise ApiError(503, 'place_lookup_failed', str(exc)) from exc
