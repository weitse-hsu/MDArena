status: ok

# traj_ana_pept2_pca_cv_suitability

## Files Checked
- `environment/inputs/reference_structure.pdb`: 35,841 bytes original, 35,841 bytes final.
- `environment/inputs/structure.gro`: 9,750,863 bytes original, 9,750,863 bytes final.
- `environment/inputs/tip_base_cv.dat`: 1,913 bytes original, 1,913 bytes final.
- `environment/inputs/trajectory.xtc`: 13,274,278,120 bytes original, 38,104,912 bytes final.

## Actions Taken
- Sourced GROMACS with `source "$HOME/.local/gromacs/2026.2/bin/GMXRC"` and confirmed `gmx --version` reported GROMACS 2026.2.
- No existing `.tpr` was present in `environment/inputs`; used `structure.gro` as the `trjconv -s` structure.
- Initial oversized XTC estimate used `max(2, ceil(13274.278120 MB / 40 MB)) = 332`.
- Ran `cd .loops/proto-tasks/traj_ana_pept2_pca_cv_suitability/environment/inputs && printf 'System\n' | gmx trjconv -s structure.gro -f trajectory.xtc -o trajectory.trim.xtc -skip 332`.
- The `-skip 332` output was 40,220,828 bytes, slightly above the decimal 40 MB threshold, so the skip value was increased.
- Ran `cd .loops/proto-tasks/traj_ana_pept2_pca_cv_suitability/environment/inputs && printf 'System\n' | gmx trjconv -s structure.gro -f trajectory.xtc -o trajectory.trim2.xtc -skip 350`.
- Verified `trajectory.trim2.xtc` was 38,104,912 bytes, replaced `trajectory.xtc` in place with it, and removed the temporary `trajectory.trim.xtc`.

## Readiness
- Oversized inputs: None remain.
- XTC files trimmed: `environment/inputs/trajectory.xtc` from 13,274,278,120 bytes to 38,104,912 bytes using final skip value 350.
- Unsupported oversized files: None.

## Missing / Feedback Needed
None