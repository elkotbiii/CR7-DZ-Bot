from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🛍️ الخدمات"), KeyboardButton(text="👤 حسابي")],
            [KeyboardButton(text="💳 شحن الرصيد"), KeyboardButton(text="📦 طلباتي")],
            [KeyboardButton(text="📞 الدعم")],
        ],
        resize_keyboard=True,
        input_field_placeholder="اختر الخدمة التي تريدها",
    )
