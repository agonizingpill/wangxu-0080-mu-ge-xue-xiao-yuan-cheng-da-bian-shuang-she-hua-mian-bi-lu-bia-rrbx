"""Draft, witness and sign a two-camera defense recording configuration."""
from fastapi import APIRouter, Depends, Response

from core.access import allow
from core.db import transaction
from domain import instructions, plan_book

router = APIRouter(prefix="/recording-plans", tags=["Privacy frame instruction"])


@router.post("", status_code=201)
def propose(body:plan_book.Proposal,actor=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return plan_book.propose(conn,body,actor["username"])


@router.get("/{code}")
def plan(code:str,_actor=Depends(allow())):
    with transaction() as conn:
        return plan_book.detail(conn,code)


@router.get("/{code}/reconciliation")
def reconciliation(code:str,_actor=Depends(allow())):
    with transaction() as conn:
        return plan_book.detail(conn,code)


@router.post("/{code}/witnesses",status_code=201)
def witness(code:str,body:plan_book.Witness,actor=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return plan_book.witness(conn,code,body,actor["username"])


@router.post("/{code}/instruction",status_code=201)
def sign(code:str,body:instructions.Signoff,response:Response,
         actor=Depends(allow("admin"))):
    with transaction() as conn:
        result = instructions.sign(conn,code,body,actor["username"])
    response.status_code = 200 if result.get("replayed") else 201
    return result


@router.get("/{code}/instruction")
def instruction(code:str,_actor=Depends(allow())):
    with transaction() as conn:
        return instructions.detail(conn,code)
