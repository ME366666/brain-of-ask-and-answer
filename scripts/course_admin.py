"""Interactive first administrator creation for the isolated class environment."""
import argparse
import asyncio
from getpass import getpass
import os

from argon2 import PasswordHasher
from tortoise import Tortoise
from tortoise.transactions import in_transaction


async def create(username=None, password=None, if_missing=False):
    os.environ["QA_PROFILE"] = "course"
    from backend.app.settings import TORTOISE_ORM
    from backend.app import accounts, config
    from backend.app.services import course
    from backend.app.api.auth import Credentials
    if not config.COURSE:
        raise RuntimeError("Run as a standalone command")
    await Tortoise.init(**TORTOISE_ORM)
    try:
        await Tortoise.generate_schemas(safe=True)
        if await course.rows("SELECT id FROM `user` WHERE role='ADMIN' AND status='NORMAL'"):
            if not if_missing:
                print("已有管理员，请使用现有账号登录。")
            return
        if username is None:
            username = input("首次创建管理员，用户名: ")
            password = getpass("密码（至少 8 位）: ")
            if password != getpass("再次输入密码: "):
                raise SystemExit("两次密码不一致")
        try:
            data = Credentials(username=username, password=password)
        except ValueError:
            raise SystemExit("用户名须为 2 至 64 位字母、数字、点、下划线或短横线，密码为 8 至 128 位") from None
        name = data.username.casefold()
        digest = PasswordHasher().hash(password)
        async with in_transaction():
            if await course.rows("SELECT id FROM `user` WHERE role='ADMIN' AND status='NORMAL' FOR UPDATE"):
                raise SystemExit("已有管理员，请登录后通过用户管理分配权限")
            uid = await course.register(name, digest)
            await course.role(uid, "admin")
            await accounts.Account.create(id=uid, username=name, password_hash=digest, role="admin")
            for item in await course.catalog():
                await accounts.Membership.create(account_id=uid, tenant="demo", kb_id=str(item["id"]),
                                                 permission="manage")
        print("课程管理员已创建，请用刚设置的账号密码登录。")
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-missing", action="store_true")
    asyncio.run(create(if_missing=parser.parse_args().if_missing))
