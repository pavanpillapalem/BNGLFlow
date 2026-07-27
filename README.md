# BNGLForge

BNGLForge prepares BioNetGen Language (`.bngl`) models for MolClustPy and creates model-specific Jupyter notebooks.

## Files

- `prepare_mcp.py` — converts one BNGL model
- `metadata_compatibility.py` — finds and converts compatible models inside a folder
- `notebook_generator.py` — creates a MolClustPy notebook for a converted model
- `molclustpy_template.ipynb` — template used to create each notebook

## Requirements

- Python 3.10 or newer
- MolClustPy
- BioNetGen and NFsim

Run generated notebooks inside the Python environment where MolClustPy is installed.

On Windows, replace `python3` with `py`.

---

## Convert one model

Run:

```bash
python3 prepare_mcp.py <model>.bngl
```

Example:

```bash
python3 prepare_mcp.py Published/McMillan2021/McMillan_2021.bngl
```

The original model is not changed.

The converted model is saved beside the original file:

```text
<model>_molclustpy.bngl
```

Example output:

```text
Published/McMillan2021/McMillan_2021_molclustpy.bngl
```

### What the converter changes

The converter:

- adds `writeXML()`
- changes the simulation method to NFsim
- keeps the original `t_end` and `n_steps` when available
- removes old simulation actions
- removes `generate_network(...)`
- supports actions inside or outside an `actions` block
- converts empty molecule types such as `A()` to `A(site)`
- converts seed-species populations to whole numbers
- places the new actions block at the end of the model

When a population is not already a whole number, the converter rounds it and prints a warning.

### Existing output files

The converter does not overwrite an existing converted model by default.

Overwriting files is not recommended because it can replace a previously tested model. Delete or rename the old converted file before running the converter again.

---

## Convert models using metadata

Use `metadata_compatibility.py` to search a folder and its subfolders for compatible models.

### MolClustPy-compatible models

```bash
python3 metadata_compatibility.py <root-folder> -molclustpy
```

Example:

```bash
python3 metadata_compatibility.py Published -molclustpy
```

### NFsim-compatible models

```bash
python3 metadata_compatibility.py <root-folder> -nfsim
```

Example:

```bash
python3 metadata_compatibility.py Published -nfsim
```

Only one compatibility option can be used at a time.

The script:

1. searches the selected folder and its subfolders
2. reads each model's compatibility metadata
3. finds the source `.bngl` file in the same model folder
4. runs `prepare_mcp.py`
5. creates a `_molclustpy.bngl` file beside the source model
6. prints the number of models created and failed

Existing converted models are not overwritten by default.

---

## Generate a MolClustPy notebook

The notebook generator takes:

```text
<model>_molclustpy.bngl
```

and creates:

```text
<model>_molclustpy.ipynb
```

Run:

```bash
python3 notebook_generator.py <model>_molclustpy.bngl
```

Example:

```bash
python3 notebook_generator.py \
Published/McMillan2021/McMillan_2021_molclustpy.bngl
```

The notebook is saved beside the converted BNGL model.

Example output:

```text
Published/McMillan2021/McMillan_2021_molclustpy.ipynb
```

### Set the number of simulation runs

The default number of runs can be changed with:

```bash
python3 notebook_generator.py \
<model>_molclustpy.bngl \
--num-runs 20
```

### Notebook template

The template must be named:

```text
molclustpy_template.ipynb
```

It must be in the same folder as:

```text
notebook_generator.py
```

The generator keeps the template structure and changes only model-specific values, including:

- BNGL filename
- simulation end time
- number of simulation steps
- number of simulation runs
- observable indexes
- molecule-count settings
- cluster-size range
- bond-count plot settings

Existing notebooks are not overwritten by default. Overwriting is not recommended because it can replace notebook changes or completed results.

---

## Complete workflow

### Step 1: Convert the BNGL model

```bash
python3 prepare_mcp.py <model>.bngl
```

### Step 2: Generate the notebook

```bash
python3 notebook_generator.py <model>_molclustpy.bngl
```

### Step 3: Run the notebook

Open the generated `.ipynb` file in the MolClustPy environment and run all cells.

---

## McMillan2021 example

Convert the model:

```bash
python3 prepare_mcp.py \
Published/McMillan2021/McMillan_2021.bngl
```

Generate its notebook:

```bash
python3 notebook_generator.py \
Published/McMillan2021/McMillan_2021_molclustpy.bngl
```

Open:

```text
Published/McMillan2021/McMillan_2021_molclustpy.ipynb
```

Then run all notebook cells inside the MolClustPy environment.

---

## Output workflow

```text
Original BNGL model
        |
        | prepare_mcp.py
        v
Converted MolClustPy BNGL model
        |
        | notebook_generator.py
        v
Model-specific Jupyter notebook
        |
        | Run all cells
        v
NFsim results and MolClustPy plots
```
