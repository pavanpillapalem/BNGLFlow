import argparse
import json
import math
import sys
from pathlib import Path



TEMPLATES = ("molclustpy_template.ipynb", "tutorial.ipynb")
LOCKED = {"b454128b", "9d261fbb", "a5ba8e8b"}


def read_blocks(path):
    blocks = {}
    current = None

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        lower = line.lower()

        if lower.startswith("begin "):
            current = lower[6:].strip()
            blocks[current] = []
        elif current and lower == "end " + current:
            current = None
        elif current and line:
            blocks[current].append(line)

    return blocks


def require(blocks, name):
    if name not in blocks:
        raise ValueError(name + " block is missing")
    return blocks[name]


def read_action_lines(path, blocks):
    if "actions" in blocks:
        return blocks["actions"]

    actions = []
    collecting = False
    depth = 0

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        lower = line.lower()

        if not collecting and lower.startswith("simulate"):
            collecting = True

        if collecting:
            actions.append(line)
            depth += line.count("(") - line.count(")")

            if depth <= 0:
                break

    return actions


def read_simulation(actions):
    text = " ".join(actions)
    start = text.lower().find("simulate")
    opening = text.find("(", start)

    if start == -1 or opening == -1:
        raise ValueError("simulate(...) action is missing")

    depth = 0
    closing = -1

    for index in range(opening, len(text)):
        if text[index] == "(":
            depth += 1
        elif text[index] == ")":
            depth -= 1

            if depth == 0:
                closing = index
                break

    if closing == -1:
        raise ValueError("simulate(...) closing parenthesis is missing")

    call = text[opening + 1:closing].strip()
    if not call.startswith("{") or not call.endswith("}"):
        raise ValueError("simulate(...) must contain options")

    options = {}

    for item in call[1:-1].split(","):
        key, separator, value = item.partition("=>")

        if separator:
            options[key.strip().lower()] = value.strip().strip("'\"")

    if options.get("method", "").lower() != "nf":
        raise ValueError('simulate method must be "nf"')

    try:
        t_start = float(options.get("t_start", "0"))
        t_end = float(options["t_end"])
        steps = float(options["n_steps"])
    except (KeyError, ValueError) as error:
        raise ValueError(
            "simulate needs numeric t_end and n_steps"
        ) from error

    if not math.isfinite(t_start) or t_start < 0:
        raise ValueError("t_start must be nonnegative")

    if not math.isfinite(t_end) or t_end <= t_start:
        raise ValueError("t_end must be greater than t_start")

    if not steps.is_integer() or steps <= 0:
        raise ValueError("n_steps must be a positive integer")

    return t_start, t_end, int(steps)


def read_molecules(lines):
    names = []
    binding_types = set()

    for line in lines:
        opening = line.find("(")
        closing = line.rfind(")")

        if opening == -1 or closing == -1:
            raise ValueError("invalid molecule type: " + line)

        name = line[:opening].split()[-1]
        sites = line[opening + 1:closing].split(",")

        names.append(name)

        if any(site.strip() and "~" not in site for site in sites):
            binding_types.add(name)

    return names, binding_types


def resolve_number(value, parameters):
    """Returns a number, or None when a symbolic value cannot be resolved."""
    try:
        return float(value)
    except ValueError:
        return parameters.get(value)

def read_parameter_values(lines):
    expressions = []

    for line in lines:
        parts = line.split(None, 1)

        if len(parts) == 2:
            name, expression = parts
            expressions.append(
                (name, expression.lstrip("= ").replace("^", "**"))
            )

    values = {}
    remaining = expressions

    for _ in range(len(expressions) + 1):
        unresolved = []

        for name, expression in remaining:
            try:
                values[name] = float(
                    eval(
                        expression,
                        {"__builtins__": {}, "math": math},
                        values,
                    )
                )
            except (
                NameError,
                ValueError,
                TypeError,
                SyntaxError,
                ZeroDivisionError,
            ):
                unresolved.append((name, expression))

        if len(unresolved) == len(remaining):
            break

        remaining = unresolved

    return values


def names_in_species(pattern):
    names = []

    for molecule in pattern.split("."):
        name = molecule.split("(", 1)[0]
        name = name.rsplit(":", 1)[-1].lstrip("$")

        if name:
            names.append(name)

    return names


