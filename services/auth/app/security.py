import hashlib
import os
import secrets
import time

import bcrypt
import jwt


def make_token(user_id, role, ttl_seconds=3600) -> str:
    claims = {
        "sub": str(user_id),
        "role": role,
        "exp": int(time.time()) + ttl_seconds,
        "jti": secrets.token_hex(16),
    }
    return jwt.encode(claims, os.environ["JWT_SECRET"], algorithm="HS256")


def verify_token(token):
    return jwt.decode(
        token,
        os.environ["JWT_SECRET"],
        algorithms=["HS256"],
        options={"require": ["exp", "sub", "role"]},
    )


def hash_password(password):
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password, hashed):
    return bcrypt.checkpw(password.encode(), hashed.encode())


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_refresh_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)
