"""Draft a dual-camera crop and record a physical demonstration."""
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import calibration, room_book


class Crop(BaseModel):
    camera: str = Field(pattern=room_book.Code)
    fit: int = Field(gt=0)
    rectangle: room_book.Rectangle


class Proposal(BaseModel):
    code: str = Field(pattern=room_book.Code)
    defense: str = Field(pattern=room_book.Code)
    ranges: list[Crop] = Field(min_length=2, max_length=2)


class Witness(BaseModel):
    camera: str = Field(pattern=room_book.Code)
    frame: room_book.Rectangle
    capture_ref: str = Field(pattern=room_book.Code)
    shield_only: bool


def get(conn, code, *, lock=False):
    sql = "SELECT * FROM recording_plans WHERE code=%s"
    row = conn.execute(sql+(" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404,"Defense plan not found")
    return row


def propose(conn, data, actor):
    catalog = room_book.scopes(conn,data.defense)
    if {x.camera for x in data.ranges} != {x["code"] for x in catalog["cameras"]}:
        raise DomainError(409,"The exact front and side cameras must both be listed")
    for crop in data.ranges:
        calibration.require_current(conn,crop.fit,crop.camera)
    values = data.model_dump(mode="json")["ranges"]
    return conn.execute(
        "INSERT INTO recording_plans(code,defense,ranges,prepared_by) VALUES(%s,%s,%s,%s) RETURNING *",
        (data.code,data.defense,Jsonb(values),actor),
    ).fetchone()


def witness(conn, code, data, actor):
    plan = get(conn,code,lock=True)
    config = next((row for row in plan["ranges"] if row["camera"]==data.camera),None)
    actual = data.frame.model_dump()
    if plan["status"]!="prepared" or config is None or config["rectangle"]!=actual or not data.shield_only:
        raise DomainError(409,"Demonstration must show the exact planned framing with the actual privacy shield")
    return conn.execute(
        "INSERT INTO witnessed_frames VALUES(%s,%s,%s,%s,%s,%s) RETURNING *",
        (code,data.camera,Jsonb(actual),data.shield_only,data.capture_ref,actor),
    ).fetchone()
