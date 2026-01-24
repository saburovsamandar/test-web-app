import os
import xlsxwriter
from docx import Document
from aiogram import Router, types, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from sqlalchemy import select, update, delete, func
from bot.database.models import async_session, Question, User, Result, Setting
import json

router = Router()


class AdminState(StatesGroup):
    waiting_doc = State()
    waiting_time = State()
    unblock_id = State()


# --- ADMIN PANEL ASOSIY ---
@router.message(F.text == "/admin")
async def admin_panel(message: types.Message):
    if str(message.from_user.id) != str(os.getenv("ADMIN_ID")):
        return

    kb = [
        [types.KeyboardButton(text="➕ Savol qo'shish"), types.KeyboardButton(text="📊 Monitor")],
        [types.KeyboardButton(text="🚀 Testni BOSHLASH"), types.KeyboardButton(text="📊 Excel yuklash")],
        [types.KeyboardButton(text="🔓 Blokdan chiqarish"), types.KeyboardButton(text="🔄 Bazani tozalash")]
    ]
    await message.answer(
        "🛠 **Admin Paneli:**\n\nBarcha funksiyalar faol holatda. Kerakli tugmani tanlang:",
        reply_markup=types.ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)
    )


# --- MONITOR ---
@router.message(F.text == "📊 Monitor")
async def monitor(message: types.Message):
    if str(message.from_user.id) != str(os.getenv("ADMIN_ID")):
        return

    async with async_session() as s:
        # 1. Umumiy statistika
        q_count = (await s.execute(select(func.count(Question.id)))).scalar() or 0
        u_count = (await s.execute(select(func.count(User.id)))).scalar() or 0

        # Tugatganlar va Haydalganlarni sanash
        finished_res = await s.execute(select(func.count(Result.id)).where(Result.score >= 0))
        finished_count = finished_res.scalar() or 0

        cheater_res = await s.execute(select(func.count(Result.id)).where(Result.score == -1))
        cheater_count = cheater_res.scalar() or 0

        txt = (
            f"📊 **MONITORING PANELI**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📝 Savollar bazasi: **{q_count} ta**\n"
            f"👥 Jami o'quvchilar: **{u_count} ta**\n"
            f"✅ Tugatganlar: **{finished_count} ta**\n"
            f"🚫 Chetlatilganlar: **{cheater_count} ta**\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"📋 **FOYDALANUVCHILAR HOLATI:**\n"
        )

        # 2. Foydalanuvchilar ro'yxatini shakllantirish
        users_query = await s.execute(select(User, Result).outerjoin(Result, User.tg_id == Result.user_id))
        users_data = users_query.all()

        user_list = []
        for u_obj, r_obj in users_data:
            if r_obj:
                if r_obj.score == -1:
                    status = "🚫 *CHETLATILGAN*"
                else:
                    status = f"✅ *TUGATDI* ({r_obj.score}/{r_obj.total})"
            elif u_obj.is_finished:
                # Natija yozilmagan lekin is_finished bo'lsa (masalan, test yopilgan)
                status = "🏁 *YAKUNLANGAN*"
            else:
                status = "🟢 *TESTDA / KUTMOQDA*"

            user_list.append(f"• {u_obj.full_name}: {status}")

        # Telegram limitini (4096 belgi) hisobga olgan holda yuborish
        final_txt = txt + ("\n".join(user_list) if user_list else "Foydalanuvchilar mavjud emas.")

        if len(final_txt) > 4000:
            # Agar ro'yxat juda uzun bo'lsa, uni bo'laklab yuborish yoki qisqartirish
            await message.answer(final_txt[:4000] + "\n\n...(ro'yxat davomi Excelda)")
        else:
            await message.answer(final_txt, parse_mode="Markdown")


