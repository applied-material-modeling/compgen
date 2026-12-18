# compgen

## Summary
compgen is a Python toolkit for generating simulation data for two phase composite materials.  It will generate structures, invoke physics codes to simulate the response for a variety of material properties, and write summaries of the results.

## Install
compgen requires Python 3.13 or newer.

1. (Optional) Create and activate a virtual environment.
2. Install the package:
   - `pip install compgen`
   - To use the reconstruction generator, `pip install compgen[mcrpy]`.  mcrpy depends on TensorFlow, which currently supports Python up to 3.13, so use Python 3.13 for this option.
   - To develop compgen, or to run the tests and demos, clone this repository and run `pip install -e .[dev,demos]` from its root.
3. Install the mesher and physics codes you want to use:
    1. [MOOSE](https://mooseframework.inl.gov/)
    2. [SCULPT](https://www.sandia.gov/files/cubit/documents/SculptSANDReport.pdf)

## Inputs

compgen pipes together several steps to generate results:
1. Generate a composite structure -- the distribution of two materials A and B over a periodic domain.  We use pixelated fixed grids to define this distribution.
2. Make an unstructured finite element mesh of the fixed grid representation, smoothing interfaces.  This might involve first filtering the fixed grid representation, then calling a mesh generator.
3. Setup input files for the physics codes describing the problem physics and boundary conditions.
4. Actually run the physics code.  This might require multiple calls, for example if we're interested in properties in different loading directions.
5. Post process the output from the physics code into a common format.  We use an [HDF5 format](https://github.com/applied-material-modeling/compgen/blob/main/doc/data.md).

compgen provides a simple API (`runner.run`) for doing all of this based on json input files.  You need two input files to invoke the runner:
1. A problem file defining the steps outlined above -- which structure generator, mesh, physics, solver, etc.
2. A system file letting compgen know how to run external tools (meshers and physics codes).

There are examples of each file type to make up the 2D and 3D demos, described below.

## Compressed output

Result files are large.  Set `output.compression` in the problem file to store them compressed:

```json
"output": {
    "compression": {"mode": "lossless+lossy", "error_bound": 1e-5}
}
```

| Mode | Field data | Everything else | Typical size |
|---|---|---|---|
| `lossless` | bit-exact | bit-exact | 17-20% |
| `lossy` | within `error_bound` | single precision | 15-21% |
| `lossless+lossy` | within `error_bound` | single precision, then compressed | 5-7% |

The same modes are available for existing files:

```python
from compgen import compression

compression.compress_file("result.h5", "small.h5", "lossless+lossy")
compression.compress_file("result.h5", "small.h5", {"mode": "lossy", "error_bound": 1e-4}, overwrite=True)
compression.decompress_file("small.h5", "restored.h5")
data = compression.load("small.h5")  # nested dictionary; also reads uncompressed files
```

See [doc/data.md](doc/data.md#compressed-files) for all settings and the file layout.

## GPU mode

Every physics can also run on GPUs, with Kokkos assembly and materials and device PETSc.
Select it per run with `"moose": {"mode": "gpu", "device": "xpu"}` in the system
configuration. See [doc/gpu.md](doc/gpu.md) for the GPU templates, how runs are mapped to a
node's devices, and an Aurora job script.

## Tests and demos

First set environment variables:
1. `MOOSE_DIR` to the root directory of your moose installation
2. `CUBIT_DIR` to the root directory of your CUBIT directory, if you want to run the demos using sculpt.  This is not necessary for the verification tests.

## Run the tests

Run the tests with `pytest`.  The general tests in the `tests` directory do not require MOOSE and are quick and cheap to run.  The verification tests in `tests/verification` are more expensive and require MOOSE.  The CPU/GPU equivalence tests in `tests/gpu` need a GPU build of MOOSE and a GPU, and are skipped unless `COMPGEN_TEST_DEVICE` is set (see [doc/gpu.md](doc/gpu.md)).

The compression tests use three full result files in `tests/reference`, stored with [Git LFS](https://git-lfs.com) (340 MB).  Run `git lfs pull` to fetch them; without them those tests are skipped.

## Run the demos

There are complete demos that generate random structures, call MOOSE to solve for some material properties, and store the results.  These demos live in `demos/complete`.  The subdirectories first split
the problems into different physics/types of material properties and then into 2D and 3D examples.

## License headers

Every source file (`*.py` and the MOOSE `*.i` templates) must start with the contents of `LICENSE` as a comment header.  CI enforces this.

- `python scripts/add_license.py` adds the header to any tracked source file that is missing it (or pass specific files as arguments).
- `python scripts/check_license.py` reports files missing the header and exits non-zero if there are any.

## Pre-commit hooks

The license check, black, and pylint run as [pre-commit](https://pre-commit.com) hooks on the files staged for each commit.  To enable them, install the dev dependencies and then install the hooks once per clone:

```
pip install -e .[dev]
pre-commit install
```

To run the hooks by hand against every file, use `pre-commit run --all-files`.
