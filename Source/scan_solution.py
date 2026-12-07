import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path


DEBUG_X64_CONDITION = "'$(Configuration)|$(Platform)'=='Debug|x64'"
OUTPUT_FILE = Path("solution.json")


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def first_descendant(element: ET.Element, name: str) -> ET.Element | None:
    return next((child for child in element.iter() if local_name(child.tag) == name), None)


def split_flags(text: str | None, prefix: str) -> list[str]:
    if not text:
        return []
    return [f"{prefix}{part.strip()}" for part in text.split(";") if part.strip()]


def scan_project(project_file: Path) -> list[dict]:
    project = ET.parse(project_file).getroot()
    debug_group = next(
        (
            element
            for element in project.iter()
            if local_name(element.tag) == "ItemDefinitionGroup"
            and element.get("Condition") == DEBUG_X64_CONDITION
        ),
        None,
    )

    includes_element = (
        first_descendant(debug_group, "AdditionalIncludeDirectories")
        if debug_group is not None
        else None
    )
    defines_element = (
        first_descendant(debug_group, "PreprocessorDefinitions")
        if debug_group is not None
        else None
    )
    raw_includes = split_flags(includes_element.text if includes_element is not None else None, "")
    includes = ["-I", "D:\\Projects\\Perimeter\\vcpkg_installed\\x64-windows\\include\\SDL2"]
    for raw_include in raw_includes:
        includes.append("-I")
        includes.append(raw_include)
    defines = split_flags(defines_element.text if defines_element is not None else None, "-D")

    records = []
    for element in project.iter():
        if local_name(element.tag) != "ClCompile":
            continue
        cpp = element.get("Include")
        if not cpp or Path(cpp).suffix.lower() != ".cpp":
            continue

        record = {"cpp": cpp, "includes": includes.copy(), "defines": defines.copy(), "project": str(project_file)}
        header = Path(cpp).with_suffix(".h")
        header_on_disk = header if header.is_absolute() else project_file.parent / header
        if header_on_disk.is_file():
            record["header"] = str(header)
        records.append(record)

    return records


def scan_solution(root: Path) -> list[dict]:
    records = []
    for project_file in sorted(root.rglob("*.vcxproj")):
        if not ("_deps" in str(project_file)) and not ("CompilerIdCXX" in str(project_file)):
            records.extend(scan_project(project_file))
    return records


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract Debug|x64 C++ compiler inputs from Visual Studio projects."
    )
    parser.add_argument("path", type=Path, help="Directory scanned recursively for .vcxproj files")
    args = parser.parse_args()

    root = args.path.resolve()
    if not root.is_dir():
        parser.error(f"directory does not exist: {root}")

    records = scan_solution(root)
    OUTPUT_FILE.write_text(json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(records)} entries to {OUTPUT_FILE.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
