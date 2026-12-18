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

"""Compress and decompress compgen HDF5 result files.

Three modes are available (see ``doc/data.md``):

- ``"lossless"``: Blosc2 on everything; decompression is bit-exact.
- ``"lossy"``: single precision everywhere and error-bounded SZ3 on the field
  data (the mesh/grid stimuli and responses); no Blosc2.
- ``"lossless+lossy"``: SZ3 on the field data, single precision plus Blosc2 on
  the rest.

In every mode the grid arrays that are exact projections of a mesh field are
replaced by one element index per grid cell and rebuilt when read. SZ3 also
compresses better with the elements in a spatially sorted order, so mesh fields
are sorted first if that makes the file smaller, and unsorted when read.
"""

import contextlib
import dataclasses
import json
import logging
import math
import os
import uuid

import h5py
import hdf5plugin
import numpy as np

from compgen import hdfwriter, mesh

logger = logging.getLogger(__name__)

MODES = ("lossless", "lossy", "lossless+lossy")

FORMAT_VERSION = 1

_CODECS = ("blosclz", "lz4", "lz4hc", "zlib", "zstd")
_SHUFFLES = {
    "none": hdf5plugin.Blosc2.NOFILTER,
    "shuffle": hdf5plugin.Blosc2.SHUFFLE,
    "bitshuffle": hdf5plugin.Blosc2.BITSHUFFLE,
}

# Everything the compressor adds to a file starts with this prefix, and is
# removed again on decompression.
_PREFIX = "compgen_"
_VERSION = _PREFIX + "compression_version"
_SETTINGS = _PREFIX + "compression_settings"
_DTYPE = _PREFIX + "dtype"  # original dtype, where the stored one differs
_SHAPE = _PREFIX + "shape"  # original shape of SZ3 and rebuilt data
_SCALE = _PREFIX + "scale"  # per-component scale; marks SZ3 data
_SORTED = _PREFIX + "sorted"  # marks SZ3 data stored in the sorted element order
_REBUILD_DTYPE = _PREFIX + "rebuild_dtype"  # marks a group with omitted data

_MESH_FIELDS = "unstructured_mesh/element_fields"
_GRID_FIELDS = "grid/cell_fields"
_INDEX = _PREFIX + "element_index"
_ORDER = _PREFIX + "element_order"

# Blosc2 cannot compress a buffer of 2 GiB or more.
_MAX_CHUNK_BYTES = 2**30


@dataclasses.dataclass(frozen=True)
class CompressionSettings:
    """Settings for compressing a result file.

    Args:
        mode (str): ``"lossless"``, ``"lossy"`` or ``"lossless+lossy"``.
        error_bound (float): Maximum absolute error of the lossy field data,
            relative to the maximum magnitude of each tensor component over all
            elements and time steps of the stored field. Rebuilt grid fields
            inherit the error of their mesh field. Unused by ``"lossless"``.
        codec (str): Blosc2 codec. ``"lossy"`` only uses it, and the next two,
            for the index arrays that the compressor adds.
        level (int): Blosc2 compression level, 0 to 9.
        shuffle (str): Blosc2 prefilter: ``"none"``, ``"shuffle"`` or
            ``"bitshuffle"``.
        min_size (int): Datasets smaller than this many bytes are stored as is.
        keep_grid (bool): Store the grid fields rather than rebuilding them
            from the mesh fields.
    """

    mode: str
    error_bound: float = 1e-5
    codec: str = "zstd"
    level: int = 9
    shuffle: str = "bitshuffle"
    min_size: int = 1000
    keep_grid: bool = False

    def __post_init__(self):
        def is_int(value):
            return isinstance(value, int) and not isinstance(value, bool)

        for name, options in (
            ("mode", MODES),
            ("codec", _CODECS),
            ("shuffle", tuple(_SHUFFLES)),
        ):
            if getattr(self, name) not in options:
                raise ValueError(
                    f"compression {name} must be one of {', '.join(options)}, "
                    f"got {getattr(self, name)!r}"
                )
        # Fields go through float32, which cannot honor a tighter bound.
        if (
            isinstance(self.error_bound, bool)
            or not isinstance(self.error_bound, (int, float))
            or not 2.0**-23 < self.error_bound < 1
        ):
            raise ValueError(
                "compression error_bound must be a number between 2^-23 (about "
                f"1.2e-7) and 1, got {self.error_bound!r}"
            )
        if not is_int(self.level) or not 0 <= self.level <= 9:
            raise ValueError(
                f"compression level must be an integer from 0 to 9, got {self.level!r}"
            )
        if not is_int(self.min_size) or self.min_size < 0:
            raise ValueError(
                "compression min_size must be a non-negative integer, "
                f"got {self.min_size!r}"
            )
        if not isinstance(self.keep_grid, bool):
            raise ValueError(
                f"compression keep_grid must be true or false, got {self.keep_grid!r}"
            )

    @classmethod
    def create(cls, settings):
        """Make settings from a mode name, a dict (e.g. the ``output.compression``
        block of a config) or existing settings."""
        if isinstance(settings, cls):
            return settings
        if isinstance(settings, str):
            return cls(settings)
        if not isinstance(settings, dict):
            raise ValueError(
                f"compression settings must be a mode or a dictionary, got {settings!r}"
            )
        unknown = set(settings) - {f.name for f in dataclasses.fields(cls)}
        if unknown:
            raise ValueError(
                f"unknown compression settings: {', '.join(sorted(map(str, unknown)))}"
            )
        if "mode" not in settings:
            raise ValueError(
                f"compression settings need a mode: one of {', '.join(MODES)}"
            )
        return cls(**settings)

    @property
    def lossy(self):
        """Whether data may be rounded."""
        return self.mode != "lossless"

    @property
    def blosc(self):
        """HDF5 filter arguments for Blosc2."""
        return dict(
            hdf5plugin.Blosc2(
                cname=self.codec, clevel=self.level, filters=_SHUFFLES[self.shuffle]
            )
        )


