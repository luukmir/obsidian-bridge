from __future__ import annotations

import argparse
import importlib
import logging
from collections.abc import Sequence
from pathlib import Path

from obsidian_bridge.config import ConfigError

logger = logging.getLogger(__name__)

TARGET_MODULES: dict[str, str] = {
    "blog": "obsidian_bridge.sync_blog",
    "docx": "obsidian_bridge.sync_docx",
    "gcal": "obsidian_bridge.sync_gcal",
    "lablog": "obsidian_bridge.sync_lablog",
}
VALID_TARGETS = (*TARGET_MODULES.keys(), "all")


def configure_logging(*, verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="[%(levelname)s] %(name)s: %(message)s",
        force=True,
    )


def _run_target(target: str, *, dry_run: bool, env_file: Path | None) -> int:
    module_name = TARGET_MODULES[target]
    module = importlib.import_module(module_name)
    return int(module.sync(dry_run=dry_run, env_file=env_file))


def run_sync(target: str, *, dry_run: bool = False, env_file: Path | None = None) -> int:
    targets = tuple(TARGET_MODULES.keys()) if target == "all" else (target,)
    failures = 0

    for item in targets:
        try:
            logger.info("Starting sync: %s", item)
            _run_target(item, dry_run=dry_run, env_file=env_file)
        except ConfigError as exc:
            logger.error("Configuration error during %s sync: %s", item, exc)
            failures += 1
        except Exception:
            logger.exception("Unexpected error during %s sync", item)
            failures += 1

    return 1 if failures else 0


def _add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Path to .env file (defaults to OBSIDIAN_BRIDGE_ENV_FILE or repo-root .env)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log planned actions without modifying files or running Nextcloud scan",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="obsidian-bridge",
        description="Synchronize an Obsidian vault with blog, Google Calendar, lab-dashboard, and DOCX sources.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    sync_parser = subparsers.add_parser("sync", help="Run one or all sync targets")
    sync_parser.add_argument(
        "target",
        choices=VALID_TARGETS,
        help="Sync target to run (blog, docx, gcal, lablog, or all)",
    )
    _add_common_options(sync_parser)

    return parser


def run_single_target(target: str, argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=f"obsidian-bridge-sync-{target}",
        description=f"Run obsidian-bridge {target} sync.",
    )
    _add_common_options(parser)
    args = parser.parse_args(argv)
    configure_logging(verbose=args.verbose)
    return run_sync(target, dry_run=args.dry_run, env_file=args.env_file)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(verbose=args.verbose)

    if args.command == "sync":
        return run_sync(args.target, dry_run=args.dry_run, env_file=args.env_file)

    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
