from clients import db, LOGGER

users_col = db["users"]
chats_col = db["chats"]


async def add_user(user_id: int):
    try:
        await users_col.update_one(
            {"_id": user_id}, {"$set": {"_id": user_id}}, upsert=True
        )
    except Exception as e:
        LOGGER.warning(f"add_user DB error: {e}")


async def add_chat(chat_id: int):
    try:
        await chats_col.update_one(
            {"_id": chat_id}, {"$set": {"_id": chat_id}}, upsert=True
        )
    except Exception as e:
        LOGGER.warning(f"add_chat DB error: {e}")


async def get_all_users():
    try:
        return [doc["_id"] async for doc in users_col.find({})]
    except Exception as e:
        LOGGER.warning(f"get_all_users DB error: {e}")
        return []


async def get_all_chats():
    try:
        return [doc["_id"] async for doc in chats_col.find({})]
    except Exception as e:
        LOGGER.warning(f"get_all_chats DB error: {e}")
        return []
