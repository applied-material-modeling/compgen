# Archived prefracture results

Generated simulation results are intentionally kept outside Git because the
Exodus, HDF5, and temporary RACCOON files are large. The archive directory is
ignored by the demo `.gitignore`.

## `prefracture_l0p015_single_material_2026-12-11`

This directory preserves the completed single-material runs before changing
the fracture regularization length:

- `case1_all_sic`: SiC properties assigned to both material blocks.
- `case1_sic_as_al`: Al properties assigned to both material blocks.
- `config_case1_all_sic.json` and `config_case1_sic_as_al.json`: exact configs
  used for those runs.

The archived runs used `l = 0.015`, corresponding to about 3.84 elements on
the 256-by-256 unit-square mesh. Their generated output, logs, and temporary
files are preserved below the two case directories.

The active cases are now configured for the narrow-fracture experiment with
`l = 0.00390625`, equal to one mesh element (`1/256`). This is deliberately
very narrow and under-resolved for a conventional phase-field calculation;
the resulting simulation should be treated as a numerical sensitivity test.