def compress_file(src, dst, settings, overwrite=False):
    """Compress an HDF5 result file.

    Args:
        src (str): Path of the uncompressed file.
        dst (str): Path of the compressed file to write.
        settings (str, dict or CompressionSettings): A mode name, or a mode with
            further settings.
        overwrite (bool): Replace `dst` if it exists.
    """
    settings = CompressionSettings.create(settings)
    with _output_file(dst, overwrite, src) as out, h5py.File(src, "r") as source:
        _compress(source, out, settings)


def decompress_file(src, dst, overwrite=False):
    """Decompress a file back to the plain HDF5 layout, with its original dtypes.

    Args:
        src (str): Path of the compressed file.
        dst (str): Path of the uncompressed file to write.
        overwrite (bool): Replace `dst` if it exists.
    """
    with _output_file(dst, overwrite, src) as out, h5py.File(src, "r") as source:
        _check_version(source, required=True)
        _decompress_group(source, out)


def load(path):
    """Read a result file, compressed or not, into memory.

    Args:
        path (str): Path of the file.

    Returns:
        dict: Nested dictionary following the file's layout: groups are
        dictionaries, datasets are arrays, and group attributes are plain values
        next to them. ``hdfwriter.write_hdf5`` writes it back to an equivalent
        file.
    """
    with h5py.File(path, "r") as source:
        _check_version(source)
        return _load_group(source)


def write_compressed(dst, data_dict, settings, overwrite=False):
    """Write a result dictionary to a compressed file.

    The result is the same as ``hdfwriter.write_hdf5`` followed by
    ``compress_file``.

    Args:
        dst (str): Path of the compressed file to write.
        data_dict (dict): Data to write, as for ``hdfwriter.write_hdf5``.
        settings (str, dict or CompressionSettings): See ``compress_file``.
        overwrite (bool): Replace `dst` if it exists.
    """
    settings = CompressionSettings.create(settings)
    with (
        _output_file(dst, overwrite) as out,
        _memory_file() as source,
    ):
        hdfwriter.write_group(source, data_dict)
        _compress(source, out, settings)


def _memory_file():
    """Open a new HDF5 file that is never written to disk."""
    return h5py.File(uuid.uuid4().hex, "w", driver="core", backing_store=False)


@contextlib.contextmanager
def _output_file(dst, overwrite, src=None):
    """Open a new HDF5 file that only appears as `dst` once fully written."""
    dst = os.fspath(dst)
    if os.path.exists(dst):
        if src is not None and os.path.samefile(src, dst):
            raise ValueError(f"source and destination are the same file: {dst}")
        if not overwrite:
            raise FileExistsError(f"{dst} exists; pass overwrite=True to replace it")
    directory, name = os.path.split(dst)
    partial = os.path.join(directory, f".{name}.{uuid.uuid4().hex}.tmp")
    try:
        with h5py.File(partial, "w") as out:
            yield out
        os.replace(partial, dst)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def _check_version(source, required=False):
    """Check that this code can read the (possibly uncompressed) open file."""
    version = source.attrs.get(_VERSION)
    if version is None:
        if required:
            raise ValueError(f"{source.filename} is not a compressed compgen file")
    elif version > FORMAT_VERSION:
        raise ValueError(
            f"{source.filename} uses compression format {version}; this compgen "
            f"reads up to {FORMAT_VERSION}"
        )


