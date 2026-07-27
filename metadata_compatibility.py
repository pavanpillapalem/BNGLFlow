import sys
from pathlib import Path

from prepare_mcp import convert


def read_flag(metadata, flag):
    """Returns True or False for a compatibility flag."""
    for line in metadata.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()

        if ":" not in line:
            continue

        key, value = line.split(":", 1)

        if key.strip().lower() == flag.lower():
            return value.strip().strip("'\"").lower() == "true"

    return False


def find_model(folder):
    """Finds the single original BNGL model in the folder."""
    models = [
        model
        for model in folder.glob("*.bngl")
        if not model.stem.endswith("_molclustpy")
    ]

    if len(models) == 0:
        raise ValueError("No source BNGL file found.")

    if len(models) > 1:
        raise ValueError("More than one source BNGL file found.")

    return models[0]


def main():
    arguments = sys.argv[1:]
    force = "--force" in arguments

    options = [
        argument
        for argument in arguments
        if argument != "--force"
    ]

    if len(options) != 2:
        print(
            "Usage: python metadata_compatibility.py "
            "<folder> (-molclustpy | -nfsim) [--force]"
        )
        return 1

    folder = Path(options[0]).expanduser().resolve()
    selected_flag = options[1].lower()

    if selected_flag == "-molclustpy":
        metadata_flag = "molclustpy_compatible"
    elif selected_flag == "-nfsim":
        metadata_flag = "nfsim_compatible"
    else:
        print("Use exactly one flag: -molclustpy or -nfsim")
        return 1

    if not folder.is_dir():
        print("Folder not found:", folder)
        return 1

    metadata = folder / "metadata.yaml"

    if not metadata.is_file():
        print("metadata.yaml not found in:", folder)
        return 1

    compatible = read_flag(metadata, metadata_flag)

    print(f"{metadata_flag}: {compatible}")

    if not compatible:
        return 0

    try:
        model = find_model(folder)
    except ValueError as error:
        print("Error:", error)
        return 1

    answer = input(
        f"Run prepare_mcp.py on {model.name}? [y/N]: "
    ).strip().lower()

    if answer not in ("y", "yes"):
        print("Cancelled.")
        return 0

    try:
        output = convert(model, force=force)
        print("Created:", output)
        return 0

    except (ValueError, OSError, UnicodeError) as error:
        print("Conversion failed:", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
