"""Python 3.9 target: no 3.10+ syntax, and every module imports under this interpreter."""
import ast
import glob
import importlib
import os
import re
import sys
import unittest

from tests.helpers import CODE

SOURCES = sorted(glob.glob(os.path.join(CODE, "*.py")) + glob.glob(os.path.join(CODE, "tests", "*.py")))


class Py39Test(unittest.TestCase):
    def test_interpreter_is_3_9(self):
        self.assertEqual(sys.version_info[:2], (3, 9), "run the tests with .venv/bin/python")

    def test_parses_as_3_9_without_match_or_union_hints(self):
        for path in SOURCES:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            ast.parse(text, filename=path, feature_version=(3, 9))
            # `X | None` compiles on 3.9 inside annotations but fails at import.
            code_only = "\n".join(l.split("#", 1)[0] for l in text.splitlines())
            self.assertIsNone(re.search(r"\|\s*None\b", code_only), path)
            self.assertIsNone(re.search(r"^\s*match\s+\S.*:\s*$", code_only, re.M), path)

    def test_every_module_imports(self):
        for path in glob.glob(os.path.join(CODE, "*.py")):
            importlib.import_module(os.path.splitext(os.path.basename(path))[0])


if __name__ == "__main__":
    unittest.main()
