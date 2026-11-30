#!/usr/bin/env python3
import os
import re
import shutil
import subprocess
from pathlib import Path

from dotenv import load_dotenv

# リポジトリルートの .env を読み込み（src/obsidian_bridge/sync_blog.py から2階層上）
REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

# === Environment Paths & Settings ===
OBSIDIAN_ROOT = Path(os.environ["OBSIDIAN_ROOT"])
REPO_DIR = Path(os.environ["BLOG_REPO_DIR"])

NEXTCLOUD_CONTAINER = os.getenv("NEXTCLOUD_CONTAINER", "nextcloud")
NEXTCLOUD_SCAN_PATH = os.getenv("NEXTCLOUD_SCAN_PATH", "/ruk3k/files/03.Obsidian")
NEXTCLOUD_UID = int(os.getenv("NEXTCLOUD_UID", "33"))
NEXTCLOUD_GID = int(os.getenv("NEXTCLOUD_GID", "33"))

REPO_UID = int(os.getenv("REPO_UID", "1000"))
REPO_GID = int(os.getenv("REPO_GID", "1000"))

CATEGORIES = [
    c.strip()
    for c in os.getenv("BLOG_CATEGORIES", "journal,technical,weekly").split(",")
    if c.strip()
]
# ====================================

OBSIDIAN_POSTS_DIR = OBSIDIAN_ROOT / "05_blog/posts"
OBS_ASSETS_DIR = OBSIDIAN_ROOT / "06_assets"
OBSIDIAN_TPL_DIR = OBSIDIAN_ROOT / "00_templates"

REPO_BLOG_DIR = REPO_DIR / "src/content/blog"
REPO_ASSETS_DIR = REPO_DIR / "src/assets"

IMG_REPO_RE = re.compile(r'(!\[[^\]]*\]\(|heroImage:\s*["\'])(?:\.\./)*assets/')
IMG_OBS_RE = re.compile(r'(!\[[^\]]*\]\(|heroImage:\s*["\'])(?:\.\./)*06_assets/')

MDX_COMMENT_RE = re.compile(r'\{/\*\s*(.*?)\s*\*/\}', re.DOTALL)
HTML_COMMENT_RE = re.compile(r'<!--\s*(.*?)\s*-->', re.DOTALL)

PASTED_MD_RE = re.compile(r'!\[([^\]]*)\]\(([^/)]+\.(?:png|jpg|jpeg|webp|gif|svg))\)', re.IGNORECASE)
PASTED_WIKI_RE = re.compile(r'!\[\[([^|\]]+\.(?:png|jpg|jpeg|webp|gif|svg))(?:\|([^\]]+))?\]\]', re.IGNORECASE)


def get_next_serial() -> str:
    """Get the next sequential number"""
    max_num = 0
    for base in [REPO_ASSETS_DIR, OBS_ASSETS_DIR]:
        if base.exists():
            for d in base.iterdir():
                if d.is_dir() and d.name.isdigit():
                    max_num = max(max_num, int(d.name))
    for cat in CATEGORIES:
        for base in [REPO_BLOG_DIR / cat, OBSIDIAN_POSTS_DIR / cat]:
            if base.exists():
                for f in base.iterdir():
                    m = re.match(r'^(\d{3})-', f.name)
                    if m:
                        max_num = max(max_num, int(m.group(1)))
    return f"{max_num + 1:03d}"


def mdx_to_md_text(mdx_text: str) -> str:
    """Convert mdx files (in the repo) into md (in the obsidian)"""
    text = IMG_REPO_RE.sub(r'\1../../../06_assets/', mdx_text)
    text = MDX_COMMENT_RE.sub(r'<!-- \1 -->', text)
    return text


def md_to_mdx_text(md_text: str) -> str:
    """Convert md files (in the obsidian) into mdx (in the repo)"""
    text = IMG_OBS_RE.sub(r'\1../../../assets/', md_text)
    text = HTML_COMMENT_RE.sub(r'{/* \1 */}', text)
    return text


def fix_nextcloud_owner(path: Path):
    """Change the ownership to Nextcloud (www-data)"""
    try:
        os.chown(path, NEXTCLOUD_UID, NEXTCLOUD_GID)
    except PermissionError:
        pass


def fix_repo_owner(path: Path):
    """Change the ownership to local repository user"""
    try:
        os.chown(path, REPO_UID, REPO_GID)
    except PermissionError:
        pass


