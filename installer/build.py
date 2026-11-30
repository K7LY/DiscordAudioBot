"""Build the Windows x64 installer with pinned portable Python and Node.js."""

import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
CACHE = BUILD / "cache"
PYTHON_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/20261124/"
    "cpython-3.13.18%2B20261124-x86_64-pc-windows-msvc-install_only.tar.gz"
)
PYTHON_SHA = "9c22438c8f107dc88505394a87a61aab3504d33d1ce4e22eb177381e5e9b244f"
NODE_VERSION = "v22.23.5"
NODE_NAME = f"node-{NODE_VERSION}-win-x64"
NODE_URL = f"https://nodejs.org/dist/{NODE_VERSION}/{NODE_NAME}.zip"
NODE_SHA = "4a191082e9706866830379d577d2cc8a50c776fcd9436a8d061b063ed0d9a0e3"
SOURCE_FILES = (
    "LICENSE", "README.md", "Setup.pyw", "audio.cjs", "bot.cjs", "bot_control.pyw",
    "broker_launch.py", "capture.py", "package.json", "package-lock.json", "requirements.txt",
)


def verify(path, expected):
    with path.open("rb") as archive:
        checksum = sha256()
        for block in iter(lambda: archive.read(1024 * 1024), b""):
            checksum.update(block)
    if checksum.hexdigest() != expected:
        raise SystemExit(f"Checksum verification failed for {path.name}.")


def download(name, url, expected):
    path = CACHE / name
    if not path.is_file():
        temporary = path.with_suffix(path.suffix + ".part")
        try:
            with urlopen(url, timeout=60) as response, temporary.open("wb") as archive:
                shutil.copyfileobj(response, archive)
            verify(temporary, expected)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    verify(path, expected)
    return path


def run(args, **options):
    subprocess.run([str(arg) for arg in args], check=True, **options)


def build(compiler):
    CACHE.mkdir(parents=True, exist_ok=True)
    python_archive = download("python-3.13.18.tar.gz", PYTHON_URL, PYTHON_SHA)
    node_archive = download(f"node-{NODE_VERSION}.zip", NODE_URL, NODE_SHA)
    with TemporaryDirectory(dir=BUILD, prefix="installer-") as folder:
        staging = Path(folder)
        payload = staging / "app"
        runtime = payload / "runtime"
        runtime.mkdir(parents=True)
        for name in SOURCE_FILES:
            shutil.copy2(ROOT / name, payload / name)
        run(["tar.exe", "-xf", python_archive, "-C", runtime])
        with ZipFile(node_archive) as archive:
            archive.extractall(staging)

        python = runtime / "python" / "python.exe"
        run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile",
             "--only-binary=:all:", "-r", payload / "requirements.txt"], cwd=payload)
        node_dist = staging / NODE_NAME
        node = node_dist / "node.exe"
        npm = node_dist / "node_modules" / "npm" / "bin" / "npm-cli.js"
        run([node, npm, "ci", "--omit=dev", "--no-audit", "--no-fund"], cwd=payload)
        portable_node = runtime / "node"
        portable_node.mkdir()
        for name in ("node.exe", "LICENSE"):
            shutil.copy2(node_dist / name, portable_node / name)

        run([python, "-B", "-c", "import tkinter, pyaudiowpatch, pystray, PIL, keyring, win32com.client"], cwd=payload)
        run([portable_node / "node.exe", "-e", "require('@discordjs/voice'); require('@snazzah/davey')"], cwd=payload)
        run([compiler, "/Q", f"/DPayload={payload}", ROOT / "installer" / "DiscordAudioBot.iss"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--iscc", default="ISCC.exe", help="Path to the Inno Setup 6.7 compiler")
    build(parser.parse_args().iscc)
