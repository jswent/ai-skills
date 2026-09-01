#!/usr/bin/env python3
"""Bundle modular smapply_cli sources into one executable Python file.

Unlike the Sheets skill's deliberately flat concatenator, this bundle installs
an in-memory importer. Modules retain their namespaces and ordinary relative
imports, which makes the larger API client safer to evolve.
"""

import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PACKAGE_ROOT = ROOT / "src" / "smapply_cli"
OUTPUT = ROOT / "smapply_skill.py"
HEADER = (
    "#!/usr/bin/env python3\n"
    "# GENERATED FILE - do not edit. Edit src/smapply_cli/ and run build.py.\n"
)


def source_modules():
    modules = {}
    for path in sorted(PACKAGE_ROOT.glob("*.py")):
        name = "smapply_cli" if path.name == "__init__.py" else "smapply_cli." + path.stem
        source = path.read_text()
        compile(source, str(path), "exec")
        modules[name] = source
    required = {"smapply_cli", "smapply_cli.cli", "smapply_cli._openapi"}
    missing = sorted(required - set(modules))
    if missing:
        raise SystemExit("Missing bundle modules: " + ", ".join(missing))
    return modules


def bundle():
    encoded = json.dumps(
        source_modules(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    body = r'''
import importlib.abc
import importlib.util
import json
import sys
from pathlib import Path

_BUNDLE_FILE = Path(__file__).resolve()
_BUNDLED_SOURCES = json.loads(__BUNDLED_SOURCES__)


class _BundledModuleFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        if fullname not in _BUNDLED_SOURCES:
            return None
        is_package = fullname == "smapply_cli"
        spec = importlib.util.spec_from_loader(fullname, self, is_package=is_package)
        if spec is not None:
            spec.origin = str(_BUNDLE_FILE)
            spec.has_location = True
        return spec

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        module.__file__ = str(_BUNDLE_FILE)
        source = _BUNDLED_SOURCES[module.__name__]
        code = compile(source, "%s::<%s>" % (_BUNDLE_FILE, module.__name__), "exec")
        exec(code, module.__dict__)


sys.meta_path.insert(0, _BundledModuleFinder())
from smapply_cli.cli import main


if __name__ == "__main__":
    sys.exit(main())
'''.lstrip("\n")
    artifact = HEADER + body.replace("__BUNDLED_SOURCES__", repr(encoded))
    compile(artifact, str(OUTPUT), "exec")
    return artifact


def main():
    OUTPUT.write_text(bundle())
    os.chmod(OUTPUT, 0o755)
    print("wrote %s" % OUTPUT)


if __name__ == "__main__":
    main()
