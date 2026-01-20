from aiogram import Router, types, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from sqlalchemy import select
from bot.database.models import async_session, User

router = Router()

class Reg(StatesGroup): name = State(); phone = State()

@router.message(CommandStart())
async def start(message: types.Message, state: FSMContext):
    async with async_session() as s:
        u = (await s.execute(select(User).where(User.tg_id == message.from_user.id))).scalar()
        if u:
            if u.is_finished: return await message.answer("🚫 **SIZ CHETLATILGANSIZ!**")
            return await message.answer(f"Xush kelibsiz {u.full_name}. Testni kuting.")
        await message.answer("Ism va familiyangizni kiriting:")
        await state.set_state(Reg.name)

@router.message(Reg.name)
async def get_name(message: types.Message, state: FSMContext):
    await state.update_data(n=message.text)
    kb = [[types.KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]]
    await message.answer("Raqamingizni yuboring:", reply_markup=types.ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True))
    await state.set_state(Reg.phone)

@router.message(Reg.phone, F.contact)
async def get_phone(message: types.Message, state: FSMContext):
    d = await state.get_data()
    async with async_session() as s:
        s.add(User(tg_id=message.from_user.id, full_name=d['n'], phone=message.contact.phone_number))
        await s.commit()
    await message.answer("✅ Ro'yxatdan o'tdingiz.", reply_markup=types.ReplyKeyboardRemove()); await state.clear()