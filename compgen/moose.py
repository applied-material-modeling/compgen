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

"""Interfaces for running physics templates and postprocessing outputs."""

import os
import os.path
import json
import shutil
import signal
import subprocess
import logging

import numpy as np
import exodusii

from compgen import materials, temp
from compgen.exoutil import get_element_field
from compgen.tensors import assemble_tensor

logger = logging.getLogger(__name__)


MODES = ("cpu", "gpu")

# Keys of a physics' "gpu" settings block that only make sense in gpu mode, so they are not
# merged into the top-level settings.
_GPU_ONLY_KEYS = ("template",)


def get_physics(
    name, settings_name="settings.json", template_name="template.i", mode="cpu"
):
    """Return the absolute path to the template and the options set for a given physics

    In ``"gpu"`` mode the physics' settings file must contain a ``"gpu"`` block. Its entries
    override the top-level settings (its ``"template"`` entry, default ``template_gpu.i``,
    names the GPU template).

    Args:
        name (str): Name of the physics template.  Can include / subdirectories.

    Keyword Args:
        settings_name (str): Name of the settings file within the physics directory.
        template_name (str): Name of the template file within the physics directory (cpu mode).
        mode (str): ``"cpu"`` (the original templates) or ``"gpu"`` (Kokkos/device PETSc
            templates).
    """
    base = os.path.join(os.path.dirname(__file__), "physics", name)
    if not os.path.isdir(base):
        raise ValueError(f"Physics '{name}' not found.")
    if mode not in MODES:
        raise ValueError(f"Unknown MOOSE mode '{mode}'; expected one of {MODES}.")

    with open(os.path.join(base, settings_name), "r", encoding="utf-8") as f:
        settings = json.load(f)
    gpu = settings.pop("gpu", None)

    if mode == "gpu":
        if gpu is None:
            raise ValueError(
                f"Physics '{name}' has no GPU version; run it with moose.mode = 'cpu'."
            )
        settings.update({k: v for k, v in gpu.items() if k not in _GPU_ONLY_KEYS})
        template_name = gpu.get("template", "template_gpu.i")

    return os.path.join(base, template_name), settings


def supports_mode(name, mode):
    """Whether a physics has a template for the given mode ("cpu" or "gpu")."""
    try:
        get_physics(name, mode=mode)
    except ValueError:
        return False
    return True


def material_property_substitutions(material_properties, physics_properties):
    """Generate substitutions for material properties.

    Args:
        material_properties (dict): Dictionary defining material properties for materials A and B.
        physics_properties (dict): Dictionary defining physics properties.

    Each substitution entry is either one input-file path or a list of paths that all receive
    the same value.
    """

    def _subs(paths, value):
        if isinstance(paths, str):
            paths = [paths]
        return [f"{path}={value}" for path in paths]

    # The templates take Young's modulus and Poisson's ratio; convert the other pairs.
    props_a = materials.resolve_elastic_constants(material_properties["A"])
    props_b = materials.resolve_elastic_constants(material_properties["B"])

    subs = []
    for ind, prop in enumerate(physics_properties["bulk_material_properties"]):
        if prop not in props_a:
            raise ValueError(f"Material property '{prop}' not defined for material A.")
        if prop not in props_b:
            raise ValueError(f"Material property '{prop}' not defined for material B.")

        subs += _subs(
            physics_properties["material_A_substitutions"][ind],
            props_a[prop],
        )
        subs += _subs(
            physics_properties["material_B_substitutions"][ind],
            props_b[prop],
        )

    for ind, prop in enumerate(
        physics_properties.get("interface_material_properties", [])
    ):
        if prop not in material_properties.get("AB", {}):
            raise ValueError(
                f"Material property '{prop}' not defined for material interface AB."
            )

        subs += _subs(
            physics_properties["interface_substitutions"][ind],
            material_properties["AB"][prop],
        )

    return subs


def target_substitutions(
    target,
    number_of_targets,
    target_substitution,
    target_name,
    zero_name,
):
    """Generate substitutions for a given target.

    Args:
        target (int): Target index.
        number_of_targets (int): Total number of targets.
        target_substitution (str | list[str]): Input-file path receiving the space-separated
            list of target values, or a list of ``number_of_targets`` paths that each receive
            one value (e.g. top-level variables ``['exx', 'exy', 'eyy']``).
        target_name (str): Name of the target variable.
        zero_name (str): Name of the zero variable.
    """
    subs = []
    for i in range(number_of_targets):
        if i == target:
            subs.append(target_name)
        else:
            subs.append(zero_name)

    if isinstance(target_substitution, str):
        return [f"{target_substitution}='{' '.join(subs)}'"]

    if len(target_substitution) != number_of_targets:
        raise ValueError(
            f"Expected {number_of_targets} target substitution paths, "
            f"got {len(target_substitution)}."
        )
    return [f"{path}={value}" for path, value in zip(target_substitution, subs)]