def ensure_serial_prefix(md_file: Path) -> tuple[Path | None, str, bool]:
    """Add a serial number to the head of the new post"""
    m = re.match(r'^(\d{3})-(.+)\.md$', md_file.name)
    if m:
        return md_file, m.group(1), False

    if md_file.stem.startswith(("無題", "Untitled")):
        return None, "", False

    safe_stem = md_file.stem.replace(" ", "-")
    existing = list(md_file.parent.glob(f"[0-9][0-9][0-9]-{safe_stem}.md"))
    if existing:
        md_file.unlink(missing_ok=True)
        print(f"[Cleanup] Removed duplicate: {md_file.name}")
        return None, "", True

    serial = get_next_serial()
    new_md_file = md_file.parent / f"{serial}-{safe_stem}.md"
    md_file.rename(new_md_file)
    fix_nextcloud_owner(new_md_file)
    print(f"[Rename] {md_file.name} -> {new_md_file.name}")
    return new_md_file, serial, True


def normalize_pasted_images(md_file: Path, serial: str, text: str) -> tuple[str, bool]:
    """Normalize pasted image links and move assets to serial directory"""
    modified = False

    def move_image(img_name: str, alt: str) -> str:
        nonlocal modified
        candidates = [
            md_file.parent / img_name,
            OBSIDIAN_POSTS_DIR / img_name,
            OBS_ASSETS_DIR / img_name,
            OBSIDIAN_ROOT / img_name,
        ]
        src_img = next((p for p in candidates if p.exists() and p.is_file()), None)
        if not src_img:
            return f"![{alt}]({img_name})"

        target_obs_dir = OBS_ASSETS_DIR / serial
        target_obs_dir.mkdir(parents=True, exist_ok=True)
        fix_nextcloud_owner(target_obs_dir)

        safe_name = img_name.replace(" ", "_")
        dst_img = target_obs_dir / safe_name
        shutil.move(str(src_img), str(dst_img))
        fix_nextcloud_owner(dst_img)
        modified = True
        return f"![{alt}](../../../06_assets/{serial}/{safe_name})"

    text = PASTED_WIKI_RE.sub(lambda m: move_image(m.group(1), m.group(2) or ""), text)
    text = PASTED_MD_RE.sub(lambda m: move_image(m.group(2), m.group(1)), text)
    return text, modified


def sync_assets_bidirectional() -> bool:
    """Sync assets folder bidirectionally"""
    obs_changed = False
    REPO_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    OBS_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    fix_nextcloud_owner(OBS_ASSETS_DIR)

    for src_base, dst_base, owner_fn, label in [
        (REPO_ASSETS_DIR, OBS_ASSETS_DIR, fix_nextcloud_owner, "Repo -> Obs"),
        (OBS_ASSETS_DIR, REPO_ASSETS_DIR, fix_repo_owner, "Obs -> Repo"),
    ]:
        for serial_dir in src_base.iterdir():
            if not serial_dir.is_dir():
                continue
            dst_dir = dst_base / serial_dir.name
            dst_dir.mkdir(parents=True, exist_ok=True)
            owner_fn(dst_dir)
            for src_img in serial_dir.iterdir():
                if not src_img.is_file():
                    continue
                dst_img = dst_dir / src_img.name
                if not dst_img.exists() or src_img.stat().st_mtime > dst_img.stat().st_mtime + 1:
                    shutil.copy2(src_img, dst_img)
                    owner_fn(dst_img)
                    if label == "Repo -> Obs":
                        obs_changed = True
                    print(f"[Asset: {label}] {serial_dir.name}/{src_img.name}")

    return obs_changed


def sync_template() -> bool:
    """Sync blog template from repo to Obsidian"""
    src_tpl = REPO_BLOG_DIR / "template.mdx"
    dst_tpl = OBSIDIAN_TPL_DIR / "04_blog_template.md"
    if src_tpl.exists():
        OBSIDIAN_TPL_DIR.mkdir(parents=True, exist_ok=True)
        converted = mdx_to_md_text(src_tpl.read_text(encoding="utf-8"))
        if not dst_tpl.exists() or dst_tpl.read_text(encoding="utf-8") != converted:
            dst_tpl.write_text(converted, encoding="utf-8")
            fix_nextcloud_owner(dst_tpl)
            print("[Template: Repo -> Obs] 00_templates/blog_template.md")
            return True
    return False


