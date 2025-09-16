import asyncio
import logging
import re
from pathlib import Path
from aiohttp import web

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import Message, FSInputFile

from app.config import settings
from app.downloader import download_video

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("tgbot")

URL_RE = re.compile(r"(https?://[^\s]+)", re.I)

def detect_source(url: str) -> str:
    u = url.lower()
    if "tiktok.com" in u:
        return "tiktok"
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    return "other"

async def start_handler(msg: Message):
    await msg.answer(
        "Привет! Пришли ссылку на видео YouTube/TikTok — я скачаю и пришлю файл. "
        "Большие файлы (>50 МБ):\n• обычный режим — дам ссылку на скачивание\n"
        "• с локальным Bot API — отправлю прямо в чат до 2 ГБ.\n\n"
        "Подсказка: можно кидать сразу несколько ссылок (по одной в сообщении)."
    )

async def url_handler(msg: Message):
    m = URL_RE.search(msg.text or "")
    if not m:
        return
    url = m.group(1)
    src = detect_source(url)
    status = await msg.reply(f"Скачиваю из {src}… Подождите ⏳")

    try:
        res = await asyncio.get_running_loop().run_in_executor(
            None, download_video, url, settings.DOWNLOAD_DIR
        )
    except Exception as e:
        log.exception("download error")
        await status.edit_text(f"Не удалось скачать: {e}")
        return

    using_local_api = bool(settings.LOCAL_BOT_API_URL)
    try:
        caption = f"{res.title}\nРазмер: {res.filesize/1024/1024:.1f} МБ"
        if using_local_api or res.filesize <= settings.MAX_STD_API_BYTES:
            file = FSInputFile(res.filepath)
            if res.filepath.suffix.lower() in {".mp4", ".mov", ".m4v"}:
                await msg.answer_video(video=file, caption=caption)
            else:
                await msg.answer_document(document=file, caption=caption)
            await status.delete()
        else:
            base = settings.EXTERNAL_BASE_URL
            if not base:
                await status.edit_text(
                    "Файл большой (>50 МБ). Включите локальный Bot API "
                    "или задайте EXTERNAL_BASE_URL для ссылки на скачивание."
                )
                return
            link = f"{base}/files/{res.filepath.name}"
            await status.edit_text(
                f"Файл большой (>50 МБ). Забрать здесь:\n{link}\n\n"
                f"{caption}\n(Совет: включите локальный Bot API, чтобы получать файл прямо в чат)"
            )
    except Exception as e:
        log.exception("send error")
        await status.edit_text(f"Ошибка при отправке: {e}")

# ---------- Локальный HTTP-сервер для раздачи файлов (fallback) ----------

async def file_handler(request: web.Request):
    name = request.match_info["name"]
    path = settings.DOWNLOAD_DIR / name
    if not path.exists():
        return web.Response(status=404, text="Not found")
    # Раздаём как статический файл
    return web.FileResponse(path)

def make_web_app() -> web.Application:
    app = web.Application()
    app.add_routes([web.get("/files/{name}", file_handler)])
    return app

async def main():
    if not settings.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN не задан в .env")


    session = None
    if settings.LOCAL_BOT_API_URL:
        api = TelegramAPIServer.from_base(settings.LOCAL_BOT_API_URL.rstrip("/"))
        session = AiohttpSession(api=api)

    bot = Bot(
        token=settings.BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.message.register(start_handler, CommandStart())
    dp.message.register(url_handler, F.text.regexp(URL_RE))


    web_app = make_web_app()
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", settings.FILE_SERVER_PORT)
    await site.start()
    log.info(f"File server on http://127.0.0.1:{settings.FILE_SERVER_PORT}/files/<name>")

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()
        await runner.cleanup()

if __name__ == "__main__":
    asyncio.run(main())
