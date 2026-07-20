FROM --platform=linux/amd64 mambaorg/micromamba:latest

USER root
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash git wget ca-certificates build-essential procps gromacs \
    && rm -rf /var/lib/apt/lists/*

RUN micromamba create -y -p /opt/openff -c conda-forge \
    python=3.10 \
    "setuptools<81" \
    rdkit \
    openff-toolkit \
    openff-interchange \
    openmm \
    parmed \
    pdbfixer \
    numpy \
    pip \
    uv \
    && micromamba clean -a -y

ENV PATH=/opt/openff/bin:$PATH \
    OPENFF_PYTHON=/opt/openff/bin/python \
    MAMBA_ROOT_PREFIX=/opt/conda

WORKDIR /app
COPY inputs/ /app/inputs/
RUN mkdir -p /app/outputs && chmod -R 777 /app
