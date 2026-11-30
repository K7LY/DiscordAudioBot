"""Register and pass the Discord bot token to the local bot process."""

from functools import cache
from importlib import import_module
import json
import msvcrt
import os
import secrets
import subprocess
import sys
from tempfile import NamedTemporaryFile
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SECRET_NAME = "discord_pc_audio_bot_token"
KEYRING_SERVICE = "DiscordAudioBot"
PROJECT = Path(__file__).resolve().parent
CONFIG_DIR = Path(os.environ["LOCALAPPDATA"]) / "DiscordPcAudioBridge"
BUNDLED = (PROJECT / "runtime" / "python" / "python.exe").is_file()
PYTHON = PROJECT / "runtime" / "python" / "python.exe" if BUNDLED else PROJECT / ".venv" / "Scripts" / "python.exe"
NODE = str(PROJECT / "runtime" / "node" / "node.exe") if BUNDLED else "node"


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
        raise RuntimeError("Bot token unavailable. Open Setup.pyw to register a token.")
    return token


def save_token(token):
    broker = load_broker()
    if broker is None:
        windows_keyring().set_password(KEYRING_SERVICE, SECRET_NAME, token)
    else:
        broker[1].set_secret(SECRET_NAME, token)


def discord_get(path, token):
    request = Request(f"https://discord.com/api/v10{path}", headers={
        "User-Agent": "DiscordAudioBot/0.1",
    })
    request.add_unredirected_header("Authorization", f"Bot {token}")
    try:
        with urlopen(request, timeout=15) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 401:
            raise RuntimeError("Discord rejected the bot token. Check or regenerate it.") from None
        if path.startswith("/channels/") and error.code in {403, 404}:
            raise RuntimeError("Discord cannot open this channel. Check the channel ID and invite the bot first.") from None
        raise RuntimeError(f"Discord API returned HTTP {error.code}.") from None
    except (URLError, TimeoutError):
        raise RuntimeError("Could not contact Discord. Check your connection and try again.") from None


def invite_url(application):
    permissions = 1024 | 1048576 | 2097152  # View Channel, Connect, Speak
    query = urlencode(dict(client_id=application["id"], integration_type=0, scope="bot", permissions=permissions))
    return f"https://discord.com/oauth2/authorize?{query}"


def app_shortcuts(shell, folder):
    directory = Path(shell.SpecialFolders(folder))
    script_argument = f'"{PROJECT / "bot_control.pyw"}"'.casefold()
    paths = [directory / "PC音声 Bot.lnk", directory / "DiscordAudioBot.lnk"]
    owned = []
    for path in paths:
        if path.is_file():
            shortcut = shell.CreateShortcut(str(path))
            if (Path(shortcut.TargetPath) == PYTHON.with_name("pythonw.exe")
                    and script_argument in (shortcut.Arguments or "").casefold()):
                owned.append(path)
    return paths, owned


def startup_registered():
    from win32com.client import Dispatch

    shell = Dispatch("WScript.Shell")
    _, owned = app_shortcuts(shell, "Startup")
    return bool(owned)


def install_shortcuts(startup):
    from win32com.client import Dispatch

    shell = Dispatch("WScript.Shell")
    script = PROJECT / "bot_control.pyw"
    for folder, flags in [("Desktop", "--start"), ("Startup", "--background --start")]:
        paths, owned = app_shortcuts(shell, folder)
        if folder == "Startup" and not startup:
            for path in owned:
                path.unlink(missing_ok=True)
            continue
        path = owned[0] if owned else paths[-1]
        shortcut = shell.CreateShortcut(str(path))
        shortcut.TargetPath = str(PYTHON.with_name("pythonw.exe"))
        shortcut.Arguments = f'"{script}" {flags}'
        shortcut.WorkingDirectory = str(PROJECT)
        shortcut.Description = "Stream Windows audio to a Discord voice channel"
        shortcut.IconLocation = str(Path(os.environ["SystemRoot"]) / "System32" / "mmsys.cpl") + ",0"
        shortcut.Save()


def configure(action, payload):
    new_token = payload.get("token", "").strip()
    token = new_token or get_token()
    application = discord_get("/oauth2/applications/@me", token)
    if not application.get("owner") or application.get("team"):
        raise RuntimeError("Create a Discord application owned by your individual account.")
    if action == "invite":
        return invite_url(application)

    channel_id = payload["channel_id"]
    if not channel_id.isascii() or not channel_id.isdecimal() or not 17 <= len(channel_id) <= 20:
        raise RuntimeError("Enter a Discord voice channel ID.")
    channel = discord_get(f"/channels/{channel_id}", token)
    if channel.get("type") != 2:
        raise RuntimeError("Choose a Discord voice channel.")
    if new_token:
        save_token(new_token)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=CONFIG_DIR, delete=False) as config:
        json.dump({"channelId": channel_id}, config)
    pending = Path(config.name)
    try:
        pending.replace(CONFIG_DIR / "config.json")
    finally:
        pending.unlink(missing_ok=True)
    if not BUNDLED:
        install_shortcuts(payload.get("startup", False))
    return channel["name"]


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


def start_bot(token, *, channel_id=None):
    env = {**os.environ, "PC_AUDIO_BOT_TOKEN": token}
    managed = channel_id is not None
    if managed:
        env["PC_AUDIO_CHANNEL_ID"] = channel_id
        env["PC_AUDIO_MANAGED"] = "1"
    return subprocess.Popen(
        [NODE, str(PROJECT / "bot.cjs")],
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
    save_token(token.strip())


def main():
    mode = sys.argv[1]
    if mode == "setup":
        payload = json.load(sys.stdin)
        try:
            result = configure(payload.pop("action"), payload)
        except Exception as error:
            token = payload.get("token", "").strip()
            detail = redact(str(error).encode("utf-8"), token).decode("utf-8")
            print(json.dumps({"error": detail}))
            return 1
        print(json.dumps({"result": result}))
        return 0
    if mode == "shortcuts":
        install_shortcuts("--startup" in sys.argv[2:])
        return 0
    if mode == "startup-status":
        print(int(startup_registered()))
        return 0
    if mode in {"ensure", "register"}:
        if mode == "register" or not (read_token() or "").strip():
            register()
        get_token()
        return 0

    token = get_token()
    if mode == "invite":
        print(invite_url(discord_get("/oauth2/applications/@me", token)))
        return 0
    lock = acquire_lock("bot.lock")
    if lock is None:
        raise SystemExit("PC Audio Bot is already running.")
    with lock:
        return relay_output(token)


def relay_output(token):
    with start_bot(token) as bot:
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
