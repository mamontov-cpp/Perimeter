#!/usr/bin/env python3
"""
Пайплайн: (solution.json или --file) -> task.txt -> opencode -> output.txt

Два режима работы:
    1. python pipeline.py [START_INDEX]     # цикл по solution.json с индекса START_INDEX
    2. python pipeline.py --file mycode.cpp # напрямую, без чтения solution.json

Цикл по solution.json:
    - Идёт от START_INDEX (по умолчанию 0) до конца массива пачками по 5 элементов.
    - На каждой итерации: пишет task.txt, запускает opencode, пишет output.txt,
      печатает номер пачки, диапазон индексов и количество файлов в ней.
    - Копирует dump_relations.json, description.json, inferred_relations.json
      в results/ с суффиксом _{counter} и очищает оригиналы (пишет []),
      если хотя бы один из 8 текущих индексов solution.json кратен 15
      (а также в самом конце, если последняя пачка не попала под условие).

Примеры:
    python pipeline.py 0
    python pipeline.py 2
    python pipeline.py                         # старт с индекса 0
    python pipeline.py --file mycode.cpp
    python pipeline.py --file mycode.cpp --solution other.json  # solution.json игнорируется
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from time import sleep

RELATION_FILES = ("dump_relations.json", "description.json", "inferred_relations.json")
RESULTS_DIR = "results"
COPY_EVERY = 15

OPENCODE_CMD = [
    "D:\\SDKs\\npm-global\\node_modules\\@opencode\\cli\\bin\\opencode.exe",
    "run",
    "--auto",
    "--model", "local-strata/qwen-3.8-flash-next-strata#high",
    "Read the task.txt and perform the task description from it",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Извлечение данных и запуск OpenCode."
    )
    parser.add_argument(
        "index",
        type=int,
        nargs="?",
        default=0,
        help="Начальный индекс (стартовый счётчик) в solution.json. "
             "По умолчанию: 0",
    )
    parser.add_argument(
        "--file",
        metavar="FILENAME",
        help="Имя файла напрямую (если указано, solution.json не читается)",
    )
    parser.add_argument(
        "--solution",
        default="Source/solution.json",
        metavar="FILE",
        help="Путь к файлу solution.json (по умолчанию: Source/solution.json)",
    )
    parser.add_argument(
        "--template",
        default="docs/task_template.txt",
        metavar="FILE",
        help="Путь к шаблону task_template.txt (по умолчанию: docs/task_template.txt)",
    )
    parser.add_argument(
        "--output",
        default="output.txt",
        metavar="FILE",
        help="Путь к выходному файлу (по умолчанию: output.txt)",
    )
    args = parser.parse_args()

    if args.index < 0:
        parser.error(f"индекс должен быть неотрицательным, получено: {args.index}")

    return args


def copy_and_clear_relations(counter: int) -> None:
    """Копирует RELATION_FILES в results/<stem>_<counter>.<ext>, затем пишет [] в оригиналы."""
    results_dir = Path(RESULTS_DIR)
    try:
        results_dir.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"Ошибка создания папки {results_dir}: {e}", file=sys.stderr)
        return

    for fname in RELATION_FILES:
        src = Path(fname)
        if not src.exists():
            print(f"  Предупреждение: файл {fname} не найден, пропуск",
                  file=sys.stderr)
            continue

        dst = results_dir / f"{src.stem}_{counter}{src.suffix}"
        try:
            shutil.copy2(src, dst)
            print(f"  Скопирован {src} -> {dst}")
            src.write_text("[]", encoding="utf-8")
            print(f"  Очищен {src}")
        except OSError as e:
            print(f"  Ошибка при обработке {src}: {e}", file=sys.stderr)


def run_opencode(template: str, cpp_name: str, output_path: Path) -> int:
    """Пишет task.txt, запускает OpenCode, пишет output.txt. Возвращает код возврата."""
    task_content = template.replace("{CppName}", cpp_name)
    Path("task.txt").write_text(task_content, encoding="utf-8")

    try:
        with output_path.open("w", encoding="utf-8") as out_file:
            result = subprocess.run(
                OPENCODE_CMD,
                stdout=out_file,
                stderr=subprocess.PIPE,
                text=True,
                check=False,
            )
    except FileNotFoundError:
        print("Ошибка: команда 'opencode' не найдена в PATH", file=sys.stderr)
        return 1

    if result.returncode != 0:
        print(f"OpenCode завершилась с кодом возврата {result.returncode}",
              file=sys.stderr)
        if result.stderr:
            print("Stderr от OpenCode:", file=sys.stderr)
            print(result.stderr, file=sys.stderr)
    return result.returncode


def main() -> int:
    args = parse_args()

    template_path = Path(args.template)
    try:
        template = template_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"Ошибка: файл {template_path} не найден", file=sys.stderr)
        return 1

    output_path = Path(args.output)

    # === Режим 1: --file (одна итерация) ===
    if args.file is not None:
        cpp_name = args.file
        print(f"Использовано имя файла из аргумента: {cpp_name!r}")
        rc = run_opencode(template, cpp_name, output_path)
        print(f"--- Финальное копирование relation-файлов (суффикс _0) ---")
        copy_and_clear_relations(0)
        return rc

    # === Режим 2: цикл по solution.json ===
    solution_path = Path(args.solution)
    try:
        with solution_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        print(f"Ошибка: файл {solution_path} не найден", file=sys.stderr)
        return 1
    except json.JSONDecodeError as e:
        print(f"Ошибка парсинга JSON: {e}", file=sys.stderr)
        return 1

    if not isinstance(data, list):
        print("Ошибка: solution.json должен содержать массив", file=sys.stderr)
        return 1

    start_index = args.index
    if start_index >= len(data):
        print(
            f"Ошибка: начальный индекс {start_index} вне диапазона "
            f"(в массиве {len(data)} элементов)",
            file=sys.stderr,
        )
        return 1

    print(f"Старт с индекса {start_index}; всего элементов: {len(data)}")

    batch_no = 0              # номер обработанной пачки
    last_counter = None       # последний обработанный индекс (для финального копирования)
    copied_in_last_batch = False
    exit_code = 0

    for idx in range(start_index, len(data), 8):
        batch_indices = list(range(idx, min(idx + 8, len(data))))
        batch_no += 1
        cpp_names = []

        for i in batch_indices:
            element = data[i]
            if not isinstance(element, dict):
                print(f"Предупреждение: элемент [{i}] не объект, пропуск",
                      file=sys.stderr)
                continue
            if "cpp" not in element:
                print(f"Предупреждение: элемент [{i}] без поля 'cpp', пропуск",
                      file=sys.stderr)
                continue
            cpp_value = element["cpp"]
            if not isinstance(cpp_value, str):
                print(f"Предупреждение: элемент [{i}].cpp не строка, пропуск",
                      file=sys.stderr)
                continue
            cpp_names.append(cpp_value)

        if not cpp_names:
            continue

        cpp_name = ",".join(cpp_names)
        counter = batch_indices[-1]
        last_counter = counter
        print(f"=== Пачка {batch_no} | индексы {batch_indices[0]}..{counter} | "
              f"файлов: {len(cpp_names)},  файлы: {cpp_name} ===")

        rc = run_opencode(template, cpp_name, output_path)
        if rc != 0:
            print(f"OpenCode вернула код {rc} в пачке {batch_no} "
                  f"(индексы {batch_indices[0]}..{counter})", file=sys.stderr)
            exit_code = rc
            # цикл не прерываем — продолжаем со следующей пачкой

        if any(i % COPY_EVERY == 0 for i in batch_indices):
            print(f"--- Копирование: один из индексов {batch_indices} "
                  f"кратен {COPY_EVERY} (суффикс _{counter}) ---")
            copy_and_clear_relations(counter)
            copied_in_last_batch = True
        else:
            copied_in_last_batch = False
        sleep(5)

    if batch_no == 0:
        print("Не обработано ни одного элемента solution.json", file=sys.stderr)
        return exit_code or 1

    # Финальное копирование, если в последней пачке не было индекса, кратного 15
    if not copied_in_last_batch and last_counter is not None:
        print(f"--- Финальное копирование relation-файлов "
              f"(суффикс _{last_counter}) ---")
        copy_and_clear_relations(last_counter)

    print(f"Готово. Обработано пачек: {batch_no}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())