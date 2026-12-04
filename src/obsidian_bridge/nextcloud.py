from __future__ import annotations

import logging
import os
import subprocess
import time
from pathlib import Path

from obsidian_bridge.config import NextcloudConfig

logger = logging.getLogger(__name__)


def fix_owner(path: Path, uid: int, gid: int, *, recursive: bool = False, dry_run: bool = False) -> None:
    """Apply POSIX uid/gid ownership to a path (and optionally its descendants)."""
    if dry_run:
        logger.debug("[dry-run] chown %d:%d %s (recursive=%s)", uid, gid, path, recursive)
        return

    targets: list[Path] = [path]
    if recursive and path.is_dir():
        for root, dirs, files in os.walk(path):
            root_path = Path(root)
            targets.extend(root_path / d for d in dirs)
            targets.extend(root_path / f for f in files)

    for target in targets:
        try:
            os.chown(target, uid, gid)
        except PermissionError:
            logger.debug("Skipping chown on %s (insufficient permissions)", target)
            return
        except FileNotFoundError:
            continue


def fix_nextcloud_owner(
    path: Path,
    config: NextcloudConfig,
    *,
    recursive: bool = False,
    dry_run: bool = False,
) -> None:
    fix_owner(path, config.uid, config.gid, recursive=recursive, dry_run=dry_run)


def scan_nextcloud(
    config: NextcloudConfig,
    *,
    subpath: str | None = None,
    delay_seconds: float = 0.0,
    dry_run: bool = False,
) -> bool:
    """Trigger a Nextcloud occ files:scan inside the configured Docker container."""
    scan_target = config.build_scan_path(subpath)
    cmd = [
        "docker",
        "exec",
        "-u",
        "www-data",
        config.container,
        "php",
        "occ",
        "files:scan",
        f"--path={scan_target}",
    ]

    if dry_run:
        logger.info("[dry-run] Would scan Nextcloud: %s", " ".join(cmd))
        return True

    if delay_seconds > 0:
        time.sleep(delay_seconds)

    logger.info("Scanning Nextcloud path: %s", scan_target)
    try:
        result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except FileNotFoundError:
        logger.warning("docker executable not found; skipping Nextcloud files:scan")
        return False

    if result.returncode != 0:
        stderr = result.stderr.strip()
        logger.warning(
            "Nextcloud files:scan exited with code %d%s",
            result.returncode,
            f": {stderr}" if stderr else "",
        )
        return False

    return True
