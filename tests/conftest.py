"""Közös teszt beállítások: a projekt gyökere legyen importálható."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