# --- EXCEL YUKLASH ---
@router.message(F.text == "📊 Excel yuklash")
async def get_excel(message: types.Message, bot: Bot):
    async with async_session() as s:
        # outerjoin orqali hamma foydalanuvchilarni olamiz (test topshirgan yoki yo'q)
        query = select(User, Result).outerjoin(Result, User.tg_id == Result.user_id)
        res_query = await s.execute(query)
        data = res_query.all()

        if not data:
            return await message.answer("❌ Bazada foydalanuvchilar yo'q.")

        path = f"Hisobot_{message.from_user.id}.xlsx"
        wb = xlsxwriter.Workbook(path)
        ws = wb.add_worksheet("Umumiy Natijalar")

        # --- STIL VA FORMATLAR ---
        header_fmt = wb.add_format({
            'bold': True, 'bg_color': '#1F4E78', 'font_color': 'white',
            'border': 1, 'align': 'center', 'valign': 'vcenter'
        })
        normal_fmt = wb.add_format({'border': 1, 'align': 'center'})

        # Chetlatilganlar uchun qizil format
        alert_fmt = wb.add_format({
            'bg_color': '#FFC7CE', 'font_color': '#9C0006', 'border': 1, 'align': 'center'
        })

        # Topshirmaganlar uchun kulrang format
        missing_fmt = wb.add_format({
            'bg_color': '#F2F2F2', 'font_color': '#7F7F7F', 'border': 1, 'align': 'center'
        })

        # --- SARLAVHALAR ---
        headers = ["№", "Ism-Familiya", "Telegram ID", "Telefon raqami", "Ball", "Jami", "Holati"]
        ws.set_row(0, 25)  # Birinchi qator balandligi
        for i, h in enumerate(headers):
            ws.write(0, i, h, header_fmt)
            ws.set_column(i, i, 20)  # Ustun kengligi

        # --- MA'LUMOTLARNI YOZISH ---
        for idx, (user_obj, res_obj) in enumerate(data, 1):
            if res_obj:
                if res_obj.score == -1:
                    status, score, fmt = "CHETLATILGAN", 0, alert_fmt
                else:
                    status, score, fmt = "YAKUNLADI", res_obj.score, normal_fmt
                total_qs = res_obj.total
            else:
                # Agar Result jadvalida yo'q bo'lsa, demak testga kirmagan
                status, score, total_qs, fmt = "TOPSHIRMADI", 0, 0, missing_fmt

            ws.write(idx, 0, idx, fmt)
            ws.write(idx, 1, user_obj.full_name, fmt)
            ws.write(idx, 2, user_obj.tg_id, fmt)
            ws.write(idx, 3, user_obj.phone, fmt)
            ws.write(idx, 4, score, fmt)
            ws.write(idx, 5, total_qs, fmt)
            ws.write(idx, 6, status, fmt)

        # Jadval oxirida kichik statistika qo'shish
        total_users = len(data)
        ws.write(total_users + 2, 0, "Jami foydalanuvchilar:", header_fmt)
        ws.write(total_users + 2, 1, total_users, normal_fmt)

        wb.close()

        # Faylni yuborish va o'chirish
        try:
            await bot.send_document(
                chat_id=message.chat.id,
                document=types.FSInputFile(path),
                caption=f"📊 **Test hisoboti tayyor!**\n📅 Sana: {message.date.strftime('%d.%m.%Y')}"
            )
        finally:
            if os.path.exists(path):
                os.remove(path)



# --- SAVOL QO'SHISH (YANGILANGAN FORMAT) ---
@router.message(F.text == "➕ Savol qo'shish")
async def add_qs(message: types.Message, state: FSMContext):
    if str(message.from_user.id) != str(os.getenv("ADMIN_ID")):
        return

    await message.answer(
        "📝 **Word (.docx) faylini yuboring.**\n\n"
        "**✅ Smart Format qoidalari:**\n"
        "1. Savollarni `---` bilan ajrating.\n"
        "2. Variantlarni `-`, `*` yoki `•` bilan boshlang.\n"
        "3. `MATN:` qismi ixtiyoriy (bo'sh qoldirsa ham bo'ladi).\n"
        "4. `JAVOB:` variant bilan harfma-harf bir xil bo'lsin.\n\n"
        "📥 *Faylni biriktirib yuboring:*",
        parse_mode="Markdown"
    )
    await state.set_state(AdminState.waiting_doc)


@router.message(AdminState.waiting_doc, F.document)
async def process_doc(message: types.Message, state: FSMContext, bot: Bot):
    # Faqat docx fayl ekanligini tekshirish
    if not message.document.file_name.endswith('.docx'):
        return await message.answer("❌ Faqat Word (.docx) formatidagi fayl yuboring!")

    status_msg = await message.answer("🔄 Fayl tahlil qilinmoqda...")
    path = f"tmp_{message.document.file_id}.docx"

    try:
        await bot.download(message.document, destination=path)
        doc = Document(path)

        async with async_session() as s:
            # Matnni yig'ish (paragraflar orasidagi bo'shliqlarni tozalash)
            paragraphs = [p.text.strip() for p in doc.paragraphs]
            full_text = "\n".join([p for p in paragraphs if p])

            # Bloklarga ajratish
            blocks = full_text.split("---")
            count = 0
            error_blocks = 0

            for b in blocks:
                lines = [l.strip() for l in b.split("\n") if l.strip()]
                if not lines:
                    continue

                r_text, q_text, opts, ans = None, "", [], ""

                for line in lines:
                    l_up = line.upper()
                    # MATN qismini olish
                    if l_up.startswith("MATN:"):
                        val = line[5:].strip()
                        r_text = val if val else None
                    # SAVOL qismini olish
                    elif l_up.startswith("SAVOL:"):
                        q_text = line[6:].strip()
                    # Variantlarni yig'ish
                    elif line.startswith(("-", "*", "•")):
                        opts.append(line[1:].strip())
                    # To'g'ri javobni olish
                    elif "JAVOB:" in l_up:
                        ans = line.split(":", 1)[1].strip()

                # Aqlli tekshiruv: Savol matni va kamida 2 ta variant bo'lishi shart
                if q_text and len(opts) >= 2:
                    s.add(Question(
                        reading_text=r_text,
                        text=q_text,
                        options=json.dumps(opts),  # Xavfsiz JSON format
                        correct_answer=ans
                    ))
                    count += 1
                else:
                    error_blocks += 1

            await s.commit()

        # Yakuniy hisobot
        msg = f"✅ Yuklash yakunlandi!\n📦 **{count} ta** savol saqlandi."
        if error_blocks > 0:
            msg += f"\n⚠️ **{error_blocks} ta** blokda xatolik aniqlandi (formatni tekshiring)."

        await status_msg.edit_text(msg, parse_mode="Markdown")

    except Exception as e:
        await status_msg.edit_text(f"❌ Kutilmagan xatolik: {str(e)}")
    finally:
        if os.path.exists(path):
            os.remove(path)
        await state.clear()

