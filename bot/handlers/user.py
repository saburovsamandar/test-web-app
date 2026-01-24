from aiogram import Router, types, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from sqlalchemy import select
from bot.database.models import async_session, User, Result

router = Router()


class Reg(StatesGroup):
    name = State()
    phone = State()


# --- 1. START KOMANDASI ---
@router.message(CommandStart())
async def start(message: types.Message, state: FSMContext):
    async with async_session() as s:
        # Userni tekshirish
        u = (await s.execute(select(User).where(User.tg_id == message.from_user.id))).scalar()

        if u:
            # Result jadvalidan chetlatilganligini tekshirish (ball -1 bo'lsa)
            res = (await s.execute(select(Result).where(Result.user_id == u.tg_id))).scalar()

            if res and res.score == -1:
                return await message.answer(
                    "🚫 **SIZ CHETLATILGANSIZ!**\nQoidabuzarlik aniqlanganligi sababli testga kirishingiz taqiqlangan.")

            if u.is_finished:
                return await message.answer(f"✅ {u.full_name}, siz test topshirib bo'lgansiz.")

            return await message.answer(
                f"👋 Xush kelibsiz {u.full_name}!\n🚀 Test boshlanishini kuting, admin tez orada testni faollashtiradi.")

        # Yangi foydalanuvchi bo'lsa
        await message.answer("Assalomu alaykum! Test botga xush kelibsiz.\n\n✍️ **Ism va familiyangizni kiriting:**")
        await state.set_state(Reg.name)


# --- 2. RO'YXATDAN O'TISH (ISM) ---
@router.message(Reg.name)
async def get_name(message: types.Message, state: FSMContext):
    if len(message.text) < 5 or " " not in message.text:
        return await message.answer("⚠️ Iltimos, ism va familiyangizni to'liq kiriting (Masalan: Alisher Navoiy):")

    await state.update_data(n=message.text)
    kb = [[types.KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]]
    await message.answer(
        f"Rahmat, **{message.text}**!\n\nPastdagi tugma orqali telefon raqamingizni yuboring:",
        reply_markup=types.ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, one_time_keyboard=True)
    )
    await state.set_state(Reg.phone)


# --- 3. RO'YXATDAN O'TISH (TELEFON) ---
@router.message(Reg.phone, F.contact)
async def get_phone(message: types.Message, state: FSMContext):
    d = await state.get_data()
    async with async_session() as s:
        # Takroriy ro'yxatdan o'tishni oldini olish
        check = (await s.execute(select(User).where(User.tg_id == message.from_user.id))).scalar()
        if not check:
            s.add(User(
                tg_id=message.from_user.id,
                full_name=d['n'],
                phone=message.contact.phone_number,
                is_finished=False
            ))
            await s.commit()

    await message.answer(
        "✅ Ro'yxatdan muvaffaqiyatli o'tdingiz!\n\n📢 Test boshlanganda sizga xabar yuboramiz. Ungacha kuting.",
        reply_markup=types.ReplyKeyboardRemove()
    )
    await state.clear()


# --- 4. AQLLI ECHO HANDLER (Tushunarsiz xabarlar uchun) ---
@router.message()
async def echo_handler(message: types.Message):
    async with async_session() as s:
        u = (await s.execute(select(User).where(User.tg_id == message.from_user.id))).scalar()

        if u:
            # Test holatini tekshirish (agar admin xabar yubormagan bo'lsa)
            await message.answer(
                f"👋 {u.full_name}, hozircha testlar faol emas.\n\n"
                "Admin testni boshlaganda sizga xabar keladi. Iltimos, kutib turing!"
            )
        else:
            await message.answer("Botdan foydalanish uchun /start bosing va ro'yxatdan o'ting.")