"""Ontology TBox API · M4.02。

端点：
  GET /ontology/classes     → 所有类 + 父类关系
  GET /ontology/properties  → 所有对象属性 + 数据属性
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(prefix="/ontology", tags=["ontology"])


def _tbox(request: Request):
    state = getattr(request.app.state, "alita", None)
    if state is None or state.tbox is None:
        return None
    return state.tbox


# ─── schemas ──────────────────────────────────────────────────────────────────

class OntologyClass(BaseModel):
    iri: str
    label: str | None
    standard_name: str | None
    comment: str | None
    parents: list[str]


class OntologyProperty(BaseModel):
    iri: str
    label: str | None
    standard_name: str | None
    comment: str | None
    kind: str          # "object" | "data"
    domains: list[str]
    ranges: list[str]  # object → class IRIs; data → xsd types


class OntologyClassesResponse(BaseModel):
    classes: list[OntologyClass]
    total: int


class OntologyPropertiesResponse(BaseModel):
    properties: list[OntologyProperty]
    total: int


# ─── endpoints ────────────────────────────────────────────────────────────────

@router.get("/classes", response_model=OntologyClassesResponse)
async def list_classes(request: Request) -> OntologyClassesResponse:
    tbox = _tbox(request)
    if tbox is None:
        return OntologyClassesResponse(classes=[], total=0)

    classes = [
        OntologyClass(
            iri=c.iri,
            label=c.labels.primary,
            standard_name=c.labels.standard_name,
            comment=c.labels.comment,
            parents=sorted(c.parents),
        )
        for c in tbox.classes.values()
    ]
    classes.sort(key=lambda c: c.label or c.standard_name or c.iri)
    return OntologyClassesResponse(classes=classes, total=len(classes))


@router.get("/properties", response_model=OntologyPropertiesResponse)
async def list_properties(request: Request) -> OntologyPropertiesResponse:
    tbox = _tbox(request)
    if tbox is None:
        return OntologyPropertiesResponse(properties=[], total=0)

    props: list[OntologyProperty] = []

    for p in tbox.object_properties.values():
        props.append(OntologyProperty(
            iri=p.iri,
            label=p.labels.primary,
            standard_name=p.labels.standard_name,
            comment=p.labels.comment,
            kind="object",
            domains=sorted(p.domains),
            ranges=sorted(p.ranges),
        ))

    for p in tbox.data_properties.values():
        props.append(OntologyProperty(
            iri=p.iri,
            label=p.labels.primary,
            standard_name=p.labels.standard_name,
            comment=p.labels.comment,
            kind="data",
            domains=sorted(p.domains),
            ranges=sorted(p.range_xsds),
        ))

    props.sort(key=lambda p: p.label or p.standard_name or p.iri)
    return OntologyPropertiesResponse(properties=props, total=len(props))
