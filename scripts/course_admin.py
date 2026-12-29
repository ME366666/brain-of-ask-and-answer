"""Interactive first administrator creation for the isolated class environment."""
import asyncio
from getpass import getpass
import os

from argon2 import PasswordHasher
from tortoise import Tortoise
from tortoise.transactions import in_transaction


async def create(username, password):
    os.environ["QA_PROFILE"] = "course"
    from backend.app.settings import TORTOISE_ORM
    from backend.app import accounts, config
    from backend.app.services import course
    from backend.app.api.auth import Credentials
    if not config.COURSE:
        raise RuntimeError("Run as a standalone command")
    data = Credentials(username=username, password=password)
    name = data.username.casefold()
    digest = PasswordHasher().hash(password)
    await Tortoise.init(**TORTOISE_ORM)
    try:
        await Tortoise.generate_schemas(safe=True)
        async with in_transaction():
            if await course.rows("SELECT id FROM `user` WHERE role='ADMIN' AND status='NORMAL' FOR UPDATE"):
                raise SystemExit("已有管理员，请登录后通过用户管理分配权限")
            uid = await course.register(name, digest)
            await course.role(uid, "admin")
            await accounts.Account.create(id=uid, username=name, password_hash=digest, role="admin")
            for item in await course.catalog():
                await accounts.Membership.create(account_id=uid, tenant="demo", kb_id=str(item["id"]),
                                                 permission="manage")
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    asyncio.run(create(input("管理员用户名: "), getpass("密码（至少 8 位）: ")))