def output_subsitutions(target, output_substitution, output_name):
    """Generate substitutions for output variables.

    Args:
        target (int): Target index.
        output_substitution (str): Substitution template for the output.
        output_name (str): Base name for output
    """
    return [f"{output_substitution}={output_name}_{target}"]


def simplify_mesh(mesh):
    """Simplify the mesh file into a simpler format.

    Args:
        mesh (str): Path to the input mesh file.
    """
    with exodusii.File(mesh, mode="r") as exo:
        coords = np.copy(exo.get_coords()[:])
        conn_a = exo.get_element_conn(1)
        conn_b = exo.get_element_conn(2)

    conn = np.concatenate((conn_a, conn_b), axis=0)
    material = np.ones(conn.shape[0], dtype=bool)
    material[len(conn_a) :] = 0  # Material B

    # Screw you 1 indexing
    return {
        "coords": coords,
        "connectivity": conn - 1,
        "element_fields": {
            "material": {
                "type": "scalar",
                "shape": tuple(),
                "data": material[np.newaxis, :],
            }
        },
    }


def append_field_results(mesh, physics, output_exo):
    """Append field results from the MOOSE output to the simplified mesh.

    Args:
        mesh (dict): Simplified mesh dictionary.
        physics (str): Name of the physics template.  Can include / subdirectories.
        output_exo (str): Path to the output Exodus file.
    """
    _, physics_settings = get_physics(physics)

    with exodusii.File(output_exo, mode="r") as exo:
        mesh["element_fields"]["stimuli"] = {}
        for field, info in physics_settings["stimuli_fields"].items():
            mesh["element_fields"]["stimuli"][field] = assemble_tensor(
                info["type"],
                int(info["dim"]),
                [get_element_field(exo, comp) for comp in info["field_components"]],
            )
        mesh["element_fields"]["responses"] = {}
        for field, info in physics_settings["response_fields"].items():
            mesh["element_fields"]["responses"][field] = assemble_tensor(
                info["type"],
                int(info["dim"]),
                [get_element_field(exo, comp) for comp in info["field_components"]],
            )

    return mesh


def generalized_stimuli_and_forces(physics, output_csv):
    """Extract generalized stimuli and forces from the MOOSE output CSV.

    Args:
        physics (str): Name of the physics template.  Can include / subdirectories.
        output_csv (str): Path to the output CSV file.
    """
    _, physics_settings = get_physics(physics)

    data = np.genfromtxt(output_csv, delimiter=",", names=True)

    stimuli = {}
    for field, info in physics_settings["stimuli_fields"].items():
        stimuli[field] = assemble_tensor(
            info["type"],
            int(info["dim"]),
            [data[comp] for comp in info["postprocessor_components"]],
        )

    responses = {}
    for field, info in physics_settings["response_fields"].items():
        responses[field] = assemble_tensor(
            info["type"],
            int(info["dim"]),
            [data[comp] for comp in info["postprocessor_components"]],
        )

    return {"stimuli": stimuli, "responses": responses}


def extract_physics_data(physics):
    """Extract physics data from the physics settings.

    Args:
        physics (str): Name of the physics template.  Can include / subdirectories.
    """
    _, physics_settings = get_physics(physics)
    return {
        "type": physics_settings["type"],
        "name": os.path.basename(physics),
        "dimension": int(os.path.split(physics)[-2][0]),
        "stimuli": physics_settings["stimuli_fields"],
        "responses": physics_settings["response_fields"],
    }


def process_output(physics, mesh, material_properties, output_exo, output_csv):
    """Process the output from a MOOSE simulation into partial (unstructured grid) data.

    Args:
        physics (str): Name of the physics template.  Can include / subdirectories.
        mesh (str): Path to the input mesh file.
        material_properties (dict): Dictionary defining material properties for materials A and B.
        output_exo (str): Path to the output Exodus file.
        output_csv (str): Path to the output CSV file.
    """
    # Convert the exodus output to a simpler unstructured mesh format
    simple_mesh = simplify_mesh(mesh)
    simple_mesh = append_field_results(simple_mesh, physics, output_exo)

    # Extract generalized stimuli and forces from the CSV output
    output_csv_data = generalized_stimuli_and_forces(physics, output_csv)

    return {
        "physics": extract_physics_data(physics),
        "unstructured_mesh": simple_mesh,
        "generalized": output_csv_data,
        "material_properties": material_properties,
    }


