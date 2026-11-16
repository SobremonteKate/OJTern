"""Make the project root importable for tests and `python -m eval.run_eval`.

pytest's default import mode adds the test file's own directory to sys.path,
which would hide `eval/` and `tailor/`. A conftest.py at the root is imported
before collection, so this puts the root on the path once.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
