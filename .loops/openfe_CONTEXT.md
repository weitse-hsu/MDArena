# OpenFE: export a full hybrid-system PDB from a dry setup run

This note records the working route for inspecting an OpenFE RBFE complex setup with all components present: protein, hybrid ligand, waters, and ions. It is based on the `fep_openfe_rbfe_dhodh` OpenFE 1.12.0 artifacts from `tmp_container_20260710192331` and the dry-run scratch directory `tmp_dry_protocol_full2`.

## Why not use `openfe quickrun --dry`

OpenFE 1.12.0 does not provide an `openfe quickrun --dry` CLI flag. The `dry` flag is on protocol unit Python `run()` methods.

For this task, calling `HybridTopologySetupUnit.run(dry=True, ...)` was enough to build the hybrid system and positions for visualization. Calling `HybridTopologyMultiStateSimulationUnit.run(dry=True, ...)` still tried to resolve the configured OpenMM compute platform first; with `compute_platform = "cuda"` and no CUDA platform available in the Docker environment, it failed before producing the desired inspection output.

## Why the default `hybrid_system.pdb` can miss waters

The PDB written by OpenFE under `shared/.../hybrid_system.pdb` is a selected/debug structure, not necessarily the full topology. In this task it omitted waters. The transformation settings contained `output_indices: "not water"`, and the serialized quickrun result reported a selected structure with far fewer atoms than the full hybrid system.

The full setup result still contained every particle. The observed dry setup for `rbfe_lig1_complex_lig3_complex.json` had:

- `36,684` particles / atoms
- `10,727` residues
- water present as `30,888` `HOH` atoms
- ions present as `35` `CL` atoms and `28` `NA` atoms

Use the raw setup outputs instead:

- `setup_result["hybrid_factory"].hybrid_topology`
- `setup_result["hybrid_system"]`
- `setup_result["hybrid_positions"]`

`hybrid_factory.hybrid_topology` is an MDTraj topology, not an OpenMM topology, so `openmm.app.PDBFile.writeFile()` is the wrong writer for the full export. Use MDTraj.

## Minimal export script

Run this inside the OpenFE environment/container that can load the transformation JSON and has `mdtraj`, `numpy`, and `openmm` installed.

```python
#!/usr/bin/env python3
from pathlib import Path
import sys

import mdtraj as md
import numpy as np
import openfe
from openmm import unit


if len(sys.argv) not in {3, 4}:
    raise SystemExit(
        "usage: export_full_hybrid_pdb.py TRANSFORMATION_JSON OUT_PDB [WORK_DIR]"
    )

transformation_json = Path(sys.argv[1])
out_pdb = Path(sys.argv[2])
work_dir = Path(sys.argv[3]) if len(sys.argv) == 4 else Path("dry_openfe_pdb")
shared = work_dir / "shared"
scratch = work_dir / "scratch"
shared.mkdir(parents=True, exist_ok=True)
scratch.mkdir(parents=True, exist_ok=True)
out_pdb.parent.mkdir(parents=True, exist_ok=True)

transformation = openfe.Transformation.from_json(transformation_json)
dag = transformation.create()

setup_units = [
    unit_obj
    for unit_obj in dag.protocol_units
    if unit_obj.__class__.__name__ == "HybridTopologySetupUnit"
]
if len(setup_units) != 1:
    raise RuntimeError(f"expected one setup unit, found {len(setup_units)}")

setup_unit = setup_units[0]
inputs = getattr(setup_unit, "inputs", None)
if inputs is None:
    inputs = getattr(setup_unit, "_inputs")

setup_result = setup_unit.run(
    dry=True,
    shared_basepath=shared,
    scratch_basepath=scratch,
    **inputs,
)

# Some execution paths return a ProtocolUnitResult-like object; direct unit dry-runs
# in this task returned a dict. Normalize either shape.
if hasattr(setup_result, "outputs"):
    setup_result = setup_result.outputs

hybrid_topology = setup_result["hybrid_factory"].hybrid_topology
hybrid_positions = setup_result["hybrid_positions"]
hybrid_system = setup_result["hybrid_system"]

xyz_nm = hybrid_positions.value_in_unit(unit.nanometer)
traj = md.Trajectory(np.asarray([xyz_nm]), hybrid_topology)
traj.save_pdb(str(out_pdb))

print("particles", hybrid_system.getNumParticles())
print("atoms", hybrid_topology.n_atoms)
print("residues", hybrid_topology.n_residues)
print("wrote", out_pdb)
```

Example for this task:

```bash
python export_full_hybrid_pdb.py \
  /app/outputs/transformations/rbfe_lig1_complex_lig3_complex.json \
  /dry/full_hybrid_system.pdb \
  /dry/work
```

The previously generated full PDB is at:

```text
/biggin/b211/reub0138/Projects/LLMsxFEP/MDArena/.loops/proto-tasks/fep_openfe_rbfe_dhodh/tmp_dry_protocol_full2/full_hybrid_system.pdb
```

## Quick PyMOL view

```bash
pymol /biggin/b211/reub0138/Projects/LLMsxFEP/MDArena/.loops/proto-tasks/fep_openfe_rbfe_dhodh/tmp_dry_protocol_full2/full_hybrid_system.pdb
```

Useful PyMOL commands:

```pml
hide everything
show cartoon, polymer
show sticks, resn UNK
show spheres, resn NA+CL
show lines, resn HOH
zoom resn UNK, 10
```

## Practical cautions

- Prefer the setup unit dry run for inspection; do not dry-run the simulation unit unless the protocol's configured OpenMM platform is available or changed to a local platform.
- The full MDTraj export and the OpenFE debug `hybrid_system.pdb` can legitimately differ in atom count because the debug PDB may honor output selections.
- Scratch directories created through Docker may be owned by root/nobody on the host.
- The example task image with OpenFE 1.12.0 was `container-test-task-fep-openfe-rbfe-dhodh-20260710192331:latest`.
