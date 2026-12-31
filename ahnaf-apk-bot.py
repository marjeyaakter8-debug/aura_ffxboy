#!/usr/bin/env python3
"""AHNAF YT APK bot.  pip install "python-telegram-bot>=21" httpx
Set TELEGRAM_BOT_TOKEN, put logo.png beside this file, then run."""
# On Render: deploy as a Web Service (not a static site).
import asyncio, html, io, os, random, re, string, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as M, Update
from telegram.error import TelegramError
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

BRAND = "AHNAF YT"
API_URL = "https://api.apkcreatorx.cv/api/v1/build"
LOGO = Path(__file__).with_name("logo.png")
MAX_SOURCE, MAX_ICON = 16 * 1024 * 1024, 12 * 1024 * 1024
PACKAGE_RE = re.compile(r"[A-Za-z]\w*(\.[A-Za-z]\w*)+", re.ASCII)
DEFAULTS = {"version_name": "1.0", "version_code": "1", "appearance_mode": "auto",
            "rotation": "auto", "splash": "true", "fullscreen": "false",
            "swipe_refresh": "true", "camera": "false", "microphone": "false"}

T = {  # key: (English, Bangla)
 "welcome": ("👋 Welcome, {n}!\n📱 <b>Turn any website into a real Android app.</b>\nSend a link, HTML, ZIP or PHP file and get a signed APK here.\n\n👇 Start a build:",
             "👋 স্বাগতম, {n}!\n📱 <b>যেকোনো ওয়েবসাইটকে Android app বানান।</b>\nLink, HTML, ZIP বা PHP file পাঠান, এখানেই signed APK পাবেন।\n\n👇 Build শুরু করুন:"),
 "html": ("📁 <b>HTML / ZIP</b> · Step 1 of 4\nSend your .html or .zip (index.html at root). Max 16 MB.",
          "📁 <b>HTML / ZIP</b> · ধাপ ১/৪\n.html বা .zip পাঠান (root-এ index.html)। সর্বোচ্চ 16 MB।"),
 "url": ("🌐 <b>Website link</b> · Step 1 of 4\nPaste your website URL.", "🌐 <b>Website link</b> · ধাপ ১/৪\nওয়েবসাইটের URL পাঠান।"),
 "php": ("🐘 <b>PHP</b> · Step 1 of 4\nSending a .php file means you consent to it being sent to the API owner's Telegram backup before building. SQLite, storage and uploads are unsupported.",
         "🐘 <b>PHP</b> · ধাপ ১/৪\n.php file পাঠালে আপনি সম্মতি দিচ্ছেন যে build-এর আগে সেটি API মালিকের Telegram backup-এ যাবে। SQLite, storage ও upload চলবে না।"),
 "name": ("🏷 <b>App name</b> · Step 2 of 4\nExample: <code>My Awesome App</code>", "🏷 <b>App-এর নাম</b> · ধাপ ২/৪\nউদাহরণ: <code>My Awesome App</code>"),
 "package": ("📦 <b>Package name</b> (optional) · Step 3 of 4\nExample: <code>com.myname.myapp</code>", "📦 <b>Package নাম</b> (ঐচ্ছিক) · ধাপ ৩/৪\nউদাহরণ: <code>com.myname.myapp</code>"),
 "icon": ("🖼 <b>App icon</b> (optional) · Step 4 of 4\nSend a square PNG/JPG.", "🖼 <b>App icon</b> (ঐচ্ছিক) · ধাপ ৪/৪\nচারকোনা PNG/JPG পাঠান।"),
 "ready": ("✅ <b>Ready to build</b>", "✅ <b>Build-এর জন্য প্রস্তুত</b>"),
 "custom": ("Send settings, one per line:\n", "Setting পাঠান, প্রতি লাইনে একটি:\n"),
 "bad": ("⚠️ Invalid input. Please try again.", "⚠️ ভুল input। আবার পাঠান।"),
 "wait": ("Building your APK…", "আপনার APK build হচ্ছে…"),
 "done": ("🎉 Your APK is ready!", "🎉 আপনার APK প্রস্তুত!"),
 "fail": ("⚠️ Build failed", "⚠️ Build ব্যর্থ হয়েছে"),
 "how": ("1. Choose source\n2. App name\n3. Package and icon\n4. Build\nFiles are processed by apkcreatorx.cv.",
         "১. Source বাছুন\n২. App-এর নাম\n৩. Package ও icon\n৪. Build\nFile প্রসেস হয় apkcreatorx.cv-তে।"),
 "limit": ("Source: 16 MB\nIcon: 12 MB", "Source: 16 MB\nIcon: 12 MB"),
 "none": ("No builds yet.", "এখনো কোনো build নেই।"),
}

