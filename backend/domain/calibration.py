"""Fit an affine image-to-room transform despite deliberately bad markers."""
from hashlib import sha256
import json
from typing import Annotated

import numpy as np
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb
from sklearn.linear_model import LinearRegression, RANSACRegressor

from core.errors import DomainError
from domain import room_book

Coordinate = Annotated[float, Field(ge=0,le=1,allow_inf_nan=False)]


class Marker(BaseModel):
    pixel: tuple[Coordinate, Coordinate]
    floor: tuple[Coordinate, Coordinate]


class Board(BaseModel):
    chart_code: str = Field(pattern=room_book.Code)
    markers: list[Marker] = Field(min_length=8, max_length=80)


def add(conn, code, record, actor):
    room_book.camera(conn, code, lock=True)
    data = record.model_dump(mode="json")["markers"]
    if len({tuple(point["pixel"]) for point in data}) != len(data):
        raise DomainError(409,"Pixel sample coordinates must be distinct")
    return conn.execute(
        "INSERT INTO calibration_boards(camera,chart_code,markers,mapped_by) VALUES(%s,%s,%s,%s) RETURNING id,camera,chart_code",
        (code,record.chart_code,Jsonb(data),actor),
    ).fetchone()


def board(conn, base):
    item = conn.execute("SELECT * FROM calibration_boards WHERE id=%s", (base,)).fetchone()
    if item is None:
        raise DomainError(404,"Calibration target board missing")
    return item


def evaluate(conn, base):
    record = board(conn, base)
    samples = record["markers"]
    pixels = np.asarray([p["pixel"] for p in samples], dtype=float)
    room = np.asarray([p["floor"] for p in samples], dtype=float)
    if np.linalg.matrix_rank(pixels-pixels.mean(axis=0)) < 2:
        raise DomainError(409,"Calibration target arrangement is collinear")
    model = RANSACRegressor(LinearRegression(), min_samples=3, residual_threshold=.033,
                            random_state=31, max_trials=240)
    try:
        model.fit(pixels, room)
    except ValueError:
        raise DomainError(409, "RANSAC found no supported room transform") from None
    mask = model.inlier_mask_
    estimate = model.estimator_
    inliers = int(mask.sum())
    if inliers < max(6, int(len(samples) * .7)) or np.linalg.matrix_rank(pixels[mask]-pixels[mask].mean(axis=0)) < 2:
        raise DomainError(409,"Room transform needs six well-placed matching markers")
    if abs(float(np.linalg.det(estimate.coef_))) < .015:
        raise DomainError(409,"Camera transform is too close to degenerate")
    error = float(np.max(np.linalg.norm(model.predict(pixels[mask])-room[mask],axis=1)))
    matrix = np.column_stack((estimate.coef_, estimate.intercept_))
    result = {"transform":matrix.round(9).tolist(),"max_inlier_error":round(error,7),
              "inliers":inliers,"outliers":len(samples)-inliers}
    return conn.execute(
        "INSERT INTO camera_fits(board,analysis,input_sha256) VALUES(%s,%s,%s) RETURNING *",
        (base,Jsonb(result),sha256(json.dumps(samples,sort_keys=True).encode()).hexdigest()),
    ).fetchone()


def fit(conn, ident):
    row = conn.execute(
        "SELECT f.*,b.camera,b.chart_code FROM camera_fits f JOIN calibration_boards b ON b.id=f.board WHERE f.id=%s",
        (ident,),
    ).fetchone()
    if row is None:
        raise DomainError(404,"Camera fit is missing")
    return row


def require_current(conn, ident, camera):
    value = fit(conn,ident)
    latest = conn.execute("SELECT max(id) AS id FROM calibration_boards WHERE camera=%s",(camera,)).fetchone()["id"]
    if value["camera"] != camera or value["board"] != latest:
        raise DomainError(409,"Fit is from another camera or a superseded chart")
    return value