# --- Compression ---


def _compress(source, out, settings):
    """Compress the open file `source` into the empty open file `out`."""
    if _VERSION in source.attrs:
        raise ValueError("the file is already compressed")
    out.attrs[_VERSION] = FORMAT_VERSION
    out.attrs[_SETTINGS] = json.dumps(dataclasses.asdict(settings))
    projection = None if settings.keep_grid else _GridProjection(source)
    order = _element_order(source, settings) if settings.lossy else None
    _compress_group(source, out, settings, projection, order)
    if projection is not None and projection.used:
        _store_index(out[_GRID_FIELDS], _INDEX, projection.index, settings)
    if order is not None:
        _store_index(out[_MESH_FIELDS], _ORDER, order, settings)


def _compress_group(source, out, settings, projection, order):
    for key, value in source.attrs.items():
        out.attrs[key] = value
    for name, item in source.items():
        if isinstance(item, h5py.Group):
            _compress_group(item, out.create_group(name), settings, projection, order)
            continue
        data = item[()]
        if item.nbytes < settings.min_size or item.size == 0 or item.ndim == 0:
            stored = out.create_dataset(name, data=data)
        elif (
            projection is not None
            and not item.attrs  # rebuilt data has nowhere to keep them
            and projection.matches(item, data)
        ):
            out.attrs[_REBUILD_DTYPE] = data.dtype.str
            out.attrs[_SHAPE] = data.shape
            continue
        elif not (settings.lossy and _is_field(item)):
            stored = _store_exact(out, name, data, settings, settings.lossy)
        elif not np.isfinite(data).all():
            logger.warning(
                "%s has non-finite values: storing it without lossy compression",
                item.name,
            )
            stored = _store_exact(out, name, data, settings)
        else:
            on_mesh = item.name.startswith(f"/{_MESH_FIELDS}/")
            stored = _store_field(
                out,
                name,
                data,
                _base_shape(item),
                settings,
                order if on_mesh else None,
            )
        for key, value in item.attrs.items():
            stored.attrs[key] = value


def _is_field(dataset):
    """Whether a dataset is a full-field (mesh or grid) stimulus or response."""
    parts = dataset.name.strip("/").split("/")
    return (
        len(parts) == 5
        and "/".join(parts[:2]) in (_MESH_FIELDS, _GRID_FIELDS)
        and parts[2] in ("stimuli", "responses")
        and parts[4] == "data"
        and dataset.dtype.kind == "f"
    )


def _base_shape(dataset):
    """Tensor shape of a field, from the ``shape`` stored next to its data."""
    return tuple(int(n) for n in dataset.parent["shape"][()])


def _narrow(data, rounding):
    """Convert 64-bit data to 32 bits if that is exact, or if `rounding` is allowed."""
    if data.dtype == np.int64:
        info = np.iinfo(np.int32)
        if info.min <= data.min() and data.max() <= info.max:
            return data.astype(np.int32)
    elif data.dtype == np.float64:
        with np.errstate(over="ignore", invalid="ignore"):
            single = data.astype(np.float32)
            restored = single.astype(np.float64)
        # Bitwise, so that signed zeros and NaN payloads count too
        if np.array_equal(restored.view(np.int64), data.view(np.int64)):
            return single
        if rounding and np.array_equal(np.isfinite(restored), np.isfinite(data)):
            return single
    return data


