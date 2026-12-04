from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
JST = timezone(timedelta(hours=9))
UTC = timezone.utc

DEFAULT_NEXTCLOUD_CONTAINER = "nextcloud"
DEFAULT_NEXTCLOUD_SCAN_PATH = "/ruk3k/files/03.Obsidian"
DEFAULT_NEXTCLOUD_UID = 33
DEFAULT_NEXTCLOUD_GID = 33
DEFAULT_REPO_UID = 1000
DEFAULT_REPO_GID = 1000
DEFAULT_BLOG_CATEGORIES = ("journal", "technical", "weekly")
DEFAULT_GCAL_DAYS_BACK = 7
DEFAULT_GCAL_DAYS_AHEAD = 60
DEFAULT_LABLOG_DAYS_BACK = 0


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class NextcloudConfig:
    container: str = DEFAULT_NEXTCLOUD_CONTAINER
    scan_path: str = DEFAULT_NEXTCLOUD_SCAN_PATH
    uid: int = DEFAULT_NEXTCLOUD_UID
    gid: int = DEFAULT_NEXTCLOUD_GID

    def build_scan_path(self, subpath: str | None = None) -> str:
        base = self.scan_path.rstrip("/")
        if not subpath:
            return base or "/"
        cleaned = subpath.strip("/")
        return f"{base}/{cleaned}" if cleaned else (base or "/")


@dataclass(frozen=True)
class VaultConfig:
    obsidian_root: Path
    nextcloud: NextcloudConfig

    @property
    def daily_dir(self) -> Path:
        return self.obsidian_root / "04_daily"

    @property
    def templates_dir(self) -> Path:
        return self.obsidian_root / "00_templates"

    @property
    def daily_template_path(self) -> Path:
        return self.templates_dir / "03_daily.md"

    def relative_scan_subpath(self, target_dir: Path) -> str | None:
        """Return target_dir relative to obsidian_root if inside the vault."""
        try:
            rel = target_dir.resolve().relative_to(self.obsidian_root.resolve())
        except ValueError:
            return None
        posix = rel.as_posix()
        return None if posix in ("", ".") else posix


@dataclass(frozen=True)
class BlogConfig:
    vault: VaultConfig
    repo_dir: Path
    categories: tuple[str, ...] = DEFAULT_BLOG_CATEGORIES
    repo_uid: int = DEFAULT_REPO_UID
    repo_gid: int = DEFAULT_REPO_GID

    @property
    def obsidian_posts_dir(self) -> Path:
        return self.vault.obsidian_root / "05_blog/posts"

    @property
    def obsidian_assets_dir(self) -> Path:
        return self.vault.obsidian_root / "06_assets"

    @property
    def repo_blog_dir(self) -> Path:
        return self.repo_dir / "src/content/blog"

    @property
    def repo_assets_dir(self) -> Path:
        return self.repo_dir / "src/assets"


@dataclass(frozen=True)
class GcalConfig:
    vault: VaultConfig
    sources: tuple[str, ...]
    days_back: int = DEFAULT_GCAL_DAYS_BACK
    days_ahead: int = DEFAULT_GCAL_DAYS_AHEAD


@dataclass(frozen=True)
class LablogConfig:
    vault: VaultConfig
    database_url: str
    days_back: int = DEFAULT_LABLOG_DAYS_BACK
    scan_delay_seconds: float = 2.0


@dataclass(frozen=True)
class DocxConfig:
    vault: VaultConfig
    src_dir: Path
    dst_dir: Path


def load_env(env_file: Path | None = None) -> Path | None:
    """Load environment variables from the given .env file, env override, or repo root."""
    candidate = env_file
    if candidate is None:
        env_override = os.getenv("OBSIDIAN_BRIDGE_ENV_FILE")
        candidate = Path(env_override) if env_override else (REPO_ROOT / ".env")

    if candidate.exists():
        load_dotenv(candidate, override=False)
        return candidate
    return None


