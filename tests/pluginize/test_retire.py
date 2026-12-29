"""元ファイルの退避・削除・復元が、条件を満たさないときに何も消さないことを確かめる。"""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / "plugins/pluginize/skills/pluginize/scripts/retire.py"
_spec = importlib.util.spec_from_file_location("retire", SCRIPT)
retire = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(retire)

PLUGIN = "new-skill@market"
SKILL_MD = "---\nname: my-skill\ndescription: 説明\n---\n\n本文 name: my-skill\n"


class RetireTestCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "backups"
        self.source = self.tmp / "skills" / "my-skill"
        (self.source / "scripts").mkdir(parents=True)
        (self.source / "SKILL.md").write_bytes(SKILL_MD.encode("utf-8"))
        (self.source / "scripts" / "run.py").write_text("print('元')\n", encoding="utf-8")
        self.install = self.tmp / "cache" / "new-skill"
        (self.install / "skills" / "new-skill").mkdir(parents=True)
        (self.install / "skills" / "new-skill" / "SKILL.md").write_text("x", encoding="utf-8")
        self.entry = {"id": PLUGIN, "version": "0.1.0", "enabled": True, "installPath": str(self.install)}

    def symlink(self, link: Path, target: Path) -> Path:
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(target, link, target_is_directory=target.is_dir())
        except OSError as e:
            self.skipTest(f"シンボリックリンクを作れない: {e}")
        return link

    def backup(self, *links: Path, source: Path = None) -> Path:
        return retire.backup(source or self.source, "new-skill", list(links), self.root)

    def remove(self, backup: Path, version: str = "0.1.0", plugins: list = None) -> None:
        listed = [self.entry] if plugins is None else plugins
        with mock.patch.object(retire, "_installed_plugins", return_value=listed):
            retire.remove(backup, PLUGIN, version)


class BackupTest(RetireTestCase):
    def test_renames_directory_and_frontmatter_only(self) -> None:
        saved = self.backup()
        self.assertEqual(saved.name, "new-skill")
        text = (saved / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(text, SKILL_MD.replace("name: my-skill", "name: new-skill", 1))
        self.assertEqual((self.source / "SKILL.md").read_text(encoding="utf-8"), SKILL_MD)

    def test_rejects_directory_without_skill_md(self) -> None:
        with self.assertRaises(retire.RetireError):
            self.backup(source=self.tmp)

    def test_rejects_name_with_path(self) -> None:
        for name in ("../x", "a/b", "", "."):
            with self.subTest(name=name), self.assertRaises(retire.RetireError):
                retire.backup(self.source, name, [], self.root)

    def test_rejects_link_to_other_place(self) -> None:
        other = self.tmp / "other"
        other.mkdir()
        with self.assertRaises(retire.RetireError):
            self.backup(self.symlink(self.tmp / "links" / "my-skill", other))

    def test_rejects_link_that_is_real_directory(self) -> None:
        with self.assertRaises(retire.RetireError):
            self.backup(self.source)


class RemoveTest(RetireTestCase):
    def assert_refused(self, backup: Path, **kwargs) -> None:
        with self.assertRaises(retire.RetireError):
            self.remove(backup, **kwargs)
        self.assertTrue((self.source / "SKILL.md").is_file())

    def test_removes_source_and_links(self) -> None:
        link = self.symlink(self.tmp / "links" / "my-skill", self.source)
        saved = self.backup(link)
        self.remove(saved)
        self.assertFalse(self.source.exists())
        self.assertFalse(os.path.lexists(link))
        self.assertTrue((saved / "scripts" / "run.py").is_file())

    def test_refuses_when_plugin_is_not_ready(self) -> None:
        saved = self.backup()
        self.assert_refused(saved, plugins=[])
        self.assert_refused(saved, version="0.2.0")
        self.assert_refused(saved, plugins=[dict(self.entry, enabled=False)])
        self.assert_refused(saved, plugins=[dict(self.entry, installPath=str(self.tmp / "none"))])

    def test_refuses_when_installed_plugin_lacks_the_skill(self) -> None:
        saved = self.backup()
        (self.install / "skills" / "new-skill" / "SKILL.md").unlink()
        self.assert_refused(saved)

    def test_refuses_when_source_changed_after_backup(self) -> None:
        saved = self.backup()
        (self.source / "scripts" / "run.py").write_text("changed", encoding="utf-8")
        self.assert_refused(saved)

    def test_refuses_when_source_gained_a_file(self) -> None:
        saved = self.backup()
        (self.source / "new.txt").write_text("x", encoding="utf-8")
        self.assert_refused(saved)

    def test_refuses_when_backup_is_damaged(self) -> None:
        saved = self.backup()
        (saved / "scripts" / "run.py").unlink()
        self.assert_refused(saved)

    def test_refuses_when_link_was_replaced_by_real_directory(self) -> None:
        link = self.symlink(self.tmp / "links" / "my-skill", self.source)
        saved = self.backup(link)
        link.unlink()
        link.mkdir()
        self.assert_refused(saved)
        self.assertTrue(link.is_dir())

    def test_ignores_os_generated_files(self) -> None:
        saved = self.backup()
        (self.source / ".DS_Store").write_bytes(b"x")
        self.remove(saved)
        self.assertFalse(self.source.exists())

    def test_symlinked_source_loses_only_the_link(self) -> None:
        link = self.symlink(self.tmp / "links" / "my-skill", self.source)
        saved = self.backup(source=link)
        self.remove(saved)
        self.assertFalse(os.path.lexists(link))
        self.assertTrue((self.source / "SKILL.md").is_file())
        retire.restore(saved)
        self.assertTrue(link.is_symlink())


class RestoreTest(RetireTestCase):
    def test_restores_original_name_and_links(self) -> None:
        link = self.symlink(self.tmp / "links" / "my-skill", self.source)
        saved = self.backup(link)
        self.remove(saved)
        retire.restore(saved)
        self.assertEqual((self.source / "SKILL.md").read_bytes(), SKILL_MD.encode("utf-8"))
        self.assertEqual(link.resolve(), self.source)

    def test_does_not_overwrite_existing_source(self) -> None:
        saved = self.backup()
        with self.assertRaises(retire.RetireError):
            retire.restore(saved)

    def test_single_file(self) -> None:
        hook = self.tmp / "hooks" / "hook.py"
        hook.parent.mkdir()
        hook.write_text("print(1)\n", encoding="utf-8")
        saved = self.backup(source=hook)
        self.assertTrue((saved / "hook.py").is_file())
        self.remove(saved)
        self.assertFalse(hook.exists())
        retire.restore(saved)
        self.assertEqual(hook.read_text(encoding="utf-8"), "print(1)\n")


class CommandLineTest(RetireTestCase):
    def test_backup_prints_path_and_failure_exits_1(self) -> None:
        base = ["backup", "--name", "new-skill", "--root", str(self.root), "--source"]
        with mock.patch("builtins.print") as out:
            self.assertEqual(retire.main(base + [str(self.source)]), 0)
        self.assertTrue(Path(json.loads(out.call_args[0][0])["backup"]).is_dir())
        with mock.patch("sys.stderr"):
            self.assertEqual(retire.main(base + [str(self.tmp / "none")]), 1)


if __name__ == "__main__":
    unittest.main()
