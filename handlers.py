import csv
import io
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from telegram import InputMediaPhoto, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

import config
import ui
from database import Database

logger = logging.getLogger(__name__)


class BotCore:
    """Ядро бота: хранит ссылку на БД, список номинантов и кэш file_id для фото."""

    def __init__(self, db: Database, candidates_path: Path):
        self.db = db
        self.candidates_path = candidates_path
        self.candidates: List[Dict] = []
        self.candidates_by_id: Dict[int, Dict] = {}
        self.photo_cache: Dict[str, str] = {}  # photo_rel_path -> telegram file_id
        self.reload_candidates()

    def reload_candidates(self) -> int:
        data = json.loads(self.candidates_path.read_text(encoding="utf-8"))
        self.candidates = data
        self.candidates_by_id = {int(c["id"]): c for c in data}
        self.photo_cache.clear()
        return len(self.candidates)

    def get_candidate(self, candidate_id: Optional[int]) -> Optional[Dict]:
        return self.candidates_by_id.get(candidate_id) if candidate_id is not None else None

    @staticmethod
    def is_admin(username: Optional[str]) -> bool:
        return bool(username and username in config.ALLOWED_ADMINS)

    # --- Вспомогательные методы отправки/редактирования ---

    async def _safe_delete(self, context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int) -> None:
        try:
            await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
        except TelegramError:
            pass

    async def _render_text(
        self,
        message,
        context: ContextTypes.DEFAULT_TYPE,
        text: str,
        reply_markup,
    ) -> bool:
        """Обновляет текстовое сообщение или заменяет фото-сообщение на текстовое.
        Возвращает False, если текст не изменился.
        """
        if not message.photo:
            try:
                await message.edit_text(
                    text,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                    disable_web_page_preview=True,
                )
                return True
            except BadRequest as e:
                err = str(e).lower()
                if "not modified" in err:
                    return False
                if "message to edit not found" in err:
                    return True

        await context.bot.send_message(
            chat_id=message.chat_id,
            text=text,
            reply_markup=reply_markup,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
        await self._safe_delete(context, message.chat_id, message.message_id)
        return True

    async def _render_candidate(
        self,
        message,
        context: ContextTypes.DEFAULT_TYPE,
        index: int,
        user_id: int,
    ) -> None:
        if not (0 <= index < len(self.candidates)):
            return

        candidate = self.candidates[index]
        user_vote_id = self.db.get_user_vote(user_id)
        text, reply_markup = ui.build_candidate_card(
            self.candidates,
            index,
            voting_open=self.db.is_voting_open(),
            user_vote_id=user_vote_id,
        )

        photo_rel = candidate.get("photo", "")
        photo_abs = config.BASE_DIR / photo_rel if photo_rel else None
        cached_id = self.photo_cache.get(photo_rel)
        has_photo = bool(cached_id or (photo_abs and photo_abs.exists()))

        if not has_photo:
            await self._render_text(message, context, text, reply_markup)
            return

        # 1. Если текущее сообщение уже с фото — обновляем медиа без удаления
        if message.photo:
            try:
                if cached_id:
                    media = InputMediaPhoto(media=cached_id, caption=text, parse_mode=ParseMode.HTML)
                    await message.edit_media(media=media, reply_markup=reply_markup)
                else:
                    with open(photo_abs, "rb") as f:
                        media = InputMediaPhoto(media=f, caption=text, parse_mode=ParseMode.HTML)
                        edited = await message.edit_media(media=media, reply_markup=reply_markup)
                        if edited and edited.photo:
                            self.photo_cache[photo_rel] = edited.photo[-1].file_id
                return
            except BadRequest as e:
                err = str(e).lower()
                if "not modified" in err or "message to edit not found" in err:
                    return
                logger.warning("Не удалось обновить медиа (%s), отправляю заново", e)

        # 2. Иначе отправляем новое фото-сообщение и удаляем старое
        try:
            if cached_id:
                sent = await context.bot.send_photo(
                    chat_id=message.chat_id,
                    photo=cached_id,
                    caption=text,
                    reply_markup=reply_markup,
                    parse_mode=ParseMode.HTML,
                )
            else:
                with open(photo_abs, "rb") as f:
                    sent = await context.bot.send_photo(
                        chat_id=message.chat_id,
                        photo=f,
                        caption=text,
                        reply_markup=reply_markup,
                        parse_mode=ParseMode.HTML,
                    )
                if sent.photo:
                    self.photo_cache[photo_rel] = sent.photo[-1].file_id
            await self._safe_delete(context, message.chat_id, message.message_id)
        except TelegramError as e:
            logger.error("Ошибка отправки фото %s: %s", photo_rel, e)
            await self._render_text(message, context, text, reply_markup)

    # --- Команды ---

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_user:
            return
        vote_id = self.db.get_user_vote(update.effective_user.id)
        chosen = self.get_candidate(vote_id)
        text, reply_markup = ui.build_main_menu(
            candidates_count=len(self.candidates),
            voting_open=self.db.is_voting_open(),
            chosen_name=chosen["vote_name"] if chosen else None,
        )
        await update.message.reply_text(
            text,
            reply_markup=reply_markup,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )

    async def cmd_result(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_user:
            return
        if not self.is_admin(update.effective_user.username):
            await update.message.reply_text("❌ У вас нет доступа к этой команде.")
            return
        total, stats = self.db.get_stats()
        text, _ = ui.build_results(
            self.candidates,
            total,
            stats,
            voting_open=self.db.is_voting_open(),
            include_zero=True,
        )
        await update.message.reply_text(text, parse_mode=ParseMode.HTML)

    async def cmd_export(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_user:
            return
        if not self.is_admin(update.effective_user.username):
            await update.message.reply_text("❌ У вас нет доступа к этой команде.")
            return

        votes = self.db.get_all_votes()
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=";")
        writer.writerow(["user_id", "username", "candidate_id", "candidate_name", "timestamp"])
        for v in votes:
            c = self.get_candidate(v["candidate_id"])
            writer.writerow([
                v["user_id"],
                v["username"] or "",
                v["candidate_id"],
                c["vote_name"] if c else "",
                v["created_at"],
            ])

        filename = f"votes_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
        await update.message.reply_document(
            document=io.BytesIO(buf.getvalue().encode("utf-8-sig")),
            filename=filename,
            caption=f"📊 Выгрузка голосов (всего: {len(votes)})",
        )

    async def cmd_toggle_voting(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not update.message or not update.effective_user:
            return
        if not self.is_admin(update.effective_user.username):
            await update.message.reply_text("❌ У вас нет доступа к этой команде.")
            return
        is_open = self.db.toggle_voting()
        status = "🟢 Голосование ОТКРЫТО" if is_open else "🔴 Голосование ЗАКРЫТО"
        await update.message.reply_text(status)

    async def cmd_reload(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Перечитывает candidates.json без перезапуска бота."""
        if not update.message or not update.effective_user:
            return
        if not self.is_admin(update.effective_user.username):
            await update.message.reply_text("❌ У вас нет доступа к этой команде.")
            return
        count = self.reload_candidates()
        await update.message.reply_text(f"🔄 Список номинантов обновлён: {count}")

    # --- Инлайн-кнопки ---

    async def on_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query or not query.message or not query.from_user:
            return

        data = query.data or ""
        message = query.message
        user_id = query.from_user.id
        username = query.from_user.username

        if data == "voted_alert":
            await query.answer("Вы уже проголосовали за этого номинанта!", show_alert=True)
            return

        if data == "results":
            total, stats = self.db.get_stats()
            text, reply_markup = ui.build_results(
                self.candidates,
                total,
                stats,
                voting_open=self.db.is_voting_open(),
                include_zero=False,
            )
            changed = await self._render_text(message, context, text, reply_markup)
            await query.answer("Обновлено" if changed else "Результаты актуальны")
            return

        await query.answer()

        if data == "menu":
            vote_id = self.db.get_user_vote(user_id)
            chosen = self.get_candidate(vote_id)
            text, reply_markup = ui.build_main_menu(
                candidates_count=len(self.candidates),
                voting_open=self.db.is_voting_open(),
                chosen_name=chosen["vote_name"] if chosen else None,
            )
            await self._render_text(message, context, text, reply_markup)

        elif data.startswith("cand:"):
            index = int(data.split(":", 1)[1])
            await self._render_candidate(message, context, index, user_id)

        elif data == "vote_menu":
            vote_id = self.db.get_user_vote(user_id)
            chosen = self.get_candidate(vote_id)
            text, reply_markup = ui.build_voting_menu(
                self.candidates,
                voting_open=self.db.is_voting_open(),
                chosen_name=chosen["vote_name"] if chosen else None,
            )
            await self._render_text(message, context, text, reply_markup)

        elif data.startswith("pick:"):
            cid = int(data.split(":", 1)[1])
            vote_id = self.db.get_user_vote(user_id)
            if not self.db.is_voting_open() or vote_id is not None:
                chosen = self.get_candidate(vote_id)
                text, reply_markup = ui.build_voting_menu(
                    self.candidates,
                    voting_open=self.db.is_voting_open(),
                    chosen_name=chosen["vote_name"] if chosen else None,
                )
                await self._render_text(message, context, text, reply_markup)
                return

            candidate = self.get_candidate(cid)
            if candidate:
                text, reply_markup = ui.build_confirm_vote(candidate)
                await self._render_text(message, context, text, reply_markup)

        elif data.startswith("confirm:"):
            cid = int(data.split(":", 1)[1])
            candidate = self.get_candidate(cid)
            if not candidate:
                return

            if not self.db.is_voting_open():
                text, reply_markup = ui.build_voting_menu(self.candidates, voting_open=False)
                await self._render_text(message, context, text, reply_markup)
                return

            recorded = self.db.add_vote(user_id, cid, username)
            if not recorded:
                vote_id = self.db.get_user_vote(user_id)
                chosen = self.get_candidate(vote_id)
                text, reply_markup = ui.build_voting_menu(
                    self.candidates,
                    voting_open=self.db.is_voting_open(),
                    chosen_name=chosen["vote_name"] if chosen else None,
                )
                await self._render_text(message, context, text, reply_markup)
                return

            text, reply_markup = ui.build_vote_success(candidate)
            await self._render_text(message, context, text, reply_markup)

    async def on_error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        logger.exception("Необработанная ошибка: %s", context.error)
