"""Serve the unified frontend and route requests to each scanning module."""

from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.staticfiles import StaticFiles

PROXY_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
HOP_HEADERS = {
    b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization",
    b"proxy-connection", b"te", b"trailer", b"transfer-encoding", b"upgrade",
}


def forwarded_headers(headers, *, request=False):
    connection = {part.strip().lower() for key, value in headers.raw
                  if key.lower() == b"connection" for part in value.split(b",")}
    excluded = HOP_HEADERS | connection
    if request:
        excluded |= {b"host", b"expect"}
    return [(key, value) for key, value in headers.raw if key.lower() not in excluded]


def create_app(label, food_url: str, frontend: Path, samples: Path, *, verification: bool = False):
    food = httpx.URL(food_url)

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=3), trust_env=False) as client:
            app.state.food_client = client
            yield

    app = FastAPI(title="LabelLens", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    async def proxy(request, prefix, path):
        if any(part in {".", ".."} for part in path.split("/")) or "\\" in path:
            raise HTTPException(status_code=404, detail="Route not found.")
        url = food.copy_with(path=f"{prefix}/{path}", query=request.scope["query_string"])
        has_body = request.headers.get("content-length") not in (None, "0") or "transfer-encoding" in request.headers
        client = app.state.food_client
        upstream = client.build_request(
            request.method, url, headers=forwarded_headers(request.headers, request=True),
            content=request.stream() if has_body else None,
        )
        try:
            response = await client.send(upstream, stream=True)
        except httpx.TimeoutException as error:
            raise HTTPException(status_code=504, detail="Food Scan timed out. Try again.") from error
        except httpx.TransportError as error:
            raise HTTPException(status_code=503, detail="Food Scan is unavailable. Check the startup log.") from error
        stream = StreamingResponse(
            response.aiter_raw(), status_code=response.status_code,
            background=BackgroundTask(response.aclose),
        )
        raw_headers = forwarded_headers(response.headers)
        if response.is_redirect:
            internal_prefix = (str(food).rstrip("/") + prefix + "/").encode()
            public_prefix = b"/api/food/" if prefix == "/api" else b"/media/"
            raw_headers = [
                (key, public_prefix + value.removeprefix(internal_prefix))
                if key.lower() == b"location" and value.startswith(internal_prefix) else (key, value)
                for key, value in raw_headers
            ]
        stream.raw_headers = raw_headers
        return stream

    @app.get("/api/health")
    def health():
        return {
            "status": "ok",
            "runtime_mode": "verification" if verification else "normal",
            "verification": verification,
            "modules": {"food": "/api/food/health", "label": "/api/label/health"},
        }

    @app.api_route("/api/food/{path:path}", methods=PROXY_METHODS)
    async def food_api(request: Request, path: str):
        return await proxy(request, "/api", path)

    @app.api_route("/media/{path:path}", methods=["GET", "HEAD"])
    async def food_media(request: Request, path: str):
        return await proxy(request, "/media", path)

    app.mount("/api/label", label)
    app.mount("/assets", StaticFiles(directory=frontend / "assets"))
    app.mount("/samples", StaticFiles(directory=samples))

    @app.api_route("/favicon.svg", methods=["GET", "HEAD"])
    def favicon():
        return FileResponse(frontend / "favicon.svg")

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"])
    def legacy_favicon():
        return RedirectResponse("/favicon.svg")

    @app.api_route("/manifest.webmanifest", methods=["GET", "HEAD"])
    def webmanifest():
        return FileResponse(
            frontend / "manifest.webmanifest",
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @app.api_route("/sw.js", methods=["GET", "HEAD"])
    def service_worker():
        return FileResponse(
            frontend / "sw.js",
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
        )

    @app.api_route("/icons.svg", methods=["GET", "HEAD"])
    def icons_sprite():
        return FileResponse(frontend / "icons.svg", media_type="image/svg+xml")

    @app.api_route("/", methods=["GET", "HEAD"])
    def homepage():
        return FileResponse(frontend / "index.html", headers={"Cache-Control": "no-cache"})

    pwa_icons = {
        "apple-touch-icon.png",
        "pwa-192x192.png",
        "pwa-512x512.png",
        "pwa-maskable-512x512.png",
        "screenshot-wide.png",
        "screenshot-narrow.png",
    }

    @app.api_route("/{path:path}", methods=["GET", "HEAD"])
    def index(path: str):
        if path in pwa_icons:
            return FileResponse(frontend / path, media_type="image/png")
        if path.split("/", 1)[0] in {"api", "assets", "media", "samples", "src"} or "." in path.rsplit("/", 1)[-1]:
            raise HTTPException(status_code=404, detail="Route not found.")
        return homepage()

    return app
