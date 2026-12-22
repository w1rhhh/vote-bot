import logging

from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler

import config
from database import Database
from handlers import BotCore

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
# Глушим лишний шум от httpx
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("bot")


def main() -> None:
    db = Database(config.DB_PATH)
    db.migrate_from_legacy(config.LEGACY_VOTES_PATH, config.LEGACY_STATE_PATH)

    core = BotCore(db=db, candidates_path=config.CANDIDATES_PATH)
    total_votes, _ = db.get_stats()

    application = (
        Application.builder()
        .token(config.BOT_TOKEN)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )

    application.add_handler(CommandHandler("start", core.cmd_start))
    application.add_handler(CommandHandler("result", core.cmd_result))
    application.add_handler(CommandHandler("export", core.cmd_export))
    application.add_handler(CommandHandler("toggle_voting", core.cmd_toggle_voting))
    application.add_handler(CommandHandler("reload", core.cmd_reload))
    application.add_handler(CallbackQueryHandler(core.on_callback))
    application.add_error_handler(core.on_error)

    logger.info("Бот запущен | Номинантов: %d | Голосов в БД: %d", len(core.candidates), total_votes)

    try:
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
