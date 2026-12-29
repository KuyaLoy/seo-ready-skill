"""The skill's own files: they load, stay light and name everything the scripts can say."""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKILL = os.path.join(ROOT, "skills", "seo-ready")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(SKILL, "scripts"))

from site_checks import CHECKS  # noqa: E402


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def tokens(text):
    return len(text.encode("utf-8")) / 4


REFERENCES = {name: read(SKILL, "references", name) for name in sorted(os.listdir(os.path.join(SKILL, "references")))}


class Skill(unittest.TestCase):
    def test_frontmatter_loads(self):
        lines = read(SKILL, "SKILL.md").split("\n")
        self.assertEqual("---", lines[0])
        head = lines[1:lines.index("---", 1)]
        self.assertEqual(["name", "description", "license"], [line.split(":")[0] for line in head])
        self.assertEqual("name: seo-ready", head[0])
        description = head[1].removeprefix("description: ")
        self.assertRegex(description, r"^'(?:[^']|'')+'$")  # it holds quotes and colons, so it is quoted itself
        self.assertLessEqual(tokens(description), 120)
        self.assertLessEqual(len(description), 1024)

    def test_light(self):
        self.assertLessEqual(tokens(read(SKILL, "SKILL.md")), 1500)
        for name, text in REFERENCES.items():
            self.assertLessEqual(tokens(text), 1500, name)

    def test_every_reference_is_named_in_the_skill_and_exists(self):
        named = set(re.findall(r"`(?:references/)?([a-z-]+\.md)`", read(SKILL, "SKILL.md")))
        self.assertEqual(set(REFERENCES), named - {"report.md", "sorted.md"})
        for name, text in REFERENCES.items():
            for other in re.findall(r"`([a-z-]+\.md)`", text):
                self.assertIn(other, {*REFERENCES, "report.md", "sorted.md"}, name)

    def test_every_check_is_explained(self):
        text = "\n".join(t for name, t in REFERENCES.items() if name != "dev-checklist.md")
        for name, *_ in CHECKS:
            family = name.split("-")[0]
            short = rf"\b{family}-[a-z]+(, -[a-z]+)*, -{re.escape(name[len(family) + 1:])}\b"  # "facts-phone, -email"
            self.assertTrue(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text) or re.search(short, text), name)

    def test_every_facts_key_is_explained_and_in_the_example(self):
        used = set(re.findall(r"""(?:site\.fact|facts\.get)\(\s*"(\w+)\"""", read(SKILL, "scripts", "site_checks.py")))
        used |= {need for _, _, needs, _ in CHECKS for need in needs}
        example = json.loads(read(SKILL, "assets", "facts.example.json"))
        for key in used:
            self.assertIn(f"`{key}`", REFERENCES["facts.md"], key)
            self.assertIn(key, example, key)

    def test_the_version_has_its_changelog_section(self):
        version = json.loads(read(ROOT, ".claude-plugin", "plugin.json"))["version"]
        self.assertIn(f"## [{version}] - ", read(ROOT, "CHANGELOG.md"))


if __name__ == "__main__":
    unittest.main()
