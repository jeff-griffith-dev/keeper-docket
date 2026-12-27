"""
app.py — keeper-web server

Serves the keeper-web HTML client and proxies:
  /api/*     → Docket API
  /keeper/*  → Keeper staging API (src/keeper-portable)

Routes:
  GET  /                    → redirect to /app/attention
  GET  /app/<page>          → serve HTML client pages
  ANY  /api/<path>          → proxy to Docket API
  ANY  /keeper/<path>       → proxy to Keeper API
  GET  /health              → server health check
"""
import os
from pathlib import Path
from flask import Flask, send_from_directory, redirect, jsonify, request
from dotenv import load_dotenv

load_dotenv()

SERVER_DIR = Path(__file__).parent
WEB_ROOT = SERVER_DIR.parent
CLIENT_DIR = WEB_ROOT / "src"
PROTOTYPE_DIR = WEB_ROOT / "prototypes"

app = Flask(__name__, static_folder=None)


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "keeper-web",
        "docket": os.environ.get("DOCKET_BASE_URL", "not configured"),
        "keeper": os.environ.get("KEEPER_BASE_URL", "http://localhost:3000"),
        "auth": "stub — X-Keeper-Token header injected, not validated",
    })


@app.route("/api/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
def api_proxy(path):
    if request.method == "OPTIONS":
        from flask import Response
        return Response(
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "GET,POST,PUT,PATCH,DELETE",
                "Access-Control-Allow-Headers": "Content-Type,Accept,X-Keeper-Token,X-Dev-User-Id",
            },
            status=204,
        )
    from docket_proxy import proxy_request
    return proxy_request(f"/{path}")


@app.route("/keeper/<path:path>", methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"])
def keeper_proxy(path):
    if request.method == "OPTIONS":
        from flask import Response
        return Response(status=204)
    from keeper_proxy import proxy_keeper_request
    return proxy_keeper_request(f"/{path}")


@app.route("/")
def index():
    return redirect("/app/attention")


@app.route("/app/<page>")
def serve_page(page):
    filename = f"{page}.html"
    if (CLIENT_DIR / filename).exists():
        return send_from_directory(CLIENT_DIR, filename)
    if (PROTOTYPE_DIR / filename).exists():
        return send_from_directory(PROTOTYPE_DIR, filename)
    return (
        f"Page '{page}' not found. Add {filename} to keeper-web/src/ to wire it up.",
        404,
    )


@app.route("/app/")
def app_index():
    return redirect("/app/attention")


@app.route("/static/<path:filename>")
def static_files(filename):
    return send_from_directory(CLIENT_DIR / "static", filename)


@app.route("/pages")
def list_pages():
    pages = {}
    if CLIENT_DIR.exists():
        pages["wired"] = [f.stem for f in CLIENT_DIR.glob("*.html")]
    if PROTOTYPE_DIR.exists():
        pages["prototypes"] = [f.stem for f in PROTOTYPE_DIR.glob("*.html")]
    return jsonify(pages)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 3001))
    debug = os.environ.get("DEBUG", "true").lower() == "true"

    print("\nkeeper-web server")
    print(f"  serving:  http://localhost:{port}")
    print(f"  client:   {CLIENT_DIR}")
    print(f"  docket:   {os.environ.get('DOCKET_BASE_URL', 'not set')}")
    print(f"  keeper:   {os.environ.get('KEEPER_BASE_URL', 'http://localhost:3000')}")
    print()

    app.run(host="0.0.0.0", port=port, debug=debug)
