#!/usr/bin/env python3
from __future__ import annotations

import logging
import os
import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from obsidian_bridge.config import BlogConfig, load_blog_config
from obsidian_bridge.nextcloud import fix_nextcloud_owner, fix_owner, scan_nextcloud

logger = logging.getLogger(__name__)

UNTITLED_PREFIXES = ("無題", "Untitled")

IMG_REPO_RE = re.compile(r'(!\[[^\]]*\]\(|heroImage:\s*["\'])(?:\.\./)*assets/')
IMG_OBS_RE = re.compile(r'(!\[[^\]]*\]\(|heroImage:\s*["\'])(?:\.\./)*06_assets/')

MDX_COMMENT_RE = re.compile(r"\{/\*\s*(.*?)\s*\*/\}", re.DOTALL)
HTML_COMMENT_RE = re.compile(r"<!--\s*(.*?)\s*-->", re.DOTALL)

PASTED_MD_RE = re.compile(
    r"!\[([^\]]*)\]\(([^/)]+\.(?:png|jpg|jpeg|webp|gif|svg))\)",
    re.IGNORECASE,
)
PASTED_WIKI_RE = re.compile(
    r"!\[\[([^|\]]+\.(?:png|jpg|jpeg|webp|gif|svg))(?:\|([^\]]+))?\]\]",
    re.IGNORECASE,
)
SERIAL_PREFIX_RE = re.compile(r"^(\d{3})-")


def get_next_serial(config: BlogConfig) -> str:
    """Return the next 3-digit sequential prefix across blog posts and assets."""
    max_num = 0
    for base in (config.repo_assets_dir, config.obsidian_assets_dir):
        if base.exists():
            for entry in base.iterdir():
                if entry.is_dir() and entry.name.isdigit():
                    max_num = max(max_num, int(entry.name))

    for category in config.categories:
        for base in (config.repo_blog_dir / category, config.obsidian_posts_dir / category):
            if base.exists():
                for entry in base.iterdir():
                    match = SERIAL_PREFIX_RE.match(entry.name)
                    if match:
                        max_num = max(max_num, int(match.group(1)))

    return f"{max_num + 1:03d}"


def mdx_to_md_text(mdx_text: str) -> str:
    """Convert repository MDX syntax into Obsidian Markdown."""
    text = IMG_REPO_RE.sub(r"\1../../../06_assets/", mdx_text)
    return MDX_COMMENT_RE.sub(r"<!-- \1 -->", text)


def md_to_mdx_text(md_text: str) -> str:
    """Convert Obsidian Markdown syntax into repository MDX."""
    text = IMG_OBS_RE.sub(r"\1../../../assets/", md_text)
    return HTML_COMMENT_RE.sub(r"{/* \1 */}", text)


def _fix_repo_owner(path: Path, config: BlogConfig, *, dry_run: bool = False) -> None:
    fix_owner(path, config.repo_uid, config.repo_gid, dry_run=dry_run)


def _fix_obs_owner(path: Path, config: BlogConfig, *, dry_run: bool = False) -> None:
    fix_nextcloud_owner(path, config.vault.nextcloud, dry_run=dry_run)


def ensure_serial_prefix(
    md_file: Path,
    config: BlogConfig,
    *,
    dry_run: bool = False,
) -> tuple[Path | None, str, bool]:
    """Assign a 3-digit serial prefix to a newly created post in Obsidian."""
    match = re.match(r"^(\d{3})-(.+)\.md$", md_file.name)
    if match:
        return md_file, match.group(1), False

    if md_file.stem.startswith(UNTITLED_PREFIXES):
        return None, "", False

    safe_stem = md_file.stem.replace(" ", "-")
    existing = list(md_file.parent.glob(f"[0-9][0-9][0-9]-{safe_stem}.md"))
    if existing:
        if not dry_run:
            md_file.unlink(missing_ok=True)
        logger.info("[Cleanup] Removed duplicate: %s", md_file.name)
        return None, "", True

    serial = get_next_serial(config)
    new_md_file = md_file.parent / f"{serial}-{safe_stem}.md"
    if not dry_run:
        md_file.rename(new_md_file)
        _fix_obs_owner(new_md_file, config)
    logger.info("[Rename] %s -> %s", md_file.name, new_md_file.name)
    return new_md_file, serial, True


