FROM ghcr.io/astral-sh/uv:latest AS uv
FROM docker.io/nvidia/cuda:12.4.1-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential git wget ca-certificates gpg \
    libfftw3-dev python3.11 python3-dev python3-pip \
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

RUN pip3 install --no-cache-dir \
    acpype \
    openmm==8.5.1 \
    MDAnalysis==2.9.0 \
    numpy \
    scipy \
    matplotlib \
    pandas \
    parmed \
    pyyaml==6.0.2 \
    rdkit

COPY --from=uv /uv /uvx /usr/local/bin/

RUN mkdir -p /app && chmod 777 /app
WORKDIR /app
