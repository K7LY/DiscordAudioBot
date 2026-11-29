"""Register and pass the Discord bot token to the local bot process."""

from functools import cache
from importlib import import_module
import msvcrt
import os
import secrets
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlencode

SECRET_NAME = "discord_pc_audio_bot_token"
KEYRING_SERVICE = "DiscordAudioBot"
PROJECT = Path(__file__).resolve().parent
CONFIG_DIR = Path(os.environ["LOCALAPPDATA"]) / "DiscordPcAudioBridge"


@cache
def load_broker():
    path_file = CONFIG_DIR / "secret-broker-path.txt"
    path = os.environ.get("DISCORD_AUDIO_BOT_SECRET_BROKER_DIR")
    if not path:
        try:
            path = path_file.read_text(encoding="utf-8-sig").strip()
        except FileNotFoundError:
            return None
    scripts = Path(path).expanduser().resolve() / "scripts"
    if not path or not (scripts / "secret_broker.py").is_file():
        raise RuntimeError("The configured Secret Broker directory is invalid.")
    sys.path.insert(0, str(scripts))
    return import_module("secret_broker"), import_module("secret_store")


def windows_keyring():
    from keyring.backends.Windows import WinVaultKeyring

    return WinVaultKeyring()


def read_token():
    broker = load_broker()
    if broker is None:
        return windows_keyring().get_password(KEYRING_SERVICE, SECRET_NAME)
    _, store = broker
    try:
        return store.get_secret(SECRET_NAME)
    except store.SecretStoreError:
        return None


def get_token():
    token = (read_token() or "").strip()
    if not token:
        raise RuntimeError("Bot token unavailable. Run Start-PC-Audio.cmd -RegisterToken.")
    return token


def redact(data, token):
    return data.replace(token.encode("utf-8"), b"[REDACTED]") if token else data


def acquire_lock(name):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    lock = (CONFIG_DIR / name).open("a+b")
    try:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        return None
    return lock


def start_bot(token, args=(), *, channel_id=None):
    env = {**os.environ, "PC_AUDIO_BOT_TOKEN": token}
    managed = channel_id is not None
    if managed:
        env["PC_AUDIO_CHANNEL_ID"] = channel_id
        env["PC_AUDIO_MANAGED"] = "1"
    return subprocess.Popen(
        ["node", str(PROJECT / "bot.cjs"), *args],
        env=env,
        stdin=subprocess.PIPE if managed else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW if managed else 0,
    )


def register_with_broker(broker):
    with broker.ThreadingHTTPServer(("127.0.0.1", 0), broker.BrokerHandler) as server:
        server.admin_token = secrets.token_urlsafe(32)
        server.mask_secret_input = True
        server.quiet = True
        params = urlencode(dict(token=server.admin_token, name=SECRET_NAME, lock_name=1))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            if not webbrowser.open(f"http://127.0.0.1:{server.server_port}/?{params}"):
                raise SystemExit("Could not open the Secret Broker form in the default browser.")
            input("Store the bot token in the Secret Broker browser tab, then press Enter here. ")
        finally:
            server.shutdown()
            thread.join()


def register():
    broker = load_broker()
    if broker is not None:
        register_with_broker(broker[0])
        return

    import tkinter as tk
    from tkinter.simpledialog import askstring

    root = tk.Tk()
    root.withdraw()
    try:
        token = askstring(
            "DiscordAudioBot",
            "Paste your Discord bot token. It will be saved in Windows Credential Manager.",
            show="*", parent=root,
        )
    finally:
        root.destroy()
    if not token or not token.strip():
        raise SystemExit("Bot token registration canceled.")
    windows_keyring().set_password(KEYRING_SERVICE, SECRET_NAME, token.strip())


def main():
    mode = sys.argv[1]
    if mode in {"ensure", "register"}:
        if mode == "register" or not (read_token() or "").strip():
            register()
        get_token()
        return 0

    token = get_token()
    if mode == "invite":
        return relay_output(token, ("--invite",))
    lock = acquire_lock("bot.lock")
    if lock is None:
        raise SystemExit("PC Audio Bot is already running.")
    with lock:
        return relay_output(token)


def relay_output(token, args=()):
    with start_bot(token, args) as bot:
        try:
            for line in bot.stdout:
                sys.stdout.buffer.write(redact(line, token))
                sys.stdout.buffer.flush()
        except KeyboardInterrupt:
            # Windows also delivers Ctrl+C to the Node child in this console.
            pass
        return bot.wait()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
