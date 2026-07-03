# syntax=docker/dockerfile:1.7
FROM ghcr.io/astral-sh/uv:latest AS uv
FROM docker.io/nvidia/cuda:12.4.1-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive
ENV MAMBA_ROOT_PREFIX=/opt/conda

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential git wget ca-certificates gpg \
    bzip2 \
    libgl1 libegl1 libx11-6 libxcb1 libxext6 libxrender1 libsm6 \
    libxkbcommon-x11-0 libdbus-1-3 \
    libfftw3-dev liblapack3 libarpack2 libhdf4-0 libcurl4 python3-dev python3-pip \
    && wget -qO- https://apt.kitware.com/keys/kitware-archive-latest.asc \
    | gpg --dearmor - > /usr/share/keyrings/kitware-archive-keyring.gpg \
    && echo 'deb [signed-by=/usr/share/keyrings/kitware-archive-keyring.gpg] https://apt.kitware.com/ubuntu/ jammy main' \
    > /etc/apt/sources.list.d/kitware.list \
    && apt-get update && apt-get install -y --no-install-recommends cmake \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt
RUN wget -q https://ftp.gromacs.org/gromacs/gromacs-2026.2.tar.gz \
    && tar xzf gromacs-2026.2.tar.gz && rm gromacs-2026.2.tar.gz \
    && cd gromacs-2026.2 && mkdir build && cd build \
    && cmake .. -DGMX_GPU=CUDA -DREGRESSIONTEST_DOWNLOAD=OFF \
    -DCMAKE_INSTALL_PREFIX=/opt/gromacs \
    && make -j$(nproc) && make install \
    && cd /opt && rm -rf gromacs-2026.2

ENV PATH=/opt/gromacs/bin:$PATH

RUN wget -qO- https://micro.mamba.pm/api/micromamba/linux-64/latest \
    | tar -xj -C /usr/local/bin --strip-components=1 bin/micromamba \
    && micromamba create -y -p /opt/pymol -c schrodinger -c conda-forge pymol-bundle=3.1.6.1 catch2=3.13.0 \
    && ln -s /opt/pymol/bin/pymol /usr/local/bin/pymol \
    && micromamba clean -a -y

# Build with: DOCKER_BUILDKIT=1 docker build --secret id=pymol_license,src=$HOME/Downloads/pymol-edu-license.lic -f environment/Dockerfile .
RUN --mount=type=secret,id=pymol_license,target=/tmp/pymol-edu-license.lic,required=true \
    mkdir -p /opt/pymol/licenses \
    && install -m 0444 /tmp/pymol-edu-license.lic /opt/pymol/licenses/pymol-edu-license.lic

ENV PYMOL_LICENSE_FILE=/opt/pymol/licenses/pymol-edu-license.lic \
    SCHRODINGER_LICENSE_FILE=/opt/pymol/licenses/pymol-edu-license.lic \
    SCHROD_LICENSE_FILE=/opt/pymol/licenses/pymol-edu-license.lic \
    LM_LICENSE_FILE=/opt/pymol/licenses/pymol-edu-license.lic

RUN pip3 install --no-cache-dir \
    uv \
    acpype \
    alchemlyb \
    openmm==8.5.1 \
    pdbfixer==1.12.0 \
    MDAnalysis==2.9.0 \
    numpy \
    scipy \
    matplotlib \
    pandas \
    parmed \
    pyyaml==6.0.2 \
    rdkit

COPY --from=uv /uv /uvx /usr/local/bin/

RUN ACPYPE_LIB="$(python3 -c 'import os, acpype; print(os.path.join(os.path.dirname(acpype.__file__), "amber_linux", "lib"))')" \
    && cd "$ACPYPE_LIB" \
    && ln -sf libhdf5.so.310.2.0 libhdf5.so.310 \
    && ln -sf libhdf5_hl.so.310.0.2 libhdf5_hl.so.310 \
    && ln -sf libzip.so.5.5 libzip.so.5 \
    && ln -sf libsz.so.2.0.1 libsz.so.2 \
    && echo "$ACPYPE_LIB" > /etc/ld.so.conf.d/acpype.conf \
    && ldconfig

RUN mkdir -p /app && chmod 777 /app
WORKDIR /app
