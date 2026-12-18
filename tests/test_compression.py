# Copyright 2026, UChicago Argonne, LLC
# All Rights Reserved
# Software Name: compgen
# By: Argonne National Laboratory
# OPEN SOURCE LICENSE (MIT)
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.

"""Round-trip tests for the HDF5 compression modes."""

import os
from pathlib import Path

import h5py
import numpy as np
import pytest

from compgen import compression, hdfwriter, mesh

REFERENCE = Path(__file__).parent / "reference"
MODES = compression.MODES

# Largest accepted compressed size, as a fraction of the original
MAX_SIZE = {
    "elasticity": {"lossless": 0.22, "lossy": 0.145, "lossless+lossy": 0.062},
    "flow_curves": {"lossless": 0.20, "lossy": 0.135, "lossless+lossy": 0.045},
    "thermal_conductivity": {"lossless": 0.19, "lossy": 0.205, "lossless+lossy": 0.056},
}


def read_plain(path):
    """All groups and datasets of a file, read without the code under test.

    Returns:
        dict: name -> (attributes, array or None for a group).
    """

    def attributes(item):
        # Arrays do not compare with ==
        return {
            k: v.tolist() if isinstance(v, np.ndarray) else v
            for k, v in item.attrs.items()
        }

    items = {}
    with h5py.File(path, "r") as f:
        items["/"] = (attributes(f), None)

        def visit(name, item):
            data = item[()] if isinstance(item, h5py.Dataset) else None
            items[name] = (attributes(item), data)

        f.visititems(visit)
    return items


def is_field(name):
    """Whether a dataset is a mesh or grid stimulus/response field."""
    parts = name.split("/")
    return (
        len(parts) == 5
        and parts[0] in ("unstructured_mesh", "grid")
        and parts[2] in ("stimuli", "responses")
        and parts[-1] == "data"
    )


def assert_same_bits(actual, expected, name):
    """Equal dtype, shape and bytes (so NaN and -0.0 count too)."""
    assert actual.dtype == expected.dtype, name
    assert actual.shape == expected.shape, name
    assert actual.tobytes() == expected.tobytes(), name


def assert_matches(actual, expected, error_bound=None):
    """Compare two `read_plain` results; fields may differ by `error_bound`
    relative to the component's largest magnitude on the mesh, if given."""
    assert actual.keys() == expected.keys()
    for name, (attrs, data) in expected.items():
        new_attrs, new = actual[name]
        assert new_attrs == attrs, name
        assert {k: type(v) for k, v in new_attrs.items()} == {
            k: type(v) for k, v in attrs.items()
        }, name
        if data is None:
            assert new is None, name
        elif error_bound is None or not is_field(name):
            assert_same_bits(new, data, name)
        else:
            assert new.dtype == data.dtype and new.shape == data.shape, name
            on_mesh = name.replace(
                "grid/cell_fields", "unstructured_mesh/element_fields"
            )
            base = expected[on_mesh.removesuffix("data") + "shape"][1]
            n_comp = int(np.prod(base, dtype=int))
            scale = np.abs(expected[on_mesh][1]).reshape(-1, n_comp).max(axis=0)
            error = np.abs(new - data).reshape(-1, n_comp).max(axis=0)
            assert np.all(error <= error_bound * scale), name


def assert_loaded(loaded, expected):
    """Compare the dictionary from `load` with a `read_plain` result."""
    seen = {"/"}

    def visit(group, prefix):
        attrs = {}
        for key, value in group.items():
            name = prefix + key
            if isinstance(value, dict):
                seen.add(name)
                visit(value, name + "/")
            elif isinstance(value, np.ndarray):
                seen.add(name)
                assert_same_bits(value, expected[name][1], name)
            else:
                attrs[key] = value
        assert attrs == expected[prefix.rstrip("/") or "/"][0]

    visit(loaded, "")
    assert seen == expected.keys()


