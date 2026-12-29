# Discord bot で受け取る設定

毎朝、bot が記事を1本ずつ Discord に投稿します。👍 / 👎 を押すと、次の実行から選び方に反映されます（押した直後には何も起きません）。

- **Web 画面も使う人**: 先に [はじめての設定](SETUP.md) を済ませてから、下の 2 と 3 だけやります
- **Discord だけで使う人**: 1 から順に進めます。Vercel は不要です

## 1. 土台を作る（Discord だけで使う人）

1. [PNBA のリポジトリ](https://github.com/merenge0252/PNBA) を自分用にコピーする
   - https://github.com/new/import を開き、URL に `https://github.com/merenge0252/PNBA` を入れる。名前は `pnba`、**Private** を選ぶ
2. https://neon.tech で無料の DB を作り、**Connect** から接続文字列（`postgresql://` で始まる）をコピーする
3. https://aistudio.google.com/apikey で Gemini の API キーを作る
4. 自分のリポジトリの **Settings → Secrets and variables → Actions → New repository secret** で2つ入れる
   - `DATABASE_URL`: Neon の接続文字列
   - `GEMINI_API_KEY`: Gemini の API キー
5. 同じ画面の **Variables** タブ → **New repository variable** で `PNBA_INTERESTS` を作り、仕事・趣味・近い予定・読みたくない話題などを書く

## 2. bot を作る

1. https://discord.com/developers/applications → **New Application** で名前を付けて作る
2. 左の **Bot** → **Reset Token** でトークンをコピーする（他人に見せない）
3. 左の **General Information** の **Application ID** をコピーし、次の URL の `ここにID` と置き換えて開く

   `https://discord.com/oauth2/authorize?client_id=ここにID&scope=bot&permissions=85056`

4. 自分のサーバーを選んで認証する（チャンネルを見る・投稿・埋め込みリンク・履歴を読む・リアクションの権限だけを渡します）
5. Discord の **ユーザー設定 → 詳細設定 → 開発者モード** をオンにし、届けたいチャンネルを右クリック → **チャンネル ID をコピー**
   - 非公開チャンネルなら、チャンネルの権限に bot を追加する
   - 👍 / 👎 は誰が押しても数えるので、自分だけのチャンネルにする

## 3. GitHub に入れて動かす

1. **Settings → Secrets and variables → Actions** で
   - **Secrets** に `PNBA_DISCORD_BOT_TOKEN`: bot のトークン
   - **Variables** に `PNBA_DISCORD_CHANNEL_ID`: チャンネル ID
2. **Actions → daily news → Run workflow** を押す（有効化を求められたら有効にする）
3. 数分後、チャンネルに記事が並べば完了です

## うまくいかないとき

Actions の実行を開き、`run` のログを見ます。

| ログ | 直し方 |
|---|---|
| `Discord API エラー 401` | トークンが違う。Reset Token で作り直して Secrets を上書き |
| `Discord API エラー 403` | bot がチャンネルを見られない、または権限が足りない。チャンネルの権限に bot を追加 |
| `Discord API エラー 404` | チャンネル ID が違う |
| `[discord]` の行が出ない | `PNBA_DISCORD_BOT_TOKEN` と `PNBA_DISCORD_CHANNEL_ID` の両方が入っているか、置き場所（Secrets / Variables）が合っているかを確認 |

Discord への投稿だけが失敗しても、Actions の実行は緑のままです。送れなかった記事は、同じ日の次の実行で送り直します。