def t(c, key, **kw):
    return T[key][c.user_data.get("lang", 0)].format(**kw)

def kb(*rows):
    return M([[B(label, callback_data=data) for label, data in row] for row in rows])

CANCEL = [("✕ Cancel", "menu")]
MENU = kb([("📁 HTML to APK", "src:html"), ("🌐 Link to APK", "src:url")],
          [("🐘 PHP to APK", "src:php")],
          [("✨ How it works", "info:how"), ("📊 My builds", "info:mine")],
          [("📏 Limits", "info:limit"), ("🌍 English / বাংলা", "lang")])

async def say(u, text, markup=None):
    return await u.effective_message.reply_text(text, parse_mode="HTML", reply_markup=markup)

async def start(u: Update, c: ContextTypes.DEFAULT_TYPE):
    if c.user_data.get("busy"):
        return
    c.user_data.pop("d", None)
    text = f"◆ <b>{BRAND}</b> · <i>APK Studio</i>\n\n" + t(c, "welcome", n=html.escape(u.effective_user.first_name))
    if LOGO.exists():
        with LOGO.open("rb") as f:
            await u.effective_message.reply_photo(f)
    await say(u, text, MENU)

async def step(u, c, name):
    c.user_data["d"]["step"] = name
    rows = {"package": [[("⏭ Skip", "skip"), ("🎲 Auto", "auto")]],
            "icon": [[("⏭ Skip", "skip")]]}.get(name, [])
    await say(u, t(c, name), kb(*rows, CANCEL))

async def confirm(u, c):
    d = c.user_data["d"]
    d["step"] = "ready"
    source = d["file"][0] if "file" in d else d["url"]
    await say(u, f"{t(c, 'ready')}\n\n🏷 {html.escape(d['app_name'])}\n📦 {d.get('package_name', 'Automatic')}\n"
                 f"📁 {html.escape(source[:80])}\n🖼 {'custom' if 'icon' in d else 'default'}",
              kb([("⚙️ Customize", "custom")], [("🚀 Build APK", "build"), ("✕ Cancel", "menu")]))

async def message(u: Update, c: ContextTypes.DEFAULT_TYPE):
    d, m = c.user_data.get("d"), u.effective_message
    if c.user_data.get("busy"):
        return
    if not d:
        return await start(u, c)
    s, text, doc = d["step"], (m.text or "").strip(), m.document
    fname = Path(doc.file_name or "").name if doc else ""
    try:
        if s in ("html", "php"):
            ok = r"\.php$" if s == "php" else r"\.(html?|zip)$"
            if not doc or not re.search(ok, fname, re.I) or not doc.file_size or doc.file_size > MAX_SOURCE:
                return await say(u, t(c, "bad"))
            d["file"] = (fname, bytes(await (await doc.get_file()).download_as_bytearray()))
            d["kind"] = s
            return await step(u, c, "name")
        if s == "url":
            url = text if "://" in text else "https://" + text
            p = urlsplit(url)
            if p.scheme not in ("http", "https") or "." not in (p.hostname or "") or " " in url or p.username or len(url) > 2048:
                return await say(u, t(c, "bad"))
            d["url"] = url
            return await step(u, c, "name")
        if s == "name" and 0 < len(text.encode()) <= 120 and "\n" not in text:
            d["app_name"] = text
            return await step(u, c, "package")
        if s == "package" and len(text) <= 200 and PACKAGE_RE.fullmatch(text):
            d["package_name"] = text
            return await step(u, c, "icon")
        if s == "icon":
            item = m.photo[-1] if m.photo else doc
            iname = "icon.jpg" if m.photo else fname
            if item and re.search(r"\.(png|jpe?g)$", iname, re.I) and item.file_size and item.file_size <= MAX_ICON:
                d["icon"] = (iname, bytes(await (await item.get_file()).download_as_bytearray()))
                return await confirm(u, c)
        if s == "custom":
            pairs = [line.split("=", 1) for line in text.splitlines() if line.strip()]
            if pairs and all(len(p) == 2 and p[0].strip() in DEFAULTS for p in pairs):
                d["opts"] = {k.strip(): v.strip() for k, v in pairs}
                return await confirm(u, c)
    except (TelegramError, ValueError):
        pass
    await say(u, t(c, "bad"))