def round_trip(src, tmp_path, settings):
    """Compress and decompress; check that both ways of reading agree.

    Returns:
        tuple: (path of the compressed file, `read_plain` of the restored one).
    """
    packed, plain = tmp_path / "packed.h5", tmp_path / "plain.h5"
    compression.compress_file(src, packed, settings)
    compression.decompress_file(packed, plain)
    restored = read_plain(plain)
    assert_loaded(compression.load(packed), restored)
    assert {p.name for p in tmp_path.iterdir()} <= {"packed.h5", "plain.h5", "src.h5"}
    return packed, restored


# --- Reference files ---


@pytest.fixture(scope="module", name="reference", params=sorted(MAX_SIZE))
def fixture_reference(request):
    """(name, path, contents) of a reference result file."""
    path = REFERENCE / f"{request.param}.h5"
    if not path.exists() or not h5py.is_hdf5(path):
        message = f"{path} is missing or a Git LFS pointer; run `git lfs pull`"
        if os.environ.get("CI"):
            pytest.fail(message)
        pytest.skip(message)
    return request.param, path, read_plain(path)


@pytest.mark.parametrize("mode", MODES)
def test_reference_round_trip(reference, mode, tmp_path):
    """Each mode restores real 3D results, exactly or within the error bound."""
    name, path, expected = reference
    packed, restored = round_trip(path, tmp_path, mode)
    assert_matches(restored, expected, None if mode == "lossless" else 1e-5)
    assert packed.stat().st_size < MAX_SIZE[name][mode] * path.stat().st_size
    with h5py.File(packed, "r") as f:
        sorted_elements = (
            "compgen_element_order" in f["unstructured_mesh/element_fields"]
        )
        assert sorted_elements == (mode != "lossless")
        # Only the generated structure needs storing on the grid
        fields = f["grid/cell_fields"]
        assert "data" in fields["material_generated"]
        assert "data" not in fields["material"]
        for kind in ("stimuli", "responses"):
            assert all("data" not in group for group in fields[kind].values())


# --- Synthetic data ---


def make_result(dim=3, n=12, base=(6,), n_out=None, dtype=np.float64):
    """Result dictionary, as from the runner, on a distorted n^dim mesh."""
    rng = np.random.default_rng(0)
    nodes = np.arange((n + 1) ** dim).reshape((n + 1,) * dim)
    coords = np.indices(nodes.shape).reshape(dim, -1).T / n
    coords += rng.uniform(-0.1, 0.1, coords.shape) / n
    corners = np.indices((2,) * dim).reshape(dim, -1).T
    conn = np.stack(
        [nodes[tuple(slice(c, n + c) for c in corner)].ravel() for corner in corners],
        axis=1,
    )
    x = coords[conn].mean(axis=1)
    phase = x.sum(axis=1)[:, None] + np.arange(np.prod(base, dtype=int))

    def field(amplitude):
        data = np.stack([np.zeros_like(phase), amplitude * np.sin(3 * phase)])
        return {
            "type": "some_tensor",
            "shape": base,
            "data": data.reshape((2, -1) + base).astype(dtype),
        }

    img = x[:, 0].reshape((n,) * dim) > 0.5
    result = {
        "index": 3,
        "physics": {"name": "test", "type": "steady", "components": ["a", "b"]},
        "material_properties": {"A": {"k": 1.5}, "AB": {}},
        "generalized": {
            "stimuli": {"e": {"type": "t", "shape": base, "data": np.ones((2,) + base)}}
        },
        "unstructured_mesh": {
            "coords": coords,
            "connectivity": conn,
            "element_fields": {
                "material": {
                    "type": "scalar",
                    "shape": (),
                    "data": img.reshape(1, -1),
                },
                "stimuli": {"e": field(1e-3)},
                "responses": {"s": field(2e5)},
            },
        },
    }
    result["grid"] = mesh.extract_grid_from_mesh(
        result["unstructured_mesh"], img, 1.0, N=n_out
    )
    return result


