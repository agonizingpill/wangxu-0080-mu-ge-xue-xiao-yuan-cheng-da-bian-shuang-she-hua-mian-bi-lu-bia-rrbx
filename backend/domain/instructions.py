"""Enforce two physical proofs and commit a privacy-bounded instruction."""
from hashlib import sha256
import json

from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb
from psycopg.errors import UniqueViolation

from core.errors import DomainError
from domain import plan_book, review, room_book


class Signoff(BaseModel):
    work_order: str = Field(pattern=room_book.Code)


def _frames(conn, code):
    frames = conn.execute(
        "SELECT * FROM witnessed_frames WHERE plan=%s ORDER BY camera", (code,)
    ).fetchall()
    return {row["camera"]: row for row in frames}, frames


def cover(conn, plan):
    room = room_book.scopes(conn, plan["defense"])
    frames_by_camera, frames = _frames(conn, plan["code"])
    if len(frames) != 2:
        raise DomainError(409, "Both cameras need an actual witnessed privacy frame")
    return review.review_plan(conn, plan, room, frames_by_camera)


def _instruction_dict(row, *, replayed=False):
    return {**row, "replayed": replayed}


def sign(conn, code, data, actor):
    # A disconnected client retries the same signed work order.  The work order
    # is the durable idempotency key; returning the stored instruction never
    # creates a second order.
    prior_work_order = conn.execute(
        "SELECT * FROM recording_instructions WHERE work_order=%s", (data.work_order,)
    ).fetchone()
    if prior_work_order is not None:
        if prior_work_order["plan"] != code:
            raise DomainError(409, "Work order is already used by another recording plan")
        return _instruction_dict(prior_work_order, replayed=True)

    plan = plan_book.get(conn, code, lock=True)
    prior_plan = conn.execute(
        "SELECT * FROM recording_instructions WHERE plan=%s", (code,)
    ).fetchone()
    if prior_plan is not None:
        if prior_plan["work_order"] == data.work_order:
            return _instruction_dict(prior_plan, replayed=True)
        raise DomainError(409, "Plan already has a signed recording instruction")

    if plan["status"] != "prepared" or plan["prepared_by"] == actor:
        raise DomainError(409, "An independent coordinator signs a prepared plan only")

    snapshot = cover(conn, plan)
    digest = sha256(json.dumps(snapshot, sort_keys=True, default=str).encode()).hexdigest()
    conn.execute("UPDATE recording_plans SET status='approved' WHERE code=%s", (code,))
    try:
        # Use a savepoint so a concurrent unique-key loss can be reconciled
        # without poisoning the surrounding request transaction.
        with conn.transaction():
            row = conn.execute(
                "INSERT INTO recording_instructions(plan,work_order,approved_by,official_fields,sha256) "
                "VALUES(%s,%s,%s,%s,%s) RETURNING *",
                (code, data.work_order, actor, Jsonb(snapshot), digest),
            ).fetchone()
    except UniqueViolation:
        # Concurrent retry can reach the unique constraint after the initial
        # transaction committed.  Reconcile and replay the same order.
        row = conn.execute(
            "SELECT * FROM recording_instructions WHERE plan=%s OR work_order=%s",
            (code, data.work_order),
        ).fetchone()
        if row is None:
            raise
        if row["work_order"] == data.work_order and row["plan"] != code:
            raise DomainError(409, "Work order is already used by another recording plan") from None
        if row["plan"] != code or row["work_order"] != data.work_order:
            raise DomainError(409, "A conflicting recording instruction already exists") from None
        return _instruction_dict(row, replayed=True)
    return _instruction_dict(row, replayed=False)


def detail(conn, code):
    row = conn.execute("SELECT * FROM recording_instructions WHERE plan=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Signed recording instructions not found")
    plan_detail = plan_book.detail(conn, code)
    return {
        **row,
        "reconciliation": {
            "plan_code": code,
            "plan_status": plan_detail["status"],
            "fit_ids": plan_detail["fit_ids"],
            "fits": plan_detail["fits"],
            "witnesses": plan_detail["witnesses"],
            "official_fit_ids": (row["official_fields"] or {}).get("fit_ids", []),
            "official_witnesses": (row["official_fields"] or {}).get("witnesses", []),
        },
    }
