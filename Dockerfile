FROM debian:trixie-slim

# Carlito and Caladea have the same widths as Calibri and Cambria, the Office
# default fonts, so converted documents keep their line breaks and page counts.
# tini runs as process 1: it passes stop signals on to the service and clears
# away processes that LibreOffice leaves behind.
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
      libreoffice-core libreoffice-writer libreoffice-calc libreoffice-impress \
      python3 python3-pip python3-uno tini \
      fonts-dejavu fonts-liberation fonts-crosextra-carlito fonts-crosextra-caladea

RUN pip3 install --break-system-packages unoserver fastapi "uvicorn[standard]" python-multipart

# No program in the image keeps a setuid or setgid bit, so none runs with more
# rights than the user who starts it
RUN find / -xdev -type f -perm /6000 -exec chmod a-s {} +

# LibreOffice and the API run as this unprivileged user: uid 1001 in group 0,
# the same ids as the SEMOSS images
RUN useradd --system --uid 1001 --gid 0 --home-dir /tmp/lo-home --no-create-home unoserver

WORKDIR /app
COPY server.py /app/server.py
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENV HOME=/tmp/lo-home
USER 1001
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
