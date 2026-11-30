"""Room inventory and asynchronous calibration measurements."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from core.jobs import enqueue
from domain import calibration, room_book

router=APIRouter(tags=["Room and sample board"])


@router.get("/defenses/{code}")
def scopes(code:str,_actor=Depends(allow())):
    with transaction() as conn:
        return room_book.scopes(conn,code)


@router.post("/cameras/{camera}/boards",status_code=201)
def capture(camera:str, body:calibration.Board, actor=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return calibration.add(conn,camera,body,actor["username"])


@router.post("/boards/{base}/fit",status_code=202)
def fit(base:int, _actor=Depends(allow("operator","admin"))):
    with transaction() as conn:
        calibration.board(conn,base)
        return enqueue(conn,"camera_affine",{"board":base})


@router.get("/camera-fits/{ident}")
def read_fit(ident:int,_actor=Depends(allow())):
    with transaction() as conn:
        return calibration.fit(conn,ident)
