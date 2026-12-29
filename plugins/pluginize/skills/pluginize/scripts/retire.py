"""プラグインへ移した元のスキル・ファイルを退避し、導入を確かめてから削除する。復元もできる。"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

DEFAULT_ROOT = Path.home() / ".local" / "share" / "pluginize" / "backups"
MANIFEST = "manifest.json"
SKILL_FILE = "SKILL.md"
IGNORED = {".DS_Store", "Thumbs.db", "desktop.ini", "__pycache__"}  # OS・Python が勝手に作るもの
NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
NAME_LINE = re.compile(rb"^(---\r?\n(?:(?!---).*\n)*?name:[ \t]*)([^\r\n]*)")


class RetireError(Exception):
    """条件を満たさず、何も変更せずに止めたことを表す。"""


def _absolute(path: Path) -> Path:
    """リンクそのものを指せるよう、最後の要素は解決しない。"""
    path = path.expanduser()
    return path.parent.resolve() / path.name


def _digest(path: Path) -> str:
    data = os.readlink(path).encode("utf-8") if path.is_symlink() else path.read_bytes()
    return hashlib.sha256(data).hexdigest()


def _hashes(root: Path) -> Dict[str, str]:
    if root.is_file():
        return {root.name: _digest(root)}
    found = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if IGNORED.isdisjoint(rel.parts) and (path.is_symlink() or path.is_file()):
            found[rel.as_posix()] = _digest(path)
    return found


def _rename_skill(skill_md: Path, name: str) -> str:
    """frontmatter の name だけを書き換え、元の値を返す。"""
    data = skill_md.read_bytes()
    match = NAME_LINE.match(data)
    if match is None:
        raise RetireError(f"frontmatter に name が無い: {skill_md}")
    skill_md.write_bytes(match.group(1) + name.encode("utf-8") + data[match.end():])
    return match.group(2).decode("utf-8")


def _check_link(link: Path, source: Path) -> None:
    if not link.is_symlink():
        raise RetireError(f"シンボリックリンクではない: {link}")
    if link.resolve() != source.resolve():
        raise RetireError(f"元のスキルを指していない: {link}")


def backup(source: Path, name: str, links: List[Path], root: Path) -> Path:
    """元を新しい名前で退避し、退避先を返す。元は変更しない。"""
    source, links = _absolute(source), [_absolute(link) for link in links]
    if not NAME_PATTERN.fullmatch(name):
        raise RetireError(f"名前に使えない: {name!r}")
    is_skill = (source / SKILL_FILE).is_file()
    if not is_skill and not source.is_file():
        raise RetireError(f"{SKILL_FILE} のあるディレクトリでもファイルでもない: {source}")
    for link in links:
        _check_link(link, source)
    base = root.expanduser().resolve() / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    saved = base / name
    real = source.resolve()
    base.mkdir(parents=True)
    if is_skill:
        shutil.copytree(real, saved, symlinks=True)
    else:
        saved.mkdir()
        shutil.copy2(real, saved / source.name)
    hashes = _hashes(real)
    if list(hashes.values()) != list(_hashes(saved).values()):
        raise RetireError(f"退避した内容が元と一致しない: {saved}")
    manifest = {
        "source": str(source),
        "source_link": os.readlink(source) if source.is_symlink() else None,
        "links": {str(link): os.readlink(link) for link in links},
        "skill_name": _rename_skill(saved / SKILL_FILE, name) if is_skill else None,
        "source_hashes": hashes,
        "backup_hashes": _hashes(saved),
    }
    (base / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return saved


def _load(saved: Path) -> dict:
    try:
        manifest = json.loads((saved.parent / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RetireError(f"退避の記録を読めない: {e}") from e
    if _hashes(saved) != manifest["backup_hashes"]:
        raise RetireError(f"退避した内容が記録と一致しない: {saved}")
    return manifest


def _installed_plugins() -> List[dict]:
    exe = shutil.which("claude")
    if exe is None:
        raise RetireError("claude が PATH に無く、導入を確かめられない")
    r = subprocess.run([exe, "plugin", "list", "--json"], capture_output=True, encoding="utf-8", errors="replace")
    try:
        return json.loads(r.stdout)
    except ValueError as e:
        raise RetireError(f"claude plugin list の結果を読めない: {r.stderr.strip()}") from e


def _check_plugin(plugin: str, version: str, skill: Optional[str]) -> None:
    for entry in _installed_plugins():
        if entry.get("id") != plugin or not entry.get("enabled") or entry.get("version") != version:
            continue
        path = Path(entry.get("installPath") or "")
        if path.is_dir() and (skill is None or (path / "skills" / skill / SKILL_FILE).is_file()):
            return
    raise RetireError(f"{plugin} {version} が導入済み・有効で、移したスキルを含む状態になっていない")


def remove(saved: Path, plugin: str, version: str) -> None:
    """すべての条件を先に確かめ、満たしたときだけ元とリンクを消す。"""
    saved = _absolute(saved)
    manifest = _load(saved)
    source = Path(manifest["source"])
    current_link = os.readlink(source) if source.is_symlink() else None
    if current_link != manifest["source_link"] or _hashes(source.resolve()) != manifest["source_hashes"]:
        raise RetireError(f"退避した後に元が変わっている: {source}")
    links = [Path(link) for link in manifest["links"]]
    for link in links:
        _check_link(link, source)
    _check_plugin(plugin, version, saved.name if manifest["skill_name"] else None)
    for link in links:
        link.unlink()
    if source.is_symlink() or source.is_file():
        source.unlink()
    else:
        shutil.rmtree(source)


def restore(saved: Path) -> None:
    """元の場所・名前・リンクに戻す。既にあるものは上書きしない。"""
    saved = _absolute(saved)
    manifest = _load(saved)
    source = Path(manifest["source"])
    for path in [source, *map(Path, manifest["links"])]:
        if os.path.lexists(path):
            raise RetireError(f"既にあるので戻さない: {path}")
    source.parent.mkdir(parents=True, exist_ok=True)
    if manifest["source_link"]:
        os.symlink(manifest["source_link"], source, target_is_directory=manifest["skill_name"] is not None)
    elif manifest["skill_name"]:
        shutil.copytree(saved, source, symlinks=True)
        _rename_skill(source / SKILL_FILE, manifest["skill_name"])
    else:
        shutil.copy2(saved / source.name, source)
    for link, target in manifest["links"].items():
        os.symlink(target, link, target_is_directory=source.is_dir())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("backup", help="退避する（元は変更しない）")
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--name", required=True, help="退避に付ける新しい名前（プラグイン側のスキル名）")
    p.add_argument("--link", type=Path, action="append", default=[], help="元を指すリンク（複数可）")
    p.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    p = sub.add_parser("remove", help="導入と退避を確かめてから元を削除する")
    p.add_argument("--backup", type=Path, required=True)
    p.add_argument("--plugin", required=True, help="<plugin>@<marketplace>")
    p.add_argument("--version", required=True)
    p = sub.add_parser("restore", help="退避から元に戻す")
    p.add_argument("--backup", type=Path, required=True)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "backup":
            print(json.dumps({"backup": str(backup(args.source, args.name, args.link, args.root))}))
        elif args.command == "remove":
            remove(args.backup, args.plugin, args.version)
        else:
            restore(args.backup)
    except (RetireError, OSError) as e:
        print(f"中止: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