def normalize_pasted_images(
    md_file: Path,
    serial: str,
    text: str,
    config: BlogConfig,
    *,
    dry_run: bool = False,
) -> tuple[str, bool]:
    """Normalize pasted image links and move image files into the serial asset directory."""
    modified = False

    def move_image(img_name: str, alt: str) -> str:
        nonlocal modified
        candidates = (
            md_file.parent / img_name,
            config.obsidian_posts_dir / img_name,
            config.obsidian_assets_dir / img_name,
            config.vault.obsidian_root / img_name,
        )
        src_img = next((p for p in candidates if p.exists() and p.is_file()), None)
        if not src_img:
            return f"![{alt}]({img_name})"

        target_obs_dir = config.obsidian_assets_dir / serial
        safe_name = img_name.replace(" ", "_")
        dst_img = target_obs_dir / safe_name

        if not dry_run:
            target_obs_dir.mkdir(parents=True, exist_ok=True)
            _fix_obs_owner(target_obs_dir, config)
            shutil.move(str(src_img), str(dst_img))
            _fix_obs_owner(dst_img, config)

        logger.info("[Image Move] %s -> 06_assets/%s/%s", src_img.name, serial, safe_name)
        modified = True
        return f"![{alt}](../../../06_assets/{serial}/{safe_name})"

    text = PASTED_WIKI_RE.sub(lambda m: move_image(m.group(1), m.group(2) or ""), text)
    text = PASTED_MD_RE.sub(lambda m: move_image(m.group(2), m.group(1)), text)
    return text, modified


def sync_assets_bidirectional(config: BlogConfig, *, dry_run: bool = False) -> tuple[int, bool]:
    """Sync image asset directories bidirectionally between repo and Obsidian."""
    changes = 0
    obs_changed = False

    if not dry_run:
        config.repo_assets_dir.mkdir(parents=True, exist_ok=True)
        config.obsidian_assets_dir.mkdir(parents=True, exist_ok=True)
        _fix_obs_owner(config.obsidian_assets_dir, config)

    directions = (
        (config.repo_assets_dir, config.obsidian_assets_dir, _fix_obs_owner, "Repo -> Obs", True),
        (config.obsidian_assets_dir, config.repo_assets_dir, _fix_repo_owner, "Obs -> Repo", False),
    )

    for src_base, dst_base, owner_fn, label, marks_obs in directions:
        if not src_base.exists():
            continue
        for serial_dir in sorted(src_base.iterdir()):
            if not serial_dir.is_dir():
                continue
            dst_dir = dst_base / serial_dir.name
            if not dry_run:
                dst_dir.mkdir(parents=True, exist_ok=True)
                owner_fn(dst_dir, config)
            for src_img in sorted(serial_dir.iterdir()):
                if not src_img.is_file():
                    continue
                dst_img = dst_dir / src_img.name
                if not dst_img.exists() or src_img.stat().st_mtime > dst_img.stat().st_mtime + 1:
                    if not dry_run:
                        shutil.copy2(src_img, dst_img)
                        owner_fn(dst_img, config)
                    changes += 1
                    if marks_obs:
                        obs_changed = True
                    logger.info("[Asset: %s] %s/%s", label, serial_dir.name, src_img.name)

    return changes, obs_changed


def sync_template(config: BlogConfig, *, dry_run: bool = False) -> bool:
    """Sync the blog MDX template from the repository to Obsidian."""
    src_tpl = config.repo_blog_dir / "template.mdx"
    dst_tpl = config.vault.templates_dir / "04_blog_template.md"
    if not src_tpl.exists():
        return False

    converted = mdx_to_md_text(src_tpl.read_text(encoding="utf-8"))
    if dst_tpl.exists() and dst_tpl.read_text(encoding="utf-8") == converted:
        return False

    if not dry_run:
        config.vault.templates_dir.mkdir(parents=True, exist_ok=True)
        dst_tpl.write_text(converted, encoding="utf-8")
        _fix_obs_owner(dst_tpl, config)
    logger.info("[Template: Repo -> Obs] 00_templates/04_blog_template.md")
    return True


