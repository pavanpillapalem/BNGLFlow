```

with:

```bash
python3 metadata_compatibility.py <root-folder> -nfsim
```

Overwrite existing converted files:

```bash
python3 metadata_compatibility.py \
  <root-folder> -molclustpy --force
```

Only one compatibility flag may be used at a time. The script prints the
number of files created and the number that failed.

### RuleHub example

```bash
python3 metadata_compatibility.py \
  RuleHub/Published/Mitra2019/04-egfrnf -nfsim
```

## Project 3: Generate a MolClustPy notebook

Project 3 takes:

```text
<model>_molclustpy.bngl
```

and creates:

```text
<model>_molclustpy.ipynb
```

The notebook is saved beside the BNGL model.

### macOS/Linux

```bash
python3 project3.py <model>_molclustpy.bngl
```

### Windows

```powershell
py project3.py <model>_molclustpy.bngl
```

Set the number of NFsim trials:

```bash
python3 project3.py \
  <model>_molclustpy.bngl --num-runs 20
```

Overwrite an existing notebook:

```bash
python3 project3.py \
  <model>_molclustpy.bngl --force
```

The generated notebook keeps the structure of the original MolClustPy
template and updates only model-specific values:

- adds the BNGL filename at the top
- finds the BNGL file beside the notebook or searches the home folder
- sets `t_end`, `n_steps`, and the number of trials
- changes observable indexes to match the model
- fixes the molecule-count list only when it does not match the molecule
  type list
- changes the cluster-size range
- selects a molecule that forms bonds for the 3B bond-count plot
- comments out the 3B plot when the model does not form molecular bonds

The import, simulation, and analysis cells are locked but remain
expanded. Plotting cells remain editable.

## Complete workflow

```text
Source BNGL model
    |
    | Project 1 or Project 2
    v
<model>_molclustpy.bngl
    |
    | Project 3
    v
<model>_molclustpy.ipynb
    |
    | Open in the MolClustPy environment and run all cells
    v
NFsim results and MolClustPy plots
```
