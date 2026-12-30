"""Local entry point for the Design Production Agent Platform MVP.

Run:
    python run.py

No third-party packages are required. Runtime data is stored under ``data/``
(or ``PLATFORM_DATA_DIR``) and is ignored by git.
"""

from platform_app.server import main


if __name__ == "__main__":
    main()

