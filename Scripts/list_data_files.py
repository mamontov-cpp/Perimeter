#!/usr/bin/env python3
"""Печатает путь к каждому файлу в исходниках и в собранном RESOURCE.

По умолчанию обходит корни:
  - Source
  - build/cmake/Source/Debug/RESOURCE  (для конфигураций CMake с папкой build/cmake)
  - build/Source/Debug/RESOURCE        (для конфигураций CMake без папки build/cmake)

Отсутствующие корни молча пропускаются, дубликаты (если оба build-варианта
существуют) убираются. Пути печатаются в прямых слэшах, по одному на строку.
"""

from __future__ import annotations

import argparse
import os
import sys

# Корень репозитория: Scripts/ лежит непосредственно в нём.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT_ROOTS = (
    "Source",
    "build/cmake/Source/Debug/RESOURCE",
    "build/Source/Debug/RESOURCE",
)


def walk_files(root: str) -> list[str]:
    """Все файлы под root (симлинки не разыменовываются), отсортированные."""
    files: list[str] = []
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False):
        for name in filenames:
            if (not name.endswith(".h")) and (not name.endswith(".cpp")) and (not name.endswith(".gitignore")) and (not name.endswith(".py")) and (not name.endswith("CMakeLists.txt"))  and (not ("RESOURCE\\Worlds" in dirpath))  and (not ("Saves" in dirpath)) and (not ("Replay" in dirpath)) and (not "Video" in dirpath) :
                files.append(os.path.join(dirpath, name))
    files.sort(key=lambda p: p.replace(os.sep, "/").lower())
    return files


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Вывести путь к каждому файлу в Source и в build/**/Debug/RESOURCE."
    )
    parser.add_argument(
        "roots",
        nargs="*",
        default=None,
        help="Необязательные корни обхода (относительно репозитория или абсолютные). "
        "Если заданы, DEFAULT_ROOTS не используются.",
    )
    parser.add_argument(
        "--abs",
        action="store_true",
        help="Печатать абсолютные пути вместо относительных к корню репозитория.",
    )
    args = parser.parse_args(argv)

    roots = args.roots if args.roots else list(DEFAULT_ROOTS)

    seen: set[str] = set()
    out: list[str] = []
    missing: list[str] = []

    for root in roots:
        root_abs = os.path.normpath(
            root if os.path.isabs(root) else os.path.join(REPO_ROOT, root)
        )
        if not os.path.isdir(root_abs):
            missing.append(root)
            continue
        for path in walk_files(root_abs):
            key = os.path.normpath(path)
            if key in seen:
                continue
            seen.add(key)
            out.append(key if args.abs else os.path.relpath(key, REPO_ROOT))

    for path in out:
        print(path.replace(os.sep, "/"))

    if missing:
        print(
            "warning: missing root(s): " + ", ".join(missing),
            file=sys.stderr,
        )
    return 0 if out else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
