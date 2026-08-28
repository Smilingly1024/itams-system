"""ทำให้เรียกใช้เป็นโมดูลได้: python -m network_viewer ..."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
