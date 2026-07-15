# Force-field parameters for dianionic phosphoaspartate

Source: Damjanović A, García-Moreno E. B., Brooks B. R. "Self-guided Langevin
dynamics study of regulatory interactions in NtrC." *Proteins: Structure,
Function, and Bioinformatics* 76(4):1007-1019 (2009).
DOI: 10.1002/prot.22439.

This paper parameterized two new phosphorylated-aspartate residues for use
with the CHARMM27/CHARMM36 protein force field: a monoanionic form (ASP1) and
a dianionic form (ASP2). The tables below give the ASP2 (dianionic) values,
reproduced here in the original CHARMM unit conventions, and the bond/angle/
dihedral terms below follow CHARMM's own potential-energy expressions and
functional-form conventions for these interactions.

The base force field already defines standard bonded and nonbonded parameters for the atom types referenced below (they are reused from other CHARMM residues/moieties, e.g.
carboxylate and nucleic-acid phosphate groups) - only the interactions listed
here were reported as missing and fitted/assigned specifically for this residue.

## Side-chain atom types and partial charges

The backbone (N, HN, CA, HA, C, O) keeps standard CHARMM protein parameters
and charges, same as unmodified aspartate - as do the two hydrogens on CB
(HB1, HB2), which this reparameterization does not touch. The side chain
differs from unmodified aspartate for exactly the eight atoms listed below
(CB itself is retyped, along with everything from CG onward, to accommodate
the new phosphoester group):

| Atom | CHARMM atom type | Partial charge (e) |
|------|-------------------|---------------------|
| CB   | CT2               | -0.18               |
| CG   | CD                | 0.51                |
| OD1  | OB                | -0.51               |
| OD2  | ON2               | -0.40               |
| P    | P                 | 1.10                |
| OP1  | ON3               | -0.90               |
| OP2  | ON3               | -0.90               |
| OP3  | ON3               | -0.90               |

OD2 is the side-chain oxygen esterified to the phosphorus; OD1 remains an
unesterified carbonyl-like oxygen. OP1/OP2/OP3 are the three terminal
phosphate oxygens.

## Bond parameters

| I   | J  | b0            | K_b                       |
|-----|----|---------------|---------------------------|
| ON2 | CD | 1.40          | 230.0                     |

## Angle parameters (with Urey-Bradley 1,3 term)

| I   | J   | K    | theta0 | K_theta | S0 | K_ub |
|-----|-----|------|--------------|---------------------------|---------------|-----------------------------|
| CD  | ON2 | P    | 120.0        | 20.0                      | 2.330         | 35.0                        |
| ON2 | CD  | CT2  | 110.5        | 55.0                      | -             | -                           |
| ON2 | CD  | CT3  | 110.5        | 55.0                      | -             | -                           |
| ON2 | CD  | OB   | 123.0        | 50.0                      | 2.262         | 210.0                       |

## Dihedral (torsion) parameters

| I  | J   | K   | L   | K_chi | n | delta |
|----|-----|-----|-----|-------------------|---|-------------|
| X  | CD  | ON2 | X   | 10.00             | 1 | 180.0       |
| X  | CD  | ON2 | X   | 2.25              | 2 | 180.0       |
| X  | CD  | ON2 | X   | 1.360             | 3 | 180.0       |
| CD | ON2 | P   | ON3 | 0.100             | 3 | 0.0         |
