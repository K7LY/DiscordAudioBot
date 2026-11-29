"""Notification area controls for the PC audio bridge."""

import json
import re
import sys
import threading
import tkinter as tk
from queue import Empty, Queue
from time import monotonic
from tkinter import ttk

from PIL import Image, ImageDraw
from pystray import Icon, Menu, MenuItem

from broker_launch import CONFIG_DIR, acquire_lock, get_token, redact, start_bot

APP_NAME = "PC音声 Bot"
SHOW_REQUEST = CONFIG_DIR / "show-controls"


def tray_image():
    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((3, 3, 60, 60), radius=13, fill="#245965")
    draw.polygon(((14, 26), (22, 26), (33, 16), (33, 48), (22, 38), (14, 38)), fill="white")
    draw.arc((24, 19, 46, 45), -53, 53, fill="white", width=4)
    draw.arc((22, 12, 54, 52), -51, 51, fill="white", width=4)
    return image


class BotControl:
    def __init__(self, root):
        self.root = root
        self.process = None
        self.bot_lock = None
        self.lines = Queue()
        self.tray_actions = Queue()
        self.stop_deadline = None
        self.closing = False
        self.last_detail = ""

        root.title(APP_NAME)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", root.withdraw)
        panel = ttk.Frame(root, padding=18)
        panel.grid()
        ttk.Label(panel, text=APP_NAME, font=("Yu Gothic UI", 14, "bold")).grid(sticky="w")
        self.status = tk.StringVar(value="停止中")
        self.detail = tk.StringVar()
        ttk.Label(panel, textvariable=self.status).grid(sticky="w", pady=(8, 0))
        ttk.Label(panel, textvariable=self.detail, width=46, wraplength=330).grid(sticky="w", pady=(2, 12))

        buttons = ttk.Frame(panel)
        buttons.grid(sticky="w")
        self.start_button = ttk.Button(buttons, text="起動", command=self.start)
        self.start_button.grid(row=0, column=0)
        self.stop_button = ttk.Button(buttons, text="停止", command=self.stop, state="disabled")
        self.stop_button.grid(row=0, column=1, padx=(8, 0))
        ttk.Button(buttons, text="通知領域にしまう", command=root.withdraw).grid(row=0, column=2, padx=(8, 0))
        self.tray = Icon("discord-pc-audio", tray_image(), APP_NAME, Menu(
            MenuItem("操作画面を開く", lambda *_: self.tray_actions.put(self.show), default=True),
            Menu.SEPARATOR,
            MenuItem("起動", lambda *_: self.tray_actions.put(self.start)),
            MenuItem("停止", lambda *_: self.tray_actions.put(self.stop)),
            Menu.SEPARATOR,
            MenuItem("終了", lambda *_: self.tray_actions.put(self.close)),
        ))
        self.status.trace_add("write", self.update_tray_title)
        self.update_tray_title()
        self.tray_thread = threading.Thread(target=self.tray.run, daemon=True)
        root.after(150, self.poll)

    def update_tray_title(self, *_):
        self.tray.title = f"{APP_NAME} · {self.status.get()}"

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def start(self):
        if self.process is not None:
            return
        try:
            self.bot_lock = acquire_lock("bot.lock")
            if self.bot_lock is None:
                self.status.set("Botは別のウィンドウで起動中")
                return
            config = json.loads((CONFIG_DIR / "config.json").read_text(encoding="utf-8-sig"))
            channel_id = config.get("channelId", "")
            if not re.fullmatch(r"\d{17,20}", channel_id):
                raise ValueError("ボイスチャンネルが未設定")
            token = get_token()
            self.process = start_bot(token, channel_id=channel_id)
        except Exception as error:
            self.release_lock()
            self.status.set("起動できなかった")
            self.detail.set(str(error))
            return

        self.last_detail = ""
        self.detail.set("")
        self.status.set("Discordに接続中…")
        self.start_button.state(["disabled"])
        self.stop_button.state(["!disabled"])
        threading.Thread(target=self.read_output, args=(self.process, token), daemon=True).start()

    def read_output(self, process, token):
        with process.stdout:
            for line in process.stdout:
                self.lines.put(redact(line, token).decode("utf-8", errors="replace").strip())
        self.lines.put(None)

    def release_lock(self):
        if self.bot_lock is not None:
            self.bot_lock.close()
            self.bot_lock = None

    def stop(self):
        if self.process is None or self.stop_deadline is not None:
            return
        self.status.set("停止中…")
        self.stop_button.state(["disabled"])
        self.stop_deadline = monotonic() + 5
        self.process.stdin.close()

    def close(self):
        self.closing = True
        if self.process is None:
            self.root.destroy()
            return
        self.stop()

    def poll(self):
        if SHOW_REQUEST.exists():
            SHOW_REQUEST.unlink(missing_ok=True)
            if not self.closing:
                self.show()
        while not self.closing:
            try:
                action = self.tray_actions.get_nowait()
            except Empty:
                break
            action()
            if self.closing and self.process is None:
                return

        while True:
            try:
                line = self.lines.get_nowait()
            except Empty:
                break
            if line is None:
                self.finished()
                if self.closing:
                    return
            elif self.stop_deadline is None:
                self.last_detail = line
                if line.startswith("Ready: "):
                    self.channel_name = line.removeprefix("Ready: ")
                    self.status.set("通話への参加を待機中")
                    self.detail.set(self.channel_name)
                elif line == "Listener joined. Connecting to voice.":
                    self.status.set("ボイスチャンネルに接続中…")
                    self.detail.set(self.channel_name)
                elif line == "Listener left. Waiting for voice.":
                    self.status.set("通話への参加を待機中")
                    self.detail.set(self.channel_name)
                elif line.startswith("Streaming Windows output: "):
                    self.status.set("配信中")
                    self.detail.set(line.removeprefix("Streaming Windows output: "))
                elif line.startswith(("Windows audio capture interrupted.", "Windows audio capture could not start.")):
                    self.status.set("音声取り込みを再試行中…")
                    self.detail.set(line)
                elif line in {"Discord voice recovered.", "Discord gateway recovered."}:
                    self.status.set("配信中" if line == "Discord voice recovered." else "Discordゲートウェイ復旧")
                    self.detail.set(line)
                else:
                    self.status.set("再接続を待機中…")
                    self.detail.set(line)

        if self.stop_deadline is not None and monotonic() >= self.stop_deadline:
            self.process.kill()
            self.stop_deadline = float("inf")
        self.root.after(150, self.poll)

    def finished(self):
        exit_code = self.process.wait()
        self.process.stdin.close()
        self.process = None
        self.release_lock()
        stopping = self.stop_deadline is not None
        self.stop_deadline = None
        self.start_button.state(["!disabled"])
        self.stop_button.state(["disabled"])
        self.status.set("停止中" if stopping or exit_code == 0 else "Botが終了した")
        self.detail.set("" if stopping else self.last_detail)
        if self.closing:
            self.root.destroy()


def main():
    background = "--background" in sys.argv
    lock = acquire_lock("controls.lock")
    if lock is None:
        if not background:
            SHOW_REQUEST.touch()
        return
    with lock:
        root = tk.Tk()
        if background:
            root.withdraw()
        control = BotControl(root)
        control.tray_thread.start()
        if "--start" in sys.argv:
            root.after_idle(control.start)
        try:
            root.mainloop()
        finally:
            control.tray.stop()
            control.tray_thread.join(timeout=2)


if __name__ == "__main__":
    main()
