import ast
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path


DUMMY_SITE = "site"
SIMULATE_NAMES = ("simulate", "simulate_ode", "simulate_ssa", "simulate_nf")
REMOVED_ACTIONS = (
    "generate_network",
    "simulate",
    "simulate_ode",
    "simulate_ssa",
    "simulate_nf",
    "writeXML",
)


def split_comment(line):
    ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
    raw = line[:-len(ending)] if ending else line
    code, marker, comment = raw.partition("#")
    return code, (marker + comment if marker else ""), ending


def block(lines, name):
    start = None
    opening = "begin " + name.lower()
    closing = "end " + name.lower()

    for index, line in enumerate(lines):
        code, _, _ = split_comment(line)
        clean = " ".join(code.strip().lower().rstrip(";").split())

        if clean == opening:
            start = index
        elif clean == closing and start is not None:
            return start, index

    return None


def decimal_number(value):
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None

    if not number.is_finite():
        return None

    return number


def integer_text(number, label):
    if number < 0 or number != number.to_integral_value():
        raise ValueError(f"{label} must be a nonnegative integer; got {number}")
    return str(int(number))


def expression_value(expression, parameters, resolving=None):
    """Safely evaluate arithmetic expressions containing known parameters."""
    resolving = set() if resolving is None else resolving
    tree = ast.parse(expression, mode="eval")

    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)

        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return Decimal(str(node.value))

        if isinstance(node, ast.Name):
            name = node.id
            if name in resolving:
                raise ValueError(f"circular parameter reference: {name}")
            if name not in parameters:
                raise ValueError(f"unknown parameter in population expression: {name}")
            return expression_value(
                parameters[name],
                parameters,
                resolving | {name},
            )

        if isinstance(node, ast.UnaryOp):
            value = evaluate(node.operand)
            if isinstance(node.op, ast.UAdd):
                return value
            if isinstance(node.op, ast.USub):
                return -value

        if isinstance(node, ast.BinOp):
            left = evaluate(node.left)
            right = evaluate(node.right)

            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Pow):
                return left ** int(right)

        raise ValueError("unsupported population expression: " + expression)

    return evaluate(tree)


def parameter_definitions(lines):
    found = block(lines, "parameters")
    if found is None:
        return {}, {}

    first, last = found
    expressions = {}
    indexes = {}

    for index in range(first + 1, last):
        code, _, _ = split_comment(lines[index])
        clean = code.strip()

        if not clean:
            continue

        clean = clean.replace("=", " ", 1) if "=" in clean else clean
        parts = clean.split(None, 1)

        if len(parts) == 2:
            name, expression = parts
            expressions[name] = expression.strip()
            indexes[name] = index

    return expressions, indexes


def replace_parameter_value(line, name, value):
    code, comment, ending = split_comment(line)
    indentation = code[:len(code) - len(code.lstrip())]
    separator = " = " if re.match(rf"^\s*{re.escape(name)}\s*=", code) else " "
    return f"{indentation}{name}{separator}{value}{comment}{ending}"


def declared_empty_molecules(lines):
    found = block(lines, "molecule types")
    if found is None:
        raise ValueError("molecule types block is missing")

    first, last = found
    pattern = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_]\w*)\s*\(\s*\)")
    names = set()

    for line in lines[first + 1:last]:
        code, _, _ = split_comment(line)
        names.update(match.group(1) for match in pattern.finditer(code))

    return names


def replace_empty_sites(lines, names):
    if not names:
        return

    patterns = {
        name: re.compile(
            rf"(?<![A-Za-z0-9_]){re.escape(name)}\s*\(\s*\)"
        )
        for name in names
    }

    for index, line in enumerate(lines):
        code, comment, ending = split_comment(line)

        for name, pattern in patterns.items():
            code = pattern.sub(f"{name}({DUMMY_SITE})", code)

        lines[index] = code + comment + ending


def fix_populations(lines):
    found = block(lines, "seed species") or block(lines, "species")
    if found is None:
        raise ValueError("seed species or species block is missing")

    parameters, parameter_indexes = parameter_definitions(lines)
    first, last = found
    used_parameters = set()

    for index in range(first + 1, last):
        code, comment, ending = split_comment(lines[index])
        words = code.split()

        if len(words) < 2:
            continue

        value = words[-1]
        direct = decimal_number(value)

        if direct is not None:
            fixed = integer_text(direct, "species population")
            if fixed != value:
                position = code.rfind(value)
                code = code[:position] + fixed + code[position + len(value):]
                lines[index] = code + comment + ending
            continue

        if value not in parameters:
            raise ValueError(
                f"species population is not numeric or a known parameter: {value}"
            )

        used_parameters.add(value)

    for name in used_parameters:
        try:
            resolved = expression_value(
                parameters[name],
                parameters,
                {name},
            )
        except (SyntaxError, ArithmeticError, ValueError) as error:
            raise ValueError(
                f"could not evaluate population parameter {name}: "
                f"{parameters[name]}"
            ) from error

        fixed = integer_text(resolved, f"population parameter {name}")
        index = parameter_indexes[name]
        lines[index] = replace_parameter_value(lines[index], name, fixed)


