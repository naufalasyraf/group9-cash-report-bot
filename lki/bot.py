"""Bot Telegram: hanya kanal input dan balasan singkat. Jalankan: python -m lki.bot"""
from __future__ import annotations

import asyncio
import functools
import logging
import re

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
from telegram.error import NetworkError, TimedOut

from . import service
from .config import load_settings
from .sheets import Store

log = logging.getLogger(__name__)

BANTUAN = (
    "Asisten pencatatan transaksi.\n"
    "- Kirim foto atau tangkapan layar bukti (saat transaksi terjadi).\n"
    "- Kirim PDF mutasi BRI atau BNI (bulan berikutnya).\n"
    "- /cocokkan: jalankan pencocokan bukti dengan mutasi.\n"
    "- /terapkan: terapkan baris yang sudah disetujui di sheet Pencocokan.\n"
    "- /status: ringkasan status bukti.\n"
    "Review dan koreksi dilakukan di spreadsheet, bukan di sini."
)


async def balas(update, teks: str, percobaan: int = 4):
    for i in range(percobaan):
        try:
            return await update.effective_message.reply_text(teks)
        except (NetworkError, TimedOut):
            await asyncio.sleep(2 ** i)
    log.warning("Balasan Telegram gagal terkirim setelah %d percobaan", percobaan)


async def ulang(fn, *a, percobaan: int = 4, **kw):
    for i in range(percobaan):
        try:
            return await fn(*a, **kw)
        except (NetworkError, TimedOut):
            if i == percobaan - 1:
                raise
            await asyncio.sleep(2 ** i)


def izin(fn):
    @functools.wraps(fn)
    async def bungkus(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        s = ctx.application.bot_data["s"]
        u = update.effective_user
        if u is None or u.id not in s.allowed_ids:
            if update.effective_message:
                await balas(update,
                    f"Akses ditolak. ID Telegram Anda: {u.id if u else '?'}. "
                    "Minta admin menambahkannya ke TELEGRAM_ALLOWED_IDS.")
            return
        try:
            return await fn(update, ctx)
        except Exception as e:  # noqa: BLE001
            log.exception("Gagal memproses pesan")
            await balas(update, f"Gagal memproses: {type(e).__name__}: {str(e)[:300]}")
    return bungkus


def _nama(update: Update) -> str:
    u = update.effective_user
    return (u.username and f"@{u.username}") or u.full_name or str(u.id)


async def _jalankan(ctx, fn, *args):
    s, store = ctx.application.bot_data["s"], ctx.application.bot_data["store"]
    return await asyncio.to_thread(fn, s, store, *args)


@izin
async def cmd_bantuan(update, ctx):
    await balas(update, BANTUAN)


@izin
async def cmd_status(update, ctx):
    store = ctx.application.bot_data["store"]
    await balas(update, await asyncio.to_thread(service.status, store))


@izin
async def cmd_cocokkan(update, ctx):
    await balas(update, await _jalankan(ctx, service.jalankan_pencocokan))


@izin
async def cmd_terapkan(update, ctx):
    await balas(update, await _jalankan(ctx, service.terapkan, _nama(update)))


async def _unduh(file_obj) -> bytes:
    f = await ulang(file_obj.get_file)
    return bytes(await ulang(f.download_as_bytearray))


@izin
async def on_foto(update, ctx):
    m = update.message
    foto = m.photo[-1]
    try:
        await ctx.bot.send_chat_action(m.chat_id, "typing")
    except (NetworkError, TimedOut):
        pass
    await balas(update, "Bukti diterima, sedang dibaca...")
    data = await _unduh(foto)
    teks = await _jalankan(ctx, service.proses_bukti, data, "image/jpeg", _nama(update),
                           foto.file_unique_id, m.caption or "")
    await balas(update, teks)


@izin
async def on_dokumen_gambar(update, ctx):
    m = update.message
    d = m.document
    try:
        await ctx.bot.send_chat_action(m.chat_id, "typing")
    except (NetworkError, TimedOut):
        pass
    await balas(update, "Bukti diterima, sedang dibaca...")
    data = await _unduh(d)
    teks = await _jalankan(ctx, service.proses_bukti, data, d.mime_type or "image/jpeg",
                           _nama(update), d.file_unique_id, m.caption or "")
    await balas(update, teks)


@izin
async def on_pdf(update, ctx):
    m = update.message
    d = m.document
    try:
        await ctx.bot.send_chat_action(m.chat_id, "typing")
    except (NetworkError, TimedOut):
        pass
    await balas(update, "File diterima, sedang diproses...")
    data = await _unduh(d)
    teks = await _jalankan(ctx, service.proses_mutasi, data, d.file_name or "mutasi.pdf", _nama(update))
    await balas(update, teks)


class _TokenFilter(logging.Filter):
    def filter(self, record):
        record.msg = re.sub(r'bot\d+:[A-Za-z0-9_-]+', 'bot<token>', str(record.msg))
        return True


def main():
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
    s = load_settings()
    store = Store.dari_settings(s)
    store.siapkan()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx").addFilter(_TokenFilter())
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    app = (Application.builder()
        .token(s.telegram_token)
        .concurrent_updates(True)
        .connect_timeout(20).read_timeout(30).write_timeout(30).pool_timeout(30)
        .http_version("1.1").get_updates_http_version("1.1")
        .build())
    app.bot_data["s"] = s
    app.bot_data["store"] = store
    app.add_handler(CommandHandler(["start", "bantuan"], cmd_bantuan))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("cocokkan", cmd_cocokkan))
    app.add_handler(CommandHandler("terapkan", cmd_terapkan))
    app.add_handler(MessageHandler(filters.PHOTO, on_foto))
    app.add_handler(MessageHandler(filters.Document.IMAGE, on_dokumen_gambar))
    app.add_handler(MessageHandler(filters.Document.PDF, on_pdf))
    log.info("Bot berjalan. Tekan Ctrl+C untuk berhenti.")
    app.run_polling(bootstrap_retries=-1)


if __name__ == "__main__":
    main()
