import asyncio, os, json, logging
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types
from aiohttp import web
from sqlalchemy import select, update
from bot.database.models import db_main, async_session, User, Question
from bot.handlers import user, admin

load_dotenv()
bot = Bot(token=os.getenv("BOT_TOKEN"))
dp = Dispatcher()


async def handle_cheat_api(request):
    try:
        body = await request.text()
        data = json.loads(body)
        u_id = data.get("user_id")

        async with async_session() as session:
            await session.execute(update(User).where(User.tg_id == u_id).values(is_blocked=True))
            await session.commit()

        await bot.send_message(u_id, f"❌ **TEST BEKOR QILINDI VA SIZ BLOKLANDINGIZ!**\nSabab: {data.get('reason')}")
        return web.Response(text="OK")
    except:
        return web.Response(text="Error", status=500)


async def get_questions_api(request):
    async with async_session() as session:
        qs = await session.scalars(select(Question))
        return web.json_response([{"id": q.id, "text": q.text, "options": q.options.split(",")} for q in qs])


async def main():
    logging.basicConfig(level=logging.INFO)
    await db_main()
    dp.include_routers(user.router, admin.router)

    app = web.Application()
    app.router.add_get('/', lambda r: web.FileResponse('./web_app/index.html'))
    app.router.add_get('/api/questions', get_questions_api)
    app.router.add_post('/api/cheat', handle_cheat_api)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, 'localhost', 8080).start()

    print("🚀 Tizim ishga tushdi...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())