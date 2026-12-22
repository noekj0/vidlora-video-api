# Vidlora — Railway release

Combined Vidlora website and video API for one Railway service. See `README-RAILWAY.txt` for the deployment steps.

The root `Dockerfile` is detected automatically by Railway. The website is served from `web/`; `/health`, `/api/resolve` and `/api/download` are served by FastAPI.

Social-video extraction is experimental and depends on source-platform access. It does not bypass login, DRM, privacy restrictions or remove embedded watermarks.