TERMINATE_GRACE_S = 30


def _terminate_process_group(proc, grace_s=TERMINATE_GRACE_S):
    """Stop a timed-out MOOSE launch and all of its MPI ranks.

    SIGTERM goes to the launcher's process group first. Launchers whose ranks are not
    their own descendants need this: HPE Cray PALS (Aurora's ``mpiexec``) has the ranks
    started by the PALS daemon, so only a catchable signal lets ``mpiexec`` forward it
    and tear the application down; a bare SIGKILL of ``mpiexec`` leaves the ranks
    running on their GPUs. If the group is still alive after ``grace_s`` seconds it is
    SIGKILLed (this alone is enough for e.g. mpirun -> hydra_pmi_proxy -> ranks).
    """
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        proc.communicate()
        return
    for sig, wait_s in ((signal.SIGTERM, grace_s), (signal.SIGKILL, None)):
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            break
        try:
            proc.communicate(timeout=wait_s)  # reap (and drain any captured output)
            return
        except subprocess.TimeoutExpired:
            continue
    proc.communicate()


def _run_moose_command(cmd, env, capture, timeout_s):
    """Run a single MOOSE command, stopping the whole process tree on timeout.

    ``subprocess.run(timeout=...)`` only kills the direct child (e.g. ``mpirun``);
    the MPI ranks it spawned would be orphaned and keep running. Launching the
    command in its own session and signalling the process group on timeout tears the
    whole tree down (see ``_terminate_process_group``).

    Args:
        cmd (list[str]): Command and arguments.
        env (dict): Environment for the subprocess.
        capture (bool): Capture stdout/stderr instead of inheriting them.
        timeout_s (float | None): Wall-clock limit in seconds; ``None`` disables it.

    Raises:
        subprocess.TimeoutExpired: The command exceeded ``timeout_s`` (tree killed).
        subprocess.CalledProcessError: The command exited with a non-zero code.
    """
    pipe = subprocess.PIPE if capture else None
    with subprocess.Popen(
        cmd, env=env, stdout=pipe, stderr=pipe, start_new_session=True
    ) as proc:
        try:
            out, err = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _terminate_process_group(proc)
            raise
        if proc.returncode != 0:
            raise subprocess.CalledProcessError(
                proc.returncode, cmd, output=out, stderr=err
            )


GPU_SLOT_ENV = "COMPGEN_GPU_SLOT"


def moose_mode(settings):
    """The MOOSE mode ("cpu" or "gpu") from ``settings["moose"]["mode"]`` (default "cpu")."""
    mode = settings.get("moose", {}).get("mode", "cpu")
    if mode not in MODES:
        raise ValueError(f"Unknown MOOSE mode '{mode}'; expected one of {MODES}.")
    return mode


def moose_device(settings):
    """The compute device for gpu mode, from ``settings["moose"]["device"]`` (e.g. "xpu")."""
    device = settings.get("moose", {}).get("device")
    if not device:
        raise ValueError(
            "MOOSE gpu mode needs a device: set moose.device (e.g. 'xpu' or 'cuda')."
        )
    return device


def gpu_ranks_per_run(settings):
    """MPI ranks (one per device) used by each MOOSE run in gpu mode."""
    gpu = settings.get("gpu", {})
    if "ranks_per_run" in gpu:
        return int(gpu["ranks_per_run"])
    if "mpi" in settings:
        return int(settings["mpi"].get("ranks", 1))
    return 1


def check_gpu_capacity(settings, nthreads):
    """Check that ``nthreads`` concurrent runs fit on the node's devices in gpu mode.

    Args:
        settings (dict): Global settings dict.
        nthreads (int): Number of concurrent workers (each gets one device slot).
    """
    if moose_mode(settings) != "gpu":
        return
    moose_device(settings)
    devices = settings.get("gpu", {}).get("devices_per_node")
    if devices is None:
        return
    needed = nthreads * gpu_ranks_per_run(settings)
    if needed > int(devices):
        raise ValueError(
            f"gpu mode: {nthreads} concurrent runs x {gpu_ranks_per_run(settings)} ranks "
            f"need {needed} devices, but gpu.devices_per_node = {devices}."
        )


