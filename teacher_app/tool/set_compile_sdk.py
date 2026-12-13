#!/usr/bin/env python3
"""Banaye hue android project mein compileSdk badlo.  Use: set_compile_sdk.py <project_dir> <36|37>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import patch_android  # noqa: E402

if len(sys.argv) != 3:
    patch_android.fail("use: set_compile_sdk.py <project_dir> <number>")
patch_android.set_compile_sdk(Path(sys.argv[1]), sys.argv[2])
