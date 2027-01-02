import subprocess
import tempfile
import unittest
from pathlib import Path

import build_repo
from build_error import BuildError

HEADER = 'scriptTitle = "Demo"\nscriptAuthor = "Someone"\nscriptVersion = 1\n'
DETAILS = "scriptTitle=Demo\nscriptAuthor=Someone\n"
BASE_URL = "https://example.com/repo"


class BuildRepoTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name, "repo")
        self.output = Path(temporary.name, "output")
        self.add("AuroraRepo/Main.lua", HEADER)
        self.add("AuroraRepo/icon.png", "icon")
        self.add(
            "AuroraRepo/Repos.ini",
            f"[Global]\nupdateurl={BASE_URL}/Update.ini\n[Filters]\niniurl={BASE_URL}/Filters.ini\n",
        )
        self.add("UtilityScripts/Demo/Main.lua", HEADER)
        self.add("UtilityScripts/Demo/icon/icon.xur", "icon")
        self.add("Filters/Demo.lua", "-- filter")
        self.add("Filters/Demo.ini", DETAILS)

    def add(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def build(self, base_url=None):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True, capture_output=True)
        build_repo.build(self.root, self.output, base_url)

    def assert_build_fails(self, message):
        with self.assertRaisesRegex(BuildError, message):
            self.build()
        self.assertFalse(self.output.exists())

    def test_reads_plain_values(self):
        source = 'scriptTitle = "A \\"B\\"";\nscriptAuthor=\'C\' -- note\nscriptVersion = 1.0\n'
        self.assertEqual(build_repo.read_lua_value(source, "scriptTitle"), 'A "B"')
        self.assertEqual(build_repo.read_lua_value(source, "scriptAuthor"), "C")
        self.assertEqual(build_repo.read_lua_value(source, "scriptVersion"), "1.0")

    def test_reads_value_on_the_next_line(self):
        source = 'scriptDescription =\n    "First\\nSecond"\n'
        value = build_repo.read_lua_value(source, "scriptDescription")
        self.assertEqual(build_repo.to_ini_value(value), "First\\nSecond")

    def test_reads_long_string(self):
        value = build_repo.read_lua_value("scriptDescription = [[First\nSecond]]\n", "scriptDescription")
        self.assertEqual(build_repo.to_ini_value(value), "First\\nSecond")

    def test_ignores_commented_values(self):
        self.assertIsNone(build_repo.read_lua_value('-- scriptTitle = "Old"\n', "scriptTitle"))

    def test_rejects_expressions(self):
        for source in ('scriptTitle = "A" .. name\n', "scriptTitle = GetTitle()\n"):
            with self.subTest(source=source), self.assertRaises(BuildError):
                build_repo.read_lua_value(source, "scriptTitle")

    def test_builds_lists_with_configured_address(self):
        self.build()
        self.assertEqual(
            (self.output / "Filters.ini").read_text(encoding="utf-8"),
            f"[Demo.lua]\nfilename=Demo.lua\nluaurl={BASE_URL}/Filters/Demo.lua\n{DETAILS}",
        )
        self.assertEqual(
            (self.output / "UtilityScripts.ini").read_text(encoding="utf-8"),
            f"[Demo]\n{DETAILS}scriptVersion=1\nzipurl={BASE_URL}/Demo.7z\npath=Demo\n",
        )

    def test_base_url_can_be_replaced(self):
        self.build("http://old.example.com/as/")
        self.assertIn("zipurl=http://old.example.com/as/Update.7z\n", (self.output / "Update.ini").read_text())

    def test_reports_missing_version(self):
        self.add("UtilityScripts/Demo/Main.lua", 'scriptTitle = "Demo"\nscriptAuthor = "Someone"\n')
        self.assert_build_fails("UtilityScripts/Demo: missing scriptVersion")

    def test_reports_missing_main_script(self):
        self.add("UtilityScripts/Broken/helper.lua", "")
        self.assert_build_fails("UtilityScripts/Broken: expected exactly one Main.lua, found 0")

    def test_reports_missing_ini(self):
        self.add("Filters/Other.lua", "")
        self.assert_build_fails("Filters/Other.lua: missing Other.ini")

    def test_reports_missing_title(self):
        self.add("Filters/Demo.ini", "scriptAuthor=Someone\n")
        self.assert_build_fails("Filters/Demo.ini: missing scriptTitle")

    def test_reports_every_problem_at_once(self):
        self.add("Filters/Demo.ini", "")
        self.add("UtilityScripts/Demo/Main.lua", "")
        self.assert_build_fails("(?s)UtilityScripts/Demo: missing.*Filters/Demo.ini: missing")

    def test_reports_configured_list_that_is_not_built(self):
        self.add("AuroraRepo/Repos.ini", f"[Global]\nupdateurl={BASE_URL}/Update.ini\n[X]\niniurl={BASE_URL}/X.ini\n")
        with self.assertRaisesRegex(BuildError, "nothing was built for .*X.ini"):
            self.build()


    def read_page(self):
        self.build()
        return (self.output / "index.html").read_text(encoding="utf-8")

    def test_page_lists_scripts_with_their_details(self):
        self.add("Filters/Demo.ini", "scriptTitle=A <b> title\nscriptAuthor=Someone\nscriptDescription=One\\nTwo\n")
        page = self.read_page()
        self.assertIn("<h4>A &lt;b&gt; title</h4>", page)
        self.assertIn("One<br>Two", page)
        self.assertIn('href="Filters/Demo.lua"', page)
        self.assertIn('href="Demo.7z"', page)
        self.assertIn("All <span data-count>2</span>", page)

    def test_page_links_to_the_other_site_and_marks_this_one(self):
        page = self.read_page()
        self.assertIn('<a aria-current="page">Scripts</a>', page)
        self.assertIn('<a href="https://xboxunity.github.io/AuroraTranslations/">Translations</a>', page)

    def test_page_shows_the_icon_of_a_script(self):
        size = (64).to_bytes(4, "big")
        icon = self.root / "UtilityScripts/Demo/icon.png"
        icon.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0\0\0\x0dIHDR" + size + size)
        self.assertIn('src="icons/Demo.png"', self.read_page())
        self.assertEqual((self.output / "icons/Demo.png").read_bytes(), icon.read_bytes())

    def test_reports_icon_that_is_no_picture(self):
        self.add("UtilityScripts/Demo/icon.png", "text")
        with self.assertRaisesRegex(BuildError, "Demo/icon.png: this is not a PNG picture"):
            self.build()


if __name__ == "__main__":
    unittest.main()
