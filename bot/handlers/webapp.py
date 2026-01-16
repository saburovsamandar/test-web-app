from aiogram import Router, F, types

router = Router()

@router.message(F.web_app_data)
async def web_app_receive(message: types.Message):
    data = message.web_app_data.data
    # data bu yerda JSON string bo'ladi
    await message.answer(f"Test natijasi qabul qilindi: {data}")


import json
from aiogram import Router, F, types

router = Router()


@router.message(F.web_app_data)
async def handle_webapp_result(message: types.Message):
    # Web Appdan kelgan JSON ma'lumotni o'qiymiz
    raw_data = message.web_app_data.data
    data = json.loads(raw_data)

    if data.get("event") == "cheat":
        await message.answer("❌ Test bekor qilindi! Siz test paytida boshqa ilovaga o'tdingiz yoki oynani yopdingiz.")

    elif data.get("event") == "answer":
        answer = data.get("value")
        await message.answer(f"✅ Test yakunlandi! Sizning javobingiz: {answer}\nNatija tez orada e'lon qilinadi.")