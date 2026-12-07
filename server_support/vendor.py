"""Serve three.js at ``/vendor``: locally from ``node_modules``, otherwise from a CDN.

``static/index.html``'s import map loads ``three`` and its addons from
``/vendor/...``. Locally (and in the browser smoke test) that is
``node_modules/three``. A host that installs only ``requirements.txt``
(Vercel's FastAPI build) has no ``node_modules``, so without a fallback every
module request 404s as JSON and the viewer never starts. The fallback redirects
to jsDelivr at exactly the version pinned in ``package.json``.
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

CDN_ROOT = "https://cdn.jsdelivr.net/npm/three@{version}/"
#: Used only if ``package.json`` is not deployed; a test pins it to package.json.
FALLBACK_THREE_VERSION = "0.187.0"


def pinned_three_version(package_json: Path) -> str:
    """The exact ``three`` version from ``package.json`` (no ranges allowed)."""

    if not package_json.exists():
        return FALLBACK_THREE_VERSION
    version = json.loads(package_json.read_text())["dependencies"]["three"]
    if not version or not version[0].isdigit():
        raise ValueError(f"package.json must pin three exactly; got {version!r}")
    return version


def cdn_url(version: str, path: str) -> str:
    return CDN_ROOT.format(version=version) + path.lstrip("/")


def mount_three(app: FastAPI, three_dir: Path, package_json: Path) -> None:
    """Mount ``/vendor`` from ``three_dir`` if installed, else redirect to the CDN."""

    if three_dir.exists():
        app.mount("/vendor", StaticFiles(directory=three_dir), name="three")
        return
    version = pinned_three_version(package_json)

    @app.get("/vendor/{path:path}", include_in_schema=False)
    def vendor_redirect(path: str) -> RedirectResponse:
        # 307 keeps module semantics; jsDelivr serves JS with CORS and the right MIME.
        return RedirectResponse(cdn_url(version, path), status_code=307)
