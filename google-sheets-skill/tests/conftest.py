import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_ROOT))          # for `import build`
sys.path.insert(0, str(SKILL_ROOT / "src"))  # for `import sheets_cli.*`
