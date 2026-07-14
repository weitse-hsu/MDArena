# This task needs PLUMED to interact with GROMACS energy (expanded-ensemble
# lambda exposed to PLUMED via EXTRACV) for alchemical metadynamics -
# mdarena:latest's native bundled PLUMED interface does not support this;
# see environment/Dockerfile.plumed-lambda's header comment for why.
FROM mdarena-plumed-lambda:latest

WORKDIR /app
COPY inputs/ /app/inputs/
RUN mkdir -p /app/outputs && chmod -R 777 /app
