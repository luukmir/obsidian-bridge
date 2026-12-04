from __future__ import annotations

from pathlib import Path

import pytest

from obsidian_bridge.config import (
    ConfigError,
    NextcloudConfig,
    load_blog_config,
    load_docx_config,
    load_gcal_config,
    load_lablog_config,
    parse_gcal_sources,
)


def test_parse_gcal_sources_handles_labels_comments_and_blanks() -> None:
    raw = """
    # comment line
    personal|https://example.com/a.ics

    |https://example.com/b.ics
    https://example.com/c.ics
    """
    assert parse_gcal_sources(raw) == (
        "https://example.com/a.ics",
        "https://example.com/b.ics",
        "https://example.com/c.ics",
    )


def test_nextcloud_build_scan_path() -> None:
    cfg = NextcloudConfig(scan_path="/ruk3k/files/03.Obsidian/")
    assert cfg.build_scan_path() == "/ruk3k/files/03.Obsidian"
    assert cfg.build_scan_path("03_research/work") == "/ruk3k/files/03.Obsidian/03_research/work"
    assert cfg.build_scan_path("/03_research/work/") == "/ruk3k/files/03.Obsidian/03_research/work"


def test_load_configs_from_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "OBSIDIAN_ROOT",
        "BLOG_REPO_DIR",
        "BLOG_CATEGORIES",
        "GCAL_SOURCES",
        "GCAL_DAYS_BACK",
        "GCAL_DAYS_AHEAD",
        "LAB_DASHBOARD_DATABASE_URL",
        "LABLOG_DAYS_BACK",
        "DOCX_SRC_DIR",
        "DOCX_DST_DIR",
        "NEXTCLOUD_CONTAINER",
        "NEXTCLOUD_SCAN_PATH",
        "NEXTCLOUD_UID",
        "NEXTCLOUD_GID",
        "REPO_UID",
        "REPO_GID",
    ):
        monkeypatch.delenv(key, raising=False)

    vault = tmp_path / "vault"
    repo = tmp_path / "blog"
    env_file = tmp_path / ".env"
    env_file.write_text(
        f'OBSIDIAN_ROOT={vault}\n'
        f'BLOG_REPO_DIR={repo}\n'
        f'BLOG_CATEGORIES=tech, notes\n'
        f'GCAL_SOURCES="work|https://example.com/work.ics"\n'
        f'GCAL_DAYS_BACK=3\n'
        f'GCAL_DAYS_AHEAD=14\n'
        f'LAB_DASHBOARD_DATABASE_URL=postgresql://u:p@localhost/db?schema=public\n'
        f'LABLOG_DAYS_BACK=30\n'
        f'NEXTCLOUD_CONTAINER=nc-prod\n'
        f'NEXTCLOUD_SCAN_PATH=/user/files/vault\n'
        f'NEXTCLOUD_UID=100\n'
        f'NEXTCLOUD_GID=200\n',
        encoding="utf-8",
    )

    blog_cfg = load_blog_config(env_file)
    assert blog_cfg.vault.obsidian_root == vault
    assert blog_cfg.repo_dir == repo
    assert blog_cfg.categories == ("tech", "notes")
    assert blog_cfg.vault.nextcloud.container == "nc-prod"
    assert blog_cfg.vault.nextcloud.uid == 100
    assert blog_cfg.vault.nextcloud.gid == 200

    gcal_cfg = load_gcal_config(env_file)
    assert gcal_cfg.sources == ("https://example.com/work.ics",)
    assert gcal_cfg.days_back == 3
    assert gcal_cfg.days_ahead == 14

    lablog_cfg = load_lablog_config(env_file)
    assert lablog_cfg.days_back == 30

    docx_cfg = load_docx_config(env_file)
    assert docx_cfg.src_dir == vault.parent / "02.rawdata" / "docx"
    assert docx_cfg.dst_dir == vault / "03_research" / "work"
    assert docx_cfg.vault.relative_scan_subpath(docx_cfg.dst_dir) == "03_research/work"


def test_missing_required_env_raises_config_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OBSIDIAN_ROOT", raising=False)
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    with pytest.raises(ConfigError, match="OBSIDIAN_ROOT"):
        load_docx_config(empty_env)