def read_counts(blocks, molecule_names):
    parameter_lines = require(blocks, "parameters")
    parameters = read_parameter_values(parameter_lines)

    species_lines = blocks.get("seed species") or blocks.get("species")

    if species_lines is None:
        raise ValueError("seed species block is missing")

    totals = {name: 0.0 for name in molecule_names}
    seed_order = []
    simple_order = True
    unresolved = False

    for line in species_lines:
        words = line.split()

        if len(words) < 2:
            continue

        population = resolve_number(words[-1], parameters)
        species_names = names_in_species("".join(words[:-1]))

        if population is None:
            print(
                "Warning: population "
                + words[-1]
                + " could not be resolved; "
                + "the notebook will use MolClustPy counts."
            )
            unresolved = True
            continue

        for name in species_names:
            if name in totals:
                totals[name] += population

        if len(species_names) == 1:
            seed_order.append(species_names[0])
        else:
            simple_order = False

    counts = []

    for name in molecule_names:
        value = totals[name]

        if not value.is_integer():
            unresolved = True

        counts.append(int(round(value)))

    if unresolved:
        return counts, False

    needs_fix = not simple_order or seed_order != molecule_names
    return counts, needs_fix

def has_bond(text, name):
    token = name + "("
    position = 0

    while True:
        position = text.find(token, position)

        if position == -1:
            return False

        closing = text.find(")", position)
        before = text[position - 1:position]

        if closing == -1:
            return False

        correct_name = position == 0 or not (
            before.isalnum() or before == "_"
        )

        if correct_name and "!" in text[position:closing]:
            return True

        position = closing + 1


def remove_top_contact(notebook):
    """Removes contact information from the top of the template notebook."""
    kept = []

    for index, cell in enumerate(notebook["cells"]):
        source = get_source(cell).lower()

        is_contact = (
            index < 6
            and cell.get("cell_type") == "markdown"
            and (
                "contact" in source
                or "e-mail" in source
                or "email:" in source
            )
        )

        if not is_contact:
            kept.append(cell)

    notebook["cells"] = kept


def get_cell(notebook, cell_id):
    for cell in notebook["cells"]:
        if cell.get("id") == cell_id:
            return cell

    raise ValueError("template cell is missing: " + cell_id)


def get_source(cell):
    source = cell.get("source", "")

    if isinstance(source, list):
        return "".join(source)

    return source


def set_source(cell, text):
    cell["source"] = text.splitlines(keepends=True)


def replace_line(text, prefix, replacement):
    lines = text.splitlines()

    for index, line in enumerate(lines):
        if line.strip().startswith(prefix):
            lines[index] = replacement
            return "\n".join(lines)

    raise ValueError("template line is missing: " + prefix)


def number_text(value):
    if value.is_integer():
        return str(int(value))

    return str(value)


def customize(notebook, model, info, num_runs):
    imports = get_cell(notebook, "b454128b")

    if "from pathlib import Path" not in get_source(imports):
        set_source(
            imports,
            "from pathlib import Path\n" + get_source(imports),
        )

    title = get_cell(notebook, "9817d712")

    set_source(
        title,
        f"# Model: `{model.name}`\n",
    )

    simulation = get_cell(notebook, "9d261fbb")

    path_code = (
        f"bng_file = {str(model)!r}\n"
        'print("Using BNGL file:", bng_file)'
    )

    text = replace_line(
        get_source(simulation),
        "bng_file =",
        path_code,
    )

    simulation_line = (
        "simObj = BNG_multiTrials("
        f"bng_file, t_end={number_text(info['t_end'])}, "
        f"steps={info['steps']}, numRuns={num_runs})"
    )

    text = replace_line(
        text,
        "simObj = BNG_multiTrials",
        simulation_line,
    )

    set_source(simulation, text)

    if info["needs_count_fix"]:
        analysis = get_cell(notebook, "a5ba8e8b")

        text = replace_line(
            get_source(analysis),
            "molecules, numSite, counts, _ =",
            "molecules, numSite, _, _ = simObj.getMolecules()",
        )

        count_line = (
            f"counts = {info['counts']!r}  "
            f"# molecule order: {info['molecules']!r}"
        )

        text = text.replace(
            "molecules, numSite, _, _ = simObj.getMolecules()",
            "molecules, numSite, _, _ = simObj.getMolecules()\n"
            + count_line,
        )

        set_source(analysis, text)

    indexes = list(range(1, len(info["observables"]) + 1))

    observable_cell = get_cell(notebook, "0ff3fea6")
    lines = get_source(observable_cell).splitlines()

    calls = [
        index
        for index, line in enumerate(lines)
        if line.strip().startswith("plotTimeCourse")
    ]

    lines[calls[0]] = (
        f"plotTimeCourse(outpath, obsList={indexes[:3]!r})"
    )

    if indexes[3:]:
        lines[calls[1]] = (
            f"plotTimeCourse(outpath, obsList={indexes[3:]!r})"
        )
    else:
        lines[calls[1]] = (
            "# No additional observable indexes for this model"
        )

    set_source(observable_cell, "\n".join(lines))

    if info["bond_choices"]:
        size_range = [1, 2]
    else:
        size_range = [1]

    cluster = get_cell(notebook, "33eca493")

    text = replace_line(
        get_source(cluster),
        "plotClusterDist(outpath, sizeRange=",
        f"plotClusterDist(outpath, sizeRange={size_range!r})",
    )

    set_source(cluster, text)

    bond_cell = get_cell(notebook, "d3734e73")

    if info["bond_choices"]:
        molecule = info["bond_choices"][0]

        bond_line = (
            f"plotBondCounts(outpath, molecules={[molecule]!r})"
        )
    else:
        bond_line = (
            "# Bond count plot unavailable: this model forms no bonds"
        )

    text = replace_line(
        get_source(bond_cell),
        "plotBondCounts(outpath, molecules=",
        bond_line,
    )

    set_source(bond_cell, text)

    for cell in notebook["cells"]:
        metadata = cell.setdefault("metadata", {})
        metadata["editable"] = False
        metadata["deletable"] = False

        if cell.get("cell_type") == "code":
            cell["execution_count"] = None
            cell["outputs"] = []
            metadata["collapsed"] = False
            metadata.setdefault("jupyter", {})[
                "source_hidden"
            ] = False

    notebook["metadata"]["bngl_model"] = model.name
    notebook["metadata"]["bngl_t_start"] = info["t_start"]


