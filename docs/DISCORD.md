# Discord bot で受け取る設定

毎朝、bot が記事を1本ずつ Discord に投稿します。👍 / 👎 を押すと、次の実行から選び方に反映されます（押した直後には何も起きません）。

使うのは GitHub・Gemini・Discord の3つだけです。Vercel と Neon は要りません。

> Web 画面（[はじめての設定](SETUP.md)）をもう使っている人は、2 と 4 の bot の部分だけやれば、両方で読めます。

## スマホで設定する人へ

パソコンが無くても、下の手順をスマホで進められます。違うのは次の点だけです。

- **GitHub・bot の作成・Gemini の画面は、アプリではなくブラウザ（Safari / Chrome）で開く**。リンクを押してアプリが開いてしまうときは、リンクを長押ししてコピーし、ブラウザに貼る
- ボタンが見つからない・表示が崩れるときは、ブラウザのメニューから **PC版サイトを表示**（iPhone は **デスクトップ用Webサイトを表示**）に切り替える
- 「右クリック」は **長押し** と読み替える
- トークンと API キーは、コピーしたらすぐ GitHub に貼る（bot のトークンは後から見られません。なくしたら Reset Token で作り直す）

GitHub の画面はメニューをたどるより、次の URL の `ユーザー名` を自分の GitHub のユーザー名に変えて開くほうが早いです。

| 開きたい画面 | URL |
|---|---|
| Secrets の登録 | `https://github.com/ユーザー名/pnba/settings/secrets/actions/new` |
| Variables の登録 | `https://github.com/ユーザー名/pnba/settings/variables/actions/new` |
| 実行（Run workflow） | `https://github.com/ユーザー名/pnba/actions/workflows/daily.yml` |

## 1. 自分用にコピーする（GitHub）

1. https://github.com/new/import を開く（アカウントが無ければ作る）
2. URL に `https://github.com/merenge0252/PNBA`、名前に `pnba` を入れ、**Private** を選んで取り込む

## 2. bot を作る（Discord）

1. ニュース専用のチャンネルを、自分のサーバーに作る
   - 👍 / 👎 は誰が押しても数えるので、自分だけのチャンネルにする
2. https://discord.com/developers/applications → **New Application** で名前を付けて作る
3. 左の **Bot** → **Reset Token** でトークンをコピーする（他人に見せない）
4. 左の **General Information** の **Application ID** をコピーし、次の URL の `ここにID` と置き換えて開く

   `https://discord.com/oauth2/authorize?client_id=ここにID&scope=bot&permissions=85056`

5. 自分のサーバーを選んで認証する（チャンネルを見る・投稿・埋め込みリンク・履歴を読む・リアクションの権限だけを渡します）
6. 非公開チャンネルなら、チャンネルの権限に bot を追加する
7. Discord の **ユーザー設定 → 詳細設定 → 開発者モード** をオンにし、チャンネルを右クリック（スマホは長押し）→ **チャンネル ID をコピー**

## 3. AI の鍵を作る（Gemini）

https://aistudio.google.com/apikey で **Create API key** を押し、出てきた文字列をコピーする。

## 4. GitHub に入れる

自分のリポジトリの **Settings → Secrets and variables → Actions** を開く。

**Secrets** タブ（**New repository secret**）:

| Name | 値 |
|---|---|
| `GEMINI_API_KEY` | 3 の鍵 |
| `PNBA_DISCORD_BOT_TOKEN` | 2 の bot のトークン |
| `PNBA_INTERESTS` | あなたの関心。仕事・趣味・近い予定・困りごと・読みたくない話題を文章で書く |

**Variables** タブ（**New repository variable**）:

| Name | 値 |
|---|---|
| `PNBA_DISCORD_CHANNEL_ID` | 2 のチャンネル ID |
| `PNBA_PER_DAY` | 1日の本数（任意。無ければ 12） |

関心を変えるときは `PNBA_INTERESTS` を上書きします。Secrets は後から中身を見られないので、元の文章は手元に残しておいてください。

## 5. 動かす

1. **Actions → daily news → Run workflow** を押す（有効化を求められたら有効にする）
2. 数分後、チャンネルに記事が並べば完了です

次の日からは、毎朝 6時すぎ〜7時ごろ（日本時間）に届きます。GitHub が混んでいると遅れます。

- **止める**: Actions → daily news → 右上の **…** → **Disable workflow**
- **情報源を変える**: `shared/defaults/sources.json` を編集する（書き方は [README](../README.md#情報源の書き方)）
- **bot の投稿は消さない**: 配信済みの記事と 👍 / 👎 は、チャンネルの投稿から読んでいます。消すと、同じ記事がまた届くことがあります

## うまくいかないとき

Actions の赤い × の実行を開き、`run` のログを見ます。

| ログ | 直し方 |
|---|---|
| `DATABASE_URL が設定されていません` | `PNBA_DISCORD_BOT_TOKEN`（Secrets）と `PNBA_DISCORD_CHANNEL_ID`（Variables）が両方とも無い。名前と置き場所を確認 |
| `PNBA_DISCORD_… が設定されていません` | 書かれている名前の設定だけが無い。名前と置き場所を確認 |
| `👍/👎 を付けられません` | 記事は届く。bot にリアクションの追加とメッセージ履歴を読む権限を付ける |
| `GEMINI_API_KEY が設定されていません` | Secrets の名前を確認 |
| `Discord API エラー 401` | トークンが違う。Reset Token で作り直して上書き |
| `Discord API エラー 403` | bot がチャンネルを見られない、または権限が足りない。チャンネルの権限に bot を追加 |
| `Discord API エラー 404` | チャンネル ID が違う |
