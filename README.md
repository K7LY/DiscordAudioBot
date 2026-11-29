# DiscordAudioBot

Windowsの既定の再生デバイスの音を、Discordのボイスチャンネルにリアルタイムで流すBot。WASAPIループバックで取り込むので、仮想オーディオケーブルは不要。Discord上で自分が指定チャンネルに入るとBotも参加し、退出すると配信を止めて待機に戻る。

Windowsの通知領域から操作でき、サインイン時に自動起動する設定も選べる。自分用に作成したDiscord Botのトークンを使う。

## セットアップ

1. Windowsに **Node.js 22.12以降**、**Python 3.10以降**（Tkinter付き）、**FFmpeg**（libopus対応）を用意する。`node`、`python`、`ffmpeg` はPATHに登録しておく。
2. リポジトリをクローンし、プロジェクトのディレクトリで以下を実行する。

   ```powershell
   npm.cmd ci
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. [Discord Developer Portal](https://discord.com/developers/applications) で **New Application** を選び、個人所有のアプリを作る。**Bot → Reset Token** でトークンを発行してコピーする。
4. `.\Start-PC-Audio.cmd -ConfigureOnly` を実行し、伏字の入力欄にトークンを貼り付ける。トークンはWindows資格情報マネージャーに保存される。ブラウザーにBotの招待ページが開いたら、自分が管理するサーバーに追加する。
5. Discordの **ユーザー設定 → 詳細設定 → 開発者モード** をオンにする。使いたいボイスチャンネルを右クリックし、**チャンネルIDをコピー** を選んで起動ウィンドウに貼り付ける。そのチャンネルでBotに **チャンネルを見る**、**接続**、**発言** を許可する。
6. デスクトップにショートカットを作る。Windowsへのサインイン時にも起動したければ `-Startup` を付ける。

   ```powershell
   .\Install-Shortcuts.ps1
   # サインイン時の自動起動も設定する場合
   .\Install-Shortcuts.ps1 -Startup
   ```

デスクトップの **DiscordAudioBot** を開くと待機を始める。通知領域のアイコンをクリックすると操作画面を開ける。画面を閉じると通知領域に戻り、右クリックメニューの **終了** でアプリを終了する。ショートカットを作らず、`.\Start-PC-Audio.cmd` からコンソールで動かすこともできる。

## 利用例

**PS5でゲーム音とPC音を一緒に聞く。** Botアプリを作ったDiscordアカウントをPS5にリンクし、PS5のDiscordから設定済みのボイスチャンネルに入る。ゲーム音とBotの音量バランスはPS5のボイスチャットカードで調整できる。 [PlayStationのDiscordボイスチャットガイド](https://www.playstation.com/ja-jp/support/games/discord-voice-chat/)

## 設定とトラブルシューティング

- マイクは取り込まない。流したいアプリがWindowsの既定の再生デバイスに出力していることを確認する。既定の出力先を変えたら配信を再開して取り込み直す。
- 配信中はチャンネルにいる人がPC音を聞ける。PC上のDiscordで同じチャンネルを聞く場合は、Botをミュートして音の回り込みを防ぐ。
- チャンネル変更は `.\Start-PC-Audio.cmd -Configure -ConfigureOnly`、トークン更新は `.\Start-PC-Audio.cmd -RegisterToken`。設定を変えたらBotを停止して起動し直す。
- チャンネル設定と診断ログは `%LOCALAPPDATA%\DiscordPcAudioBridge` に保存される。接続や音声取り込みのトラブルは `diagnostics.log` で確認できる。
- 既存のCodex Secret Brokerを使う場合は、ユーザー環境変数 `DISCORD_AUDIO_BOT_SECRET_BROKER_DIR`、または同じユーザー領域の `secret-broker-path.txt` に、`scripts` を含むSecret Brokerのルートのパスを指定する。

## ライセンス

[MIT](./LICENSE)
