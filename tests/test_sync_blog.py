from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from obsidian_bridge.config import BlogConfig, NextcloudConfig, VaultConfig
from obsidian_bridge.sync_blog import md_to_mdx_text, mdx_to_md_text, sync


def _make_blog_config(tmp_path: Path) -> BlogConfig:
    vault = VaultConfig(
        obsidian_root=tmp_path / "vault",
        nextcloud=NextcloudConfig(container="nc", scan_path="/u/files/vault"),
    )
    return BlogConfig(
        vault=vault,
        repo_dir=tmp_path / "blog",
        categories=("technical",),
    )


def test_markdown_mdx_roundtrip_conversions() -> None:
    mdx = (
        'heroImage: "../../../assets/001/hero.png"\n'
        "{/* draft note */}\n"
        "![alt](../../../assets/001/fig.png)\n"
    )
    md = mdx_to_md_text(mdx)
    assert 'heroImage: "../../../06_assets/001/hero.png"' in md
    assert "<!-- draft note -->" in md
    assert "![alt](../../../06_assets/001/fig.png)" in md
    assert md_to_mdx_text(md) == mdx


def test_sync_blog_skips_untitled_and_copies_pasted_image_in_single_run(tmp_path: Path) -> None:
    cfg = _make_blog_config(tmp_path)
    obs_cat = cfg.obsidian_posts_dir / "technical"
    obs_cat.mkdir(parents=True)
    (cfg.repo_blog_dir / "technical").mkdir(parents=True)

    # Untitled note must NOT be renamed or synced to repo
    (obs_cat / "無題.md").write_text("# draft", encoding="utf-8")
    (obs_cat / "Untitled 1.md").write_text("# draft 2", encoding="utf-8")

    # New post with pasted image in Obsidian
    (obs_cat / "my image.png").write_bytes(b"fake-png-bytes")
    (obs_cat / "new post.md").write_text(
        "# Hello\n\n![[my image.png|Diagram]]\n<!-- note -->\n",
        encoding="utf-8",
    )

    with patch("obsidian_bridge.sync_blog.scan_nextcloud") as mock_scan:
        changes = sync(cfg)

    assert changes > 0
    assert (obs_cat / "無題.md").exists()
    assert not (cfg.repo_blog_dir / "technical" / "無題.mdx").exists()
    assert not (cfg.repo_blog_dir / "technical" / "Untitled 1.mdx").exists()

    renamed_md = obs_cat / "001-new-post.md"
    repo_mdx = cfg.repo_blog_dir / "technical" / "001-new-post.mdx"
    assert renamed_md.exists()
    assert repo_mdx.exists()
    assert "![Diagram](../../../06_assets/001/my_image.png)" in renamed_md.read_text(encoding="utf-8")
    assert "![Diagram](../../../assets/001/my_image.png)" in repo_mdx.read_text(encoding="utf-8")
    assert "{/* note */}" in repo_mdx.read_text(encoding="utf-8")

    # Image moved in Obsidian and copied to repo in the SAME run
    assert (cfg.obsidian_assets_dir / "001" / "my_image.png").exists()
    assert (cfg.repo_assets_dir / "001" / "my_image.png").exists()
    mock_scan.assert_called_once()


def test_sync_blog_dry_run_makes_no_modifications(tmp_path: Path) -> None:
    cfg = _make_blog_config(tmp_path)
    (cfg.repo_blog_dir / "technical").mkdir(parents=True)
    (cfg.repo_blog_dir / "template.mdx").write_text("{/* tpl */}", encoding="utf-8")
    (cfg.repo_blog_dir / "technical" / "001-hello.mdx").write_text("# Hi", encoding="utf-8")

    with patch("obsidian_bridge.sync_blog.scan_nextcloud") as mock_scan:
        changes = sync(cfg, dry_run=True)

    assert changes == 2
    assert not (cfg.vault.templates_dir / "04_blog_template.md").exists()
    assert not (cfg.obsidian_posts_dir / "technical" / "001-hello.md").exists()
    mock_scan.assert_called_once_with(cfg.vault.nextcloud, dry_run=True)
