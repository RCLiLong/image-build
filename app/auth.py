"""认证：PBKDF2 口令哈希 + JWT(HS256) + FastAPI 依赖（登录用户 / 管理员）。"""
import hashlib
import hmac
import secrets
import time

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import config, db

_ITERATIONS = 260_000
_bearer = HTTPBearer(auto_error=False)


# ---------- 口令 ----------
def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), _ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iters)
        ).hex()
        return hmac.compare_digest(calc, digest)
    except (ValueError, TypeError):
        return False


# ---------- JWT ----------
def create_token(user: dict) -> str:
    now_ts = int(time.time())
    payload = {
        "sub": str(user["id"]),
        "username": user["username"],
        "role": user["role"],
        "iat": now_ts,
        "exp": now_ts + int(config.TOKEN_HOURS * 3600),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm="HS256")


# ---------- FastAPI 依赖 ----------
def verify_credentials(username: str, password: str) -> dict | None:
    """校验用户名/口令（供 docker basic auth 与登录复用）。"""
    user = db.get_user_by_name((username or "").strip())
    if user is None or not user["enabled"]:
        return None
    if not verify_password(password or "", user["pw_hash"]):
        return None
    return user


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    if creds is None:
        raise HTTPException(status_code=401, detail="未登录或登录已过期")
    try:
        payload = jwt.decode(
            creds.credentials, config.JWT_SECRET, algorithms=["HS256"]
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="无效的登录凭据")

    user = db.get_user(int(payload["sub"]))
    if user is None:
        raise HTTPException(status_code=401, detail="账号不存在")
    if not user["enabled"]:
        raise HTTPException(status_code=401, detail="账号已被禁用，请联系管理员")
    return user


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user
