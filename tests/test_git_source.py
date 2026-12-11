import unittest
from pathlib import Path
from unittest.mock import patch

from reporadar.git_source import GitRepositorySource, canonical_git_url


class GitSourceTests(unittest.TestCase):
    def test_normalizes_and_accepts_https_and_ssh(self):
        self.assertEqual(canonical_git_url(" https://GitHub.com/acme/app.git/ "), "https://github.com/acme/app.git")
        self.assertEqual(canonical_git_url("ssh://git@github.com/acme/app.git"), "ssh://git@github.com/acme/app.git")
        self.assertEqual(canonical_git_url("git@github.com:acme/app.git"), "git@github.com:acme/app.git")

    def test_rejects_unsupported_or_credential_bearing_urls(self):
        for url in ("file:///tmp/repo", "git://example.com/repo", "https://user:token@example.com/repo", "https://example.com/repo?token=x"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                canonical_git_url(url)

    def test_checkout_runs_git_without_a_shell_and_removes_temp_checkout(self):
        source = GitRepositorySource("https://github.com/acme/app.git")
        seen = {}

        def fake_run(args, **kwargs):
            seen["args"] = args
            seen["kwargs"] = kwargs
            Path(args[-1]).mkdir()
            (Path(args[-1]) / "main.py").write_text("def main(): pass\n")
            class Result:
                returncode = 0
                stderr = ""
                stdout = ""
            return Result()

        with patch("reporadar.git_source.subprocess.run", side_effect=fake_run):
            with source.checkout() as checkout:
                self.assertTrue((checkout / "main.py").exists())
                temp_path = checkout
            self.assertFalse(temp_path.exists())
        self.assertIsInstance(seen["args"], list)
        self.assertNotIn("shell", seen["kwargs"])
        self.assertEqual(seen["args"][1:4], ["clone", "--depth", "1"])


if __name__ == "__main__": unittest.main()
