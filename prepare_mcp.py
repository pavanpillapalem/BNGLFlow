#!/usr/bin/env python3
import sys
from pathlib import Path

DUMMY_SITE = "site"
SIM_NAMES = ("simulate_ode", "simulate_nf", "simulate_ssa", "simulate")
ACTION_NAMES = ("generate_network", "writexml") + SIM_NAMES


def split_comment(line):
    i = line.find("#")
    return (line, "") if i < 0 else (line[:i], line[i:])


def clean_line(line):
    return " ".join(split_comment(line)[0].strip().lower().split())


def find_block(lines, name):
    start = None

    for i, line in enumerate(lines):
        text = clean_line(line)

        if text == "begin " + name:
            start = i
        elif start is not None and text == "end " + name:
            return start, i

    return None


def call_name(line):
    code = split_comment(line)[0]
    i = code.find("(")

    return "" if i < 0 else code[:i].strip().lower()


def molecule_changes(lines):
    block = find_block(lines, "molecule types")
    changes = {}

    if block is None:
        return changes

    for line in lines[block[0] + 1:block[1]]:
        words = split_comment(line)[0].strip().split()

        if not words:
            continue

        item = words[0].rstrip(";")
        left = item.find("(")
        right = item.rfind(")")

        if left < 0 or right < 0:
            continue

        name = item[:left]
        sites = item[left + 1:right]
        numeric = {}

        for site in sites.split(","):
            site = site.strip()

            if site.isdigit():
                numeric[site] = "site" + site

        changes[name] = (not sites.strip(), numeric)

    return changes


def replace_sites(text, molecule, change):
    target = molecule + "("
    dummy, numeric = change
    position = 0

    while True:
        start = text.find(target, position)

        if start < 0:
            return text

        if start and (
            text[start - 1].isalnum()
            or text[start - 1] == "_"
        ):
            position = start + 1
            continue

        end = text.find(")", start + len(target))

        if end < 0:
            return text

        inside = text[start + len(target):end]

        if dummy and not inside.strip():
            inside = DUMMY_SITE
        else:
            parts = inside.split(",")

            for i, part in enumerate(parts):
                lead = part[:len(part) - len(part.lstrip())]
                value = part.lstrip()

                for old, new in numeric.items():
                    if (
                        value == old
                        or value.startswith(old + "!")
                        or value.startswith(old + "~")
                    ):
                        parts[i] = lead + new + value[len(old):]
                        break

            inside = ",".join(parts)

        text = text[:start] + target + inside + text[end:]
        position = start + len(target) + len(inside) + 1


def normalize_sites(lines):
    changes = molecule_changes(lines)
    result = []

    for line in lines:
        code, comment = split_comment(line)

        for molecule, change in changes.items():
            code = replace_sites(code, molecule, change)

        result.append(code + comment)

    return result


def read_parameters(lines):
    block = find_block(lines, "parameters")
    values = {}

    if block is None:
        return values

    for line in lines[block[0] + 1:block[1]]:
        parts = split_comment(line)[0].strip().split(None, 1)

        if len(parts) != 2:
            continue

        name, expression = parts

        try:
            values[name] = float(
                eval(
                    expression.lstrip("= "),
                    {"__builtins__": {}},
                    values,
                )
            )
        except (
            ValueError,
            TypeError,
            SyntaxError,
            NameError,
            ZeroDivisionError,
        ):
            pass

    return values


def fix_populations(lines):
    block = (
        find_block(lines, "seed species")
        or find_block(lines, "species")
    )

    if block is None:
        return lines

    values = read_parameters(lines)

    for i in range(block[0] + 1, block[1]):
        raw = lines[i]
        newline = "\n" if raw.endswith("\n") else ""
        body = raw[:-1] if newline else raw
        code, comment = split_comment(body)
        parts = code.strip().rsplit(None, 1)

        if len(parts) != 2:
            continue

        species, token = parts

        try:
            population = (
                values[token]
                if token in values
                else float(token)
            )
        except ValueError:
            continue

        if population < 0:
            raise ValueError(
                "Negative population for " + species
            )

        integer = int(population + 0.5)

        if abs(population - integer) > 1e-9:
            print(
                f"Warning: rounding {species} "
                f"from {population} to {integer}"
            )

        indent = code[:len(code) - len(code.lstrip())]
        spacer = " " if comment else ""

        lines[i] = (
            f"{indent}{species} {integer}"
            f"{spacer}{comment}{newline}"
        )

    return lines


def find_simulation(lines):
    for start, line in enumerate(lines):
        if call_name(line) not in SIM_NAMES:
            continue

        call = ""
        depth = 0

        for line in lines[start:]:
            code = split_comment(line)[0]
            call += code.strip() + " "
            depth += code.count("(") - code.count(")")

            if depth <= 0:
                return call.strip()

    return ""


def split_options(text):
    parts = []
    current = ""
    depth = 0

    for char in text:
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
            continue

        if char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1

        current += char

    if current.strip():
        parts.append(current.strip())

    return parts


def make_nf_simulation(call):
    if "{" not in call or "}" not in call:
        return (
            'simulate({method=>"nf", '
            "t_end=>100, n_steps=>20})"
        )

    options = call[
        call.find("{") + 1:call.rfind("}")
    ]

    kept = []

    for option in split_options(options):
        key = option.split("=>", 1)[0].strip().lower()

        if key not in ("method", "suffix"):
            kept.append(option)

    if not kept:
        kept = ["t_end=>100", "n_steps=>20"]

    return (
        "simulate({"
        + ", ".join(['method=>"nf"'] + kept)
        + "})"
    )


def remove_old_actions(lines):
    block = find_block(lines, "actions")

    if block:
        lines = (
            lines[:block[0]]
            + lines[block[1] + 1:]
        )

    result = []
    i = 0

    while i < len(lines):
        if call_name(lines[i]) not in ACTION_NAMES:
            result.append(lines[i])
            i += 1
            continue

        code = split_comment(lines[i])[0]
        depth = code.count("(") - code.count(")")
        i += 1

        while depth > 0 and i < len(lines):
            code = split_comment(lines[i])[0]
            depth += code.count("(") - code.count(")")
            i += 1

    return result


def insert_commands(lines, simulation):
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"

    return lines + [
        "\nwriteXML()\n",
        simulation + "\n",
    ]


def convert(input_file, force=False):
    source = Path(input_file).expanduser().resolve()

    if (
        not source.is_file()
        or source.suffix.lower() != ".bngl"
    ):
        raise ValueError(
            "Input must be a valid .bngl file: "
            + str(source)
        )

    output = source.with_name(
        source.stem + "_molclustpy.bngl"
    )

    if output.exists() and not force:
        raise FileExistsError(
            "Output exists; use --force: "
            + str(output)
        )

    lines = source.read_text(
        encoding="utf-8"
    ).splitlines(keepends=True)

    lines = normalize_sites(lines)
    lines = fix_populations(lines)

    simulation = make_nf_simulation(
        find_simulation(lines)
    )

    lines = remove_old_actions(lines)
    lines = insert_commands(lines, simulation)

    output.write_text(
        "".join(lines),
        encoding="utf-8",
    )

    return output


def main():
    args = sys.argv[1:]
    force = "--force" in args
    files = [x for x in args if x != "--force"]

    if len(files) != 1:
        print(
            "Usage: python prepare_mcp.py "
            "model.bngl [--force]"
        )
        return 1

    try:
        print("Wrote:", convert(files[0], force))
        return 0

    except (
        ValueError,
        OSError,
        UnicodeError,
    ) as error:
        print("Error:", error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
