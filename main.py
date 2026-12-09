"""Punctul de pornire.

    python main.py            -> interfața grafică
    python main.py --help     -> opțiunile pentru linia de comandă
"""
import sys

from generator.cli import main

if __name__ == "__main__":
    sys.exit(main())
