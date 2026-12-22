#!/usr/bin/env bash
set -e
mkdir -p "$HOME"

# unoserver exits when one conversion runs longer than
# CONVERSION_TIMEOUT_SECONDS, or when LibreOffice stops. This loop starts it
# again, so /health reports not ready only until LibreOffice is back.
run_unoserver() {
  while true; do
    unoserver --interface 127.0.0.1 --port 2003 --uno-port 2002 \
      --conversion-timeout "${CONVERSION_TIMEOUT_SECONDS:-600}" || true
    sleep 1
  done
}
run_unoserver &

until unoping --host 127.0.0.1 --port 2003 >/dev/null 2>&1; do sleep 0.5; done
exec uvicorn server:app --host 0.0.0.0 --port 8080
