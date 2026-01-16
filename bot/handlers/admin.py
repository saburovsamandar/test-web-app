import os
from aiogram import Router, types
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from bot.database.models import async_session, Question

router = Router()

class AddQ(StatesGroup):
    text = State()
    options = State()
    correct = State()

@router.message(Command("admin"))
async def admin_panel(message: types.Message):
    if str(message.from_user.id) == os.getenv("ADMIN_ID"):
        await message.answer("Admin panel. Savol qo'shish uchun /add bosing.")

@router.message(Command("add"))
async def add_start(message: types.Message, state: FSMContext):
    if str(message.from_user.id) == os.getenv("ADMIN_ID"):
        await message.answer("Savol matni?")
        await state.set_state(AddQ.text)

@router.message(AddQ.text)
async def add_text(message: types.Message, state: FSMContext):
    await state.update_data(text=message.text)
    await message.answer("Variantlar (vergul bilan ajrating):")
    await state.set_state(AddQ.options)

@router.message(AddQ.options)
async def add_options(message: types.Message, state: FSMContext):
    await state.update_data(options=message.text)
    await message.answer("To'g'ri javob matni?")
    await state.set_state(AddQ.correct)

@router.message(AddQ.correct)
async def add_finish(message: types.Message, state: FSMContext):
    data = await state.get_data()
    async with async_session() as session:
        session.add(Question(text=data['text'], options=data['options'], correct=message.text))
        await session.commit()
    await message.answer("✅ Savol saqlandi!")
    await state.clear()