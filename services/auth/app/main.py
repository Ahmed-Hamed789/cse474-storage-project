from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field, field_validator

from . import db, security
from .common import ApiError, create_app, ok


@asynccontextmanager
async def lifespan(app):
    db.start(Path(__file__).with_name("schema.sql").read_text())
    try:
        yield
    finally:
        db.close()


app = create_app("auth", db.ready, lifespan)
bearer = HTTPBearer(auto_error=False)


class Login(BaseModel):
    email: EmailStr
    password: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, value):
        if not 8 <= len(value.encode()) <= 72:
            raise ApiError(
                422, "VALIDATION_ERROR", "Password must be 8 to 72 UTF-8 bytes"
            )
        return value


class Registration(Login):
    name: str = Field(min_length=1)


class Refresh(BaseModel):
    refresh_token: str


@app.post("/auth/register", status_code=201)
def register(body: Registration):
    hashed = security.hash_password(body.password)
    with db.conn() as connection:
        user = connection.execute(
            """
            INSERT INTO users(name,email,password_hash) VALUES (%s,%s,%s)
            ON CONFLICT(email) DO NOTHING RETURNING id,role
        """,
            (body.name, body.email.lower(), hashed),
        ).fetchone()
        if not user:
            raise ApiError(409, "EMAIL_TAKEN", "Email already registered")
        return ok(
            {
                "user_id": user["id"],
                "token": security.make_token(user["id"], user["role"]),
            },
            201,
        )


def issue_pair(connection, user):
    token, digest = security.new_refresh_token()
    connection.execute(
        """
        INSERT INTO refresh_tokens(user_id,token_hash,expires_at)
        VALUES (%s,%s,now()+interval '7 days')
    """,
        (user["id"], digest),
    )
    return ok(
        {"token": security.make_token(user["id"], user["role"]), "refresh_token": token}
    )


@app.post("/auth/login")
def login(body: Login):
    with db.conn() as connection:
        user = connection.execute(
            "SELECT id,role,password_hash FROM users WHERE email=%s",
            (body.email.lower(),),
        ).fetchone()
        if not user or not security.check_password(
            body.password, user["password_hash"]
        ):
            raise ApiError(401, "INVALID_CREDENTIALS", "Invalid email or password")
        return issue_pair(connection, user)


@app.post("/auth/refresh")
def refresh(body: Refresh):
    with db.conn() as connection:
        consumed = connection.execute(
            """
            DELETE FROM refresh_tokens WHERE token_hash=%s AND expires_at > now()
            RETURNING user_id
        """,
            (security.token_hash(body.refresh_token),),
        ).fetchone()
        if not consumed:
            raise ApiError(401, "INVALID_TOKEN", "Invalid refresh token")
        user = connection.execute(
            "SELECT id,role FROM users WHERE id=%s", (consumed["user_id"],)
        ).fetchone()
        return issue_pair(connection, user)


@app.get("/auth/verify")
def verify(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    if credentials:
        try:
            claims = security.verify_token(credentials.credentials)
            return ok({"user_id": int(claims["sub"]), "role": claims["role"]})
        except (jwt.InvalidTokenError, ValueError):
            pass
    raise ApiError(401, "INVALID_TOKEN", "Invalid access token")
