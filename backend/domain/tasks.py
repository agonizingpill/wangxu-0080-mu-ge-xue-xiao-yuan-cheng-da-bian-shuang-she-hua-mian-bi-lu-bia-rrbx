"""Durable affine-fit worker entry point."""
from core.errors import DomainError
from domain.calibration import evaluate


def run(conn,kind,payload):
    if kind=="camera_affine":
        return evaluate(conn,payload["board"])
    raise DomainError(422,"Unknown room calibration job")
