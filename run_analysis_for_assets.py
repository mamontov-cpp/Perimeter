#!/usr/bin/env python3
"""
Пайплайн для анализа ассетов: (files_to_analyze.txt или --file) -> task.txt -> opencode -> output.txt

Два режима работы:
    1. python run_analysis_for_assets.py [START_INDEX]
       # цикл по Scripts/files_to_analyze.txt с индекса START_INDEX
    2. python run_analysis_for_assets.py --file myfile.cppi
       # напрямую, без чтения files_to_analyze.txt

Цикл по files_to_analyze.txt:
    - Идёт от START_INDEX (по умолчанию 0) до конца файла чанками по 100 строк.
    - На каждой итерации: пишет task.txt, запускает opencode, пишет output.txt,
      печатает номер чанка, диапазон индексов и количество файлов в нём.
    - По завершении каждого чанка копирует
      dump_relations.json, description.json, inferred_relations.json
      в results/ с суффиксом _{counter} и очищает оригиналы (пишет []).
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from time import sleep

RELATION_FILES = ("dump_relations.json", "description.json", "inferred_relations.json")
RESULTS_DIR = "results"
CHUNK_SIZE = 100

OPENCODE_CMD = [
    "D:\\SDKs\\npm-global\\node_modules\\@opencode\\cli\\bin\\opencode.exe",
    "run",
    "--auto",
    "--model", "local-strata/qwen-3.8-flash-next-strata#high",
    "Read the task.txt and perform the task description from it",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Извлечение данных по ассетам и запуск OpenCode."
    )
    parser.add_argument(
        "index",
        type=int,
        nargs="?",
        default=0,
        help="Начальный индекс (стартовый счётчик) в files_to_analyze.txt. "
             "По умолчанию: 0",
    )
    parser.add_argument(
        "--file",
        metavar="FILENAME",
        help="Имя файла напрямую (если указано, files_to_analyze.txt не читается)",
    )
    parser.add_argument(
        "--input",
        default="Scripts/files_to_analyze.txt",
        metavar="FILE",
        help="Путь к файлу со списком файлов (по умолчанию: Scripts/files_to_analyze.txt)",
    )
    parser.add_argument(
        "--template",
        default="docs/task_template_for_assets.txt",
        metavar="FILE",
        help="Путь к шаблону task_template_for_assets.txt (по умолчанию: docs/task_template_for_assets.txt)",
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


def run_opencode(template: str, file_names: str, output_path: Path) -> int:
    """Пишет task.txt, запускает OpenCode, пишет output.txt. Возвращает код возврата."""
    task_content = template.replace("{CppName}", file_names)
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
        file_names = args.file
        print(f"Использовано имя файла из аргумента: {file_names!r}")
        rc = run_opencode(template, file_names, output_path)
        print(f"--- Финальное копирование relation-файлов (суффикс _0) ---")
        copy_and_clear_relations(0)
        return rc

    # === Режим 2: цикл по files_to_analyze.txt ===
    input_path = Path(args.input)
    try:
        lines = input_path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        print(f"Ошибка: файл {input_path} не найден", file=sys.stderr)
        return 1

    # Индексируем все непустые строки
    indexed_files = [(i, line.strip()) for i, line in enumerate(lines) if line.strip()]

    start_index = args.index
    if start_index >= len(indexed_files):
        print(
            f"Ошибка: начальный индекс {start_index} вне диапазона "
            f"(в файле {len(indexed_files)} непустых строк)",
            file=sys.stderr,
        )
        return 1

    print(f"Старт с индекса {start_index}; всего непустых строк: {len(indexed_files)}")

    chunk_no = 0
    last_counter = None
    exit_code = 0

    for chunk_start in range(start_index, len(indexed_files), CHUNK_SIZE):
        chunk_items = indexed_files[chunk_start:chunk_start + CHUNK_SIZE]
        chunk_no += 1
        batch_indices = [i for i, _ in chunk_items]
        file_names_list = [name for _, name in chunk_items]

        file_names = "\n".join(file_names_list)
        counter = batch_indices[-1]
        last_counter = counter
        print(f"=== Чанк {chunk_no} | индексы {batch_indices[0]}..{counter} | "
              f"файлов: {len(file_names_list)} ===")

        rc = run_opencode(template, file_names, output_path)
        if rc != 0:
            print(f"OpenCode вернула код {rc} в чанке {chunk_no} "
                  f"(индексы {batch_indices[0]}..{counter})", file=sys.stderr)
            exit_code = rc

        print(f"--- Копирование по завершении чанка {chunk_no} "
              f"(суффикс _{counter}) ---")
        copy_and_clear_relations(counter)
        sleep(5)

    if chunk_no == 0:
        print("Не обработано ни одного элемента files_to_analyze.txt", file=sys.stderr)
        return exit_code or 1

    print(f"Готово. Обработано чанков: {chunk_no}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
