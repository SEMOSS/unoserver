FROM debian:trixie-slim

# Carlito and Caladea have the same widths as Calibri and Cambria, the Office
# default fonts, so converted documents keep their line breaks and page counts.
# tini runs as process 1: it passes stop signals on to the service and clears
# away processes that LibreOffice leaves behind.
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
      libreoffice-core libreoffice-writer libreoffice-calc libreoffice-impress \
      python3 python3-uno tini \
      fonts-dejavu fonts-liberation fonts-crosextra-carlito fonts-crosextra-caladea

# The Python packages, in the exact versions uv.lock names and checked against
# its hashes. The build stops when uv.lock does not match pyproject.toml.
# They go into /app/.venv, a virtual environment on Debian's own Python. It also
# sees Debian's Python packages, because python3-uno, the library that talks to
# LibreOffice, is one of them. uv is there for this step only and does not stay
# in the image.
WORKDIR /app
COPY pyproject.toml uv.lock /app/
RUN --mount=from=astral/uv:0.14.0,source=/uv,target=/usr/local/bin/uv \
    uv venv --no-cache --system-site-packages --python /usr/bin/python3 && \
    uv sync --no-cache --locked --no-python-downloads --compile-bytecode
ENV PATH="/app/.venv/bin:$PATH"

# No program in the image keeps a setuid or setgid bit, so none runs with more
# rights than the user who starts it
RUN find / -xdev -type f -perm /6000 -exec chmod a-s {} +

# LibreOffice and the API run as this unprivileged user: uid 1001 in group 0,
# the same ids as the SEMOSS images
RUN useradd --system --uid 1001 --gid 0 --home-dir /tmp/lo-home --no-create-home unoserver

COPY server.py /app/server.py
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV HOME=/tmp/lo-home
USER 1001
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
