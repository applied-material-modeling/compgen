# Generate case configurations

`energy_summary.csv` contains one tensile (mode I) and one shear (mode II) row
for each case 1–10. Generate the corresponding configurations with:

```bash
python info/generate_configs_from_energy_summary.py
```

The script copies `info/config_template.json` and writes
`configs/config_case1.json` through `configs/config_case10.json`. It
embeds the interface fracture energies and strengths for each case, converting
J/m² to N/mm and GPa to MPa, and sets the per-case output, temp, and log paths.
All other settings, including the prefracture and ellipse-buffer settings, come
from the template. `configs/config_case0.json` is not modified.

The script also writes `configs/config_case1_sic_as_al.json`: case 1 with
material B (SiC) given all of material A's (Al's) bulk properties (stiffness,
Poisson's ratio, density, `l`, `Gc`, `psic`). The interface values are the same
as case 1. Its results go to `simulations/case1_sic_as_al/`.

Edit `info/config_template.json` to change settings for all cases. The template
has `null` for the fields the script fills in, so do not run the template
directly.