import random
import time

from app import store
from app.common import ApiError, ok, require_internal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

router = APIRouter(prefix="/chaos", dependencies=[Depends(require_internal)])


def active():
    with store.connection() as db:
        return dict(db.execute("SELECT type,value FROM chaos_rules WHERE enabled=1"))


def apply():
    rules = active()
    if "latency" in rules:
        time.sleep(rules["latency"] / 1000)
    if random.random() < rules.get("error-rate", 0):
        raise ApiError(503, "CHAOS_ERROR", "Injected failure")


def set_rule(kind, value):
    with store.connection() as db:
        db.execute(
            """INSERT INTO chaos_rules(type,value,enabled) VALUES(?,?,1)
        ON CONFLICT(type) DO UPDATE SET value=excluded.value,enabled=1""",
            (kind, value),
        )
    return ok(active())


class Latency(BaseModel):
    ms: int = Field(ge=0, le=60000)


class ErrorRate(BaseModel):
    rate: float = Field(ge=0, le=1)


@router.post("/latency")
def latency(body: Latency):
    return set_rule("latency", body.ms)


@router.post("/error-rate")
def error_rate(body: ErrorRate):
    return set_rule("error-rate", body.rate)


@router.delete("")
def clear():
    with store.connection() as db:
        db.execute("DELETE FROM chaos_rules")
    return ok({})
