# Data Provenance

MDArena's own material is released under the MIT License (see [LICENSE](../LICENSE)),
**to the extent we hold rights in it**. This file records the third-party
scientific data redistributed here and the citations its authors ask for.

## Force fields and parameter sets

| Component | Tasks | Source and terms |
|---|---|---|
| `charmm36-jul2022.ff` | 46, 47 | CHARMM36 (July 2022), GROMACS port by András Wacha via [charmm2gmx](https://gitlab.com/awacha/charmm2gmx) (BSD-3-Clause), based on the original port by Raman, Lemkul, Best and MacKerell. Upstream force-field files are **MIT** ([mackerell-lab/charmm36-force-field](https://github.com/mackerell-lab/charmm36-force-field)). Includes CGenFF 4.6 parameters. Cite: Wacha & Lemkul, *J. Chem. Inf. Model.* 63, 4246 (2023). |
| `amber99sb-star-ildn-mut.ff` | 09, 39 | AMBER99SB\*-ILDN with mutation support. The bundled `forcefield.doc` asks that Lindorff-Larsen, Piana, Palmo, Maragakis, Klepeis, Dror & Shaw be cited. |
| `oplsaa_dec.ff` | 18 | OPLS-AA/L with decane parameters; OPLS-AA/L ships with GROMACS (LGPL-2.1). |
| `toppar/` trees, lipid `.itp` files | 09, 23, 25–27, 29, 30, 33–37, 39, 46, 49 | CHARMM-GUI–style output; derived parameters inherit the CHARMM36 terms above. |

## Ligand structures

The 3D coordinates shipped under `environment/inputs/ligands/` were generated
locally (RDKit and PyMOL writer signatures, no upstream metadata) rather than
redistributed from any collection. The *compounds* are from published
medicinal-chemistry work — the file names are the papers' own compound numbering
(`11a`–`13b` for D3, `4g`–`4r` for A2A, `6`–`17` for mGlu5, numeric IDs for
OX2R) — and those publications should be cited per task.

`38_pept2_qm_cluster_orca/environment/inputs/ligand.sdf` is amoxicillin,
PubChem CID [33613](https://pubchem.ncbi.nlm.nih.gov/compound/33613) (public domain).

## Experimental structures (Protein Data Bank)

wwPDB/RCSB release structural data without copyright restriction, so
redistribution is unrestricted. The obligation is citation, and it applies
equally to processed derivatives. Citations below are from each file's `JRNL`
records.

| Task | PDB ID | Primary citation |
|---|---|---|
| 03 | 3PWH | *Structure* 19, 1283 (2011), doi:10.1016/j.str.2011.06.014 |
| 07 | 6X8F | *J. Med. Chem.* 63, 13561 (2020), doi:10.1021/acs.jmedchem.0c00948 |
| 13 | 1A6M | *Biophys. J.* 77, 2153 (1999) |
| 21 | 4S0V | *Nature* 519, 247 (2015), doi:10.1038/nature14035 |
| 21 | 5WQC, 5WS3 | *Structure* 26, 7 (2018), doi:10.1016/j.str.2017.11.005 |
| 23, 37 | 4EIY | *Science* 337, 232 (2012), doi:10.1126/science.1219218 |
| 25 | 5CGC | *J. Med. Chem.* 58, 6653 (2015), doi:10.1021/acs.jmedchem.5b00892 |
| 26 | 3PBL | *Science* 330, 1091 (2010), doi:10.1126/science.1197410 |
| 27 | 6GT3 | *J. Immunother. Cancer* (2020) |
| 29 | 9BIS | *Nat. Commun.* 15, 8755 (2024), doi:10.1038/s41467-024-53096-6 |

Task 30 uses PDB 6NQ0; only derived coordinates are shipped. Several other
tasks ship processed structures whose headers have been stripped by
GROMACS/MDAnalysis/PDBFixer.
