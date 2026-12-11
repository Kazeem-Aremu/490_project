"""Puts the sibling folders Router/ (router.py) and Evaluator/ (eval-record, mock evaluator) on the
import path. Import this before importing anything from those folders."""
import os
import sys

_ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
for _folder in ("Router", "Evaluator"):
    _path = os.path.join(_ROOT, _folder)
    if _path not in sys.path:
        sys.path.append(_path)
