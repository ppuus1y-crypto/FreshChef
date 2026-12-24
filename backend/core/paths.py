"""Single source for repository-relative paths; avoids parents[N] arithmetic per module."""
from pathlib import Path

REPO_ROOT=Path(__file__).resolve().parents[2]
