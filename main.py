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

    try:
        uid = int(uid_str)
    except ValueError:
        return web.Response(status=400, text="ID formati noto'g'ri")

    async with async_session() as s:
        # 1. Foydalanuvchini bazadan olish
        u_res = await s.execute(select(User).where(User.tg_id == uid))
        u = u_res.scalar()

        if not u:
            return web.Response(status=403, text="Siz ro'yxatdan o'tmagansiz. Botga qaytib /start bosing.")

        # 2. Haqiqiy BLOK (Chetlatilganlik) holatini tekshirish
        # Result jadvalida score = -1 bo'lsa, u qoidabuzar hisoblanadi
        res_check = await s.execute(
            select(Result).where(Result.user_id == uid, Result.score == -1)
        )
        blocked_result = res_check.scalar()

        if blocked_result:
            return web.Response(status=403, text="Siz qoidabuzarlik sababli testdan chetlatilgansiz!")

        # 3. Testni shunchaki topshirib bo'lganlik holati
        if u.is_finished:
            return web.Response(status=403, text="Siz testni yakunlab bo'lgansiz. Natijani botdan ko'ring.")

        # 4. Savollarni olish
        qs_res = await s.execute(select(Question))
        qs = qs_res.scalars().all()

        if not qs:
            return web.Response(status=404, text="Hozirda savollar mavjud emas.")

        # 5. Admin tomonidan belgilangan test vaqtini olish
        sett_res = await s.execute(select(Setting))
        sett = sett_res.scalar()
        duration = sett.test_duration if sett else 15

        # 6. JSON formatida savollarni qaytarish
        return web.json_response({
            "questions": [
                {
                    "reading_text": q.reading_text if q.reading_text else "",
                    "text": q.text,
                    "options": q.options
                } for q in qs
            ],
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
            # Savollarni olish
            qs_res = await s.execute(select(Question))
            qs = qs_res.scalars().all()

            score = 0
            for i, q in enumerate(qs):
                # Web App dan kelgan tartib bo'yicha javoblarni solishtirish
                # q.correct_answer bazadagi to'g'ri javob matni bilan solishtiriladi
                if user_answers.get(str(i)) == q.correct_answer:
                    score += 1

            u_res = await s.execute(select(User).where(User.tg_id == uid))
            u = u_res.scalar()

            if u and not u.is_finished:
                # 1. Foydalanuvchi holatini 'yakunladi' deb o'zgartirish
                await s.execute(update(User).where(User.tg_id == uid).values(is_finished=True))

                # 2. Natijani saqlash
                new_result = Result(
                    user_id=uid,
                    name=u.full_name,
                    score=score,
                    total=len(qs)
                )
                s.add(new_result)
                await s.commit()

                # 3. Telegram xabar
                result_msg = (
                    f"🏁 **Test yakunlandi!**\n\n"
                    f"👤 Foydalanuvchi: **{u.full_name}**\n"
                    f"✅ To'g'ri javoblar: **{score} ta**\n"
                    f"📊 Jami savollar: **{len(qs)} ta**\n\n"
                    f"Natijangiz saqlandi."
                )
                await bot.send_message(uid, result_msg)

        return web.Response(text="ok")
    except Exception as e:
        print(f"CRITICAL ERROR in api_finish: {e}")
        return web.Response(status=500)


# --- API: CHETLATISH (ANTI-CHEAT) ---
async def api_disqualify(request):
    """Xavfsizlik datchiklari ishga tushganda foydalanuvchini bloklash"""
    try:
        # 1. Kelayotgan ma'lumotni xavfsiz o'qish
        raw_body = await request.text()
        if not raw_body:
            return web.Response(status=400, text="Ma'lumot topilmadi")

        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError:
            return web.Response(status=400, text="JSON formati noto'g'ri")

        uid = data.get('uid')
        reason = data.get('reason', 'Noma\'lum qoidabuzarlik')

        if not uid:
            return web.Response(status=400, text="UID majburiy")

        async with async_session() as s:
            # 2. Foydalanuvchini bazadan qidirish
            u_res = await s.execute(select(User).where(User.tg_id == uid))
            u = u_res.scalar()

            # 3. Faqat hali testda bo'lgan foydalanuvchini bloklaymiz
            # (is_finished False bo'lishi kerak, bu takroriy bloklanishni oldini oladi)
            if u and u.is_finished is False:
                # Bazada holatni yangilash
                await s.execute(
                    update(User)
                    .where(User.tg_id == uid)
                    .values(is_finished=True)
                )

                # Chetlatish natijasini qo'shish (-1 ball chetlatilganlik belgisi)
                disqualify_result = Result(
                    user_id=uid,
                    name=u.full_name,
                    score=-1,
                    total=0
                )
                s.add(disqualify_result)

                # Barcha o'zgarishlarni bazaga yozish (Commit)
                await s.commit()

                # 4. Foydalanuvchiga Telegram orqali xabar yuborish
                dis_msg = (
                    f"🚫 **DIQQAT: SIZ TESTDAN CHETLATILDINGIZ!**\n\n"
                    f"Sabab: **{reason}**\n\n"
                    f"Test qoidalari (Home/Recent Apps/Screenshot) buzilgani aniqlandi."
                )
                try:
                    await bot.send_message(uid, dis_msg)
                except Exception as send_err:
                    print(f"Xabar yuborib bo'lmadi (Bot bloklangan bo'lishi mumkin): {send_err}")

        return web.Response(text="ok")

    except Exception as e:
        print(f"CRITICAL ERROR in api_disqualify: {e}")
        return web.Response(status=500, text="Serverda xatolik")

# --- ASOSIY ISHGA TUSHIRISH ---
async def main():
    # 1. Bazani tayyorlash
    await db_main()

    # 2. Web server
    app = web.Application()

    # Statik fayllar va API yo'llari
    # Web App papkangiz ichidagi index.html ni o'qiydi
    app.router.add_get('/', lambda r: web.FileResponse('./web_app/index.html'))
    app.router.add_get('/api/questions', api_qs)
    app.router.add_post('/api/finish', api_finish)
    app.router.add_post('/api/disqualify', api_disqualify)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', 8080)
    await site.start()

    print("✅ Web Server 8080 portda ishga tushdi (Reading + Security enabled).")

    # 3. Botni ishga tushirish
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("\n❌ Tizim to'xtatildi.")