# --- TESTNI BOSHLASH ---

@router.message(F.text == "🚀 Testni BOSHLASH")
async def start_test(message: types.Message, state: FSMContext):
    if str(message.from_user.id) != str(os.getenv("ADMIN_ID")):
        return

    await message.answer(
        "⏱ **Test davomiyligini kiriting (minutlarda):**\n\n"
        "ℹ️ Xabar faqat testni topshirmagan va blokdan ochilgan foydalanuvchilarga yuboriladi."
    )
    await state.set_state(AdminState.waiting_time)


@router.message(AdminState.waiting_time)
async def start_final(message: types.Message, state: FSMContext, bot: Bot):
    # 1. Kiritilgan ma'lumotni tekshirish
    if not message.text.isdigit():
        return await message.answer("⚠️ Iltimos, faqat raqam kiriting (masalan: 15):")

    mins = int(message.text)

    async with async_session() as s:
        # 2. Test vaqtini sozlamalarga saqlash
        await s.execute(delete(Setting))
        s.add(Setting(test_duration=mins))

        # 3. Faqat testni topshirmagan foydalanuvchilarni olish
        # Blokdan ochilganlar is_finished=False bo'lgani uchun shu ro'yxatga kiradi
        users_query = await s.execute(select(User).where(User.is_finished == False))
        users = users_query.scalars().all()

        if not users:
            await state.clear()
            return await message.answer("❌ Test topshirishi kerak bo'lgan faol foydalanuvchilar topilmadi.")

        # 4. Web App tugmasini tayyorlash
        kb = types.InlineKeyboardMarkup(inline_keyboard=[
            [types.InlineKeyboardButton(
                text="🚀 Testni boshlash",
                web_app=types.WebAppInfo(url=os.getenv("WEB_URL"))
            )]
        ])

        sent_count = 0
        error_count = 0

        # Adminni kutib qolmasligi uchun jarayon boshlanganini bildiramiz
        status_msg = await message.answer(f"🔄 Xabar yuborish boshlandi (0/{len(users)})...")

        # 5. Xabarlarni tarqatish
        for u in users:
            try:
                await bot.send_message(
                    u.tg_id,
                    f"🔔 **DIQQAT: TEST BOSHLANDI!**\n\n"
                    f"⏰ Ajratilgan vaqt: **{mins} minut**\n"
                    f"⚠️ **Qoida:** Test davomida ekrandan chiqish, skrinshot olish yoki boshqa ilovaga o'tish chetlatilishga sabab bo'ladi!",
                    reply_markup=kb
                )
                sent_count += 1
            except Exception:
                error_count += 1

            # Har 10 ta xabarda admin panelini yangilab turish (agar foydalanuvchi ko'p bo'lsa)
            if sent_count % 10 == 0:
                try:
                    await status_msg.edit_text(f"🔄 Jarayon: ({sent_count}/{len(users)}) yuborildi...")
                except:
                    pass

        await s.commit()

    # 6. Yakuniy hisobot
    report = (
        f"✅ **Test muvaffaqiyatli yuborildi!**\n\n"
        f"📊 **Statistika:**\n"
        f"• Jami mo'ljallangan: {len(users)} ta\n"
        f"• Muvaffaqiyatli yetkazildi: **{sent_count} ta**\n"
        f"• Yetkazib berilmadi: {error_count} ta (botni bloklaganlar)"
    )

    await status_msg.edit_text(report)
    await state.clear()


