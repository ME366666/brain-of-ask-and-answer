"""Promote an existing local account by exact ID on a trusted server."""
import argparse
import asyncio
from tortoise import Tortoise
from backend.app import config
from backend.app.accounts import Account


async def promote(user_id):
    if config.COURSE:
        raise SystemExit("Use python -m scripts.course_admin for course databases")
    await Tortoise.init(**config.orm_options(["backend.app.accounts"]))
    try:
        if not await Account.filter(id=user_id, active=True, tenant="demo").update(role="admin"):
            raise SystemExit("Active demo account not found")
        print("Admin enabled:", user_id)
    finally:
        await Tortoise.close_connections()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user_id")
    asyncio.run(promote(parser.parse_args().user_id))
