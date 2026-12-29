# Unoserver

A small FastAPI service for converting office documents with LibreOffice through
`unoserver`.

The container starts `unoserver` in the background, waits until it is ready, and
then serves a simple HTTP API on port `8080`.

## API

- `GET /health` answers `{"ok": true}` while a conversion is running or when
  `unoserver` answers a ping, otherwise HTTP 503.
- `POST /convert` converts the file uploaded in the multipart `file` field. The
  optional `to` query parameter names the output format, such as `pdf` or
  `docx`, and defaults to `pdf`. The response carries the MIME type of that
  format.

The format is letters and digits only; anything else gets HTTP 400. Each
conversion works in its own temporary folder under fixed file names. Only the
extension of the uploaded name is used, and only when it is letters and digits;
LibreOffice detects the format of any other file from its contents.

Conversions that arrive together run one after another: `unoserver` converts
one document at a time, so each conversion waits for its turn inside the API.
`/health` runs apart from the conversions and keeps answering while they run or
wait.

`CONVERSION_TIMEOUT_SECONDS` (default `600`, 10 minutes) limits how long one
conversion may run. A conversion that runs longer fails with HTTP 500 and stops LibreOffice
and `unoserver`. The container starts them again, and `/health` returns HTTP
503 until LibreOffice is back. The same happens when LibreOffice stops for any
other reason, such as a document that needs more memory than the container
has. Keep the limit at least as long as the time SEMOSS waits for a conversion
(`UNOSERVER_TIMEOUT_SECONDS`, default `600`).

A failed conversion returns HTTP 500 with the end of `unoconvert`'s error
output, which names the cause.

The container runs as the unprivileged user `unoserver`, uid `1001` in group
`0`, the same ids as the SEMOSS images. The code in `/app` is owned by root, and
no program in the image has a setuid or setgid bit. `tini` runs as process 1,
passes stop signals to the service and clears finished processes.
Besides DejaVu and Liberation, it includes Carlito and Caladea, which have the
same widths as Calibri and Cambria, so converted Office documents keep their
layout.

## Run Locally

Build the image:

```sh
docker build -t unoserver .
```

Start the service:

```sh
docker run --rm -p 8080:8080 unoserver
```

Check health:

```sh
curl http://localhost:8080/health
```

Convert a document to PDF:

```sh
curl -X POST "http://localhost:8080/convert?to=pdf" \
  -F "file=@example.docx" \
  --output example.pdf
```

## Python Packages

`pyproject.toml` lists the Python packages the service uses and the versions it
accepts. `uv.lock` names the exact version and the hash of each of them and of
every package they bring in. The image installs exactly what `uv.lock` holds,
so building the same commit again gives the same Python packages. The build
stops when a download does not match its hash, or when `uv.lock` does not match
`pyproject.toml`.

LibreOffice, Python and `python3-uno`, the library that talks to LibreOffice,
come from Debian, in the newest version Debian has at build time. The packages
from `uv.lock` go into the virtual environment `/app/.venv`, which uses Debian's
Python and also sees `python3-uno`.

After a change in `pyproject.toml`, bring `uv.lock` up to date (needs
[uv](https://docs.astral.sh/uv/) 0.14 or newer):

```sh
uv lock
```

Move every package to the newest version `pyproject.toml` accepts:

```sh
uv lock --upgrade
```

uv only takes releases that are at least a week old. `pyproject.toml` shows how
to make an exception for a security fix that cannot wait.

## Deploy

The build workflow publishes a multi-architecture image (`linux/amd64` and
`linux/arm64`) to `quay.io/semoss/unoserver`, tagged with the build date
(`yyyy-mm-dd`) and `latest`:

```sh
docker pull quay.io/semoss/unoserver:latest
```

The Kubernetes manifests live in
[SEMOSS-deployment](https://github.com/SEMOSS/SEMOSS-deployment), under
`optional-services/semoss-maintained/unoserver/`.

## Files

- `server.py` defines the FastAPI application.
- `entrypoint.sh` starts `unoserver`, starts it again whenever it exits, and
  then starts `uvicorn`.
- `Dockerfile` builds the LibreOffice-based runtime image, with `tini` as its
  entrypoint.
- `pyproject.toml` lists the Python packages, and `uv.lock` holds the exact
  versions the image installs.