def _require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set in .env or the environment")
    return value


def _parse_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


def parse_gcal_sources(raw: str) -> tuple[str, ...]:
    """Parse GCAL_SOURCES lines, supporting optional 'label|URL' entries and comments."""
    urls: list[str] = []
    for line in raw.splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned.startswith("#"):
            continue
        url = cleaned.split("|", 1)[1].strip() if "|" in cleaned else cleaned
        if url:
            urls.append(url)
    return tuple(urls)


def load_nextcloud_config() -> NextcloudConfig:
    return NextcloudConfig(
        container=os.getenv("NEXTCLOUD_CONTAINER", DEFAULT_NEXTCLOUD_CONTAINER).strip()
        or DEFAULT_NEXTCLOUD_CONTAINER,
        scan_path=os.getenv("NEXTCLOUD_SCAN_PATH", DEFAULT_NEXTCLOUD_SCAN_PATH).strip()
        or DEFAULT_NEXTCLOUD_SCAN_PATH,
        uid=_parse_int("NEXTCLOUD_UID", DEFAULT_NEXTCLOUD_UID),
        gid=_parse_int("NEXTCLOUD_GID", DEFAULT_NEXTCLOUD_GID),
    )


def load_vault_config(env_file: Path | None = None) -> VaultConfig:
    load_env(env_file)
    return VaultConfig(
        obsidian_root=Path(_require_env("OBSIDIAN_ROOT")),
        nextcloud=load_nextcloud_config(),
    )


def load_blog_config(env_file: Path | None = None) -> BlogConfig:
    vault = load_vault_config(env_file)
    raw_categories = os.getenv("BLOG_CATEGORIES", ",".join(DEFAULT_BLOG_CATEGORIES))
    categories = tuple(c.strip() for c in raw_categories.split(",") if c.strip())
    if not categories:
        raise ConfigError("BLOG_CATEGORIES must contain at least one category")

    return BlogConfig(
        vault=vault,
        repo_dir=Path(_require_env("BLOG_REPO_DIR")),
        categories=categories,
        repo_uid=_parse_int("REPO_UID", DEFAULT_REPO_UID),
        repo_gid=_parse_int("REPO_GID", DEFAULT_REPO_GID),
    )


def load_gcal_config(env_file: Path | None = None) -> GcalConfig:
    vault = load_vault_config(env_file)
    raw_sources = _require_env("GCAL_SOURCES")
    sources = parse_gcal_sources(raw_sources)
    if not sources:
        raise ConfigError("GCAL_SOURCES does not contain any valid calendar URLs")

    return GcalConfig(
        vault=vault,
        sources=sources,
        days_back=_parse_int("GCAL_DAYS_BACK", DEFAULT_GCAL_DAYS_BACK),
        days_ahead=_parse_int("GCAL_DAYS_AHEAD", DEFAULT_GCAL_DAYS_AHEAD),
    )


def load_lablog_config(env_file: Path | None = None) -> LablogConfig:
    vault = load_vault_config(env_file)
    return LablogConfig(
        vault=vault,
        database_url=_require_env("LAB_DASHBOARD_DATABASE_URL"),
        days_back=_parse_int("LABLOG_DAYS_BACK", DEFAULT_LABLOG_DAYS_BACK),
    )


def load_docx_config(env_file: Path | None = None) -> DocxConfig:
    vault = load_vault_config(env_file)
    raw_src = os.getenv("DOCX_SRC_DIR", "").strip()
    raw_dst = os.getenv("DOCX_DST_DIR", "").strip()

    src_dir = Path(raw_src) if raw_src else (vault.obsidian_root.parent / "02.rawdata" / "docx")
    dst_dir = Path(raw_dst) if raw_dst else (vault.obsidian_root / "03_research" / "work")

    return DocxConfig(
        vault=vault,
        src_dir=src_dir,
        dst_dir=dst_dir,
    )
