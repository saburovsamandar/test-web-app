import os
import xlsxwriter
from docx import Document
from aiogram import Router, types, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from sqlalchemy import select, update, delete, func
from bot.database.models import async_session, Question, User, Result, Setting

router = Router()


class AdminState(StatesGroup):
    waiting_doc = State()
    waiting_time = State()
    unblock_id = State()


# --- ADMIN PANEL ASOSIY ---
@router.message(F.text == "/admin")
async def admin_panel(message: types.Message):
    # Admin ID tekshiruvi (.env faylidan olinadi)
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


# --- MONITOR: SAVOLLAR SONI VA FOYDALANUVCHILAR ---
@router.message(F.text == "📊 Monitor")
async def monitor(message: types.Message):
    async with async_session() as s:
        # Savollar sonini hisoblash
        q_count_res = await s.execute(select(func.count(Question.id)))
        q_count = q_count_res.scalar()

        # Foydalanuvchilarni bazadan olish
        users_res = await s.execute(select(User))
        users = users_res.scalars().all()

        txt = f"📊 **Monitor Paneli**\n\n"
        txt += f"📝 Umumiy savollar soni: **{q_count} ta**\n"
        txt += f"👤 Jami ro'yxatdan o'tganlar: **{len(users)} ta**\n"
        txt += "--------------------------------\n"

        user_list = []
        for u in users:
            status = "🚫 BLOK (Chetlatilgan/Tugatgan)" if u.is_finished else "🟢 Faol"
            user_list.append(f"• {u.full_name} (`{u.tg_id}`): {status}")

        final_txt = txt + ("\n".join(user_list) if users else "Hali foydalanuvchilar yo'q.")
        await message.answer(final_txt)


# --- EXCEL YUKLASH: NATIJALAR VA TELEFON RAQAMLARI ---
@router.message(F.text == "📊 Excel yuklash")
async def get_excel(message: types.Message, bot: Bot):
    async with async_session() as s:
        # User va Result jadvallarini bog'lab ma'lumot olish
        query = select(Result, User.phone).join(User, Result.user_id == User.tg_id)
        res_query = await s.execute(query)
        results_data = res_query.all()

        if not results_data:
            return await message.answer("❌ Hali natijalar bazada mavjud emas.")

        path = "Natijalar.xlsx"
        wb = xlsxwriter.Workbook(path)
        ws = wb.add_worksheet("Test Natijalari")

        # Dizayn formatlari
        header_fmt = wb.add_format({
            'bold': True, 'bg_color': '#4F81BD', 'font_color': 'white',
            'border': 1, 'align': 'center', 'valign': 'vcenter'
        })
        normal_fmt = wb.add_format({
            'border': 1, 'align': 'center', 'valign': 'vcenter'
        })
        alert_fmt = wb.add_format({
            'bg_color': '#FFC7CE', 'font_color': '#9C0006', 'border': 1,
            'bold': True, 'align': 'center', 'valign': 'vcenter'
        })

        # Sarlavhalar
        headers = ["Ism-Familiya", "To'g'ri javob", "Jami savollar", "Telefon raqami", "Holati"]
        for i, h in enumerate(headers):
            ws.write(0, i, h, header_fmt)
            ws.set_column(i, i, 20)

        # Ma'lumotlarni yozish
        for idx, row in enumerate(results_data, 1):
            res_obj, phone = row
            # Chetlatilgan foydalanuvchi tekshiruvi (score == -1)
            if res_obj.score == -1:
                ws.write(idx, 0, res_obj.name, alert_fmt)
                ws.write(idx, 1, "0", alert_fmt)
                ws.write(idx, 2, "0", alert_fmt)
                ws.write(idx, 3, phone, alert_fmt)
                ws.write(idx, 4, "CHETLATILGAN", alert_fmt)
            else:
                ws.write(idx, 0, res_obj.name, normal_fmt)
                ws.write(idx, 1, res_obj.score, normal_fmt)
                ws.write(idx, 2, res_obj.total, normal_fmt)
                ws.write(idx, 3, phone, normal_fmt)
                ws.write(idx, 4, "YAKUNLADI", normal_fmt)

        wb.close()

        await bot.send_document(
            chat_id=message.chat.id,
            document=types.FSInputFile(path),
            caption=f"📊 Umumiy {len(results_data)} ta natija yuklandi.\n\nTelefon raqamlari bilan birga."
        )

        if os.path.exists(path):
            os.remove(path)


# --- SAVOL QO'SHISH ---
@router.message(F.text == "➕ Savol qo'shish")
async def add_qs(message: types.Message, state: FSMContext):
    await message.answer(
        "📝 Word (.docx) faylini yuboring.\n\n"
        "**Format:**\nSavol matni\n- Variant 1\n- Variant 2\n- Variant 3\nJAVOB: Variant matni\n---\nKeyingi savol..."
    )
    await state.set_state(AdminState.waiting_doc)


