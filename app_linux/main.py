#!/usr/bin/env python3
"""
iPod Wrapped - Main Entry Point (Linux/GTK)

Usage:
    python main.py
"""
import os
import sys

if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)

    # add project root to path so backend imports work
    project_root = os.path.dirname(script_dir)
    sys.path.insert(0, project_root)

    from frontend.app import run
    run()
