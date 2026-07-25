import sys
from pathlib import Path


def code(line):
    return line.split("#", 1)[0].strip()


def find_block(lines, name):
    start = None
    for index, line in enumerate(lines):
        text = code(line).lower()
        if text == "begin " + name:
            start = index
        if text == "end " + name and start is not None:
            return start, index
    raise ValueError(name + " block is missing")


def integer(value, label, line_number):
    try:
        number = float(value)
    except ValueError:
        return None
    if number < 0 or not number.is_integer():
        raise ValueError(f"line {line_number}: {label} '{value}' must be an integer")
    return str(int(number))


def fix_sites(lines):
    molecule_start, molecule_end = find_block(lines, "molecule types")
    model_start, model_end = find_block(lines, "model")
    names = []

    for line in lines[molecule_start + 1:molecule_end]:
        first_word = code(line).split()
        if first_word and first_word[0].endswith("()"):
            names.append(first_word[0][:-2])

    for index in range(model_start, model_end):
        for name in names:
            lines[index] = lines[index].replace(name + "()", name + "(site)")


def fix_populations(lines):
    try:
        species_start, species_end = find_block(lines, "seed species")
    except ValueError:
        species_start, species_end = find_block(lines, "species")

    parameter_names = set()
    for index in range(species_start + 1, species_end):
        words = code(lines[index]).split()
        if len(words) < 2:
            continue
        value = words[-1]
        fixed = integer(value, "species population", index + 1)
        if fixed is None:
            parameter_names.add(value)
        elif fixed != value:
            lines[index] = lines[index].replace(value, fixed, 1)

    if not parameter_names:
        return

    parameter_start, parameter_end = find_block(lines, "parameters")
    found = set()
    for index in range(parameter_start + 1, parameter_end):
        words = code(lines[index]).replace("=", " ").split()
        if len(words) < 2 or words[0] not in parameter_names:
            continue
        name, value = words[0], words[1]
        found.add(name)
        fixed = integer(value, "population parameter " + name, index + 1)
        if fixed is None:
            raise ValueError(name + " is not a number")
        if fixed != value:
            lines[index] = lines[index].replace(value, fixed, 1)

    missing = parameter_names - found
    if missing:
        raise ValueError("population parameter not found: " + ", ".join(sorted(missing)))


def use_nf(simulate):
    opening = simulate.find("{")
    closing = simulate.rfind("}")
    if opening < 0 or closing < opening:
        raise ValueError("simulate needs an options block")

    options = []
    for option in simulate[opening + 1:closing].split(","):
        name = option.split("=>", 1)[0].strip().lower()
        if name != "method":
            options.append(option.strip())
    options.insert(0, 'method=>"nf"')
    return simulate[:opening + 1] + ", ".join(options) + simulate[closing:]


def fix_actions(lines):
    _, model_end = find_block(lines, "model")
    simulate = None
    for line in lines[model_end + 1:]:
        if code(line).lower().startswith("simulate"):
            simulate = use_nf(code(line))
            break

    del lines[model_end + 1:]
    lines.extend(["\n", "begin actions\n", "  writeXML()\n"])
    if simulate:
        lines.append("  " + simulate + "\n")
    lines.append("end actions\n")


def convert(input_file, force=False):
    source = Path(input_file).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".bngl":
        raise ValueError("input must be an existing .bngl file")

    output = source.with_name(source.stem + "_molclustpy.bngl")
    if output.exists() and not force:
        raise ValueError(output.name + " exists; use --force")

    lines = source.read_text(encoding="utf-8").splitlines(keepends=True)
    fix_sites(lines)
    fix_populations(lines)
    fix_actions(lines)
    output.write_text("".join(lines).rstrip() + "\n", encoding="utf-8")
    return output


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python prepare_molclustpy.py name.bngl [--force]")
        raise SystemExit(1)
    try:
        force = "--force" in sys.argv or "-f" in sys.argv
        print("Created:", convert(sys.argv[1], force))
    except (ValueError, OSError, UnicodeError) as error:
        print("ERROR:", error, file=sys.stderr)
        raise SystemExit(1)
