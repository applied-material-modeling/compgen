# Choosing aluminum fracture parameters in RACCOON

**For the current run, keep `E = 68000` MPa and `ν = 0.35`. Start with `l = 0.015` mm and test mesh convergence. Check the source of `Gc = 20` N/mm and calibrate `psic` against damage onset.** Changing `psic` already changes your result. The next question is which energy it acts on. The input deck, alloy/temper, mesh spacing, and calibration data are unknown. The 6061-T6 values below are reference points.

## Parameter decisions · N–mm–MPa

| Parameter | Current | What the agent should use |
|---|---:|---|
| Young’s modulus | 68,000 MPa | Keep for the baseline. For 6061-T6, the datasheet gives 68,900 MPa. |
| Poisson’s ratio | 0.35 | Keep for the baseline. Use 0.33 to reproduce the cited 6061-T6 data. Record plane stress or plane strain. |
| Density | 5.0 | Trace unit conversion and use in the solver. For physical Al, 2,700 kg/m³ gives **2.70 × 10⁻⁹ tonne/mm³** with seconds or **0.00270 g/mm³** with milliseconds. A quasistatic solve without density-dependent terms is insensitive to this input. |
| Fracture energy, `Gc` | 20 N/mm | Keep as a trial if alloy data are pending. It implies **39.4 MPa√m** in plane strain. For comparison, 6061-T6 in T–L orientation has $K_{Ic}=29$ MPa√m, giving **10.9 N/mm** with the datasheet moduli. Use toughness from the relevant alloy, orientation and specimen scale. With explicit plasticity, check how the source partitioned plastic work and fracture energy. |
| Regularization length, `l` | 0.015 mm | Keep fixed for the first mesh comparison. Try **7.5 then 3.75 µm** elements along the entire prospective crack path in both mechanics and fracture meshes. Compare extension load and wake width. |
| Critical energy density, `psic` | 90 MPa | Keep 90 as the comparison run. In the elastic rational law it implies **3.50 GPa** uniaxial onset stress. For an effective elastic model deliberately targeting **310 MPa** onset, use **0.71 MPa**. In a ductile law, select the value from the active energies at observed damage onset, as described below. |

The 310 MPa value is the typical **ultimate tensile strength** of 6061-T6. Using it as effective damage onset is a modeling choice. If you have onset measurements for the actual Al matrix, use those. [6061-T6 datasheet][al] · [Elastic toughness conversion][lefm] · [Ductile aluminum calibration][hu]

## Read these three items from the generated input

1. **Driving energy.** Find `RationalDegradationFunction`, `CrackGeometricFunction` and the parsed fracture energy on the aluminum block. Trace `psic` into both apps if using a MultiApp. For an intact, homogeneous, uniaxial elastic coupon with all tensile energy active and negligible residual stiffness,
   $\psi_c=\sigma_{\rm onset}^2/(2E)$. For the RACCOON ductile example, output `psie_active + psip_active` in an unnotched coupon at the **experimentally observed onset strain**. Use that energy density as the first estimate and verify the predicted onset with damage enabled. Custom splits or degradation laws require the actual active-energy expression. [Rational material][rational] · [Ductile input][ductile] · [Geelen et al., §3.1][geelen]
2. **Softening law.** If $\alpha=d$, $p=2$, $a_2=1$, $a_3=0$ and residual stiffness is negligible, the Geelen bound in RACCOON units is $a_1=3G_c/(8\ell\psi_c)\ge3$. Your inputs give **5.56**, which passes. At fixed `Gc = 20` and `l = 0.015`, the ceiling is **166.7 MPa**. This is a mathematical limit for that shape. Recalculate it if the parameters change. The ductile tutorial uses a different shape. [Matrix input][matrix] · [Geelen et al., Eqs. 21–23, with $L=2\ell$][geelen]
3. **Toughness and width.** For elastic Mode I, $G=K_I^2/E'$, where $E'=E$ in plane stress and $E'=E/(1-\nu^2)$ in plane strain. Use consistent length units for $K_I$. For $\alpha=d$, the ideal unloaded crack has full width $4\ell(1-\sqrt{0.5})$ at $d=0.5$, or **17.6 µm** here. Measure across the fully damaged wake, several $\ell$ behind the tip. This value gives a width scale for a loaded specimen. [LEFM relation][lefm] · [Crack profiles][width]

## Use existing runs before changing inputs

| Observed behavior | Next action |
|---|---|
| The high-damage core advances, with a broad low-damage zone ahead | Compare runs at **equal crack advance** on a fixed 0–1 color scale. Track the connected $d\ge0.9$ core and the $d=0.1$ contour. In the elastic rational law, larger `psic` generally shortens the process zone and raises onset stress. Check whether the increase also delays extension beyond the measured load. |
| The crack advances, but the $d=0.5$ band stays too wide behind it | Finish the fixed-`l` mesh comparison first. If the width has converged and a narrower wake is required, try **`l = 0.0075` mm** and halve local element sizes to preserve resolution. Hold the calibrated strength and toughness fixed and recheck the extension load. |
| The high-damage core stays at the seed while the ligament accumulates damage | Freeze damage and apply a small opening displacement. Check that the seed faces open and that active energy peaks ahead of the seed on **both** meshes. If the seed opens, compare the elastic driving $G$ or $J$ with `Gc`. If extension occurs in a single increment, halve the load step and check staggered convergence. |

**Report from each trial:** active law, units, parameter changed, local $h/\ell$, coupon onset stress or strain, load at first extension, and wake width at matched crack advance. Prefer values that reproduce measured onset and extension load and give a mesh-converged width. If measurements are unavailable, label the result a sensitivity study. [RACCOON Mode-I benchmark][mode] · [Kristensen et al., crack initiation and mesh studies][kris]

[al]: https://s3.amazonaws.com/xometry.craft/files/specsheets/ASM-Aluminum-6061-T6-Material-Data-Sheet.pdf
[lefm]: https://www.fracturemechanics.org/sif.html
[hu]: https://www.sandia.gov/research/publications/details/a-variational-phase-field-model-for-ductile-fracture-with-coalescence-dissi-2021-08-01/
[rational]: https://hugary1995.github.io/raccoon/source/materials/pff_constitutive_functions/RationalDegradationFunction.html
[ductile]: https://hugary1995.github.io/raccoon/tutorials/08_ductile_fracture.html
[geelen]: https://arxiv.org/pdf/1809.09691
[matrix]: https://hugary1995.github.io/raccoon/tutorials/04_fiber_reinforced_matrix.html
[width]: https://cems-lab.github.io/autumn-school/book/02_phase_field_energy.html
[mode]: https://hugary1995.github.io/raccoon/tutorials/02_mode1_brittle_fracture.html
[kris]: https://arxiv.org/pdf/2103.05443