def write_source(tmp_path, result):
    """Write a result uncompressed; return its path and contents."""
    src = tmp_path / "src.h5"
    hdfwriter.write_hdf5(src, result)
    return src, read_plain(src)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    "shape",
    [
        {"dim": 2, "n": 40, "base": (2,)},
        {"dim": 2, "n": 40, "base": ()},
        {"dim": 2, "n": 2, "base": (3,)},  # everything below min_size
        {"dim": 2, "n": 8, "base": (2, 2)},  # short SZ3 streams
        {"dim": 3, "base": (3, 3)},
        {"dim": 3, "n_out": 6},  # grid cells equidistant from several elements
        {"dim": 3, "n_out": 24},
        {"dim": 3, "dtype": np.float32},
    ],
    ids=str,
)
def test_synthetic_round_trip(tmp_path, mode, shape):
    """Dimensions, tensor shapes, resolutions and dtypes the physics can give.

    The mesh coordinates are not exact in single precision here, unlike those
    of the reference files, so the lossy modes round them.
    """
    src, expected = write_source(tmp_path, make_result(**shape))
    _, restored = round_trip(src, tmp_path, mode)
    if mode != "lossless":
        attrs, coords = restored["unstructured_mesh/coords"]
        original = expected["unstructured_mesh/coords"][1]
        np.testing.assert_allclose(coords, original, rtol=1e-7)
        restored["unstructured_mesh/coords"] = (attrs, original)
    assert_matches(restored, expected, None if mode == "lossless" else 1e-5)


@pytest.mark.parametrize("error_bound", [2e-7, 1e-6, 1e-3, 1e-1])
def test_error_bound_is_respected(tmp_path, error_bound):
    """The bound holds where float32 rounding matters, and loosening it loses accuracy."""
    result = make_result(dim=2, n=64)
    result["unstructured_mesh"]["coords"] = (
        np.round(result["unstructured_mesh"]["coords"] * 1024) / 1024
    )  # exact in single precision
    del result["grid"]
    src, expected = write_source(tmp_path, result)
    _, restored = round_trip(
        src, tmp_path, {"mode": "lossy", "error_bound": error_bound}
    )
    assert_matches(restored, expected, error_bound)
    if error_bound > 1e-4:
        with pytest.raises(AssertionError):
            assert_matches(restored, expected, error_bound / 100)


@pytest.mark.parametrize("mode", MODES)
def test_zero_component_and_zero_step_stay_exact(tmp_path, mode):
    """All-zero components and steps come back as zeros."""
    result = make_result()
    del result["grid"]
    stress = result["unstructured_mesh"]["element_fields"]["responses"]["s"]["data"]
    stress[..., 2] = 0.0
    src, _ = write_source(tmp_path, result)
    _, restored = round_trip(src, tmp_path, mode)
    data = restored["unstructured_mesh/element_fields/responses/s/data"][1]
    assert not data[0].any() and not data[..., 2].any()


@pytest.mark.parametrize("mode", MODES)
def test_non_finite_fields_are_stored_exactly(tmp_path, mode, caplog):
    """SZ3 would turn NaN into a number, so such fields bypass it."""
    result = make_result()
    del result["grid"]
    stress = result["unstructured_mesh"]["element_fields"]["responses"]["s"]["data"]
    stress[1, 5, 0], stress[1, 6, 1] = np.nan, -np.inf
    src, expected = write_source(tmp_path, result)
    _, restored = round_trip(src, tmp_path, mode)
    name = "unstructured_mesh/element_fields/responses/s/data"
    assert_same_bits(restored[name][1], expected[name][1], name)
    assert ("non-finite" in caplog.text) == (mode != "lossless")


