"""Set up DiscordAudioBot from a Windows dialog."""

import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from broker_launch import BUNDLED, CONFIG_DIR, PROJECT, PYTHON

VENV = PROJECT / ".venv"
CONFIG = CONFIG_DIR / "config.json"
DEVELOPER_PORTAL = "https://discord.com/developers/applications"


def run_command(args, *, data=None, timeout=180):
    return subprocess.run(
        args, cwd=PROJECT, input=data, capture_output=True, encoding="utf-8", errors="replace",
        timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW,
    )


def run_step(args, failure):
    try:
        result = run_command(args)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError(failure) from None
    if result.returncode:
        raise RuntimeError(failure)
    return result.stdout


def prepare_dependencies(report):
    if BUNDLED:
        return
    if sys.version_info < (3, 11):
        raise RuntimeError("Tkinter付きのPython 3.11以降でセットアップを開き直してください。")
    report("Node.jsとFFmpegを確認しています…")
    node = shutil.which("node.exe")
    ffmpeg = shutil.which("ffmpeg.exe")
    if not node or not shutil.which("npm.cmd"):
        raise RuntimeError("Node.js 22.12以降をインストールしてから開き直してください。")
    version = run_step([node, "--version"], "Node.jsを起動できませんでした。")
    match = re.match(r"v(\d+)\.(\d+)", version.strip())
    if not match or tuple(map(int, match.groups())) < (22, 12):
        raise RuntimeError("Node.js 22.12以降をインストールしてください。")
    if not ffmpeg or "libopus" not in run_step(
        [ffmpeg, "-hide_banner", "-encoders"], "FFmpegを起動できませんでした。",
    ):
        raise RuntimeError("libopus対応のFFmpegをインストールし、PATHに登録してください。")

    if not PYTHON.is_file():
        report("Pythonの実行環境を作っています…")
        console_python = Path(sys.executable).with_name("python.exe")
        run_step([str(console_python), "-m", "venv", str(VENV)], "Python環境を作成できませんでした。")
    if run_command([str(PYTHON), "-c", "import sys; sys.exit(sys.version_info < (3, 11))"], timeout=15).returncode:
        raise RuntimeError("既存の .venv をPython 3.11以降で作り直すか、EXE版を使ってください。")

    version_check = """from importlib.metadata import version
from pathlib import Path
for requirement in Path('requirements.txt').read_text().splitlines():
    package, expected = requirement.split('==')
    if version(package) != expected:
        raise SystemExit(1)
"""
    if run_command([str(PYTHON), "-c", version_check], timeout=15).returncode:
        report("Pythonパッケージをインストールしています…")
        run_step(
            [str(PYTHON), "-m", "pip", "install", "-r", "requirements.txt"],
            "Pythonパッケージのインストールに失敗しました。インターネット接続を確認してください。",
        )
    node_check = """for (const [name, version] of Object.entries(require('./package.json').dependencies)) {
  if (require(name).version !== version &&
      require('./node_modules/' + name + '/package.json').version !== version) process.exit(1);
}"""
    if run_command([node, "-e", node_check], timeout=15).returncode:
        report("Discordの音声ライブラリをインストールしています…")
        run_step(
            [os.environ["ComSpec"], "/d", "/c", "npm.cmd", "ci", "--no-audit", "--no-fund"],
            "Discordの音声ライブラリのインストールに失敗しました。インターネット接続を確認してください。",
        )