def sync_articles_bidirectional() -> bool:
    """Sync posts folder bidirectionally"""
    obs_changed = False
    for cat in CATEGORIES:
        repo_cat = REPO_BLOG_DIR / cat
        obs_cat = OBSIDIAN_POSTS_DIR / cat
        repo_cat.mkdir(parents=True, exist_ok=True)
        obs_cat.mkdir(parents=True, exist_ok=True)
        fix_repo_owner(repo_cat)
        fix_nextcloud_owner(obs_cat)

        for md_file in list(obs_cat.glob("*.md")):
            _, _, renamed = ensure_serial_prefix(md_file)
            if renamed:
                obs_changed = True

        stems = {p.stem for p in repo_cat.glob("*.mdx")} | {p.stem for p in obs_cat.glob("*.md")}

        for stem in sorted(stems):
            mdx_file = repo_cat / f"{stem}.mdx"
            md_file = obs_cat / f"{stem}.md"
            m_serial = re.match(r'^(\d{3})-', stem)
            serial = m_serial.group(1) if m_serial else get_next_serial()

            if mdx_file.exists() and not md_file.exists():
                converted = mdx_to_md_text(mdx_file.read_text(encoding="utf-8"))
                md_file.write_text(converted, encoding="utf-8")
                fix_nextcloud_owner(md_file)
                stat = mdx_file.stat()
                os.utime(md_file, (stat.st_atime, stat.st_mtime))
                obs_changed = True
                print(f"[Article: Repo -> Obs] {cat}/{stem}.md")

            elif md_file.exists() and not mdx_file.exists():
                raw_text = md_file.read_text(encoding="utf-8")
                norm_text, obs_updated = normalize_pasted_images(md_file, serial, raw_text)
                if obs_updated:
                    md_file.write_text(norm_text, encoding="utf-8")
                    fix_nextcloud_owner(md_file)
                    obs_changed = True
                converted = md_to_mdx_text(norm_text)
                mdx_file.write_text(converted, encoding="utf-8")
                fix_repo_owner(mdx_file)
                stat = md_file.stat()
                os.utime(mdx_file, (stat.st_atime, stat.st_mtime))
                print(f"[Article: Obs -> Repo] {cat}/{stem}.mdx")

            else:
                mdx_mtime = mdx_file.stat().st_mtime
                md_mtime = md_file.stat().st_mtime

                if md_mtime > mdx_mtime + 1:
                    raw_text = md_file.read_text(encoding="utf-8")
                    norm_text, obs_updated = normalize_pasted_images(md_file, serial, raw_text)
                    if obs_updated:
                        md_file.write_text(norm_text, encoding="utf-8")
                        fix_nextcloud_owner(md_file)
                        obs_changed = True
                    converted = md_to_mdx_text(norm_text)
                    if mdx_file.read_text(encoding="utf-8") != converted:
                        mdx_file.write_text(converted, encoding="utf-8")
                        fix_repo_owner(mdx_file)
                        print(f"[Update: Obs -> Repo] {cat}/{stem}.mdx")
                    stat = md_file.stat()
                    os.utime(mdx_file, (stat.st_atime, stat.st_mtime))

                elif mdx_mtime > md_mtime + 1:
                    converted = mdx_to_md_text(mdx_file.read_text(encoding="utf-8"))
                    if md_file.read_text(encoding="utf-8") != converted:
                        md_file.write_text(converted, encoding="utf-8")
                        fix_nextcloud_owner(md_file)
                        obs_changed = True
                        print(f"[Update: Repo -> Obs] {cat}/{stem}.md")
                    stat = mdx_file.stat()
                    os.utime(md_file, (stat.st_atime, stat.st_mtime))

    return obs_changed


def scan_nextcloud():
    subprocess.run(
        [
            "docker", "exec", "-u", "www-data", NEXTCLOUD_CONTAINER,
            "php", "occ", "files:scan", f"--path={NEXTCLOUD_SCAN_PATH}",
        ],
        check=False,
        stdout=subprocess.DEVNULL,
    )


def main():
    changed_a = sync_assets_bidirectional()
    changed_t = sync_template()
    changed_m = sync_articles_bidirectional()

    if changed_a or changed_t or changed_m:
        scan_nextcloud()


if __name__ == "__main__":
    main()