@router.message(AdminState.waiting_doc, F.document)
async def process_doc(message: types.Message, state: FSMContext, bot: Bot):
    path = f"tmp_{message.document.file_id}.docx"
    await bot.download(message.document, destination=path)
    try:
        doc = Document(path)
        async with async_session() as s:
            full_text = "\n".join([p.text for p in doc.paragraphs if p.text.strip()])
            blocks = full_text.split("---")
            count = 0
            for b in blocks:
                lines = [l.strip() for l in b.split("\n") if l.strip()]
                if len(lines) >= 3:
                    q_text = lines[0]
                    opts = [l[1:].strip() for l in lines if l.startswith(("-", "*"))]
                    ans_line = [l for l in lines if "JAVOB:" in l.upper()]
                    if ans_line:
                        ans = ans_line[0].split(":")[1].strip()
                        s.add(Question(text=q_text, options=", ".join(opts), correct_answer=ans))
                        count += 1
            await s.commit()
        await message.answer(f"✅ {count} ta savol yuklandi.")
    except Exception as e:
        await message.answer(f"❌ Xatolik: {str(e)}")
    finally:
        if os.path.exists(path): os.remove(path)
        await state.clear()


# --- TESTNI BOSHLASH ---
@router.message(F.text == "🚀 Testni BOSHLASH")
async def start_test(message: types.Message, state: FSMContext):
    await message.answer("⏱ Vaqtni kiriting (minutlarda):")
    await state.set_state(AdminState.waiting_time)


@router.message(AdminState.waiting_time)
async def start_final(message: types.Message, state: FSMContext, bot: Bot):
    if not message.text.isdigit():
        return await message.answer("⚠️ Faqat raqam kiriting!")
    mins = int(message.text)
    async with async_session() as s:
        # Eski vaqtni o'chirib yangisini yozish
        await s.execute(delete(Setting))
        s.add(Setting(test_duration=mins))

        # Faol foydalanuvchilarni olish
        users_query = await s.execute(select(User).where(User.is_finished == False))
        users = users_query.scalars().all()

        if not users:
            return await message.answer("❌ Faol foydalanuvchi yo'q.")

        kb = types.InlineKeyboardMarkup(inline_keyboard=[
            [types.InlineKeyboardButton(text="🚀 Testni ochish", web_app=types.WebAppInfo(url=os.getenv("WEB_URL")))]
        ])

        count = 0
        for u in users:
            try:
                await bot.send_message(u.tg_id, f"🔔 **TEST BOSHLANDI!**\nVaqt: {mins} minut.", reply_markup=kb)
                count += 1
            except Exception:
                pass
        await s.commit()

    await message.answer(f"🚀 Test {count} kishiga yuborildi.")
    await state.clear()


# --- BLOKDAN CHIQARISH ---
@router.message(F.text == "🔓 Blokdan chiqarish")
async def unblock(message: types.Message, state: FSMContext):
    await message.answer("🔓 Foydalanuvchi Telegram ID sini yuboring:")
    await state.set_state(AdminState.unblock_id)


@router.message(AdminState.unblock_id)
async def unblock_done(message: types.Message, state: FSMContext, bot: Bot):
    if not message.text.isdigit():
        return await message.answer("⚠️ ID raqam bo'lishi kerak!")

    uid = int(message.text)
    async with async_session() as s:
        user_res = await s.execute(select(User).where(User.tg_id == uid))
        if not user_res.scalar():
            return await message.answer("❌ Foydalanuvchi topilmadi.")

        await s.execute(update(User).where(User.tg_id == uid).values(is_finished=False))
        # Avvalgi natijasini o'chirish (qayta topshirish uchun)
        await s.execute(delete(Result).where(Result.user_id == uid))
        await s.commit()

    try:
        await bot.send_message(uid, "✅ Admin sizni blokdan chiqardi. Endi qaytadan test topshirishingiz mumkin!")
    except Exception:
        pass

    await message.answer(f"✅ {uid} blokdan ochildi.")
    await state.clear()


# --- BAZANI TOZALASH (TO'LIQ VA TO'G'RI TARTIBDA) ---
@router.message(F.text == "🔄 Bazani tozalash")
async def clear_db(message: types.Message):
    # Admin tekshiruvi
    if str(message.from_user.id) != str(os.getenv("ADMIN_ID")):
        return

    try:
        async with async_session() as s:
            # Foreign Key xatoliklari bo'lmasligi uchun tartib bilan o'chiramiz
            await s.execute(delete(Result))  # Birinchi natijalar
            await s.execute(delete(Question))  # Keyin savollar
            await s.execute(delete(User))  # Keyin foydalanuvchilar
            await s.execute(delete(Setting))  # Oxirida sozlamalar

            await s.commit()

        await message.answer(
            "♻️ **Baza to'liq tozalandi!**\n\nBarcha savollar, foydalanuvchilar va natijalar o'chirib tashlandi.")
    except Exception as e:
        await message.answer(f"❌ Bazani tozalashda xatolik yuz berdi: {str(e)}")