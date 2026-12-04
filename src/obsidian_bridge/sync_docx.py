#!/usr/bin/env python3
from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from markitdown import MarkItDown

from obsidian_bridge.config import DocxConfig, load_docx_config
from obsidian_bridge.nextcloud import fix_nextcloud_owner, scan_nextcloud

logger = logging.getLogger(__name__)


def sanitize_text(text: str) -> str:
    return text.encode("utf-8", "ignore").decode("utf-8")


def sync(
    config: DocxConfig | None = None,
    *,
    dry_run: bool = False,
    env_file: Path | None = None,
) -> int:
    """Convert new or updated DOCX files into Markdown inside the Obsidian vault."""
    cfg = config or load_docx_config(env_file)

    logger.debug("DOCX source=%s destination=%s", cfg.src_dir, cfg.dst_dir)
    if not dry_run:
        cfg.src_dir.mkdir(parents=True, exist_ok=True)
        cfg.dst_dir.mkdir(parents=True, exist_ok=True)

    if not cfg.src_dir.exists():
        logger.info("DOCX source directory does not exist: %s", cfg.src_dir)
        return 0

    converter: MarkItDown | None = None
    converted_count = 0

    for docx_path in sorted(cfg.src_dir.rglob("*.docx")):
        if docx_path.name.startswith("~$"):
            continue

        rel_path = docx_path.relative_to(cfg.src_dir)
        out_path = (cfg.dst_dir / rel_path).with_suffix(".md")

        if out_path.exists() and out_path.stat().st_mtime >= docx_path.stat().st_mtime:
            continue

        if dry_run:
            logger.info("[dry-run] Would convert %s -> %s", rel_path, out_path)
            converted_count += 1
            continue

        if converter is None:
            converter = MarkItDown()

        out_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            result = converter.convert(str(docx_path))
            clean_md = sanitize_text(result.text_content)
            header = f'---\nsource_docx: "{rel_path.as_posix()}"\n---\n\n'
            out_path.write_text(header + clean_md, encoding="utf-8")
            logger.info("[Converted] %s -> %s", rel_path, out_path)
            converted_count += 1
        except Exception:
            logger.exception("Failed to convert %s", rel_path)

    if converted_count > 0:
        fix_nextcloud_owner(cfg.dst_dir, cfg.vault.nextcloud, recursive=True, dry_run=dry_run)
        scan_subpath = cfg.vault.relative_scan_subpath(cfg.dst_dir)
        scan_nextcloud(cfg.vault.nextcloud, subpath=scan_subpath, dry_run=dry_run)

    logger.info("DOCX sync finished (%d file(s) converted)", converted_count)
    return converted_count


def main(argv: Sequence[str] | None = None) -> int:
    from obsidian_bridge.cli import run_single_target

    return run_single_target("docx", argv)


if __name__ == "__main__":
    raise SystemExit(main())
