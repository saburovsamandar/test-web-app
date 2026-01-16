import os
from aiogram import Router, types, F
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from sqlalchemy import select
from bot.database.models import async_session, User

router = Router()


class Registration(StatesGroup):
    name = State()
    phone = State()


async def is_blocked(tg_id):
    async with async_session() as session:
        res = await session.execute(select(User).where(User.tg_id == tg_id))
        user = res.scalar_one_or_none()
        return user.is_blocked if user else False


@router.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    if await is_blocked(message.from_user.id):
        return await message.answer("❌ Siz bloklangansiz!")

    await message.answer("To'liq ism-familiyangizni kiriting:")
    await state.set_state(Registration.name)


@router.message(Registration.name)
async def get_name(message: types.Message, state: FSMContext):
    await state.update_data(name=message.text)
    kb = [[types.KeyboardButton(text="📱 Kontakt yuborish", request_contact=True)]]
    await message.answer("Telefon raqamingizni yuboring:",
                         reply_markup=types.ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True))
    await state.set_state(Registration.phone)


@router.message(Registration.phone, F.contact)
async def get_phone(message: types.Message, state: FSMContext):
    data = await state.get_data()
    async with async_session() as session:
        session.add(User(tg_id=message.from_user.id, full_name=data['name'], phone=message.contact.phone_number))
        await session.commit()

    markup = types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="📝 Testni boshlash", web_app=types.WebAppInfo(url=os.getenv("WEB_APP_URL")))]
    ])
    await message.answer("Ro'yxatdan o'tdingiz!", reply_markup=types.ReplyKeyboardRemove())
    await message.answer("Testni boshlash:", reply_markup=markup)
    await state.clear()