def gpu_bind_script():
    """Path to the wrapper that gives each MPI rank its own device (see gpu_bind.sh)."""
    return os.path.join(os.path.dirname(__file__), "share", "gpu_bind.sh")


def build_moose_command(settings, args, slot=None):
    """Form the command line and environment for one MOOSE run.

    In cpu mode this is ``[mpi ...] moose <options> <args>``.

    In gpu mode each run gets a block of ``ranks_per_run`` consecutive devices starting at
    ``slot * ranks_per_run`` (the slot is unique per concurrent worker, see
    ``runner.run``). Each rank is pinned to one device by ``gpu_bind.sh`` (or
    ``gpu.wrapper``), which sets ``gpu.visible_devices_env`` (default ``ZE_AFFINITY_MASK``)
    to ``offset + local rank``. If ``gpu.cpu_bind`` lists one CPU core range per device, the
    ranks are also bound to the cores of their devices (``--cpu-bind=list:...``, as used by
    Aurora's mpiexec). ``--compute-device=<moose.device>`` is added to the MOOSE options.

    Args:
        settings (dict): Global settings dict.
        args (list[str]): MOOSE arguments (input file and substitutions).

    Keyword Args:
        slot (int): Device slot; defaults to the ``COMPGEN_GPU_SLOT`` environment variable
            (set per worker by the runner) or 0.

    Returns:
        tuple: (command list, environment dict)
    """
    moose = settings["moose"]
    cmd = [moose["executable"]] + moose.get("options", []) + list(args)
    env = dict(os.environ) | moose.get("environment", {})
    mpi = settings.get("mpi")

    if moose_mode(settings) != "gpu":
        if mpi is not None:
            cmd = (
                [mpi["executable"], mpi["rank_command"], str(mpi["ranks"])]
                + mpi.get("extra_args", [])
                + cmd
            )
        return cmd, env

    cmd.append(f"--compute-device={moose_device(settings)}")

    gpu = settings.get("gpu", {})
    if slot is None:
        slot = int(os.environ.get(GPU_SLOT_ENV, "0"))
    ranks = gpu_ranks_per_run(settings)
    first = slot * ranks
    devices = gpu.get("devices_per_node")
    if devices is not None and first + ranks > int(devices):
        raise ValueError(
            f"gpu mode: slot {slot} needs devices {first}..{first + ranks - 1}, but "
            f"gpu.devices_per_node = {devices}."
        )

    env |= gpu.get("environment", {})
    env["COMPGEN_DEVICE_OFFSET"] = str(first)
    env["COMPGEN_VISIBLE_DEVICES_ENV"] = gpu.get(
        "visible_devices_env", "ZE_AFFINITY_MASK"
    )
    wrapper = gpu.get("wrapper", ["bash", gpu_bind_script()])
    if isinstance(wrapper, str):
        wrapper = [wrapper]

    if mpi is None:
        if ranks != 1:
            raise ValueError(
                "gpu mode with more than one rank per run needs an 'mpi' section."
            )
        return wrapper + cmd, env

    launch = [mpi["executable"], mpi["rank_command"], str(ranks)] + mpi.get(
        "extra_args", []
    )
    cpu_bind = gpu.get("cpu_bind")
    if cpu_bind:
        if first + ranks > len(cpu_bind):
            raise ValueError(
                f"gpu.cpu_bind lists {len(cpu_bind)} core ranges but slot {slot} uses "
                f"devices {first}..{first + ranks - 1}."
            )
        launch.append("--cpu-bind=list:" + ":".join(cpu_bind[first : first + ranks]))
    return launch + wrapper + cmd, env


def _select_load_cases(load_cases, ntotal, physics):
    """Indices of the load cases to run: all ``ntotal``, or the validated ``load_cases``."""
    if load_cases is None:
        return list(range(ntotal))
    targets = [int(t) for t in load_cases]
    bad = [t for t in targets if not 0 <= t < ntotal]
    if bad or not targets or len(set(targets)) != len(targets):
        raise ValueError(
            f"load_cases must be distinct indices in [0, {ntotal}) for physics "
            f"'{physics}', got {list(load_cases)}."
        )
    return targets