def _store_exact(out, name, data, settings, rounding=False):
    """Store data in the smallest suitable dtype, with Blosc2 if the mode uses it."""
    stored = _narrow(data, rounding)
    options = {}
    if settings.mode != "lossy":
        options = settings.blosc
        # One chunk, or one per time step
        steps = data.ndim >= 3 or data.shape[0] == 1
        row_bytes = stored.nbytes // stored.shape[0]
        rows = 1 if steps else min(stored.shape[0], _MAX_CHUNK_BYTES // row_bytes)
        options["chunks"] = (max(rows, 1),) + stored.shape[1:]
    dataset = out.create_dataset(name, data=stored, **options)
    if stored.dtype != data.dtype:
        dataset.attrs[_DTYPE] = data.dtype.str
    return dataset


def _store_index(out, name, index, settings):
    """Store an index array of the compressor itself, with Blosc2 in every mode."""
    index = _narrow(index.astype(np.int64), False)
    return out.create_dataset(name, data=index, chunks=index.shape, **settings.blosc)


def _store_field(out, name, data, base_shape, settings, order=None):
    """Store a ``(steps, ...) + base_shape`` field with SZ3.

    Each component is scaled to [-1, 1]. The array is stored flat, with one chunk
    per component per step, so that each chunk is a single 1-D stream. It is flat
    because SZ3 does not compress chunks that have a dimension of length 1.
    `order`, if given, sorts the elements.
    """
    values = data.reshape(data.shape[0], -1, math.prod(base_shape))
    scale = np.abs(values).max(axis=(0, 1)).astype(np.float64)
    scale[scale == 0] = 1.0
    if order is not None:
        values = values[:, order]
    scaled = (values / scale).transpose(0, 2, 1).astype(np.float32)
    # Leave room for the rounding to float32, here and (for single precision
    # input) when restoring, so that the total error respects the bound.
    margin = 2.0**-24 if data.dtype == np.float64 else 2.0**-23
    dataset = out.create_dataset(
        name,
        data=scaled.ravel(),
        chunks=(values.shape[1],),
        **hdf5plugin.SZ3(absolute=settings.error_bound - margin),
    )
    dataset.attrs[_DTYPE] = data.dtype.str
    dataset.attrs[_SHAPE] = data.shape
    dataset.attrs[_SCALE] = scale
    if order is not None:
        dataset.attrs[_SORTED] = True
    return dataset


def _raster_order(coords, conn, material=None):
    """Order of the elements by material, then row by row through the domain.

    Rows run along the last axis. They are as wide as the elements of a regular
    mesh with the same number of elements, so about as wide as the actual ones.
    """
    n = max(round(len(conn) ** (1 / coords.shape[1])), 1)
    low, span = coords.min(axis=0), np.ptp(coords, axis=0)
    span[span == 0] = 1.0
    centroids = ((coords[conn].mean(axis=1) - low) / span * n).T
    # lexsort takes the most significant key last
    keys = [centroids[-1], *np.floor(centroids[:-1])[::-1]]
    if material is not None:
        keys.append(material)
    return np.lexsort(keys)


def _element_order(source, settings):
    """Element order to store the mesh fields in, or None to keep theirs.

    Sorting pays off for most meshes, but not all, and the order has to be
    stored too: compress the fields both ways and compare.
    """
    if _MESH_FIELDS not in source:
        return None
    unstructured = source["unstructured_mesh"]
    if "coords" not in unstructured or "connectivity" not in unstructured:
        return None
    conn = unstructured["connectivity"][()]
    fields = [
        group["data"]
        for kind in ("stimuli", "responses")
        for group in source[_MESH_FIELDS].get(kind, {}).values()
        if _is_field(group["data"])
        and group["data"].nbytes >= settings.min_size
        and group["data"].shape[1] == len(conn)
    ]
    if not fields:
        return None
    material = source[_MESH_FIELDS].get("material/data")
    if material is not None:
        material = material[()].reshape(-1)
        material = material if len(material) == len(conn) else None
    order = _raster_order(unstructured["coords"][()], conn, material)

    with _memory_file() as trial:
        kept, resorted = [], [_store_index(trial, "order", order, settings)]
        for i, field in enumerate(fields):
            data = field[()]
            if not np.isfinite(data).all():
                continue  # not stored with SZ3
            args = (data, _base_shape(field), settings)
            kept.append(_store_field(trial, f"kept{i}", *args))
            resorted.append(_store_field(trial, f"sorted{i}", *args, order))
        trial.flush()
        sizes = [
            sum(dataset.id.get_storage_size() for dataset in group)
            for group in (kept, resorted)
        ]
    return order if sizes[1] < sizes[0] else None


def _project(values, index, shape):
    """Grid array of `shape` from ``(steps, elements, ...)`` mesh data."""
    return values[:, index].reshape(shape)


class _GridProjection:
    """Finds the grid arrays that are projections of a mesh field.

    ``index`` is the mesh element of each grid cell. It is stored in the
    compressed file, not recomputed when reading: when several elements are
    equally close, the choice could differ between machines.
    """

    def __init__(self, source):
        self._source = source
        self._cells = None
        self.index = None
        self.used = False

    def matches(self, dataset, data):
        """Whether `data` can be rebuilt bit for bit from a mesh field."""
        prefix = f"/{_GRID_FIELDS}/"
        if not dataset.name.startswith(prefix) or not dataset.name.endswith("/data"):
            return False
        mesh_name = f"{_MESH_FIELDS}/{dataset.name.removeprefix(prefix)}"
        if mesh_name not in self._source or "shape" not in dataset.parent:
            return False
        field = self._source[mesh_name]
        per_cell = field.shape[0] * math.prod(_base_shape(dataset))
        if field.dtype != data.dtype or data.size % per_cell:
            return False
        if not self._locate(data.size // per_cell):
            return False
        rebuilt = _project(field[()], self.index, data.shape)
        if rebuilt.tobytes() != data.tobytes():
            return False
        self.used = True
        return True

    def _locate(self, cells):
        """Set ``index`` for a grid of `cells` cells; False if there is none."""
        if self._cells is None:
            self._cells = cells
            coords = self._source["unstructured_mesh/coords"][()]
            conn = self._source["unstructured_mesh/connectivity"][()]
            length = self._source[_GRID_FIELDS].attrs.get("lx")
            dim = coords.shape[1]
            n = round(cells ** (1 / dim))
            if length is not None and n**dim == cells:
                index = mesh.nearest_elements(coords, conn, float(length), n)
                self.index = index.astype(np.int64)
        return self.index is not None and cells == self._cells


# --- Decompression ---


def _read_dataset(dataset, cache):
    """Read a dataset of a compressed or plain file in its original form.

    `cache` is a dictionary that keeps the index arrays between calls.
    """
    data = dataset[()]
    if isinstance(data, np.generic):
        data = np.asarray(data)  # so that it is not mistaken for an attribute
    attrs = dataset.attrs
    if _SCALE in attrs:
        shape = tuple(int(n) for n in attrs[_SHAPE])
        scale = attrs[_SCALE]
        values = data.reshape(shape[0], len(scale), -1).astype(np.float64)
        values *= scale[:, None]
        values = values.transpose(0, 2, 1)
        if _SORTED in attrs:
            values = values[:, _read_unsort(dataset.file, cache)]
        data = np.ascontiguousarray(values).reshape(shape)
    if _DTYPE in attrs:
        data = data.astype(attrs[_DTYPE])
    return data


def _read_unsort(root, cache):
    """Position in the sorted order of each element of the original order."""
    if _ORDER not in cache:
        cache[_ORDER] = np.argsort(root[_MESH_FIELDS][_ORDER][()])
    return cache[_ORDER]


def _rebuild(group, cache):
    """Rebuild the omitted ``data`` of a grid field group."""
    root = group.file
    if _INDEX not in cache:
        cache[_INDEX] = root[_GRID_FIELDS][_INDEX][()]
    field = group.name.removeprefix(f"/{_GRID_FIELDS}/")
    values = _read_dataset(root[f"{_MESH_FIELDS}/{field}/data"], cache)
    data = _project(values, cache[_INDEX], tuple(group.attrs[_SHAPE]))
    return data.astype(group.attrs[_REBUILD_DTYPE])


def _read_group(group, cache):
    """Yield the original ``(name, item)`` pairs of a group; an item is a
    subgroup or a ``(array, attributes)`` pair."""
    for name, item in group.items():
        if isinstance(item, h5py.Group):
            yield name, item
        elif not name.startswith(_PREFIX):
            yield name, (_read_dataset(item, cache), _original_attrs(item))
    if _REBUILD_DTYPE in group.attrs:
        yield "data", (_rebuild(group, cache), {})


def _original_attrs(item):
    return {k: v for k, v in item.attrs.items() if not k.startswith(_PREFIX)}


def _decompress_group(source, out, cache=None):
    cache = {} if cache is None else cache
    for key, value in _original_attrs(source).items():
        out.attrs[key] = value
    for name, item in _read_group(source, cache):
        if isinstance(item, h5py.Group):
            _decompress_group(item, out.create_group(name), cache)
        else:
            data, attrs = item
            dataset = out.create_dataset(name, data=data)
            for key, value in attrs.items():
                dataset.attrs[key] = value


def _load_group(source, cache=None):
    cache = {} if cache is None else cache
    loaded = {
        key: value.item() if isinstance(value, np.generic) else value
        for key, value in _original_attrs(source).items()
    }
    for name, item in _read_group(source, cache):
        if isinstance(item, h5py.Group):
            loaded[name] = _load_group(item, cache)
        else:
            loaded[name] = item[0]
    return loaded
