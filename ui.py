from typing import Dict, List, Optional, Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def make_progress_bar(percentage: float, length: int = 10) -> str:
    filled = round(percentage / 100 * length)
    return "▓" * filled + "░" * (length - filled)


def build_main_menu(
    candidates_count: int,
    voting_open: bool,
    chosen_name: Optional[str] = None,
) -> Tuple[str, InlineKeyboardMarkup]:
    status_line = ""
    if chosen_name:
        status_line = f"\n✅ <b>Ваш выбор:</b> {chosen_name}\n"
    elif not voting_open:
        status_line = "\n🔒 <b>Голосование завершено.</b> Вы можете ознакомиться с номинантами и результатами.\n"

    text = (
        "🏆 <b>Премия «Бизнес-признание предпринимателей Кузбасса 2026»</b>\n\n"
        "Сообщество предпринимателей <b>«Полезные связи»</b> проводит онлайн-голосование за выдающихся "
        f"предпринимателей региона. В этом этапе участвуют <b>{candidates_count} номинантов</b>.\n\n"
        "🎯 <b>Как проголосовать:</b>\n"
        "• Изучите истории номинантов\n"
        "• Выберите одного участника\n"
        "• Подтвердите свой выбор\n\n"
        "🔒 Каждый пользователь может проголосовать только <b>один раз</b>."
        f"{status_line}\n"
        "Выберите действие:"
    )

    keyboard = [
        [InlineKeyboardButton(f"📋 Номинанты ({candidates_count})", callback_data="cand:0")],
        [InlineKeyboardButton("🗳️ Голосование", callback_data="vote_menu")],
        [InlineKeyboardButton("📈 Результаты", callback_data="results")],
    ]
    return text, InlineKeyboardMarkup(keyboard)


def build_candidate_card(
    candidates: List[Dict],
    index: int,
    voting_open: bool,
    user_vote_id: Optional[int],
) -> Tuple[str, InlineKeyboardMarkup]:
    candidate = candidates[index]
    total = len(candidates)
    prev_idx = (index - 1) % total
    next_idx = (index + 1) % total

    text = (
        f"🏆 <b>Номинант {index + 1} из {total}</b>\n"
        f"👤 <b>{candidate['name']}</b>\n\n"
        f"{candidate['description']}\n\n"
        f"🔗 <a href=\"{candidate['channel_link']}\">Подробнее о номинанте</a>"
    )

    keyboard = [
        [
            InlineKeyboardButton("◀️ Назад", callback_data=f"cand:{prev_idx}"),
            InlineKeyboardButton("🏠 Меню", callback_data="menu"),
            InlineKeyboardButton("Далее ▶️", callback_data=f"cand:{next_idx}"),
        ]
    ]

    if user_vote_id is not None:
        if user_vote_id == candidate["id"]:
            keyboard.append(
                [InlineKeyboardButton("❤️ Вы проголосовали за этого номинанта", callback_data="voted_alert")]
            )
    elif voting_open:
        keyboard.append(
            [InlineKeyboardButton("✅ Проголосовать за этого номинанта", callback_data=f"pick:{candidate['id']}")]
        )

    return text, InlineKeyboardMarkup(keyboard)


