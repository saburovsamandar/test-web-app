import asyncio
import os
import json
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiohttp import web
from sqlalchemy import select, update, delete
from bot.database.models import db_main, async_session, User, Question, Result, Setting
from bot.handlers import admin, user

# .env faylidan o'zgaruvchilarni yuklash
load_dotenv()

# Bot va Dispatcher obyektlarini yaratish
bot = Bot(token=os.getenv("BOT_TOKEN"))
dp = Dispatcher()

# Handlerlarni ulash
dp.include_router(admin.router)
dp.include_router(user.router)


# --- API: SAVOLLARNI OLISH ---
async def api_qs(request):
    """Foydalanuvchi testni boshlaganda savollarni yuborish uchun API"""
    uid_str = request.query.get('uid')
    if not uid_str:
        return web.Response(status=400, text="Foydalanuvchi ID (uid) topilmadi")

    uid = int(uid_str)
    async with async_session() as s:
        # Foydalanuvchini bazadan tekshirish
        u_res = await s.execute(select(User).where(User.tg_id == uid))
        u = u_res.scalar()

        # Foydalanuvchi ro'yxatdan o'tmagan bo'lsa yoki testni tugatgan bo'lsa kirishni taqiqlash
        if not u or u.is_finished:
            return web.Response(status=403, text="Siz chetlatilgansiz yoki testni yakunlagansiz!")

        # Savollarni olish
        qs_res = await s.execute(select(Question))
        qs = qs_res.scalars().all()

        # Admin tomonidan belgilangan test vaqtini olish
        sett_res = await s.execute(select(Setting))
        sett = sett_res.scalar()
        duration = sett.test_duration if sett else 15

        # Savollarni JSON formatida qaytarish
        return web.json_response({
            "questions": [{"text": q.text, "options": q.options} for q in qs],
            "duration": duration
        })


# --- API: TESTNI YAKUNLASH ---
async def api_finish(request):
    """Test muvaffaqiyatli yakunlanganda natijani hisoblash va saqlash"""
    try:
        data = await request.json()
        uid = data.get('uid')
        user_answers = data.get('answers', {})

        async with async_session() as s:
            # To'g'ri javoblar bilan solishtirish uchun savollarni olish
            qs_res = await s.execute(select(Question))
            qs = qs_res.scalars().all()

            score = 0
            for i, q in enumerate(qs):
                # Savol tartib raqami bo'yicha foydalanuvchi javobini tekshirish
                if user_answers.get(str(i)) == q.correct_answer:
                    score += 1

            # Foydalanuvchi ma'lumotlarini olish
            u_res = await s.execute(select(User).where(User.tg_id == uid))
            u = u_res.scalar()

            if u and not u.is_finished:
                # 1. Foydalanuvchi holatini 'yakunladi' deb o'zgartirish
                await s.execute(update(User).where(User.tg_id == uid).values(is_finished=True))

                # 2. Natijani 'Results' jadvaliga saqlash
                new_result = Result(
                    user_id=uid,
                    name=u.full_name,
                    score=score,
                    total=len(qs)
                )
                s.add(new_result)
                await s.commit()

                # 3. Telegram orqali xabar yuborish
                result_msg = (
                    f"🏁 **Test yakunlandi!**\n\n"
                    f"👤 Foydalanuvchi: **{u.full_name}**\n"
                    f"✅ To'g'ri javoblar: **{score} ta**\n"
                    f"📊 Jami savollar: **{len(qs)} ta**\n\n"
                    f"Natijangiz saqlandi va adminlarga yuborildi."
                )
                await bot.send_message(uid, result_msg)

        return web.Response(text="ok")
    except Exception as e:
        print(f"CRITICAL ERROR in api_finish: {e}")
        return web.Response(status=500)


# --- API: CHETLATISH (ANTY-CHEAT) ---
async def api_disqualify(request):
    """Ilovadan chiqqan yoki chatga o'tgan foydalanuvchini bloklash"""
    try:
        # Navigator.sendBeacon orqali keladigan ma'lumotni o'qish
        body = await request.text()
        data = json.loads(body)
        uid = data.get('uid')

        async with async_session() as s:
            u_res = await s.execute(select(User).where(User.tg_id == uid))
            u = u_res.scalar()

            # Agar foydalanuvchi hali bloklanmagan bo'lsa
            if u and not u.is_finished:
                # 1. Bazada bloklash
                await s.execute(update(User).where(User.tg_id == uid).values(is_finished=True))

                # 2. Excelda 'CHETLATILGAN' chiqishi uchun score = -1 bilan saqlash
                disqualify_result = Result(
                    user_id=uid,
                    name=u.full_name,
                    score=-1,  # Exceldagi qizil rang belgisi
                    total=0
                )
                s.add(disqualify_result)
                await s.commit()

                # 3. Telegramga ogohlantirish yuborish
                try:
                    dis_msg = (
                        "🚫 **DIQQAT: SIZ CHETLATILDINGIZ!**\n\n"
                        "Test vaqtida ilovadan chiqqaningiz yoki boshqa chatga o'tganingiz aniqlandi. "
                        "Qoidalarga ko'ra natijangiz bekor qilindi va qayta kirish taqiqlandi."
                    )
                    await bot.send_message(uid, dis_msg)
                except Exception as e:
                    print(f"Xabar yuborishda xato: {e}")

        return web.Response(text="ok")
    except Exception as e:
        print(f"CRITICAL ERROR in api_disqualify: {e}")
        return web.Response(status=500)


# --- ASOSIY ISHGA TUSHIRISH ---
async def main():
    # 1. Ma'lumotlar bazasini tayyorlash
    await db_main()

    # 2. Web serverni sozlash
    app = web.Application()

    # Static va API yo'nalishlari
    app.router.add_get('/', lambda r: web.FileResponse('./web_app/index.html'))
    app.router.add_get('/api/questions', api_qs)
    app.router.add_post('/api/finish', api_finish)
    app.router.add_post('/api/disqualify', api_disqualify)

    # 3. Serverni ishga tushirish (8080 portida)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', 8080)
    await site.start()

    print("✅ Web Server 8080 portda ishga tushdi.")
    print("🚀 Bot Polling rejimida ishlamoqda...")

    # 4. Botni ishga tushirish
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("\n❌ Tizim to'xtatildi.")