async def request_apk(d):
    fields = {"app_name": (None, d["app_name"])}
    if "package_name" in d:
        fields["package_name"] = (None, d["package_name"])
    if "file" in d:
        fields[d["kind"]] = (*d["file"], "application/octet-stream")
        if d["kind"] == "php":
            fields["php_consent"] = (None, "yes")
    else:
        fields["url"] = (None, d["url"])
    if "icon" in d:
        fields["icon"] = (*d["icon"], "application/octet-stream")
    for k, v in {**DEFAULTS, **d.get("opts", {})}.items():
        fields[k] = (None, v)
    async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=20)) as client:
        r = await client.post(API_URL, files=fields)
    kind = r.headers.get("content-type", "")
    if r.status_code != 200 or not kind.startswith("application/vnd.android.package-archive"):
        try:
            detail = r.json().get("error")
        except (ValueError, AttributeError):
            detail = None
        raise RuntimeError(detail or f"HTTP {r.status_code}")
    return r.content

async def build(u, c):
    d = c.user_data["d"]
    c.user_data["busy"] = True
    try:
        msg = await say(u, f"⏳ <b>{t(c, 'wait')}</b>")
        task = asyncio.create_task(request_apk(d))
        pct = 0
        while not task.done():
            await asyncio.wait({task}, timeout=3)
            if not task.done() and pct < 90:
                pct += 10
                try:
                    await msg.edit_text(f"⏳ {t(c, 'wait')}\n{'▰' * (pct // 10)}{'▱' * (10 - pct // 10)} {pct}% (approx.)")
                except TelegramError:
                    pass
        apk = task.result()
        fname = (re.sub(r'[\\/:*?"<>|]', "_", d["app_name"]).strip(". ") or "app") + ".apk"
        size = f"{len(apk) / 1024:.1f} KB"
        await u.effective_message.reply_document(
            io.BytesIO(apk), filename=fname, caption=f"{t(c, 'done')}\n{size} · {BRAND}",
            reply_markup=kb([("🔁 Build another", "menu")]))
        c.user_data.setdefault("history", []).append(f"{d['app_name']} · {size}")
        c.user_data.pop("d", None)
    except (httpx.HTTPError, RuntimeError, TelegramError) as e:
        await say(u, f"{t(c, 'fail')}\n{html.escape(str(e)[:300])}", kb([("🔁 Retry", "build")], CANCEL))
    finally:
        c.user_data["busy"] = False

async def button(u: Update, c: ContextTypes.DEFAULT_TYPE):
    q = u.callback_query
    await q.answer()
    data, d = q.data, c.user_data.get("d")
    if c.user_data.get("busy"):
        return
    if data == "menu":
        await start(u, c)
    elif data == "lang":
        c.user_data["lang"] = 1 - c.user_data.get("lang", 0)
        await start(u, c)
    elif data.startswith("src:"):
        c.user_data["d"] = {}
        await step(u, c, data[4:])
    elif data.startswith("info:"):
        key = data[5:]
        if key == "mine":
            items = c.user_data.get("history", [])[-10:]
            await say(u, html.escape("\n".join(items)) if items else t(c, "none"))
        else:
            await say(u, t(c, key))
    elif not d:
        await start(u, c)
    elif data == "skip" and d["step"] == "package":
        await step(u, c, "icon")
    elif data == "skip" and d["step"] == "icon":
        await confirm(u, c)
    elif data == "auto" and d["step"] == "package":
        rand = "".join(random.choices(string.ascii_lowercase, k=6))
        d["package_name"] = "com.ahnafyt.app" + rand
        await step(u, c, "icon")
    elif data == "custom" and d["step"] == "ready":
        d["step"] = "custom"
        await say(u, t(c, "custom") + "<code>" + "\n".join(f"{k}={v}" for k, v in DEFAULTS.items()) + "</code>")
    elif data == "build" and d["step"] == "ready":
        await build(u, c)

class Health(BaseHTTPRequestHandler):  # keeps Render's port check happy
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass

def main():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN first.")
    app = Application.builder().token(token).concurrent_updates(True).build()
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("start", start, filters=private))
    app.add_handler(CallbackQueryHandler(button))
    app.add_handler(MessageHandler(private & ~filters.COMMAND, message))
    port = int(os.getenv("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Health)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.run_polling()

if __name__ == "__main__":
    main()