def inspect_model(model):
    blocks = read_blocks(model)

    t_start, t_end, steps = read_simulation(
        read_action_lines(model, blocks)
    )

    observables = [
        line.split()[1]
        for line in require(blocks, "observables")
        if len(line.split()) >= 3
    ]

    molecules, binding_types = read_molecules(
        require(blocks, "molecule types")
    )

    counts, needs_fix = read_counts(
        blocks,
        molecules,
    )

    bond_text = " ".join(
        blocks.get("reaction rules", [])
        + blocks.get("seed species", [])
        + blocks.get("species", [])
    )

    bond_choices = [
        name
        for name in molecules
        if name in binding_types and has_bond(bond_text, name)
    ]

    return {
        "t_start": t_start,
        "t_end": t_end,
        "steps": steps,
        "observables": observables,
        "molecules": molecules,
        "counts": counts,
        "needs_count_fix": needs_fix,
        "bond_choices": bond_choices,
    }


def find_template():
    folder = Path(__file__).resolve().parent

    for name in TEMPLATES:
        template = folder / name

        if template.is_file():
            return template

    expected = " or ".join(TEMPLATES)
    raise ValueError(
        expected + " must be in the same folder as " + Path(__file__).name
    )


def generate(input_file, num_runs=10, force=False):
    model = Path(input_file).expanduser().resolve()

    if not model.is_file():
        raise ValueError("input file does not exist: " + str(model))

    if not model.name.lower().endswith("_molclustpy.bngl"):
        raise ValueError(
            "input file must end in _molclustpy.bngl"
        )

    output = model.with_suffix(".ipynb")

    if output.exists() and not force:
        raise ValueError(output.name + " exists; use --force")

    template = find_template()
    notebook = json.loads(template.read_text(encoding="utf-8"))

    customize(
        notebook,
        model,
        inspect_model(model),
        num_runs,
    )

    output.write_text(
        json.dumps(notebook, indent=1) + "\n",
        encoding="utf-8",
    )

    return output

def positive_integer(value):
    number = int(value)

    if number <= 0:
        raise argparse.ArgumentTypeError(
            "must be greater than zero"
        )

    return number


def main():
    parser = argparse.ArgumentParser(
        description="Create a MolClustPy notebook from an MCP-ready BNGL model."
    )

    parser.add_argument("input_file", help="Path to a _molclustpy.bngl model")
    parser.add_argument(
        "--num-runs",
        type=positive_integer,
        default=10,
    )
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
    )

    arguments = parser.parse_args()

    try:
        output = generate(
            arguments.input_file,
            arguments.num_runs,
            arguments.force,
        )

        print("Created:", output)

    except (ValueError, OSError, UnicodeError) as error:
        print("ERROR:", error, file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
