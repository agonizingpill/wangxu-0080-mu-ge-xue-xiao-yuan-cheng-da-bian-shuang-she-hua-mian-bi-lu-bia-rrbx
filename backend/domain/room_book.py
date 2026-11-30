"""Represent a defense room's camera slots and immutable seat zones."""
from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator

Code = r"^[A-Z0-9-]{3,28}$"


class Rectangle(BaseModel):
    x0: float = Field(ge=0, le=1, allow_inf_nan=False)
    y0: float = Field(ge=0, le=1, allow_inf_nan=False)
    x1: float = Field(ge=0, le=1, allow_inf_nan=False)
    y1: float = Field(ge=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def area(self):
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("Retained crop must have nonzero area")
        return self


def camera(conn, code, *, lock=False):
    sql = "SELECT * FROM cameras WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise HTTPException(404, "Camera not registered for a defense")
    return row


def scopes(conn, defense):
    room = conn.execute("SELECT * FROM defenses WHERE code=%s", (defense,)).fetchone()
    if room is None:
        raise HTTPException(404, "Defense room not found")
    cams = conn.execute("SELECT * FROM cameras WHERE defense=%s ORDER BY code", (defense,)).fetchall()
    zones = conn.execute("SELECT * FROM seats WHERE defense=%s ORDER BY code", (defense,)).fetchall()
    return {"room": room, "cameras": cams, "zones": zones}
