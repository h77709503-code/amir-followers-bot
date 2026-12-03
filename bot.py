import os
import json
import html
import logging
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, MessageHandler, ContextTypes, filters
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)

# Data is kept in memory per Telegram chat and is cleared when the bot restarts.
FOLLOWERS = {}


def extract_usernames(data):
    """Parse Instagram's followers_1.json export format."""
    usernames = set()

    def walk(obj):
        if isinstance(obj, dict):
            sld = obj.get("string_list_data")
            if isinstance(sld, list):
                for item in sld:
                    if isinstance(item, dict):
                        value = item.get("value")
                        if isinstance(value, str) and value.strip():
                            usernames.add(value.strip().lstrip("@"))
            for value in obj.values():
                if isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(data)
    return sorted(usernames, key=str.casefold)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "سلام! 👋\n"
        "برای نمایش و جست‌وجوی فالوورها، فایل خروجی رسمی اینستاگرام "
        "با نامی مثل followers_1.json را همین‌جا ارسال کن.\n\n"
        "دستورها:\n"
        "/count — تعداد فالوورها\n"
        "/list — نمایش فهرست (هر بار حداکثر ۱۰۰ مورد)\n"
        "/search نام — جست‌وجوی آیدی\n"
        "/clear — پاک کردن فهرست بارگذاری‌شده\n\n"
        "این ربات رمز عبور یا کد ورود اینستاگرام نمی‌خواهد."
    )


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc:
        return

    filename = (doc.file_name or "").lower()
    if not filename.endswith(".json"):
        await update.message.reply_text(
            "فعلاً فقط فایل JSON خروجی اینستاگرام پشتیبانی می‌شود "
            "(معمولاً followers_1.json)."
        )
        return

    if doc.file_size and doc.file_size > 15 * 1024 * 1024:
        await update.message.reply_text("حجم فایل بیشتر از ۱۵ مگابایت است.")
        return

    tg_file = await doc.get_file()
    local_path = Path(f"/tmp/followers_{update.effective_chat.id}.json")
    await tg_file.download_to_drive(custom_path=local_path)

    try:
        data = json.loads(local_path.read_text(encoding="utf-8-sig"))
        usernames = extract_usernames(data)
    except Exception:
        await update.message.reply_text(
            "فایل خوانده نشد. مطمئن شو فایل JSON اصلیِ خروجی اینستاگرام است."
        )
        return
    finally:
        try:
            local_path.unlink(missing_ok=True)
        except Exception:
            pass

    if not usernames:
        await update.message.reply_text(
            "از این فایل آیدی‌ای پیدا نشد. فایل followers_1.json را ارسال کن."
        )
        return

    FOLLOWERS[update.effective_chat.id] = usernames
    await update.message.reply_text(
        f"✅ فایل دریافت شد.\n"
        f"تعداد آیدی‌های پیدا‌شده: {len(usernames)}\n"
        "برای دیدن فهرست /list و برای جست‌وجو /search نام را بفرست."
    )


async def count_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    users = FOLLOWERS.get(update.effective_chat.id)
    if users is None:
        await update.message.reply_text("اول فایل followers_1.json را ارسال کن.")
        return
    await update.message.reply_text(f"تعداد فالوورها: {len(users)}")


async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    users = FOLLOWERS.get(update.effective_chat.id)
    if users is None:
        await update.message.reply_text("اول فایل followers_1.json را ارسال کن.")
        return
    if not users:
        await update.message.reply_text("فهرست خالی است.")
        return

    # Telegram message size limit; send batches of 100 usernames.
    for start in range(0, len(users), 100):
        batch = users[start:start + 100]
        text = "\n".join(f"@{html.escape(u)}" for u in batch)
        await update.message.reply_text(
            f"فالوورها {start + 1} تا {start + len(batch)}:\n{text}"
        )


async def search_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    users = FOLLOWERS.get(update.effective_chat.id)
    if users is None:
        await update.message.reply_text("اول فایل followers_1.json را ارسال کن.")
        return
    query = " ".join(context.args).strip().lstrip("@").casefold()
    if not query:
        await update.message.reply_text("روش استفاده: /search username")
        return
    matches = [u for u in users if query in u.casefold()]
    if not matches:
        await update.message.reply_text("موردی پیدا نشد.")
        return
    result = "\n".join(f"@{html.escape(u)}" for u in matches[:100])
    suffix = f"\n... و {len(matches) - 100} مورد دیگر" if len(matches) > 100 else ""
    await update.message.reply_text(
        f"{len(matches)} نتیجه پیدا شد:\n{result}{suffix}"
    )


async def clear_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    FOLLOWERS.pop(update.effective_chat.id, None)
    await update.message.reply_text("فهرست بارگذاری‌شده پاک شد.")


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError(
            "متغیر TELEGRAM_BOT_TOKEN تنظیم نشده است. "
            "توکن را در متغیر محیطی قرار بده؛ داخل کد عمومی منتشر نکن."
        )

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("count", count_cmd))
    app.add_handler(CommandHandler("list", list_cmd))
    app.add_handler(CommandHandler("search", search_cmd))
    app.add_handler(CommandHandler("clear", clear_cmd))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.run_polling()


if __name__ == "__main__":
    main()
