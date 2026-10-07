"""Adds the FastAPI backend package to sys.path so ml/ can import and reuse
app.core.evidence / app.core.ats_score directly instead of re-implementing
grounding and ATS-scoring logic (see README's "reuse, don't duplicate")."""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))
