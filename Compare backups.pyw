"""Open the local Bimmhacks backup comparison window."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "installer"))
from backup_compare import open_compare

open_compare()
