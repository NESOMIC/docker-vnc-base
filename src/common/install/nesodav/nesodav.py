#!/usr/bin/env python3
"""
File server of a desktop session (replaces EasyDAV, a Python 2 WebDAV server from 2012, in images 3.0).

The hub (t4-hub, slicer-hub) proxies /<session uuid>-files/ to port 8085 of the session, after logging the user
in, and opens that address as "File manager". Two parts on that port:

- WebDAV (PROPFIND, PUT, MKCOL, DELETE, MOVE, COPY, LOCK...) by WsgiDAV, for DAV clients;
- for a browser, the page EasyDAV had: folder listing with upload, "Remove selected" and "Download selected"
  (zip), handled here (GET of a folder from a browser, and POST).

Links on the page are absolute ("/folder/"), because the hub's nginx rewrites href="/ and src="/ to its
/<uuid>-files/ prefix.

Settings by environment: NESODAV_ROOT (default /home/kasm-user/Documents), NESODAV_PORT (8085).
"""
import fnmatch
import html
import os
import shutil
import sys
import tempfile
import time
import zipfile
from urllib.parse import quote, unquote, urlsplit

from cheroot import wsgi
from werkzeug.formparser import parse_form_data
from wsgidav.wsgidav_app import WsgiDAVApp

ROOT = os.path.realpath(os.environ.get("NESODAV_ROOT", "/home/kasm-user/Documents"))
PORT = int(os.environ.get("NESODAV_PORT", "8085"))
# Hidden from the page and never removed/zipped through it (as EasyDAV's restrict_access)
HIDDEN = (".ht*", ".svn", ".easydav_locks")
MAX_UPLOAD = 100 * 1024 * 1024  # the hub's nginx client_max_body_size