@pytest.mark.parametrize("mode", MODES)
def test_grid_that_is_not_a_projection_is_kept(tmp_path, mode):
    """Grid arrays that cannot be rebuilt exactly are stored; others still rebuild."""
    result = make_result()
    grid = result["grid"]["cell_fields"]
    grid["responses"]["s"]["data"][1, 0, 0, 0, 0] *= 1.5
    grid["material"]["data"] = ~grid["material"]["data"]
    src, expected = write_source(tmp_path, result)
    packed, restored = round_trip(src, tmp_path, mode)
    with h5py.File(packed, "r") as f:
        fields = f["grid/cell_fields"]
        assert "data" in fields["responses/s"] and "data" in fields["material"]
        assert "data" not in fields["stimuli/e"]
    name = "grid/cell_fields/material/data"
    assert_same_bits(restored[name][1], expected[name][1], name)
    name = "grid/cell_fields/responses/s/data"
    # Stored on its own, so the bound is relative to its own largest magnitude
    original = expected[name][1]
    error = np.abs(restored[name][1] - original).max(axis=(0, 1, 2, 3))
    bound = 0 if mode == "lossless" else 1e-5
    assert np.all(error <= bound * np.abs(original).max(axis=(0, 1, 2, 3)))


@pytest.mark.parametrize("mode", MODES)
def test_dataset_attributes_and_scalars_survive(tmp_path, mode):
    """Attributes on datasets, projected grid data included, and scalar datasets
    are not part of the compgen format but must not be lost or changed."""
    src, _ = write_source(tmp_path, make_result())
    with h5py.File(src, "r+") as f:
        f["grid/cell_fields/responses/s/data"].attrs["units"] = "MPa"
        f["unstructured_mesh/element_fields/responses/s/data"].attrs["units"] = "MPa"
        f["scalar"] = np.float64(1.5)
        f["single"] = np.float32(2.5)
    expected = read_plain(src)
    packed, restored = round_trip(src, tmp_path, mode)
    for name, (attrs, _) in expected.items():
        assert restored[name][0] == attrs, name
    again = tmp_path / "plain.h5"
    hdfwriter.write_hdf5(again, compression.load(packed))
    rewritten = read_plain(again)
    for name in ("scalar", "single"):
        assert_same_bits(restored[name][1], expected[name][1], name)
        assert_same_bits(rewritten[name][1], expected[name][1], name)


@pytest.mark.parametrize("dim,n", [(2, 60), (3, 24)])
@pytest.mark.parametrize("shuffled", [True, False])
def test_elements_are_sorted_only_if_smaller(tmp_path, dim, n, shuffled):
    """Scattered elements are sorted for SZ3 and come back in their own order;
    sorting a mesh that is already in raster order is not worth storing."""
    result = make_result(dim=dim, n=n)
    del result["grid"]
    if shuffled:
        unstructured = result["unstructured_mesh"]
        fields = unstructured["element_fields"]
        order = np.random.default_rng(1).permutation(n**dim)
        unstructured["connectivity"] = unstructured["connectivity"][order]
        for field in (
            fields["material"],
            fields["stimuli"]["e"],
            fields["responses"]["s"],
        ):
            field["data"] = field["data"][:, order]
    src, expected = write_source(tmp_path, result)
    packed, restored = round_trip(src, tmp_path, "lossless+lossy")
    with h5py.File(packed, "r") as f:
        stored = "compgen_element_order" in f["unstructured_mesh/element_fields"]
    assert stored == shuffled
    name = "unstructured_mesh/coords"
    restored[name] = expected[name]  # rounded to single precision
    assert_matches(restored, expected, 1e-5)


@pytest.mark.parametrize("mode", MODES)
def test_keep_grid_stores_grid(tmp_path, mode):
    """keep_grid leaves the grid readable without rebuilding."""
    src, expected = write_source(tmp_path, make_result())
    packed, restored = round_trip(src, tmp_path, {"mode": mode, "keep_grid": True})
    with h5py.File(packed, "r") as f:
        assert "data" in f["grid/cell_fields/responses/s"]
    if mode == "lossless":
        assert_matches(restored, expected)


