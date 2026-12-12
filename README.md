# Obsidian Bridge (`obsidian-bridge`)

Scripts and `systemd` timers for keeping an Obsidian vault in sync with an Astro/MDX blog repository, Google Calendar, `lab-dashboard`, and DOCX sources.

---

## アーキテクチャ / Architecture

```mermaid
flowchart LR
    BLOG["Astro / MDX Blog Repo"] <-->|"sync blog (manual)"| CLI["obsidian-bridge CLI<br/>(Python + fcntl.flock)"]
    DOCX["DOCX Source Dir"] -->|"sync docx (15m)"| CLI
    GCAL["Google Calendar<br/>(iCalendar feeds)"] -->|"sync gcal (5m)"| CLI
    LAB["lab-dashboard<br/>(PostgreSQL Attendance)"] -->|"sync lablog (daily)"| CLI
    CLI --> VAULT["Obsidian Vault<br/>(Daily Notes / Research / Blog)"]
    CLI -->|"chown + occ files:scan"| NC["Nextcloud Container"]
```

---

## 日本語

### 連携機能

- **ブログ (`blog` / `sync_blog`)**: Obsidian とブログリポジトリ間で記事と画像を双方向同期します。Obsidian の Markdown とリポジトリの MDX の画像パス・コメント記法を変換し、貼り付けた画像の移動、記事への連番付与（`無題` / `Untitled` はスキップ）、テンプレート同期も行います。**手動実行のみ**（タイマーなし）。
- **DOCX 変換 (`docx` / `sync_docx`)**: `DOCX_SRC_DIR`（既定: `<OBSIDIAN_ROOT の親>/02.rawdata/docx`）配下の `.docx` を `markitdown` で Markdown に変換し、`DOCX_DST_DIR`（既定: `<OBSIDIAN_ROOT>/03_research/work`）へ出力します。一時ファイル (`~$*`) や更新されていないファイルはスキップします。
- **Google Calendar (`gcal` / `sync_gcal`)**: `GCAL_SOURCES` に登録した iCalendar フィードから繰り返し予定を含むイベントを取得し、デイリーノートの `## 📅 Schedule` に反映します。時刻は JST 表示で、既定では過去 7 日・未来 60 日が対象です。予定のない未来日のノートは新規作成しません。
- **研究室の出退勤 (`lablog` / `sync_lablog`)**: lab-dashboard の PostgreSQL `Attendance` テーブルから日付、出退勤時刻、コメント、滞在時間を取得し、デイリーノートの `## 🧪 Laboratory Log` に反映します。時刻は JST 表示で、対象ノートがない場合は `00_templates/03_daily.md` から作成します。既定では全期間（`LABLOG_DAYS_BACK=0`）を同期します。

いずれの同期も既存のノート全体は置き換えず、担当するセクションやファイルだけを更新します。デイリーノートを更新する `gcal` / `lablog` はファイルロックで排他制御されます。Obsidian 側に変更があった場合、Nextcloud 用の所有者設定 (`chown`) と `occ files:scan` も実行します。

### ディレクトリ構成

```text
obsidian-bridge/
├── src/obsidian_bridge/
│   ├── cli.py              # 統合 CLI エントリポイント
│   ├── config.py           # .env 読み込み・設定データクラス
│   ├── daily_note.py       # デイリーノート部分更新・ファイルロック制御
│   ├── nextcloud.py        # chown & occ files:scan 連携
│   ├── sync_blog.py        # Obsidian <-> MDX ブログ双方向同期
│   ├── sync_docx.py        # DOCX -> Markdown 自動変換
│   ├── sync_gcal.py        # Google Calendar iCal 同期
│   └── sync_lablog.py      # lab-dashboard PostgreSQL 出退勤同期
├── systemd/                # テンプレートサービス & 定期実行タイマー
├── scripts/                # systemd ユニットのインストール／削除スクリプト
├── tests/                  # pytest ユニットテスト (6 ファイル / 23 ケース)
├── pyproject.toml
└── .env.example
```

### 設定

[.env.example](.env.example) を参考に、リポジトリルートの `.env` に必要な値を設定します。

| 変数 | 用途 |
| --- | --- |
| `OBSIDIAN_ROOT` | Obsidian vault のパス（必須） |
| `BLOG_REPO_DIR` | ブログリポジトリのパス（`blog` で必須） |
| `BLOG_CATEGORIES` | 同期するブログカテゴリ（既定: `journal,technical,weekly`） |
| `REPO_UID` / `REPO_GID` | ブログリポジトリ側の所有者 UID/GID（既定: `1000`） |
| `GCAL_SOURCES` | iCalendar URL。複数行可、`ラベル\|URL` 形式や `#` コメント対応（`gcal` で必須） |
| `GCAL_DAYS_BACK` / `GCAL_DAYS_AHEAD` | カレンダー同期範囲の日数（既定: `7` / `60`） |
| `LAB_DASHBOARD_DATABASE_URL` | lab-dashboard の PostgreSQL 接続 URL（`lablog` で必須） |
| `LABLOG_DAYS_BACK` | 出退勤同期の遡及日数。`0` で全期間（既定: `0`） |
| `DOCX_SRC_DIR` / `DOCX_DST_DIR` | DOCX 変換元・変換先ディレクトリ（省略時は `OBSIDIAN_ROOT` から自動算出） |
| `NEXTCLOUD_CONTAINER` | Nextcloud の Docker コンテナ名（既定: `nextcloud`） |
| `NEXTCLOUD_SCAN_PATH` | Nextcloud のスキャン対象パス（既定: `/user/files/Vault`） |
| `NEXTCLOUD_UID` / `NEXTCLOUD_GID` | Nextcloud 側の所有者 UID/GID（既定: `33`） |

