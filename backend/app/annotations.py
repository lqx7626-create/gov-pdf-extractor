from .fields import FieldKey, definitions

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from .models import Annotation, PageSpan



class Selection(BaseModel):
    page: int = Field(ge=1)
    bbox: tuple[float, float, float, float]
    span_ids: list[int] = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def check_box(self):
        a, b, c, d = self.bbox
        if not (0 <= a < c <= 1 and 0 <= b < d <= 1):
            raise ValueError("invalid bbox")
        return self


def register_annotations(api, session, lookup):
    from fastapi import Depends

    @api.get("/documents/{id}/annotations")
    def annotations(id: str, db=Depends(session)):
        lookup(db, id)
        return db.scalars(select(Annotation).filter_by(document_id=id)).all()

    @api.put("/documents/{id}/annotations/{field}")
    def save(id: str, field: FieldKey, body: Selection, db=Depends(session)):
        lookup(db, id, body.page)
        if field not in definitions(db):
            raise HTTPException(422, "未知字段")
        rows = db.scalars(select(PageSpan).filter_by(document_id=id, page=body.page)
                          .where(PageSpan.id.in_(body.span_ids)).order_by(PageSpan.id)).all()
        a, b, c, d = body.bbox
        if len(rows) != len(body.span_ids) or any(
            x >= c or y >= d or z <= a or w <= b for x, y, z, w in (s.bbox for s in rows)
        ):
            raise HTTPException(422, "选区与原文不符，请重新框选")
        lines = {}
        for s in rows:
            lines.setdefault((s.block_no, s.line_no), []).append(s.text)
        mark = db.merge(Annotation(document_id=id, field=field, page=body.page,
                                   bbox=body.bbox, span_ids=[s.id for s in rows],
                                   text="\n".join("".join(line) for line in lines.values())))
        db.commit()
        return mark

    @api.delete("/documents/{id}/annotations/{field}")
    def remove(id: str, field: FieldKey, db=Depends(session)):
        mark = db.get(Annotation, (id, field))
        if mark:
            db.delete(mark)
            db.commit()
        return {"removed": bool(mark)}
