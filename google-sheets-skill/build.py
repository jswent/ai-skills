#!/usr/bin/env python3
"""Bundle src/sheets_cli/ into the single-file sheets_skill.py artifact.

Rules the source modules must follow to stay bundlable:
- intra-package imports only as `from .module import name` (stripped here);
  `from . import module` is rejected because the module object won't exist
  in the flat bundle
- single-line imports only (no parenthesized continuation for stdlib imports)
- bootstrap.py is emitted first, verbatim: its warnings filters and venv
  re-exec must run before any google/urllib3 import
"""
import re
from pathlib import Path

ROOT = Path(__file__).parent
SRC = ROOT / "src" / "sheets_cli"
OUT = ROOT / "sheets_skill.py"

MODULE_ORDER = ["bootstrap", "auth", "ranges", "grid", "inspect_cmd",
                "values_cmds", "admin_cmds", "cli"]

HEADER = ("#!/usr/bin/env python3\n"
          "# GENERATED FILE - do not edit. Edit src/sheets_cli/ and run build.py.\n")

RELATIVE_IMPORT = re.compile(r"^from \.\w+ import ")
BAD_RELATIVE = re.compile(r"^from \. import ")


def bundle():
    bootstrap = (SRC / "bootstrap.py").read_text()
    imports = []
    bodies = []
    for name in MODULE_ORDER[1:]:
        body_lines = []
        for line in (SRC / f"{name}.py").read_text().splitlines():
            if BAD_RELATIVE.match(line):
                raise SystemExit(
                    f"{name}.py: 'from . import x' is not bundlable; "
                    "use 'from .x import name'")
            if RELATIVE_IMPORT.match(line):
                continue
            if line.startswith("import ") or line.startswith("from "):
                if line not in imports:
                    imports.append(line)
                continue
            body_lines.append(line)
        body = "\n".join(body_lines).strip("\n")
        bodies.append(f"\n\n# --- {name} ---\n\n{body}\n")
    parts = [HEADER, "\n", bootstrap.strip("\n"), "\n\n",
             "\n".join(imports), "\n"]
    parts.extend(bodies)
    parts.append("\n\nif __name__ == \"__main__\":\n    main()\n")
    text = "".join(parts)
    compile(text, str(OUT), "exec")  # syntax sanity before anyone runs it
    return text


def main():
    OUT.write_text(bundle())
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
