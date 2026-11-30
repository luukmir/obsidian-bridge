# obsidian-bridge

Scripts for keeping an Obsidian vault in sync with a blog repository, Google
Calendar, and lab-dashboard.

## 日本語

### 連携機能

- **ブログ (`sync_blog`)**: Obsidian とブログリポジトリ間で記事と画像を双方向同期します。Obsidian の Markdown とリポジトリの MDX の画像パス・コメント記法を変換し、貼り付けた画像の移動、記事への連番付与も行います。ブログのテンプレートはリポジトリから Obsidian へ同期します。
- **Google Calendar (`sync_gcal`)**: `GCAL_SOURCES` に登録した iCalendar フィードから繰り返し予定を含むイベントを取得し、デイリーノートの `## 📅 Schedule` に反映します。時刻は JST 表示で、今日から過去7日・未来60日が対象です。予定のない未来日のノートは新規作成しません。
- **研究室の出退勤 (`sync_lablog`)**: lab-dashboard の PostgreSQL `Attendance` テーブルから日付、出退勤時刻、コメント、滞在時間を取得し、デイリーノートの `## 🧪 Laboratory Log` に反映します。時刻は JST 表示です。対象ノートがない場合は `00_templates/03_daily.md` から作成します。既定では全期間を同期し、`sync_lablog.py` の `DAYS_BACK` を正の値にすると直近の日数に限定できます。

いずれの同期も既存のノート全体は置き換えず、担当するセクションやファイルだけを更新します。Obsidian 側に変更があった場合、Nextcloud 用の所有者設定とファイルスキャンも行います。

### 設定

リポジトリルートの `.env` に必要な値を設定します。

| 変数 | 用途 |
| --- | --- |
| `OBSIDIAN_ROOT` | Obsidian vault のパス（必須） |
| `BLOG_REPO_DIR` | ブログリポジトリのパス（ブログ同期で必須） |
| `BLOG_CATEGORIES` | 同期するブログカテゴリ。既定値は `journal,technical,weekly` |
| `GCAL_SOURCES` | iCalendar URL。複数行にでき、`ラベル\|URL` 形式も利用可能（Google Calendar 同期で必須） |
| `LAB_DASHBOARD_DATABASE_URL` | lab-dashboard の PostgreSQL 接続 URL（出退勤同期で必須） |
| `NEXTCLOUD_CONTAINER` | Nextcloud の Docker コンテナ名。既定値は `nextcloud` |
| `NEXTCLOUD_SCAN_PATH` | Nextcloud のスキャン対象パス。既定値は `/ruk3k/files/03.Obsidian` |

ブログ同期では所有者 UID/GID を `NEXTCLOUD_UID` / `NEXTCLOUD_GID`（既定値 `33`）と `REPO_UID` / `REPO_GID`（既定値 `1000`）で変更できます。
接続 URL やカレンダー URL などの秘密情報は README に書かず、`.env` で管理してください。

### 実行

```sh
uv sync
uv run python -m obsidian_bridge.sync_blog
uv run python -m obsidian_bridge.sync_gcal
uv run obsidian-bridge-sync-lablog
```

各コマンドは手動または cron から実行してください。

## English

### Integrations

- **Blog (`sync_blog`)**: Bidirectionally syncs posts and assets between Obsidian and the blog repository. It converts image paths and comment syntax between Obsidian Markdown and repository MDX, moves pasted images into the assets directory, and assigns serial numbers to posts. The blog template is synced from the repository to Obsidian.
- **Google Calendar (`sync_gcal`)**: Reads events, including recurring events, from the iCalendar feeds in `GCAL_SOURCES` and writes them to the `## 📅 Schedule` section of daily notes. Event times are displayed in JST. The sync window is seven days in the past through 60 days in the future; it does not create a new note for a future date with no events.
- **Lab attendance (`sync_lablog`)**: Reads dates, check-in/out times, comments, and stay duration from lab-dashboard's PostgreSQL `Attendance` table and writes them to `## 🧪 Laboratory Log` in daily notes. Times are displayed in JST. If a note does not exist, it is created from `00_templates/03_daily.md`. By default, all records are synced; set a positive `DAYS_BACK` in `sync_lablog.py` to limit the lookback period.

Each sync updates only its managed section or files rather than replacing an
entire note. When Obsidian files change, the scripts also apply the configured
Nextcloud ownership and trigger a file scan.

### Configuration

Set the required values in the repository-root `.env` file:

| Variable | Purpose |
| --- | --- |
| `OBSIDIAN_ROOT` | Path to the Obsidian vault (required) |
| `BLOG_REPO_DIR` | Path to the blog repository (required for blog sync) |
| `BLOG_CATEGORIES` | Blog categories to sync; defaults to `journal,technical,weekly` |
| `GCAL_SOURCES` | One or more iCalendar URLs; supports multiline `label\|URL` entries (required for calendar sync) |
| `LAB_DASHBOARD_DATABASE_URL` | lab-dashboard PostgreSQL connection URL (required for attendance sync) |
| `NEXTCLOUD_CONTAINER` | Nextcloud Docker container name; defaults to `nextcloud` |
| `NEXTCLOUD_SCAN_PATH` | Nextcloud scan path; defaults to `/ruk3k/files/03.Obsidian` |

For blog sync, ownership IDs can be changed with `NEXTCLOUD_UID` /
`NEXTCLOUD_GID` (defaults: `33`) and `REPO_UID` / `REPO_GID` (defaults: `1000`).
Keep secrets such as database and calendar URLs in `.env`, not in this README.

### Run

```sh
uv sync
uv run python -m obsidian_bridge.sync_blog
uv run python -m obsidian_bridge.sync_gcal
uv run obsidian-bridge-sync-lablog
```

Run the commands manually or from cron.