def execute_moose_simulations(  # pylint: disable=too-many-locals
    physics,
    mesh,
    material_properties,
    settings=None,
    output_name="output",
    problem_id=None,
    load_cases=None,
):
    """
    Execute the MOOSE simulations for a given physics template and mesh.

    Args:
        physics (str): Name of the physics template.  Can include / subdirectories.
        mesh (str): Path to the input mesh file.
        material_properties (dict): Dictionary defining material properties for materials A and B.

    Keyword Args:
        settings (dict): Global settings dict
        output_name (str): Base name for output files
        problem_id (str): Problem UUID, used only to tag per-load-case log messages
            so failures/timeouts are greppable by problem.
        load_cases (list[int]): Indices of the load cases to run, in the physics' load
            ordering. Default (None) runs every load case. Results keep their original
            indices, so a subset writes the same file suffixes as a full run.
    """
    if settings is None:
        settings = {}

    mode = moose_mode(settings)
    template_input, physics_settings = get_physics(physics, mode=mode)

    # Temp storage
    with temp.TempDirectory(settings) as (cwd, tmpdir):
        # Need the mesh and the template
        shutil.copy(os.path.join(cwd, mesh), os.path.join(tmpdir, "mesh.exo"))
        shutil.copy(os.path.join(cwd, template_input), os.path.join(tmpdir, "input.i"))

        # Form the substitutions for material properties
        mat_subs = material_property_substitutions(
            material_properties,
            physics_settings["material_properties"],
        )

        outputs = []

        sub_type = physics_settings.get("substitution_mode", "iterative")
        if sub_type == "dictlist":
            sub_dict = physics_settings["substitution_dictionary"]
            # Check that all values in the dictionary have the same length
            lengths = [len(v) for v in sub_dict.values()]
            if len(set(lengths)) != 1:
                raise ValueError(
                    "All values in the substitution dictionary must have the same length."
                )
            N = lengths[0]
        elif sub_type == "iterative":
            N = int(physics_settings["number_of_targets"])
        else:
            raise ValueError(f"Unknown substitution mode '{sub_type}'.")

        # Per-load-case wall-clock limit. The config value is in MINUTES; an
        # absent value or any value <= 0 means no timeout.
        timeout_min = settings.get("moose", {}).get("timeout")
        timeout_s = timeout_min * 60 if timeout_min and timeout_min > 0 else None

        targets = _select_load_cases(load_cases, N, physics)

        for target in targets:
            if sub_type == "dictlist":
                target_subs = [f"{key}={sub_dict[key][target]}" for key in sub_dict]
            elif sub_type == "iterative":
                target_subs = target_substitutions(
                    target,
                    physics_settings["number_of_targets"],
                    physics_settings["target_substitution"],
                    physics_settings["target_name"],
                    physics_settings["zero_name"],
                )
            else:
                raise ValueError(f"Unknown substitution mode '{sub_type}'.")
            output_subs = output_subsitutions(
                target,
                physics_settings["output_substitution"],
                output_name,
            )
            cmd, env = build_moose_command(
                settings,
                ["-i", "input.i"] + mat_subs + target_subs + output_subs,
            )

            try:
                _run_moose_command(
                    cmd,
                    env=env,
                    capture=(not settings.get("verbose", False)),
                    timeout_s=timeout_s,
                )
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as e:
                # A timeout means the solve exceeded the configured wall-clock
                # limit (typically stuck in time-step cutback) and the whole
                # process tree has been killed; a non-zero exit code means a
                # non-converged (or otherwise failed) solve.  With
                # moose.allow_partial_loads, skip just this load case and keep the
                # loads that already succeeded.
                reason = (
                    f"exceeded the {timeout_min:g}-minute timeout"
                    if isinstance(e, subprocess.TimeoutExpired)
                    else f"did not converge (exit code {e.returncode})"
                )
                # By default a failed load case fails the whole structure (main's
                # behavior), so every written result has all N load cases.
                if not settings["moose"].get("allow_partial_loads", False):
                    raise RuntimeError(
                        f"Load case {target} of physics '{physics}' {reason}."
                    ) from e
                logger.warning(
                    "Problem %s: Load case %d of physics '%s' %s; skipping this "
                    "load and continuing.",
                    problem_id,
                    target,
                    physics,
                    reason,
                )
                continue

            # Open the copy in the temp dir; `mesh` is relative to the original cwd.
            result = process_output(
                physics,
                "mesh.exo",
                material_properties,
                f"{output_name}_{target}.e",
                f"{output_name}_{target}.csv",
            )
            # Tag the result with its load index (and load values when available)
            # so downstream output keeps a 1-to-1 index <-> load correspondence
            # even when some load cases are skipped.
            result["index"] = target
            if sub_type == "dictlist":
                result["loads"] = {key: sub_dict[key][target] for key in sub_dict}
            outputs.append(result)

    if not outputs:
        raise RuntimeError(
            f"All {len(targets)} load cases failed to converge for physics '{physics}'."
        )

    return outputs
