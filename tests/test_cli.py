from __future__ import annotations

from unittest.mock import patch

from obsidian_bridge.cli import main


def test_cli_sync_single_target() -> None:
    with patch("obsidian_bridge.cli._run_target", return_value=2) as mock_run:
        code = main(["sync", "gcal", "--dry-run"])

    assert code == 0
    mock_run.assert_called_once_with("gcal", dry_run=True, env_file=None)


def test_cli_sync_all_continues_after_error() -> None:
    def _fake_run(target: str, *, dry_run: bool, env_file: object) -> int:
        if target == "gcal":
            raise RuntimeError("boom")
        return 0

    with patch("obsidian_bridge.cli._run_target", side_effect=_fake_run) as mock_run:
        code = main(["sync", "all"])

    assert code == 1
    assert [call.args[0] for call in mock_run.call_args_list] == ["blog", "docx", "gcal", "lablog"]