# --- BLOKDAN CHIQARISH ---
@router.message(F.text == "🔓 Blokdan chiqarish")
async def unblock_list(message: types.Message):
    # Adminligini tekshirish
    if str(message.from_user.id) != str(os.getenv("ADMIN_ID")):
        return

    async with async_session() as s:
        # Faqat chetlatilgan (score == -1) o'quvchilarni bazadan olamiz
        query = select(User, Result).join(Result, User.tg_id == Result.user_id).where(Result.score == -1)
        res_query = await s.execute(query)
        cheaters = res_query.all()

        if not cheaters:
            return await message.answer("✅ Hozirda bloklangan (chetlatilgan) foydalanuvchilar yo'q.")

        await message.answer(f"🚫 **Bloklanganlar ro'yxati ({len(cheaters)} ta):**\nOchish uchun tugmani bosing:")

        # Har bir bloklangan odamni bittalab, o'zining ochish tugmasi bilan chiqaramiz
        for u_obj, r_obj in cheaters:
            kb = types.InlineKeyboardMarkup(inline_keyboard=[
                [types.InlineKeyboardButton(text=f"🔓 {u_obj.full_name}ni ochish",
                                            callback_data=f"fast_unblock_{u_obj.tg_id}")]
            ])

            await message.answer(
                f"👤 **Ism:** {u_obj.full_name}\n"
                f"🆔 **ID:** `{u_obj.tg_id}`\n"
                f"📱 **Tel:** {u_obj.phone}",
                reply_markup=kb,
                parse_mode="Markdown"
            )


# --- TUGMA BOSILGANDA OCHISH ---
@router.callback_query(F.data.startswith("fast_unblock_"))
async def process_fast_unblock(callback: types.CallbackQuery, bot: Bot):
    # Callback ma'lumotidan foydalanuvchi ID-sini ajratib olamiz
    uid = int(callback.data.split("_")[2])

    async with async_session() as s:
        # 1. User statusini 'is_finished = False' qilamiz
        await s.execute(update(User).where(User.tg_id == uid).values(is_finished=False))
        # 2. Result jadvalidagi -1 balli natijani butunlay o'chiramiz
        await s.execute(delete(Result).where(Result.user_id == uid))
        await s.commit()

    # Foydalanuvchiga xushxabarni yuboramiz
    try:
        await bot.send_message(uid, "✅ Siz blokdan chiqdingiz! Endi testni qaytadan boshlashingiz mumkin.")
    except:
        pass

    # Admin xabarini "Ochildi" holatiga o'zgartiramiz (ekran tozaligi uchun)
    await callback.message.edit_text(f"✅ Foydalanuvchi (ID: {uid}) muvaffaqiyatli blokdan ochildi.")
    await callback.answer("Blokdan ochildi!")
# --- BAZANI TOZALASH ---
@router.message(F.text == "🔄 Bazani tozalash")
async def clear_db_request(message: types.Message):
    # Admin ekanligini tekshirish
    if str(message.from_user.id) != str(os.getenv("ADMIN_ID")):
        return

    # Tasdiqlash tugmalari
    kb = types.InlineKeyboardMarkup(inline_keyboard=[
        [
            types.InlineKeyboardButton(text="✅ Ha, o'chirish", callback_data="confirm_db_clear"),
            types.InlineKeyboardButton(text="❌ Bekor qilish", callback_data="cancel_db_clear")
        ]
    ])

    await message.answer(
        "⚠️ **DIQQAT: Barcha ma'lumotlar o'chib ketadi!**\n\n"
        "Baza tozalansa:\n"
        "1. Barcha savollar o'chadi.\n"
        "2. Barcha foydalanuvchilar o'chadi.\n"
        "3. Barcha test natijalari o'chadi.\n\n"
        "Haqiqatdan ham hammasini o'chirmoqchimisiz?",
        reply_markup=kb
    )


# --- TUGMA BOSILGANDA ISHLAYDIGAN QISM ---
@router.callback_query(F.data.in_(["confirm_db_clear", "cancel_db_clear"]))
async def process_db_clear_callback(callback: types.CallbackQuery):
    # Adminligini qayta tekshirish
    if str(callback.from_user.id) != str(os.getenv("ADMIN_ID")):
        return await callback.answer("Sizga ruxsat yo'q!", show_alert=True)

    if callback.data == "confirm_db_clear":
        try:
            async with async_session() as s:
                # Navbat bilan o'chirish
                await s.execute(delete(Result))
                await s.execute(delete(Question))
                await s.execute(delete(User))
                await s.execute(delete(Setting))
                await s.commit()

            await callback.message.edit_text(
                "♻️ **Baza muvaffaqiyatli tozalandi!** Hamma ma'lumotlar o'chirib yuborildi.")
        except Exception as e:
            await callback.message.edit_text(f"❌ Xatolik yuz berdi: {e}")

    else:
        # Bekor qilish bosilsa
        await callback.message.edit_text("❌ **Amal bekor qilindi.** Ma'lumotlar o'z joyida qoldi.")

    await callback.answer()