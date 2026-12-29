"""US01 local account endpoints."""
import secrets
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.concurrency import run_in_threadpool
from tortoise.exceptions import IntegrityError

from tortoise.transactions import in_transaction
from .. import accounts, config
from ..services import course
from ..identity import security

router = APIRouter(prefix="/api/auth", tags=["账号"])
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_hex(32))


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=2, max_length=64, pattern=r"^[\w.-]+$")
    password: SecretStr = Field(min_length=8, max_length=128)


class Profile(BaseModel):
    id: str
    username: str
    role: str


class Details(Profile):
    kb_ids: list[str]


class Token(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    user: Details


@router.post("/register", status_code=201)
async def register(body: Credentials) -> Profile:
    digest = await run_in_threadpool(hasher.hash, body.password.get_secret_value())
    try:
        async with in_transaction():
            name = body.username.casefold()
            uid = await course.register(name, digest) if config.COURSE else uuid.uuid4().hex
            user = await accounts.Account.create(id=uid, username=name, password_hash=digest)
    except IntegrityError:
        raise HTTPException(409, "用户名已存在") from None
    return Profile.model_validate(user, from_attributes=True)


@router.post("/login")
async def login(body: Credentials, response: Response) -> Token:
    user = await accounts.Account.get_or_none(username=body.username.casefold())
    try:
        await run_in_threadpool(hasher.verify, user.password_hash if user else dummy,
                                body.password.get_secret_value())
    except VerificationError:
        user = None
    if not user or not user.active:
        raise HTTPException(401, "账号或密码无效")
    await accounts.refresh_access(user)
    response.headers["Cache-Control"] = "no-store"
    return Token(access_token=await accounts.issue(user), token_type="bearer",
                 expires_in=accounts.TTL, user=Details.model_validate(user, from_attributes=True))


@router.get("/me")
async def me(auth=Depends(security)) -> Details:
    session = await accounts.resolve(auth)
    return Details.model_validate(session.account, from_attributes=True)


@router.post("/logout", status_code=204)
async def logout(auth=Depends(security)):
    session = await accounts.resolve(auth)
    await session.delete()