def sync_articles_bidirectional(config: BlogConfig, *, dry_run: bool = False) -> tuple[int, bool]:
    """Sync blog articles bidirectionally between repo MDX and Obsidian Markdown."""
    changes = 0
    obs_changed = False

    for category in config.categories:
        repo_cat = config.repo_blog_dir / category
        obs_cat = config.obsidian_posts_dir / category
        if not dry_run:
            repo_cat.mkdir(parents=True, exist_ok=True)
            obs_cat.mkdir(parents=True, exist_ok=True)
            _fix_repo_owner(repo_cat, config)
            _fix_obs_owner(obs_cat, config)

        if obs_cat.exists():
            for md_file in sorted(obs_cat.glob("*.md")):
                _, _, renamed = ensure_serial_prefix(md_file, config, dry_run=dry_run)
                if renamed:
                    changes += 1
                    obs_changed = True

        repo_stems = {p.stem for p in repo_cat.glob("*.mdx")} if repo_cat.exists() else set()
        obs_stems = (
            {p.stem for p in obs_cat.glob("*.md") if not p.stem.startswith(UNTITLED_PREFIXES)}
            if obs_cat.exists()
            else set()
        )
        stems = repo_stems | obs_stems

        for stem in sorted(stems):
            mdx_file = repo_cat / f"{stem}.mdx"
            md_file = obs_cat / f"{stem}.md"
            match_serial = SERIAL_PREFIX_RE.match(stem)
            serial = match_serial.group(1) if match_serial else get_next_serial(config)

            if mdx_file.exists() and not md_file.exists():
                converted = mdx_to_md_text(mdx_file.read_text(encoding="utf-8"))
                if not dry_run:
                    md_file.write_text(converted, encoding="utf-8")
                    _fix_obs_owner(md_file, config)
                    stat = mdx_file.stat()
                    os.utime(md_file, (stat.st_atime, stat.st_mtime))
                changes += 1
                obs_changed = True
                logger.info("[Article: Repo -> Obs] %s/%s.md", category, stem)

            elif md_file.exists() and not mdx_file.exists():
                raw_text = md_file.read_text(encoding="utf-8")
                norm_text, obs_updated = normalize_pasted_images(
                    md_file,
                    serial,
                    raw_text,
                    config,
                    dry_run=dry_run,
                )
                if obs_updated:
                    if not dry_run:
                        md_file.write_text(norm_text, encoding="utf-8")
                        _fix_obs_owner(md_file, config)
                    obs_changed = True
                converted = md_to_mdx_text(norm_text)
                if not dry_run:
                    mdx_file.write_text(converted, encoding="utf-8")
                    _fix_repo_owner(mdx_file, config)
                    stat = md_file.stat()
                    os.utime(mdx_file, (stat.st_atime, stat.st_mtime))
                changes += 1
                logger.info("[Article: Obs -> Repo] %s/%s.mdx", category, stem)

            else:
                mdx_mtime = mdx_file.stat().st_mtime
                md_mtime = md_file.stat().st_mtime

                if md_mtime > mdx_mtime + 1:
                    raw_text = md_file.read_text(encoding="utf-8")
                    norm_text, obs_updated = normalize_pasted_images(
                        md_file,
                        serial,
                        raw_text,
                        config,
                        dry_run=dry_run,
                    )
                    if obs_updated:
                        if not dry_run:
                            md_file.write_text(norm_text, encoding="utf-8")
                            _fix_obs_owner(md_file, config)
                        obs_changed = True
                    converted = md_to_mdx_text(norm_text)
                    if mdx_file.read_text(encoding="utf-8") != converted:
                        if not dry_run:
                            mdx_file.write_text(converted, encoding="utf-8")
                            _fix_repo_owner(mdx_file, config)
                        changes += 1
                        logger.info("[Update: Obs -> Repo] %s/%s.mdx", category, stem)
                    if not dry_run:
                        stat = md_file.stat()
                        os.utime(mdx_file, (stat.st_atime, stat.st_mtime))

                elif mdx_mtime > md_mtime + 1:
                    converted = mdx_to_md_text(mdx_file.read_text(encoding="utf-8"))
                    if md_file.read_text(encoding="utf-8") != converted:
                        if not dry_run:
                            md_file.write_text(converted, encoding="utf-8")
                            _fix_obs_owner(md_file, config)
                        changes += 1
                        obs_changed = True
                        logger.info("[Update: Repo -> Obs] %s/%s.md", category, stem)
                    if not dry_run:
                        stat = mdx_file.stat()
                        os.utime(md_file, (stat.st_atime, stat.st_mtime))

    return changes, obs_changed


def sync(
    config: BlogConfig | None = None,
    *,
    dry_run: bool = False,
    env_file: Path | None = None,
) -> int:
    """Run blog template, article, and asset synchronization."""
    cfg = config or load_blog_config(env_file)

    changed_template = sync_template(cfg, dry_run=dry_run)
    article_changes, obs_changed_articles = sync_articles_bidirectional(cfg, dry_run=dry_run)
    asset_changes, obs_changed_assets = sync_assets_bidirectional(cfg, dry_run=dry_run)

    total_changes = int(changed_template) + article_changes + asset_changes
    if changed_template or obs_changed_articles or obs_changed_assets:
        scan_nextcloud(cfg.vault.nextcloud, dry_run=dry_run)

    logger.info("Blog sync finished (%d change(s))", total_changes)
    return total_changes


def main(argv: Sequence[str] | None = None) -> int:
    from obsidian_bridge.cli import run_single_target

    return run_single_target("blog", argv)


if __name__ == "__main__":
    raise SystemExit(main())
