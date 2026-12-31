from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload

from ..db import get_db
from ..deps import current_user, require_product
from ..models import Collection, Companion, User
from ..payloads import companion_payload

router = APIRouter(prefix='/api/v1/products/{product}', tags=['catalog'])


@router.get('/companions')
def companions(
    product: str,
    kind: str | None = Query(default=None),
    collection: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: User = Depends(current_user),
):
    require_product(product)
    query = db.query(Companion).options(joinedload(Companion.collection)).filter(Companion.active.is_(True))
    if kind:
        query = query.filter(Companion.kind == kind)
    if collection:
        query = query.join(Collection).filter(Collection.slug == collection)
    rows = query.order_by(Companion.name).all()
    return {'results': [companion_payload(row) for row in rows], 'next_cursor': None}


@router.get('/collections')
def collections(product: str, db: Session = Depends(get_db), _user: User = Depends(current_user)):
    require_product(product)
    rows = (
        db.query(Collection)
        .options(joinedload(Collection.companions).joinedload(Companion.collection))
        .order_by(Collection.sort)
        .all()
    )
    results = []
    for row in rows:
        results.append({
            'id': row.id,
            'slug': row.slug,
            'title': row.title,
            'companions': [companion_payload(item) for item in row.companions if item.active],
        })
    return {'results': results}
