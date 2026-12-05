#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent

# Environment files, highest priority first: the repository root .env (used on
# servers, also read by systemd) and backend/.env (local development). Variables
# that are already set in the environment are never overridden.
ENV_FILES = (BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env")


def main() -> None:
    from config.settings.env import load_env_files

    load_env_files(ENV_FILES)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
