import argparse
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description="Run source-preserved regression tests without a model server")
    parser.add_argument("--profile", choices=("public", "course"), default="course")
    args = parser.parse_args()
    paths = [ROOT, ROOT / "finer" / "engine" / "common", ROOT / "finer" / "engine" / "profiles" / args.profile,
             ROOT / "tests" / "engine"]
    sys.path[:0] = [str(path) for path in paths]
    import unittest
    suite = unittest.TestSuite()
    test_directory = ROOT / "tests" / "engine"
    for path in sorted(test_directory.glob("*tests.py")):
        if args.profile == "public" and path.name == "repair_tests.py":
            continue
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName(path.stem))
    if args.profile == "course":
        suite.addTests(unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern="runtime_tests.py"))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
