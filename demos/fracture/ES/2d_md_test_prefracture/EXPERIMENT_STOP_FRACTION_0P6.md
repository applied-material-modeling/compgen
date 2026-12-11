# Narrow-fracture experiment: stop fraction 0.6

The previous completed runs used a narrow phase-field fracture with
`l = 0.00390625`, equal to one element on the `256 x 256` unit-square mesh.
They stopped when the reaction force satisfied:

```text
R_y < R_y_max * 0.8
```

Before changing the stopping criterion, the complete Al-only and SiC-only
results were archived in:

```text
archived_results/narrow_fracture_stop_fraction_0p8_2026-12-11/
```

The current experiment keeps all other settings unchanged:

- `case1_sic_as_al`: Al properties in both material blocks.
- `case1_all_sic`: SiC properties in both material blocks.
- Existing pre-fracture geometry: horizontal segment from `(0, 0.5)` to
  `(0.4, 0.5)`.
- Phase-field length: `l = 0.00390625`.
- Mesh: `256 x 256` quadrilateral elements.

Only the stopping criterion changes to:

```text
R_y < R_y_max * 0.6
```

This means each simulation should continue farther after the peak reaction
force than the archived `0.8` runs. After completion, the existing HDF5
visualization script will regenerate damage, interface-damage, stress, and
material plots, and the raw Exodus element plotter will generate initial and
final element-damage images without interpolation.