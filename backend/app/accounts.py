"""Local accounts and independently revocable logins."""
import os
import secrets
import time
import uuid

from . import config
from .settings import JWT_ALGORITHM, JWT_EXPIRE_HOURS
import jwt
from fastapi import HTTPException
from tortoise import Model, fields

SECRET = os.getenv("QA_JWT_SECRET") or secrets.token_hex(32)
if len(SECRET.encode()) < 32:
    raise RuntimeError("QA_JWT_SECRET must contain at least 32 bytes")
TTL = JWT_EXPIRE_HOURS * 3600 if config.COURSE else 3600
ALLOW_DEMO = not config.COURSE and os.getenv("QA_ALLOW_DEMO", "1") == "1"


class Account(Model):
    id = fields.CharField(max_length=32, primary_key=True)
    username = fields.CharField(max_length=64, unique=True)
    password_hash = fields.CharField(max_length=255)
    tenant = fields.CharField(max_length=80, default="demo")
    role = fields.CharField(max_length=16, default="employee")
    active = fields.BooleanField(default=True)
    kb_ids = fields.JSONField(default=list)


async def refresh_access(user):
    from .services.knowledge_bases import shared_ids

    if config.COURSE:
        from .services.course import check_account
        await check_account(user)
    # Existing databases may still contain old membership rows. They no longer
    # participate in access decisions, including for already issued tokens.
    user.kb_ids = await shared_ids(user.tenant)


class LoginSession(Model):
    id = fields.CharField(max_length=32, primary_key=True)
    account = fields.ForeignKeyField("models.Account", related_name="logins")
    expires = fields.BigIntField(db_index=True)


async def issue(account):
    now = int(time.time())
    sid = uuid.uuid4().hex
    await LoginSession.filter(expires__lte=now).delete()
    await LoginSession.create(id=sid, account=account, expires=now + TTL)
    return jwt.encode({"sub": str(account.id), "role": "ADMIN" if account.role == "admin" else "USER", "jti": sid, "iat": now, "exp": now + TTL},
                      SECRET, algorithm=JWT_ALGORITHM)


async def resolve(auth):
    denied = HTTPException(401, "登录凭证无效或已过期", headers={"WWW-Authenticate": "Bearer"})
    if not auth:
        raise denied
    try:
        claims = jwt.decode(auth.credentials, SECRET, algorithms=[JWT_ALGORITHM],
                            options={"require": ["sub", "jti", "iat", "exp"]})
    except jwt.InvalidTokenError:
        raise denied from None
    login = await LoginSession.filter(id=claims["jti"], account_id=claims["sub"],
                                      expires__gt=int(time.time()), account__active=True
                                      ).select_related("account").first()
    if not login:
        raise denied
    await refresh_access(login.account)
    return login
