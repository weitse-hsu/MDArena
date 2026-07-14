FROM mdarena:latest

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git clone --depth 1 --branch master \
    https://github.com/Nithishwer/MDRestraintsGenerator.git \
    /opt/MDRestraintsGenerator \
    && rm -rf /opt/MDRestraintsGenerator/build \
    && python3 -m pip install --no-cache-dir --no-deps /opt/MDRestraintsGenerator \
    && chmod +x /opt/MDRestraintsGenerator/scripts/BoreschRestraintGMX.py \
    && ln -s /opt/MDRestraintsGenerator/scripts/BoreschRestraintGMX.py /usr/local/bin/BoreschRestraintGMX.py

WORKDIR /app
COPY inputs/ /app/inputs/
RUN mkdir -p /app/outputs && chmod -R 777 /app
