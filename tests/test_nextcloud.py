from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from obsidian_bridge.config import NextcloudConfig
from obsidian_bridge.nextcloud import scan_nextcloud


def test_scan_nextcloud_builds_expected_command() -> None:
    cfg = NextcloudConfig(container="nc", scan_path="/ruk3k/files/03.Obsidian")
    fake_result = SimpleNamespace(returncode=0, stderr="")

    with patch("obsidian_bridge.nextcloud.subprocess.run", return_value=fake_result) as mock_run:
        ok = scan_nextcloud(cfg, subpath="03_research/work")

    assert ok is True
    mock_run.assert_called_once_with(
        [
            "docker",
            "exec",
            "-u",
            "www-data",
            "nc",
            "php",
            "occ",
            "files:scan",
            "--path=/ruk3k/files/03.Obsidian/03_research/work",
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def test_scan_nextcloud_dry_run_skips_subprocess() -> None:
    cfg = NextcloudConfig()
    with patch("obsidian_bridge.nextcloud.subprocess.run") as mock_run:
        assert scan_nextcloud(cfg, dry_run=True) is True
    mock_run.assert_not_called()


def test_scan_nextcloud_returns_false_on_nonzero_exit() -> None:
    cfg = NextcloudConfig()
    fake_result = SimpleNamespace(returncode=1, stderr="container stopped")
    with patch("obsidian_bridge.nextcloud.subprocess.run", return_value=fake_result):
        assert scan_nextcloud(cfg) is False
