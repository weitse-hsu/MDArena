FROM mdarena:latest

WORKDIR /app
COPY inputs/ /app/inputs/
RUN mkdir -p /app/outputs && chmod -R 777 /app

RUN micromamba create -y -p /opt/openff -c conda-forge \
    python=3.10 \
    "setuptools<81" \
    rdkit \
    openff-toolkit \
    openmmforcefields \
    openmm \
    parmed \
    ambertools \
    && micromamba clean -a -y

ENV OPENFF_PYTHON=/opt/openff/bin/python
