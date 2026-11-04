#!/bin/sh
set -eu
RD_PROJECT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
mkdir -p "$RD_PROJECT_ROOT/.tools/bin"
if [ ! -x "$RD_PROJECT_ROOT/.tools/bin/uv" ]; then
    RD_UV_INSTALLER="$RD_PROJECT_ROOT/.tools/uv-install.sh"
    curl -LsSf https://astral.sh/uv/0.13.7/install.sh -o "$RD_UV_INSTALLER"
    UV_UNMANAGED_INSTALL="$RD_PROJECT_ROOT/.tools/bin" sh "$RD_UV_INSTALLER"
fi
if [ -f "$RD_PROJECT_ROOT/uv.lock" ]; then
    "$RD_PROJECT_ROOT/scripts/uv" sync --locked
else
    "$RD_PROJECT_ROOT/scripts/uv" sync
fi
"$RD_PROJECT_ROOT/scripts/uv" run --locked python -m ipykernel install --sys-prefix --name reference-delta --display-name 'Python (ReferenceDelta)'
