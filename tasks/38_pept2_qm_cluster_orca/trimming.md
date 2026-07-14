status: ok

# pept2_qm_cluster_orca

## Files Checked
- `environment/inputs/structure.pdb`: 11,423,799 bytes original; 11,423,799 bytes final.
- `environment/inputs/ligand.sdf`: 6,401 bytes original; 6,401 bytes final.
- Total regular-file input size: 11,430,200 bytes original; 11,430,200 bytes final (10.90 MiB, 11.43 MB).
- `.xtc` files found: None.

## Actions Taken
- No `.xtc` files were present, so no GROMACS trimming was required.
- Skip values used: None.
- Commands used:
  - `find .loops/proto-tasks/pept2_qm_cluster_orca/environment/inputs -type f -printf '%s\t%p\n'`
  - `find .loops/proto-tasks/pept2_qm_cluster_orca/environment/inputs -type f -name '*.xtc' -printf '%s\t%p\n'`
- No files under `environment/inputs` were modified.

## Readiness
- Total input size: 11,430,200 bytes (10.90 MiB, 11.43 MB), below 2 GB.
- XTC files over 40 MB: None.
- XTC files trimmed: None.
- Unsupported oversized condition: None.

## Missing / Feedback Needed
None