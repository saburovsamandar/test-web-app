from bot.database.models import async_session
from bot.database.models import User, Question
from sqlalchemy import select


async def set_user(tg_id, full_name, phone):
    async with async_session() as session:
        user = await session.scalar(select(User).where(User.tg_id == tg_id))

        if not user:
            session.add(User(tg_id=tg_id, full_name=full_name, phone=phone))
            await session.commit()


async def get_questions():
    async with async_session() as session:
        return await session.scalars(select(Question))