class SetupWindow:
    def __init__(self, root):
        self.root = root
        self.events = Queue()
        self.busy = False
        root.title("DiscordAudioBot セットアップ")
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        panel = ttk.Frame(root, padding=22)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        ttk.Label(panel, text="DiscordAudioBot セットアップ", font=("Yu Gothic UI", 16, "bold")).grid(sticky="w")
        ttk.Button(
            panel, text="DiscordでBotを作成", command=lambda: webbrowser.open(DEVELOPER_PORTAL),
        ).grid(sticky="w", pady=(12, 14))

        ttk.Label(panel, text="Botトークン").grid(sticky="w")
        self.token = tk.StringVar()
        token_field = ttk.Entry(panel, textvariable=self.token, show="●", width=56)
        token_field.grid(sticky="ew", pady=(5, 2))
        ttk.Label(panel, text="登録済みのトークンを使う場合は空欄のまま。").grid(sticky="w")
        invite = ttk.Button(panel, text="Botの招待ページを開く", command=lambda: self.begin("invite"))
        invite.grid(sticky="w", pady=(8, 16))

        ttk.Label(panel, text="ボイスチャンネルID").grid(sticky="w")
        self.channel = tk.StringVar()
        try:
            self.channel.set(json.loads(CONFIG.read_text(encoding="utf-8-sig")).get("channelId", ""))
        except (OSError, ValueError):
            pass
        channel_field = ttk.Entry(panel, textvariable=self.channel)
        channel_field.grid(sticky="ew", pady=(5, 2))
        ttk.Label(
            panel, text="Discordの開発者モードで、チャンネルを右クリックしてIDをコピー。",
        ).grid(sticky="w")

        self.startup = tk.BooleanVar(value=self.read_startup_setting())
        startup_option = ttk.Checkbutton(
            panel, text="Windowsサインイン時に自動起動する", variable=self.startup,
        )
        if not BUNDLED:
            startup_option.grid(sticky="w", pady=(14, 2))
        self.run_after = tk.BooleanVar(value=True)
        run_option = ttk.Checkbutton(
            panel, text="セットアップ完了後にBotを開く", variable=self.run_after,
        )
        run_option.grid(sticky="w")
        self.status = tk.StringVar()
        ttk.Label(panel, textvariable=self.status, wraplength=470).grid(sticky="w", pady=(12, 8))
        finish = ttk.Button(panel, text="設定を保存してセットアップ", command=lambda: self.begin("install"))
        finish.grid(sticky="e")
        self.controls = (token_field, invite, channel_field, startup_option, run_option, finish)
        root.after(100, self.poll)

    def read_startup_setting(self):
        if BUNDLED or not PYTHON.is_file():
            return False
        try:
            result = run_command([str(PYTHON), "-B", str(PROJECT / "broker_launch.py"), "startup-status"], timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0 and result.stdout.strip() == "1"

    def close(self):
        if not self.busy:
            self.root.destroy()

    def begin(self, action):
        if self.busy:
            return
        channel_id = self.channel.get().strip()
        if action == "install" and not re.fullmatch(r"[0-9]{17,20}", channel_id):
            self.status.set("ボイスチャンネルIDを入力してください。")
            return
        payload = dict(action=action, token=self.token.get().strip(), channel_id=channel_id, startup=self.startup.get())
        self.busy = True
        self.status.set("準備しています…")
        for control in self.controls:
            control.state(["disabled"])
        threading.Thread(target=self.setup, args=(payload,), daemon=True).start()

    def setup(self, payload):
        try:
            prepare_dependencies(lambda message: self.events.put(("progress", message)))
            self.events.put(("progress", "Discordに設定を確認しています…"))
            output = run_command(
                [str(PYTHON), "-B", str(PROJECT / "broker_launch.py"), "setup"],
                data=json.dumps(payload), timeout=45,
            )
            try:
                reply = json.loads(output.stdout)
            except ValueError:
                raise RuntimeError("セットアップ処理を完了できませんでした。") from None
            if output.returncode:
                raise RuntimeError(reply.get("error", "セットアップ処理を完了できませんでした。"))
            self.events.put((payload["action"], reply["result"]))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            self.events.put(("error", str(error)))

    def poll(self):
        try:
            event, detail = self.events.get_nowait()
        except Empty:
            pass
        else:
            if event == "progress":
                self.status.set(detail)
            else:
                self.busy = False
                for control in self.controls:
                    control.state(["!disabled"])
                if event == "invite":
                    webbrowser.open(detail)
                    self.status.set("ブラウザーでBotを追加し、ボイスチャンネルIDを入力してください。")
                elif event == "install":
                    self.token.set("")
                    self.status.set(f"セットアップ完了。接続先は「{detail}」。")
                    if self.run_after.get():
                        try:
                            subprocess.Popen(
                                [str(PYTHON.with_name("pythonw.exe")), "-B", str(PROJECT / "bot_control.pyw"), "--start"],
                                cwd=PROJECT, creationflags=subprocess.CREATE_NO_WINDOW,
                            )
                        except OSError:
                            self.status.set("設定は保存されました。ショートカットからBotを開いてください。")
                            self.root.after(100, self.poll)
                            return
                    location = "スタートメニューからBotを起動できます。" if BUNDLED else "デスクトップにショートカットを作成しました。"
                    messagebox.showinfo(
                        "DiscordAudioBot", location + "\n"
                        "Botがすでに起動中の場合は、停止してから起動し直すと新しい設定が反映されます。",
                        parent=self.root,
                    )
                    self.root.destroy()
                    return
                else:
                    self.status.set(detail)
        self.root.after(100, self.poll)


if __name__ == "__main__":
    root = tk.Tk()
    SetupWindow(root)
    root.mainloop()
