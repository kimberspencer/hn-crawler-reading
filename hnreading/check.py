"""Structural privacy check on a published aggregates.json.

    python -m hnreading.check site/data/aggregates.json
"""
import json
import sys

from .build import check_structure


def main() -> None:
    path = sys.argv[1]
    with open(path) as f:
        out = json.load(f)
    check_structure(out)
    print(f"ok: {path}")


if __name__ == "__main__":
    main()