@pytest.mark.parametrize("mode", MODES)
def test_write_compressed_matches_compress_file(tmp_path, mode):
    """Compressing from memory gives the same contents as from a file."""
    result = make_result()
    src, _ = write_source(tmp_path, result)
    compression.compress_file(src, tmp_path / "a.h5", mode)
    compression.write_compressed(tmp_path / "b.h5", result, mode)
    assert_matches(read_plain(tmp_path / "b.h5"), read_plain(tmp_path / "a.h5"))


def test_load_plain_file_round_trips(tmp_path):
    """`load` reads uncompressed files, and write_hdf5 writes its result back."""
    src, expected = write_source(tmp_path, make_result())
    loaded = compression.load(src)
    assert_loaded(loaded, expected)
    hdfwriter.write_hdf5(tmp_path / "again.h5", loaded)
    assert_matches(read_plain(tmp_path / "again.h5"), expected)


@pytest.mark.parametrize("shuffle", ["none", "shuffle", "bitshuffle"])
def test_blosc_settings(tmp_path, shuffle):
    """Other codec settings stay lossless."""
    src, expected = write_source(tmp_path, make_result())
    settings = {"mode": "lossless", "codec": "lz4", "level": 3, "shuffle": shuffle}
    _, restored = round_trip(src, tmp_path, settings)
    assert_matches(restored, expected)


@pytest.mark.parametrize(
    "settings,message",
    [
        ("gzip", "mode"),
        (None, "mode or a dictionary"),
        ({}, "need a mode"),
        ({"mode": "lossy", "eps": 1e-3}, "unknown"),
        ({"mode": "lossy", "error_bound": 0}, "error_bound"),
        ({"mode": "lossy", "error_bound": 1e-8}, "error_bound"),
        ({"mode": "lossy", "error_bound": "1e-3"}, "error_bound"),
        ({"mode": "lossy", "error_bound": float("nan")}, "error_bound"),
        ({"mode": "lossless", "level": 10}, "level"),
        ({"mode": "lossless", "codec": "lzma"}, "codec"),
        ({"mode": "lossless", "shuffle": True}, "shuffle"),
        ({"mode": "lossless", "min_size": -1}, "min_size"),
        ({"mode": "lossless", "keep_grid": "no"}, "keep_grid"),
    ],
)
def test_invalid_settings(settings, message):
    """Bad settings are rejected with the name of the setting."""
    with pytest.raises(ValueError, match=message):
        compression.CompressionSettings.create(settings)


def test_file_errors(tmp_path):
    """Existing, identical, already compressed and plain files are guarded."""
    src, expected = write_source(tmp_path, make_result(dim=2))
    packed = tmp_path / "packed.h5"
    compression.compress_file(src, packed, "lossless")
    with pytest.raises(FileExistsError):
        compression.compress_file(src, packed, "lossless")
    compression.compress_file(src, packed, "lossless", overwrite=True)
    with pytest.raises(ValueError, match="same file"):
        compression.compress_file(src, src, "lossless", overwrite=True)
    with pytest.raises(ValueError, match="already compressed"):
        compression.compress_file(packed, tmp_path / "twice.h5", "lossless")
    with pytest.raises(ValueError, match="not a compressed"):
        compression.decompress_file(src, tmp_path / "plain.h5")
    # Nothing partial is left behind, and the source is untouched
    assert {p.name for p in tmp_path.iterdir()} == {"src.h5", "packed.h5"}
    assert_matches(read_plain(src), expected)


def test_newer_format_is_rejected(tmp_path):
    """A file from a future format version gives a clear error."""
    src, _ = write_source(tmp_path, make_result(dim=2))
    packed = tmp_path / "packed.h5"
    compression.compress_file(src, packed, "lossless")
    with h5py.File(packed, "r+") as f:
        f.attrs["compgen_compression_version"] = 99
    with pytest.raises(ValueError, match="format 99"):
        compression.load(packed)
