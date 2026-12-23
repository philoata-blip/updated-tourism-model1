import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

class LayoutTest(unittest.TestCase):
    def test_catalogue_loads_with_default_path(self):
        from pricing import Catalogue
        self.assertIn('giza', Catalogue().items)

    def test_app_imports_without_core_dir(self):
        os.environ.pop('CORE_DIR', None)
        import app
        self.assertTrue(app.PROMPT)
