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

## `narrow_fracture_stop_fraction_0p8_2026-12-11`

This archive preserves the completed narrow-fracture runs using the stopping
criterion `R_y < R_y_max * 0.8`. It includes both the SiC-only case
(`case1_all_sic`) and the Al-only case (`case1_sic_as_al`), along with their
raw RACCOON files, HDF5 outputs, logs, generated GIFs, raw element-damage
plots, and exact configurations.

The next experiment keeps the same materials, mesh, pre-existing fracture,
and one-element phase-field length, but changes the stopping criterion to
`R_y < R_y_max * 0.6` in both active configurations. The purpose is to
continue the simulations farther down the post-peak response and compare the
damage, stress, and raw element-width plots against the archived `0.8` runs.