def build_voting_menu(
    candidates: List[Dict],
    voting_open: bool,
    chosen_name: Optional[str] = None,
) -> Tuple[str, InlineKeyboardMarkup]:
    if chosen_name:
        text = (
            "🔐 <b>Вы уже проголосовали!</b>\n\n"
            f"Ваш голос отдан за: <b>{chosen_name}</b>\n\n"
            "Каждый пользователь может проголосовать только один раз."
        )
        keyboard = [
            [InlineKeyboardButton("📈 Смотреть результаты", callback_data="results")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="menu")],
        ]
    elif not voting_open:
        text = (
            "🔒 <b>Голосование завершено</b>\n\n"
            "Приём новых голосов остановлен. Вы можете посмотреть итоговые результаты."
        )
        keyboard = [
            [InlineKeyboardButton("📈 Результаты", callback_data="results")],
            [InlineKeyboardButton("🏠 Главное меню", callback_data="menu")],
        ]
    else:
        text = (
            "🗳️ <b>Меню голосования</b>\n\n"
            "Выберите номинанта, которого хотите поддержать:\n\n"
            "🔒 <b>Важно:</b> проголосовать можно только один раз, изменить выбор после подтверждения нельзя."
        )
        keyboard = [[InlineKeyboardButton("📋 Посмотреть карточки номинантов", callback_data="cand:0")]]
        for c in candidates:
            keyboard.append([InlineKeyboardButton(f"💼 {c['vote_name']}", callback_data=f"pick:{c['id']}")])
        keyboard.append([InlineKeyboardButton("🏠 Главное меню", callback_data="menu")])

    return text, InlineKeyboardMarkup(keyboard)


def build_confirm_vote(candidate: Dict) -> Tuple[str, InlineKeyboardMarkup]:
    text = (
        "🔔 <b>Подтверждение голоса</b>\n\n"
        f"Вы собираетесь проголосовать за:\n<b>{candidate['vote_name']}</b>\n\n"
        "⚠️ <i>Обратите внимание: переголосовать после подтверждения будет невозможно.</i>"
    )
    keyboard = [
        [
            InlineKeyboardButton("✅ Подтвердить", callback_data=f"confirm:{candidate['id']}"),
            InlineKeyboardButton("❌ Отмена", callback_data="vote_menu"),
        ]
    ]
    return text, InlineKeyboardMarkup(keyboard)


def build_vote_success(candidate: Dict) -> Tuple[str, InlineKeyboardMarkup]:
    text = (
        "✨ <b>Ваш голос записан!</b>\n\n"
        f"Вы поддержали: <b>{candidate['vote_name']}</b>\n\n"
        "🙏 Спасибо за участие в премии «Бизнес-признание предпринимателей Кузбасса 2026»!"
    )
    keyboard = [
        [InlineKeyboardButton("📈 Смотреть результаты", callback_data="results")],
        [InlineKeyboardButton("🏠 Главное меню", callback_data="menu")],
    ]
    return text, InlineKeyboardMarkup(keyboard)


def build_results(
    candidates: List[Dict],
    total_votes: int,
    stats: Dict[int, Tuple[int, str]],
    voting_open: bool,
    include_zero: bool = False,
) -> Tuple[str, InlineKeyboardMarkup]:
    rows = []
    for c in candidates:
        votes, first_ts = stats.get(c["id"], (0, ""))
        if include_zero or votes > 0:
            rows.append({"name": c["vote_name"], "votes": votes, "first_ts": first_ts})

    rows.sort(key=lambda x: (-x["votes"], x["first_ts"]))

    status_badge = "🟢 Идёт голосование" if voting_open else "🔴 Голосование завершено"
    header = "📊 <b>Полная статистика голосования</b>" if include_zero else "📈 <b>Результаты голосования</b>"

    lines = [
        header,
        f"Статус: {status_badge}",
        f"Всего голосов: <b>{total_votes}</b>",
        "\n⭐ <b>Номинанты:</b>",
    ]

    if not rows:
        lines.append("\nПока нет голосов. Будьте первым, кто поддержит номинанта!")
    else:
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        for idx, data in enumerate(rows, 1):
            pct = (data["votes"] / total_votes * 100) if total_votes > 0 else 0.0
            medal = medals.get(idx, f"{idx}.") if data["votes"] > 0 else "•"
            bar = make_progress_bar(pct)
            lines.append(
                f"\n{medal} <b>{data['name']}</b>\n"
                f"   <code>{bar}</code> <b>{data['votes']}</b> ({pct:.1f}%)"
            )

    keyboard = [
        [
            InlineKeyboardButton("🔄 Обновить", callback_data="results"),
            InlineKeyboardButton("🏠 Главное меню", callback_data="menu"),
        ]
    ]
    return "\n".join(lines), InlineKeyboardMarkup(keyboard)
