#!/usr/bin/env python3
"""
End-to-end tests for inserting a step, run on real files in a temporary directory.

The unit tests mock the file system, so they can't show what happens to the user's files.
"""

import json
import os
import tempfile
import unittest
from io import StringIO
from unittest.mock import patch

from killercoda_cli import cli


class TestStepInsertion(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.chdir, os.getcwd())
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        os.chdir(directory.name)

    def scenario(self, files, steps):
        """Write the files ({path: content}) and an index.json with these steps."""
        for path, content in files.items():
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w") as file:
                file.write(content)
        with open("index.json", "w") as file:
            json.dump({"details": {"steps": steps}}, file)

    def insert(self, number, step_type="r"):
        """Insert a step titled "New" through the CLI, and return what it printed."""
        with patch("sys.argv", ["killercoda-cli"]), patch(
            "builtins.input", side_effect=["New", str(number), step_type]
        ), patch("sys.stdout", new_callable=StringIO) as stdout, patch("traceback.print_exc"):
            cli.main()
        return stdout.getvalue()

    def files(self):
        """Return {path: content} for every file but index.json."""
        found = {}
        for root, _, names in os.walk("."):
            for name in names:
                path = os.path.relpath(os.path.join(root, name))
                if path != "index.json":
                    with open(path) as file:
                        found[path] = file.read()
        return found

    def steps(self):
        with open("index.json") as file:
            return json.load(file)["details"]["steps"]

    def assert_index_matches_files(self):
        for step in self.steps():
            for key in ("text", "background", "foreground", "verify"):
                if key in step:
                    self.assertTrue(os.path.isfile(step[key]), f"{key} of {step} doesn't exist")

    def assert_refused(self, number, *names):
        """The insertion fails with a message that has these names, and changes nothing."""
        files, steps = self.files(), self.steps()
        output = self.insert(number)
        self.assertIn("An error occurred:", output)
        for name in names:
            self.assertIn(name, output)
        self.assertEqual(self.files(), files)
        self.assertEqual(self.steps(), steps)

    def test_folder_and_markdown_with_the_same_number_are_refused(self):
        self.scenario(
            {"step1/step1.md": "folder text", "step1.md": "file text"},
            [{"title": "One", "text": "step1/step1.md"}],
        )
        for number in (1, 2):
            with self.subTest(number=number):
                self.assert_refused(number, "step1.md", "'step1'")

    def test_padded_and_plain_numbers_are_the_same_number(self):
        self.scenario(
            {"step1/step1.md": "plain", "step01/step01.md": "padded"},
            [{"title": "One", "text": "step1/step1.md"}],
        )
        self.assert_refused(1, "'step01'", "'step1'")

    def test_every_file_in_a_step_folder_moves_with_it(self):
        self.scenario(
            {
                "step1/step1.md": "text",
                "step1/verify.sh": "verify",
                "step1/solution.sh": "solution",
                "step1/.env": "hidden",
                "step1/assets/app.yaml": "nested",
            },
            [{"title": "One", "text": "step1/step1.md", "verify": "step1/verify.sh"}],
        )
        self.insert(1)
        files = self.files()
        self.assertEqual(
            {path: text for path, text in files.items() if path.startswith("step2")},
            {
                "step2/step2.md": "text",
                "step2/verify.sh": "verify",
                "step2/solution.sh": "solution",
                "step2/.env": "hidden",
                "step2/assets/app.yaml": "nested",
            },
        )
        self.assertEqual(
            sorted(path for path in files if path.startswith("step1")),
            ["step1/background.sh", "step1/foreground.sh", "step1/step1.md"],
        )
        self.assert_index_matches_files()

    def test_a_step_folder_that_holds_the_next_markdown_name_is_refused(self):
        self.scenario(
            {"step1/step1.md": "text", "step1/step2.md": "notes"},
            [{"title": "One", "text": "step1/step1.md"}],
        )
        self.assert_refused(1, "step1/step1.md", "step1/step2.md")

    def test_index_renumbers_every_script_and_adds_none(self):
        self.scenario(
            {
                "step1/step1.md": "one",
                "step1/background.sh": "b",
                "step1/foreground.sh": "f",
                "step1/verify.sh": "v",
                "step2/step2.md": "two",
            },
            [
                {
                    "title": "One",
                    "text": "step1/step1.md",
                    "background": "step1/background.sh",
                    "foreground": "step1/foreground.sh",
                    "verify": "step1/verify.sh",
                },
                {"title": "Two", "text": "step2/step2.md"},
            ],
        )
        self.insert(1, "v")
        self.assertEqual(
            self.steps(),
            [
                {"title": "New", "text": "step1/step1.md", "verify": "step1/verify.sh"},
                {
                    "title": "One",
                    "text": "step2/step2.md",
                    "background": "step2/background.sh",
                    "foreground": "step2/foreground.sh",
                    "verify": "step2/verify.sh",
                },
                {"title": "Two", "text": "step3/step3.md"},
            ],
        )
        self.assert_index_matches_files()

    def test_index_keeps_other_file_names(self):
        self.scenario(
            {"step1/text.md": "one", "intro.md": "two"},
            [{"title": "One", "text": "step1/text.md"}, {"title": "Two", "text": "intro.md"}],
        )
        self.insert(1)
        self.assertEqual(
            [step["text"] for step in self.steps()], ["step1/step1.md", "step2/text.md", "intro.md"]
        )
        self.assert_index_matches_files()

    def test_standalone_markdown_stays_standalone(self):
        self.scenario(
            {"step1.md": "one", "step2/step2.md": "two"},
            [{"title": "One", "text": "step1.md"}, {"title": "Two", "text": "step2/step2.md"}],
        )
        self.insert(1)
        files = self.files()
        self.assertEqual((files["step2.md"], files["step3/step3.md"]), ("one", "two"))
        self.assertEqual(
            [step["text"] for step in self.steps()],
            ["step1/step1.md", "step2.md", "step3/step3.md"],
        )
        self.assert_index_matches_files()

    def test_repeated_insertions_lose_nothing(self):
        """An insertion must not leave a folder behind that makes the next one fail."""
        self.scenario(
            {"step1.md": "one", "step2/step2.md": "two", "step3.md": "three"},
            [
                {"title": "One", "text": "step1.md"},
                {"title": "Two", "text": "step2/step2.md"},
                {"title": "Three", "text": "step3.md"},
            ],
        )
        for number in (1, 2, 4, 1):
            self.assertNotIn("An error occurred:", self.insert(number))
            self.assert_index_matches_files()
        self.assertEqual(len(self.steps()), 7)
        self.assertLessEqual({"one", "two", "three"}, set(self.files().values()))


if __name__ == "__main__":
    unittest.main()
