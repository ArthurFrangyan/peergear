"""PeerGear — Unified Linux suite installer, offline USB pack builder & GitHub Pages APT repo generator."""

import os

_DEFAULT_VERSION = "0.1.0"


def _read_version():
    # type: () -> str
    bundled = globals().get("__bundle_version__")
    if bundled:
        return str(bundled)
    here = os.path.dirname(os.path.realpath(__file__))
    ver_file = os.path.join(os.path.dirname(os.path.dirname(here)), "VERSION")
    try:
        with open(ver_file, "r", encoding="utf-8") as fh:
            txt = fh.read().strip()
            if txt:
                return txt
    except OSError:
        pass
    return _DEFAULT_VERSION


__version__ = _read_version()
__build__ = str(globals().get("__bundle_build__", __version__))
BUNDLE_PATH = globals().get("__bundle_path__")
BUNDLE_CLI_BYTES = globals().get("__bundle_cli_bytes__")
