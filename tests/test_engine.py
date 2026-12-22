import unittest
from unittest import mock

from k2exe import catalog, engine


class VersionTests(unittest.TestCase):
    def test_w1hkj_reads_only_its_own_files_and_letter_suffixes(self):
        html = ('<a href="flrig-2.0.9.tar.gz">x</a><a href="flrig-2.0.13a.tar.gz">x</a>'
                '<a href="fldigi-4.2.13.tar.gz">x</a>')
        self.assertEqual(catalog.parse_w1hkj("flrig", html), "2.0.13a")

    def test_empty_page_is_an_error_not_an_empty_version(self):
        with self.assertRaises(LookupError):
            catalog.parse_tqsl("<html></html>")

    def test_github_tag_prefix(self):
        with mock.patch.object(catalog, "fetch",
                               return_value=("https://github.com/a/b/releases/tag/Release-2.2.6", "")):
            self.assertEqual(catalog.github("a/b", "Release-")(), "2.2.6")


class PlanTests(unittest.TestCase):
    def test_missing_requirement_is_added_first(self):
        with mock.patch.object(engine.shutil, "which", return_value=None):
            self.assertEqual(engine.plan(["fldigi"], {}), ["hamlib", "fldigi"])

    def test_present_requirement_is_left_alone(self):
        self.assertEqual(engine.plan(["fldigi"], {"hamlib": {"version": "4.0"}}), ["fldigi"])

    def test_selected_requirement_still_goes_first(self):
        self.assertEqual(engine.plan(["fldigi", "hamlib"], {"hamlib": {}}), ["hamlib", "fldigi"])


class AvailabilityTests(unittest.TestCase):
    def test_trixie_only_apps_are_refused_on_bookworm(self):
        app = catalog.BY_ID["wsjtx"]
        self.assertEqual(engine.unavailable(app, "arm64", "bookworm"), "needs trixie")
        self.assertEqual(engine.unavailable(app, "arm64", "trixie"), "")
        self.assertIn("armhf", engine.unavailable(app, "armhf", "trixie"))


class CatalogTests(unittest.TestCase):
    def test_every_supported_arch_has_an_https_url(self):
        for app in catalog.APPS:
            for cpu in app.arches:
                self.assertTrue(app.url("1.2.3", cpu).startswith("https://"), app.id)
            for need in app.requires:
                self.assertIn(need, catalog.BY_ID)


if __name__ == "__main__":
    unittest.main()
