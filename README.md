# DiscordAudioBot

Windowsの既定の再生デバイスの音を、Discordのボイスチャンネルにリアルタイムで流すBot。WASAPIループバックで取り込むので、仮想オーディオケーブルは不要。Discord上で自分が指定チャンネルに入るとBotも参加し、退出すると配信を止めて待機に戻る。

Windowsの通知領域から操作でき、サインイン時に自動起動する設定も選べる。自分用に作成したDiscord Botのトークンを使う。

## セットアップ

1. Windowsに [Node.js](https://nodejs.org/) **22.12以降**、[Python](https://www.python.org/downloads/windows/) **3.10以降**（Tkinter付き）、[FFmpeg](https://ffmpeg.org/download.html#build-windows)（libopus対応）を用意する。Node.jsとFFmpegはPATHに登録しておく。
2. リポジトリをクローンするかZIPを展開し、使い続けるフォルダーに置く。**[Setup.pyw](./Setup.pyw)** をダブルクリックする。開かない場合は、右クリックの **プログラムから開く** でPythonを選ぶ。
3. **DiscordでBotを作成** を押し、Discord Developer Portalで個人所有のアプリを作る。**Bot → Reset Token** でトークンを発行してコピーする。
4. 伏字の欄にトークンを貼り付け、**Botの招待ページを開く** を押す。ブラウザーで自分が管理するサーバーにBotを追加する。
5. Discordの **ユーザー設定 → 詳細設定 → 開発者モード** をオンにする。使いたいボイスチャンネルを右クリックして **チャンネルIDをコピー** し、セットアップ画面に貼り付ける。そのチャンネルでBotに **チャンネルを見る**、**接続**、**発言** を許可する。
6. 自動起動が必要ならチェックを入れ、**設定を保存してセットアップ** を押す。プロジェクトの依存パッケージとデスクトップのショートカットはセットアップが用意する。トークンはWindows資格情報マネージャーに保存される。

デスクトップの **DiscordAudioBot** を開くと待機を始める。通知領域のアイコンをクリックすると操作画面を開ける。画面を閉じると通知領域に戻り、右クリックメニューの **終了** でアプリを終了する。ショートカットを作らず、`.\Start-PC-Audio.cmd` からコンソールで動かすこともできる。

## 利用例

**PS5でゲーム音とPC音を一緒に聞く。** Botアプリを作ったDiscordアカウントをPS5にリンクし、PS5のDiscordから設定済みのボイスチャンネルに入る。ゲーム音とBotの音量バランスはPS5のボイスチャットカードで調整できる。 [PlayStationのDiscordボイスチャットガイド](https://www.playstation.com/ja-jp/support/games/discord-voice-chat/)

## 設定とトラブルシューティング

- マイクは取り込まない。流したいアプリがWindowsの既定の再生デバイスに出力していることを確認する。既定の出力先を変えたら配信を再開して取り込み直す。
- 配信中はチャンネルにいる人がPC音を聞ける。PC上のDiscordで同じチャンネルを聞く場合は、Botをミュートして音の回り込みを防ぐ。
- チャンネル変更やトークン更新は `Setup.pyw` をもう一度開く。今のトークンを使う場合はトークン欄を空欄のままにする。設定を変えたらBotを停止して起動し直す。
- チャンネル設定と診断ログは `%LOCALAPPDATA%\DiscordPcAudioBridge` に保存される。接続や音声取り込みのトラブルは `diagnostics.log` で確認できる。
- 既存のCodex Secret Brokerを使う場合は、ユーザー環境変数 `DISCORD_AUDIO_BOT_SECRET_BROKER_DIR`、または同じユーザー領域の `secret-broker-path.txt` に、`scripts` を含むSecret Brokerのルートのパスを指定する。

## ライセンス

[MIT](./LICENSE)