接続 URL やカレンダー URL などの秘密情報は `.env` で管理し、リポジトリにコミットしないでください。

### 手動実行

```sh
uv sync
uv run obsidian-bridge sync blog
uv run obsidian-bridge sync docx
uv run obsidian-bridge sync gcal
uv run obsidian-bridge sync lablog
uv run obsidian-bridge sync all
```

共通オプションとして `--dry-run`、`--env-file <PATH>`、`-v` / `--verbose` が利用できます。
個別のエントリーポイント（`obsidian-bridge-sync-{blog,docx,gcal,lablog}`）および `python -m obsidian_bridge.sync_*` からの呼び出しにも対応しています。

### systemd timer による定期実行

テンプレートサービス `systemd/obsidian-bridge@.service.in` と対象ごとの `.timer` ユニットで管理します。

| ターゲット | タイマー | 実行間隔 |
| --- | --- | --- |
| `blog` | なし（手動のみ） | — |
| `docx` | `obsidian-bridge@docx.timer` | 15分毎 (`*:0/15`) |
| `gcal` | `obsidian-bridge@gcal.timer` | 5分毎 (`*:0/5`) |
| `lablog` | `obsidian-bridge@lablog.timer` | 毎晩0時 (`*-*-* 00:00:00`) |

インストールと有効化（事前に `uv sync` を実行済みであること）：

```sh
# 生成されるユニットの確認（dry-run）
./scripts/install-systemd.sh --dry-run

# /etc/systemd/system/ へ配置してタイマーを有効化
sudo ./scripts/install-systemd.sh
```

運用コマンド例：

```sh
# タイマー一覧の確認
systemctl list-timers --all 'obsidian-bridge@*'

# ブログ同期の手動実行（root 権限が必要な Vault 構成の場合）
sudo systemctl start obsidian-bridge@blog.service

# ログ確認
journalctl -u 'obsidian-bridge@*' -n 50 --no-pager
journalctl -t obsidian-bridge-gcal -f

# アンインストール
sudo ./scripts/uninstall-systemd.sh
```

### テスト

```sh
uv run pytest
```

---

## English

### Integrations

- **Blog (`blog` / `sync_blog`)**: Bidirectionally syncs posts and image assets between Obsidian and the blog repository. Converts image paths and comment syntax between Obsidian Markdown and repository MDX, moves pasted images into numbered asset directories, assigns 3-digit serial prefixes (skipping `無題` / `Untitled` drafts), and syncs the blog template from the repository to Obsidian. **Manual execution only** (no timer).
- **DOCX (`docx` / `sync_docx`)**: Converts `.docx` files under `DOCX_SRC_DIR` (default: `<parent of OBSIDIAN_ROOT>/02.rawdata/docx`) to Markdown via `markitdown` into `DOCX_DST_DIR` (default: `<OBSIDIAN_ROOT>/03_research/work`), skipping temporary `~$*` files and up-to-date outputs.
- **Google Calendar (`gcal` / `sync_gcal`)**: Fetches events (including recurring events) from the iCalendar feeds in `GCAL_SOURCES` and updates the `## 📅 Schedule` section of daily notes in JST. Defaults to 7 days back through 60 days ahead without creating empty future notes.
- **Lab attendance (`lablog` / `sync_lablog`)**: Reads check-in/out timestamps, notes, and stay durations from lab-dashboard's PostgreSQL `Attendance` table and updates `## 🧪 Laboratory Log` in JST, creating notes from `00_templates/03_daily.md` when absent. Defaults to syncing all records (`LABLOG_DAYS_BACK=0`).

Each sync updates only its managed section or files. Daily-note writers (`gcal` and `lablog`) coordinate with an external file lock (`fcntl.flock`) so concurrent timer runs cannot overwrite each other. When Obsidian files change, ownership (`chown`) and `occ files:scan` are applied automatically.

### Configuration

Copy [.env.example](.env.example) to `.env` in the repository root and set the required values. Keep secrets out of version control.

### Manual Usage

```sh
uv sync
uv run obsidian-bridge sync blog
uv run obsidian-bridge sync docx
uv run obsidian-bridge sync gcal
uv run obsidian-bridge sync lablog
uv run obsidian-bridge sync all
```

All commands support `--dry-run`, `--env-file <PATH>`, and `-v` / `--verbose`.
Per-target scripts (`obsidian-bridge-sync-{blog,docx,gcal,lablog}`) and `python -m obsidian_bridge.sync_*` remain supported.

### systemd Timers

This repository provides a template service (`systemd/obsidian-bridge@.service.in`) and per-target timer units:

| Target | Timer Unit | Schedule |
| --- | --- | --- |
| `blog` | Manual only | — |
| `docx` | `obsidian-bridge@docx.timer` | Every 15 minutes (`*:0/15`) |
| `gcal` | `obsidian-bridge@gcal.timer` | Every 5 minutes (`*:0/5`) |
| `lablog` | `obsidian-bridge@lablog.timer` | Daily at 00:00 (`*-*-* 00:00:00`) |

Install and enable after running `uv sync`:

```sh
./scripts/install-systemd.sh --dry-run
sudo ./scripts/install-systemd.sh
```

Useful operational commands:

```sh
systemctl list-timers --all 'obsidian-bridge@*'
sudo systemctl start obsidian-bridge@blog.service
journalctl -u 'obsidian-bridge@*' -n 50 --no-pager
sudo ./scripts/uninstall-systemd.sh
```

### Tests

```sh
uv run pytest
```

---

## ライセンス / License

[MIT License](LICENSE)
