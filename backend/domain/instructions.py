"""Enforce two physical proofs and commit a privacy-bounded instruction."""
from hashlib import sha256
import json

from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import calibration, geometry, plan_book, room_book


class Signoff(BaseModel):
    work_order: str = Field(pattern=room_book.Code)


def cover(conn, plan):
    room = room_book.scopes(conn,plan["defense"])
    frames = conn.execute("SELECT * FROM witnessed_frames WHERE plan=%s ORDER BY camera",(plan["code"],)).fetchall()
    if len(frames)!=2:
        raise DomainError(409,"Both cameras need an actual witnessed privacy frame")
    by_camera = {r["camera"]:r for r in frames}
    allowed = set()
    safe_views = []
    for crop in sorted(plan["ranges"],key=lambda x:x["camera"]):
        camera = crop["camera"]
        room_book.camera(conn,camera,lock=True)
        model = calibration.require_current(conn,crop["fit"],camera)
        result = model["analysis"]
        footprint = geometry.footprint(crop["rectangle"],result["transform"])
        for zone in room["zones"]:
            if zone["category"]=="no_record":
                safe_area = geometry.inflated(zone,.012+result["max_inlier_error"])
                if geometry.intersection_area(footprint,safe_area)>1e-8:
                    raise DomainError(409,f"{camera} overlaps protected seat {zone['code']}")
            elif geometry.intersection_area(footprint,zone) >= .92*(zone["x1"]-zone["x0"])*(zone["y1"]-zone["y0"]):
                allowed.add(zone["code"])
        safe_views.append({**crop,"board":model["board"],"actual_frame":by_camera[camera]["capture_ref"]})
    if not allowed:
        raise DomainError(409,"No consented speaker seat is sufficiently visible")
    return {"defense":plan["defense"],"permitted_views":safe_views,"covered_speakers":sorted(allowed)}


def sign(conn, code, data, actor):
    plan = plan_book.get(conn,code,lock=True)
    if plan["status"]!="prepared" or plan["prepared_by"]==actor:
        raise DomainError(409,"An independent coordinator signs a prepared plan only")
    snapshot = cover(conn,plan)
    digest = sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()
    conn.execute("UPDATE recording_plans SET status='approved' WHERE code=%s",(code,))
    return conn.execute("INSERT INTO recording_instructions(plan,work_order,approved_by,official_fields,sha256) "
                        "VALUES(%s,%s,%s,%s,%s) RETURNING *",
                        (code,data.work_order,actor,Jsonb(snapshot),digest)).fetchone()


def detail(conn, code):
    row = conn.execute("SELECT * FROM recording_instructions WHERE plan=%s",(code,)).fetchone()
    if row is None:
        raise DomainError(404,"Signed recording instructions not found")
    return row
