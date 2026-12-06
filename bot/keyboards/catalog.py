from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def service_keyboard(services: list[dict]) -> InlineKeyboardMarkup | None:
    rows: list[list[InlineKeyboardButton]] = []
    for service in services:
        service_id = service.get("id")
        if service_id is None:
            continue
        callback_value = str(service_id)
        if not callback_value or len(callback_value.encode("utf-8")) > 55:
            continue
        name = str(service.get("name") or service.get("title") or f"خدمة #{service_id}")
        label = name if len(name) <= 32 else f"{name[:29]}..."
        rows.append([
            InlineKeyboardButton(
                text=f"📦 {label}",
                callback_data=f"svc:{callback_value}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None