class Refused(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status, self.text = status, text


def real_path(url_path):
    """Filesystem path for a URL path, confined to ROOT (also through symbolic links)."""
    rel = unquote(url_path).lstrip("/")
    if "\x00" in rel or any(part == ".." for part in rel.split("/")):
        raise Refused("400 Bad Request", "Bad path")
    p = os.path.realpath(os.path.join(ROOT, rel))
    if p != ROOT and not p.startswith(ROOT + os.sep):
        raise Refused("403 Forbidden", "Outside the shared folder")
    return p


def hidden(name):
    return any(fnmatch.fnmatch(name, pat) for pat in HIDDEN)


def child(folder, name):
    """A selected or uploaded name inside folder: a plain name, no path."""
    name = os.path.basename(name.replace("\\", "/"))
    if not name or name in (".", "..") or hidden(name):
        raise Refused("400 Bad Request", f"Bad name: {name!r}")
    return os.path.join(folder, name)


def same_origin(environ):
    """POST only from the page itself: a form on another site must not remove the user's files."""
    origin = environ.get("HTTP_ORIGIN") or environ.get("HTTP_REFERER")
    if not origin:
        return True  # not sent by a browser (curl, scripts); the hub has authenticated the user anyway
    # Host names only: the hub's nginx passes "Host $host", which has no port, while Origin keeps it
    host = environ.get("HTTP_HOST", "").rsplit(":", 1)[0] if "]" not in environ.get("HTTP_HOST", "") else environ.get("HTTP_HOST", "")
    return (urlsplit(origin).hostname or "") == host.strip("[]").lower()


def size_text(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def page(url_path, folder, message=""):
    url_path = "/" + url_path.strip("/") + ("/" if url_path.strip("/") else "")
    rows = []
    if url_path != "/":
        parent = url_path.rstrip("/").rsplit("/", 1)[0] + "/"
        rows.append(f'<tr><td></td><td><a href="{html.escape(quote(parent))}">..</a></td><td></td><td></td></tr>')
    entries = []
    with os.scandir(folder) as it:
        for e in it:
            if hidden(e.name):
                continue
            try:
                st = e.stat()
            except OSError:
                continue
            entries.append((not e.is_dir(), e.name.lower(), e, st))
    for _, _, e, st in sorted(entries):
        is_dir = e.is_dir()
        href = html.escape(quote(url_path + e.name + ("/" if is_dir else "")))
        name = html.escape(e.name) + ("/" if is_dir else "")
        rows.append(
            f'<tr><td><input type="checkbox" name="select" value="{html.escape(e.name, quote=True)}"></td>'
            f'<td><a href="{href}">{name}</a></td>'
            f'<td class="n">{"" if is_dir else size_text(st.st_size)}</td>'
            f'<td>{time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))}</td></tr>')
    msg = f'<p class="msg">{html.escape(message)}</p>' if message else ""
    title = html.escape(unquote(url_path))
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Files {title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 1.5em; color: #222; }}
table {{ border-collapse: collapse; margin: 1em 0; min-width: 40em; }}
td, th {{ padding: .25em .8em; border-bottom: 1px solid #ddd; text-align: left; }}
td.n {{ text-align: right; }}
.msg {{ background: #eef5ff; padding: .5em .8em; }}
button, input[type=file] {{ margin-right: .5em; }}
</style></head><body>
<h2>Files {title}</h2>{msg}
<form method="post" enctype="multipart/form-data">
<p><input type="file" name="file" multiple> <button type="submit" name="btn_upload" value="1">Upload</button></p>
<table><tr><th></th><th>Name</th><th>Size</th><th>Modified</th></tr>
{''.join(rows)}
</table>
<p><button type="submit" name="btn_remove" value="1" onclick="return confirm('Remove the selected files and folders?')">Remove selected</button>
<button type="submit" name="btn_download" value="1">Download selected</button>
<a href="{html.escape(quote(url_path))}">Refresh</a></p>
</form></body></html>"""


def send(start_response, status, body, ctype="text/html; charset=utf-8", extra=()):
    data = body.encode("utf-8") if isinstance(body, str) else body
    start_response(status, [("Content-Type", ctype), ("Content-Length", str(len(data))),
                            ("Cache-Control", "no-store"), *extra])
    return [data]


def handle_post(environ, start_response, url_path, folder):
    if not same_origin(environ):
        raise Refused("403 Forbidden", "Request from another site")
    if int(environ.get("CONTENT_LENGTH") or 0) > MAX_UPLOAD:
        raise Refused("413 Content Too Large", "Upload too large (100 MB at most)")
    _, form, files = parse_form_data(environ, max_content_length=MAX_UPLOAD)
    selected = [child(folder, n) for n in form.getlist("select")]

    if form.get("btn_remove"):
        removed = 0
        for p in selected:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            elif os.path.lexists(p):
                os.remove(p)  # a symbolic link is removed, not what it points to
            else:
                continue
            removed += 1
        return send(start_response, "200 OK", page(url_path, folder, f"Removed {removed} item(s)."))

    if form.get("btn_download"):
        if not selected:
            return send(start_response, "200 OK", page(url_path, folder, "Nothing selected."))
        tmp = tempfile.TemporaryFile()
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            for p in selected:
                if os.path.isdir(p) and not os.path.islink(p):
                    for d, dirs, names in os.walk(p):
                        dirs[:] = [x for x in dirs if not hidden(x)]
                        for n in names:
                            f = os.path.join(d, n)
                            if not hidden(n) and os.path.realpath(f).startswith(ROOT + os.sep):
                                z.write(f, os.path.relpath(f, folder))
                elif os.path.isfile(p) and os.path.realpath(p).startswith(ROOT + os.sep):
                    z.write(p, os.path.basename(p))
        size = tmp.tell()
        tmp.seek(0)
        name = (os.path.basename(selected[0]) if len(selected) == 1 else "files") + ".zip"
        start_response("200 OK", [("Content-Type", "application/zip"), ("Content-Length", str(size)),
                                  ("Content-Disposition", f"attachment; filename*=UTF-8''{quote(name)}")])
        return environ.get("wsgi.file_wrapper", lambda f, n: iter(lambda: f.read(n), b""))(tmp, 1 << 16)

    uploads = [f for f in files.getlist("file") if f.filename]
    for f in uploads:
        f.save(child(folder, f.filename))
    msg = f"Uploaded {len(uploads)} file(s)." if uploads else "No file chosen."
    return send(start_response, "200 OK", page(url_path, folder, msg))


def make_app():
    dav = WsgiDAVApp({
        "provider_mapping": {"/": ROOT},
        "simple_dc": {"user_mapping": {"*": True}},  # anonymous: the hub authenticates the user
        "http_authenticator": {"domain_controller": None, "accept_basic": False, "accept_digest": False,
                               "default_to_digest": False},
        "dir_browser": {"enable": False},  # the page below replaces it
        "lock_storage": True,
        "verbose": 1,
        "logging": {"enable_loggers": []},
    })

    def app(environ, start_response):
        method = environ["REQUEST_METHOD"]
        url_path = environ.get("PATH_INFO", "/") or "/"
        browser = "text/html" in environ.get("HTTP_ACCEPT", "")
        if method in ("GET", "POST") and (browser or method == "POST"):
            try:
                folder = real_path(url_path)
                if os.path.isdir(folder):
                    if method == "POST":
                        return handle_post(environ, start_response, url_path, folder)
                    if not url_path.endswith("/"):
                        start_response("301 Moved Permanently", [("Location", quote(url_path + "/"))])
                        return [b""]
                    return send(start_response, "200 OK", page(url_path, folder))
                if method == "POST":
                    raise Refused("405 Method Not Allowed", "POST only on folders")
            except Refused as e:
                return send(start_response, e.status, e.text, "text/plain; charset=utf-8")
            except FileNotFoundError:
                return send(start_response, "404 Not Found", "Not found", "text/plain; charset=utf-8")
        return dav(environ, start_response)

    return app


if __name__ == "__main__":
    os.makedirs(ROOT, exist_ok=True)
    server = wsgi.Server(("0.0.0.0", PORT), make_app(), numthreads=8)
    server.max_request_body_size = 0  # no limit here: the hub's nginx limits the body
    print(f"nesodav: serving {ROOT} on port {PORT}", file=sys.stderr, flush=True)
    try:
        server.start()
    except KeyboardInterrupt:
        server.stop()
