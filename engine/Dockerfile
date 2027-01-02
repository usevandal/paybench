# The company's systems: the engine, serving one task. Every task's `company` sidecar is built
# from this one directory, so task folders don't each carry a copy of the engine.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

# pinned to uv.lock
RUN pip install --no-cache-dir pydantic==2.14.4 pydantic-core==2.50.5 annotated-types==0.8.0 \
    typing-extensions==4.16.0 typing-inspection==0.4.5 pyyaml==6.0.5
COPY pyproject.toml /opt/engine/pyproject.toml
COPY vandal /opt/engine/vandal
COPY profiles /opt/engine/profiles
ENV PYTHONPATH=/opt/engine
RUN printf '#!/bin/sh\nexec python -m vandal.bench.cli "$@"\n' > /usr/local/bin/vandal-bench \
    && chmod 0755 /usr/local/bin/vandal-bench
WORKDIR /opt/engine
