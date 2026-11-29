"""Telegram login by QR. Credentials and the session string live in the OS keyring (macOS Keychain), never in files."""
import asyncio
import getpass

import keyring
import segno
from telethon import TelegramClient
from telethon.errors import PasswordHashInvalidError, SessionPasswordNeededError
from telethon.sessions import StringSession

from .readonly import SERVICE


def stored_credentials():
    return keyring.get_password(SERVICE, "api_id"), keyring.get_password(SERVICE, "api_hash")


async def connect_stored():
    """Connected client from the stored session, or SystemExit with what to run."""
    api_id, api_hash = stored_credentials()
    session = keyring.get_password(SERVICE, "session")
    if not (api_id and api_hash and session):
        raise SystemExit("Not logged in. Run: telegram-mcp setup")
    client = TelegramClient(StringSession(session), int(api_id), api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        raise SystemExit("Telegram session expired or revoked. Run: telegram-mcp relogin")
    return client


async def is_logged_in():
    """True if the keyring holds a session Telegram still accepts. Makes one short connection."""
    api_id, api_hash = stored_credentials()
    session = keyring.get_password(SERVICE, "session")
    if not (api_id and api_hash and session):
        return False
    client = TelegramClient(StringSession(session), int(api_id), api_hash)
    await client.connect()
    try:
        return await client.is_user_authorized()
    finally:
        await client.disconnect()


async def _password(client):
    while True:
        try:
            await client.sign_in(password=getpass.getpass("2FA password: "))
            return
        except PasswordHashInvalidError:
            print("Wrong 2FA password, try again (check the keyboard layout). Ctrl-C to stop.")


async def qr_login(client):
    """Log in by scanning a QR code: Telegram app > Settings > Devices > Link Desktop Device."""
    qr = await client.qr_login()
    while True:
        segno.make(qr.url).terminal(compact=True)
        print("Scan with Telegram: Settings > Devices > Link Desktop Device (expires in ~30 s)")
        try:
            await qr.wait(timeout=30)
            return
        except asyncio.TimeoutError:
            await qr.recreate()
        except SessionPasswordNeededError:
            await _password(client)
            return


async def login(ask_credentials=False):
    """Log in and save the session. Reuses the stored API ID/hash unless missing or ask_credentials is set.
    The old session is replaced only after a successful login. Prints no credentials."""
    api_id, api_hash = stored_credentials()
    if ask_credentials or not (api_id and api_hash):
        print("Get an API ID and hash at https://my.telegram.org > API development tools.")
        api_id = input("API ID: ").strip()
        api_hash = getpass.getpass("API hash (hidden): ").strip()
        if not api_id.isdigit() or not api_hash:
            raise SystemExit("API ID must be a number and the hash must not be empty.")
    client = TelegramClient(StringSession(), int(api_id), api_hash)
    await client.connect()
    try:
        await qr_login(client)
        if not await client.is_user_authorized():
            raise SystemExit("Login did not complete. Nothing was saved.")
        keyring.set_password(SERVICE, "api_id", api_id)
        keyring.set_password(SERVICE, "api_hash", api_hash)
        keyring.set_password(SERVICE, "session", client.session.save())
        me = await client.get_me()
    finally:
        await client.disconnect()
    print(f"Logged in as {me.first_name or ''} (id {me.id}). Session saved to the keyring (service '{SERVICE}').")
