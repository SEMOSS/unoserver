"""HTTP API for converting office documents with LibreOffice.

The container runs two processes, both started by entrypoint.sh:

- unoserver, which keeps one LibreOffice running in the background and listens
  on 127.0.0.1:2003. It handles one request at a time.
- uvicorn, serving this FastAPI app on port 8080.

A conversion saves the upload to a temporary folder, runs the unoconvert
command line tool against unoserver, and returns the converted file.
Conversions that arrive together wait here and run one after another.

Endpoints:
  GET  /health            {"ok": true}, or HTTP 503 when unoserver does not answer
  POST /convert?to=pdf    multipart upload in the `file` field; returns the file
"""

import asyncio, mimetypes, os, re, shutil, subprocess, tempfile, threading
from contextlib import contextmanager
from fastapi import FastAPI, UploadFile, HTTPException
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware

# A file extension or output format: lowercase letters and digits only, so
# neither can name a path outside the conversion's temporary folder
FORMAT_PATTERN = re.compile(r"[a-z0-9]{1,10}")
# Seconds /health waits for unoping before reporting unoserver not ready
PING_TIMEOUT_SECONDS = 5

# Longest error text returned for a failed conversion, in characters
ERROR_TEXT_LIMIT = 500

# Conversions this server has running or waiting for their turn. unoserver
# answers one request at a time, so while a conversion runs an unoping waits
# for it to finish.
active_conversions = 0
active_conversions_lock = threading.Lock()

# Held by the one conversion that is talking to unoserver. unoserver converts
# one document at a time and keeps only a few connections waiting, so the
# others wait for this lock instead of all connecting at once.
conversion_turn = threading.Lock()

app = FastAPI(
    title="Unoserver API",
    version="1.0.0",
    description="API for converting documents using unoserver",
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@contextmanager
def converting():
    """Count a conversion as active for as long as the with block lasts.

    Conversions run on several worker threads at once, so the counter is only
    changed while holding the lock.
    """
    global active_conversions
    with active_conversions_lock:
        active_conversions += 1
    try:
        yield
    finally:
        # Runs even when the conversion fails, so the count never stays high
        with active_conversions_lock:
            active_conversions -= 1


# An async def, so the check runs on the event loop and never waits for one of
# the worker threads the conversions use
@app.get("/health")
async def healthz():
    """Report whether the service can convert documents.

    Returns `{"ok": true}` while a conversion is running or when unoserver
    answers a ping. Returns HTTP 503 when unoserver does not answer.
    """
    # A running conversion shows LibreOffice is working. unoserver stops
    # LibreOffice when a conversion runs past --conversion-timeout, so a hung
    # conversion ends and the next check pings unoserver again.
    if active_conversions > 0:
        return {"ok": True}
    # unoping exits 0 when unoserver answers
    ping = await asyncio.create_subprocess_exec("unoping", "--host", "127.0.0.1", "--port", "2003")
    try:
        returncode = await asyncio.wait_for(ping.wait(), PING_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        ping.kill()
        await ping.wait()
        raise HTTPException(503, "unoserver not ready")
    if returncode != 0:
        raise HTTPException(503, "unoserver not ready")
    return {"ok": True}


# A plain def, so FastAPI runs each conversion on a worker thread and /health
# keeps answering while LibreOffice works
@app.post("/convert")
def convert(file: UploadFile, to: str = "pdf"):
    """Convert the uploaded file to the format named by `to`.

    Send the file as multipart form data in the `file` field. `to` is the
    output format's file extension, such as `pdf`, `docx`, `xlsx` or `pptx`,
    and defaults to `pdf`. The response body is the converted file, with the
    MIME type of that format.

    Example:
        curl -F "file=@report.doc" "http://localhost:8080/convert?to=docx" -o report.docx

    Errors: HTTP 400 when the file has no name or `to` is not letters and
    digits; HTTP 500 with unoconvert's error output when the conversion fails.
    """
    if not file.filename:
        raise HTTPException(400, "File must have a filename")
    target = to.lower()
    if not FORMAT_PATTERN.fullmatch(target):
        raise HTTPException(400, "to must be a format name of letters and digits, such as pdf or docx")
    # Only the extension of the uploaded name is used, and only when it is
    # letters and digits; the files inside the temporary folder always have
    # fixed names. "../../x.docx" gives "docx"; "notes.v2 (final)" gives none.
    source = os.path.splitext(os.path.basename(file.filename))[1][1:].lower()
    if not FORMAT_PATTERN.fullmatch(source):
        source = ""
    # The folder and everything in it are deleted when the with block ends,
    # whether the conversion worked or not
    with tempfile.TemporaryDirectory() as d:
        # LibreOffice detects the input format from the file itself, so an
        # upload without an extension still converts
        src = os.path.join(d, f"input.{source}" if source else "input")
        out = os.path.join(d, f"output.{target}")
        # Copied to disk in chunks, so a large upload is never held whole in memory
        with open(src, "wb") as f:
            shutil.copyfileobj(file.file, f)
        # Counted from the moment it starts waiting, so /health reports ok
        # for as long as conversions are queued
        with converting(), conversion_turn:
            proc = subprocess.run(
                ["unoconvert", "--port", "2003", "--convert-to", target, src, out],
                capture_output=True,
            )
        if proc.returncode != 0:
            # The end of unoconvert's output names the error
            raise HTTPException(500, proc.stderr.decode(errors="replace")[-ERROR_TEXT_LIMIT:])
        # For example application/pdf, or the Office Open XML type for docx;
        # a format with no known type is sent as application/octet-stream
        media_type = mimetypes.guess_type(out)[0] or "application/octet-stream"
        with open(out, "rb") as f:
            return Response(f.read(), media_type=media_type)