def top_level_split(text):
    items = []
    start = 0
    depth = 0
    quote = None
    escaped = False

    for index, char in enumerate(text):
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue

        if char in "'\"":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
        elif char == "," and depth == 0:
            items.append(text[start:index].strip())
            start = index + 1

    items.append(text[start:].strip())
    return [item for item in items if item]


def convert_simulate(call):
    match = re.match(
        r"\s*(simulate(?:_ode|_ssa|_nf)?)\s*\((.*)\)\s*;?\s*$",
        call,
        re.IGNORECASE | re.DOTALL,
    )
    if not match:
        raise ValueError("could not parse simulation action")

    inside = match.group(2).strip()

    if not (inside.startswith("{") and inside.endswith("}")):
        raise ValueError("simulation action must contain {...} options")

    options = top_level_split(inside[1:-1])
    kept = []

    for option in options:
        key, separator, _ = option.partition("=>")
        normalized = key.strip().lower()

        if separator and normalized in {"method", "suffix"}:
            continue

        kept.append(option.strip())

    kept.insert(0, 'method=>"nf"')
    return "simulate({" + ", ".join(kept) + "})"


def action_name(code):
    match = re.match(r"\s*([A-Za-z_]\w*)\s*\(", code)
    return match.group(1) if match else None


def remove_old_actions(lines):
    """Remove active legacy/action-block actions and return the simulation call."""
    simulate = None
    action_comments = []
    actions = block(lines, "actions")

    if actions is not None:
        first, last = actions
        body = lines[first + 1:last]
        scan_start, scan_end = first, last + 1

        for line in body:
            _, comment, _ = split_comment(line)
            if comment:
                action_comments.append(comment)
    else:
        scan_start, scan_end = 0, len(lines)

    remove_indexes = set()
    index = scan_start

    while index < scan_end:
        if index >= len(lines):
            break

        code, _, _ = split_comment(lines[index])
        name = action_name(code)

        if name not in REMOVED_ACTIONS:
            index += 1
            continue

        start = index
        text_parts = []
        depth = 0
        started = False

        while index < scan_end and index < len(lines):
            part, _, _ = split_comment(lines[index])
            text_parts.append(part.strip())

            for char in part:
                if char == "(":
                    depth += 1
                    started = True
                elif char == ")" and started:
                    depth -= 1

            remove_indexes.add(index)
            index += 1

            if started and depth == 0:
                break

        call = " ".join(text_parts).strip()

        if name in SIMULATE_NAMES:
            simulate = convert_simulate(call)

    if actions is not None:
        first, last = actions
        del lines[first:last + 1]
    else:
        lines[:] = [
            line for idx, line in enumerate(lines)
            if idx not in remove_indexes
        ]

    if simulate is None:
        raise ValueError("active simulation action is missing")

    return simulate, action_comments


def insert_actions(lines, simulate, comments):
    new_lines = ["begin actions\n"]

    for comment in comments:
        new_lines.append("  " + comment.rstrip() + "\n")

    new_lines.extend([
        "  writeXML()\n",
        "  " + simulate + "\n",
        "end actions\n",
    ])

    model = block(lines, "model")

    if model is None:
        if lines and lines[-1].strip():
            lines.append("\n")
        lines.extend(new_lines)
        return

    _, model_end = model
    lines[model_end:model_end] = new_lines


def convert(input_file, force=False):
    source = Path(input_file).expanduser().resolve()

    if not source.is_file():
        raise ValueError(f"file not found: {source}")

    if source.suffix.lower() != ".bngl":
        raise ValueError("input file must end in .bngl")

    if source.stem.endswith("_molclustpy"):
        raise ValueError("file already appears converted")

    output = source.with_name(source.stem + "_molclustpy.bngl")

    if output.exists() and not force:
        raise ValueError(
            f"{output.name} already exists; use --force to replace it"
        )

    lines = source.read_text(encoding="utf-8").splitlines(keepends=True)

    empty_names = declared_empty_molecules(lines)
    replace_empty_sites(lines, empty_names)
    fix_populations(lines)
    simulate, comments = remove_old_actions(lines)
    insert_actions(lines, simulate, comments)

    output.write_text(
        "".join(lines).rstrip() + "\n",
        encoding="utf-8",
    )

    return output


def main():
    force = any(item in ("--force", "-f") for item in sys.argv[1:])
    arguments = [
        item for item in sys.argv[1:]
        if item not in ("--force", "-f")
    ]

    if len(arguments) != 1:
        print("Usage: python prepare_mcp.py model.bngl [--force]")
        return 1

    try:
        print("Created:", convert(arguments[0], force))
    except (ValueError, OSError, UnicodeError) as error:
        print("ERROR:", error, file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
