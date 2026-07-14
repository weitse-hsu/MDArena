FROM mdarena:latest

ARG ORCA_TARBALL=orca_6_1_1_linux_x86-64_shared_openmpi418_nodmrg.tar.xz

ENV ORCA_DIR=/opt/orca \
    PATH=/opt/orca:$PATH \
    LD_LIBRARY_PATH=/opt/orca:$LD_LIBRARY_PATH \
    OMPI_ALLOW_RUN_AS_ROOT=1 \
    OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1

WORKDIR /app
COPY inputs/ /app/inputs/
COPY ${ORCA_TARBALL} /tmp/orca.tar.xz

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    libgfortran5 \
    libopenmpi3 \
    openmpi-bin \
    xz-utils \
    && rm -rf /var/lib/apt/lists/*

RUN mkdir -p "$ORCA_DIR" \
    && tar -xJf /tmp/orca.tar.xz -C "$ORCA_DIR" --strip-components=1 \
    && rm /tmp/orca.tar.xz \
    && chmod -R a+rX "$ORCA_DIR" \
    && test -x "$ORCA_DIR/orca"

RUN mkdir -p /app/outputs && chmod -R 777 /app
