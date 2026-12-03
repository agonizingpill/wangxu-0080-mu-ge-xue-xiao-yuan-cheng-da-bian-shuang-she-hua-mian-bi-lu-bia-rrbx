"""Draft a dual-camera crop and record a physical demonstration."""
from pydantic import BaseModel, Field, model_validator
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain import review, room_book


class Crop(BaseModel):
    camera: str = Field(pattern=room_book.Code)
    rectangle: room_book.Rectangle
    # Canonical two-fit reference.  ``fits`` and legacy ``fit`` are accepted
    # as aliases so older clients keep working.
    fit_ids: list[int] | None = Field(default=None, max_length=2)
    fits: list[int] | None = Field(default=None, max_length=2)
    fit: int | None = Field(default=None, gt=0)

    @model_validator(mode="before")
    @classmethod
    def merge_fit_references(cls, data):
        if not isinstance(data, dict):
            return data
        ids = review.payload_fit_ids(data)
        if ids:
            return {**data, "fit_ids": ids}
        return data

    @model_validator(mode="after")
    def validate_fit_references(self):
        ids = review.dedupe_ids(self.fit_ids)
        if not ids:
            raise ValueError("Crop requires fit_ids, fits, or a legacy fit reference")
        if len(ids) > 2:
            raise ValueError("Each camera crop may reference at most two batch fits")
        self.fit_ids = ids
        return self


class Proposal(BaseModel):
    code: str = Field(pattern=room_book.Code)
    defense: str = Field(pattern=room_book.Code)
    ranges: list[Crop] = Field(min_length=2, max_length=2)


class Witness(BaseModel):
    camera: str = Field(pattern=room_book.Code)
    frame: room_book.Rectangle
    capture_ref: str = Field(pattern=room_book.Code)
    shield_only: bool
    # A single-camera retake can commit its replacement pair together with the
    # new witness.  When omitted, the pair already stored in the plan is used.
    fit_ids: list[int] | None = Field(default=None, max_length=2)
    fits: list[int] | None = Field(default=None, max_length=2)
    fit: int | None = Field(default=None, gt=0)

    @model_validator(mode="before")
    @classmethod
    def merge_fit_references(cls, data):
        if not isinstance(data, dict):
            return data
        ids = review.payload_fit_ids(data)
        if ids:
            return {**data, "fit_ids": ids}
        return data

    @model_validator(mode="after")
    def validate_fit_references(self):
        if self.fit_ids is not None:
            ids = review.dedupe_ids(self.fit_ids)
            if not ids:
                raise ValueError("Witness fit references cannot be empty")
            if len(ids) > 2:
                raise ValueError("A camera witness may reference at most two batch fits")
            self.fit_ids = ids
        return self


def get(conn, code, *, lock=False):
    sql = "SELECT * FROM recording_plans WHERE code=%s"
    row = conn.execute(sql + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Defense plan not found")
    return row


def canonical_crop(crop):
    ids = review.dedupe_ids(crop.fit_ids)
    rectangle = crop.rectangle.model_dump(mode="json")
    return {
        "camera": crop.camera,
        "fit_ids": ids,
        "fits": ids,
        "fit": ids[0],
        "rectangle": rectangle,
    }


def propose(conn, data, actor):
    catalog = room_book.scopes(conn, data.defense)
    expected_cameras = {x["code"] for x in catalog["cameras"]}
    if {x.camera for x in data.ranges} != expected_cameras:
        raise DomainError(409, "The exact front and side cameras must both be listed")

    ranges = []
    for crop in data.ranges:
        review.require_fit_set(conn, crop.camera, crop.fit_ids)
        ranges.append(canonical_crop(crop))

    return conn.execute(
        "INSERT INTO recording_plans(code,defense,ranges,prepared_by) VALUES(%s,%s,%s,%s) RETURNING *",
        (data.code, data.defense, Jsonb(ranges), actor),
    ).fetchone()


def detail(conn, code):
    plan = get(conn, code)
    witnesses = conn.execute(
        "SELECT * FROM witnessed_frames WHERE plan=%s ORDER BY camera", (code,)
    ).fetchall()
    fit_ids = []
    fits = []
    for crop in plan["ranges"]:
        ids = review.stored_fit_ids(crop)
        for fit_id in ids:
            fit_row = review.calibration.fit(conn, fit_id)
            fit_ids.append(fit_id)
            fits.append(review.fit_summary(fit_row))
    return {
        **plan,
        "fit_ids": fit_ids,
        "fits": fits,
        "witnesses": witnesses,
    }


def witness(conn, code, data, actor):
    plan = get(conn, code, lock=True)
    config = next((row for row in plan["ranges"] if row["camera"] == data.camera), None)
    actual = data.frame.model_dump(mode="json")
    if plan["status"] != "prepared" or config is None or config["rectangle"] != actual or not data.shield_only:
        raise DomainError(409, "Demonstration must show the exact planned framing with the actual privacy shield")

    if data.fit_ids is not None:
        fit_ids, _rows = review.require_fit_set(conn, data.camera, data.fit_ids)
    else:
        fit_ids = review.stored_fit_ids(config)
        review.require_fit_set(conn, data.camera, fit_ids)

    # Accept the witness only when every selected fit keeps the protected seat
    # out of the projected crop after the error inflation.
    room = room_book.scopes(conn, plan["defense"])
    camera_review = review.assess_camera(
        conn, data.camera, fit_ids, actual, room["zones"]
    )
    review.assert_camera_safe(camera_review)

    replacement = {
        "camera": data.camera,
        "fit_ids": fit_ids,
        "fits": fit_ids,
        "fit": fit_ids[0],
        "rectangle": actual,
    }
    new_ranges = []
    replaced = False
    for row in plan["ranges"]:
        if row["camera"] == data.camera:
            new_ranges.append(replacement)
            replaced = True
        else:
            ids = review.stored_fit_ids(row)
            new_ranges.append({
                **row,
                "fit_ids": ids,
                "fits": ids,
                "fit": ids[0],
            })
    if not replaced:  # pragma: no cover - guarded by config lookup above
        raise DomainError(404, "Camera is not part of the recording plan")

    conn.execute(
        "UPDATE recording_plans SET ranges=%s WHERE code=%s",
        (Jsonb(new_ranges), code),
    )

    previous = conn.execute(
        "SELECT capture_ref FROM witnessed_frames WHERE plan=%s AND camera=%s",
        (code, data.camera),
    ).fetchone()
    row = conn.execute(
        "INSERT INTO witnessed_frames VALUES(%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (plan,camera) DO UPDATE SET "
        "exact_frame=EXCLUDED.exact_frame, shield_only=EXCLUDED.shield_only, "
        "capture_ref=EXCLUDED.capture_ref, witnessed_by=EXCLUDED.witnessed_by "
        "RETURNING *",
        (code, data.camera, Jsonb(actual), data.shield_only, data.capture_ref, actor),
    ).fetchone()
    return {
        **row,
        "replayed": bool(previous is not None and previous["capture_ref"] == data.capture_ref),
        "plan_ranges": new_ranges,
        "fit_ids": fit_ids,
    }
