# Brennan's diagnosis, things we've tried.

We tried `mean_filter.radius = 1` versus the previous value of `3` and did not
see a change in the damage results.

# Possible reasons for diffuse fracturing

This note records possible explanations for the broad damage bands observed in
the 2D Raccoon phase-field fracture simulations in this directory. It is a
diagnostic guide, not a prescription to submit a new simulation.

## Current resolution experiment

We are testing `l = 0.015` on the current 256 by 256 mesh:

```text
l = 0.015
h = 1/256 = 0.00390625
l/h = 3.84
```

This replaces the earlier sensitivity-test value `l = 0.00390625`, for which
`l/h = 1`. The generated configurations and the exact Raccoon inputs should be
verified after regeneration. The controlled first run is the single-material
`case_al_only` case.

## Reference model

The Raccoon Mode-I tutorial uses an alternative minimization scheme: the
displacement problem is solved with fixed phase field `d`, then the phase-field
problem is solved with the updated displacement energy. The tutorial uses a
finite phase-field regularization length `l`; therefore, a phase-field crack is
not a mathematically zero-width line. Damage is expected to occupy a band whose
width is related to `l`.

Reference:

<https://hugary1995.github.io/raccoon/tutorials/02_mode1_brittle_fracture.html>

The tutorial also refines the mesh around the crack. The phase-field length
must be resolved by multiple elements for the damage profile and crack path to
be reliable.

## Highest-priority issue: the length scale is under-resolved

The earlier active configuration used:

```text
l = 0.00390625
```

The domain is a unit square and the material image/mesh is based on 256 by 256
pixels. Thus the approximate element size is:

```text
h = 1/256 = 0.00390625
l/h = 1
```

This gives only one element per phase-field length. It is deliberately a very
narrow, under-resolved sensitivity test, as documented in
`archived_results/README.md`. With `l/h` this small, the result can be strongly
mesh-dependent and may appear smeared, unstable, or otherwise unlike a clean
localized crack.

The current experiment uses `l = 0.015`, corresponding to about 3.84 elements
per length scale. This is a more useful first debugging case than the earlier
under-resolved sensitivity test.

## Verify the generated input, not only the JSON configuration

The configuration files are inputs to the generator. The actual Raccoon input
files under `simulations/<case>/tmp/<run>/` are the files that determine what
was solved.

For every run, check that the value of `l` agrees in all of these places:

1. The generated main input, `input.i`.
2. The generated phase-field input, `fracture.i`.
3. The command-line substitutions recorded in the run log.

The phase-field file should use the same value in both the initial condition
and the phase-field material properties, for example:

```text
CohesiveDamageIC
l = ${l}

ADPFFDiffusion
ADPFFSource
```

An earlier inspected run showed `l = 0.015` in the generated main input while
the active JSON configuration contained `l = 0.00390625`. This may reflect an
older temporary directory, but it must be resolved before comparing results.

Useful checks are:

```bash
grep -nE '^(l|Gc_A|Gc_B|psic_A|psic_B)' \
  simulations/<case>/tmp/<run>/input.i

grep -nE 'l =|CohesiveDamageIC|ADPFFDiffusion|ADPFFSource' \
  simulations/<case>/tmp/<run>/fracture.i
```

## Do not confuse the material exclusion corridor with crack width

The generator contains:

```json
"material_exclusion_width": 10.0
```

This is a width in image pixels for the material-placement exclusion corridor.
It prevents ellipses from being placed across the intended initial crack path;
it does **not** set the width of the Raccoon phase-field damage.

The actual initial phase-field crack is initialized by `CohesiveDamageIC` in
`fracture.i`, and its length scale is controlled by `l`. Therefore, the
material exclusion width should not be treated as a likely cause of diffuse
Raccoon damage. If the damage is already broad at time index 0, inspect the
generated `CohesiveDamageIC` field, the substituted `l`, and the plotting method
instead.

## Plotting can make damage look wider

There are several different damage representations in this workflow:

- The raw Exodus nodal field `d` contains the original nodal values.
- The raw element plot marks an element damaged when the maximum of its corner
  nodal values exceeds a threshold.
- The HDF5/interpolated plots resample the field to a regular grid.

In particular, `plot_raw_element_damage.py` uses the equivalent logic:

```python
element_damage = nodal_damage[connectivity].max(axis=1)
damaged = element_damage >= threshold
```

The element-max rule can mark a whole element because only one corner has high
damage. Interpolation can smooth the field further. For diagnosis, inspect the
raw nodal plot and compare multiple thresholds, such as `d >= 0.1`, `0.5`, and
`0.9`.

The raw nodal plotting command also writes the initial state at time index 0:

```bash
python plotting/plot_raw_nodal_damage.py \
  --exodus simulations/<case>/tmp/<run>/output_0_fracture0.e \
  --time-index 9 \
  --output simulations/<case>/output/raw_nodal_damage/final_t9.png
```

## Material contrast can broaden or redirect damage

The two-material cases have a large contrast. In the default template:

```text
E_A  = 68000
E_B  = 401000
Gc_A = 20
Gc_B = 0.036
```

The fracture energies differ by more than two orders of magnitude. Damage is
therefore strongly biased toward material B and may concentrate, spread, or
change direction near material interfaces. This should be separated from
phase-field resolution effects by first checking the single-material cases:

- SiC properties assigned to both material blocks.
- Al properties assigned to both material blocks.

Only after those cases show a sensible localized response should the
heterogeneous cases be used to diagnose interface behavior.

## Energy split and degradation

The current elasticity template uses:

```text
decomposition = NONE
```

This is compatible with the simple Raccoon tutorial setup, but it does not
restrict damage to tensile energy. Under mixed or compressive stress states,
damage can consequently be driven by energy that would not normally open a
Mode-I crack. A tension/compression or active-energy split may be worth testing
after the mesh and initialization issues are controlled.

The current model also uses a rational degradation function with parameters:

```text
p   = 2
a2  = 1
a3  = 0
eta = 1e-6
```

Changing degradation parameters before resolving the basic mesh and input
consistency issues would make the results harder to interpret.

## Recommended debugging order

1. **Check the exact generated inputs.** Confirm one consistent `l` in
   `input.i`, `fracture.i`, and the log for the same run.
2. **Inspect time index 0.** Determine whether the broad region exists before
   loading propagates the crack.
3. **Use a resolved single-material test.** The current experiment uses
   `l = 0.015` on the existing 256 by 256 mesh. A refined-mesh comparison would
   still be needed if a narrower `l` is required physically.
4. **Compare raw nodal fields.** Use several damage thresholds before relying
   on interpolated or element-max plots.
5. **Compare single-material cases.** This separates regularization problems
   from material/interface effects.
6. **Only then test energy splitting, degradation parameters, and stopping
   criteria.** The stop fraction changes how far the post-peak response is
   followed; it does not fix an under-resolved phase field.

## Practical interpretation

A narrow, sharp-looking fracture requires all of the following:

- A phase-field length that is resolved by several elements.
- A compatible prefracture initialization.
- Consistent generated Raccoon inputs.
- A sufficiently fine mesh near the crack.
- A plot that does not aggregate or interpolate the field in a way that hides
  the actual nodal profile.

The current setup violates at least the first condition. The material exclusion
corridor is separate from the phase-field width and is not, by itself, a reason
to expect diffuse Raccoon fracture.