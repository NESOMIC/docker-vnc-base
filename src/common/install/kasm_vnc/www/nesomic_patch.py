#!/usr/bin/env python3
"""
NESOMIC changes to the KasmVNC web client (kasmtech/noVNC at the commit KasmVNC's release pins), applied to the
source before `npm run build`. Each change must match exactly once, so a client update that moves the code fails
the build instead of shipping an unpatched client.

Until KasmVNC 1.1.0 (images up to 2.0) the same changes lived in copies of app/ui.js and vnc.html, and the hubs
(t4-hub, slicer-hub) rewrote dist/main.bundle.js with sed when a session started. Since 1.5 the client is a
minified Vite build with hashed file names, so everything is done here.

Usage: python3 nesomic_patch.py <noVNC checkout>
"""
import sys
from pathlib import Path

root = Path(sys.argv[1])


def patch(rel, old, new):
    f = root / rel
    s = f.read_text()
    n = s.count(old)
    if n != 1:
        sys.exit(f"nesomic_patch: {rel}: expected 1 match, found {n}:\n{old}")
    f.write_text(s.replace(old, new))


# 1. Sessions are served by the hub under /<session uuid>/, and the hub's nginx forwards that prefix (WebSocket
#    included) to the session. Connect relative to the page (/<uuid>/websockify), not to host:port/websockify.
patch("app/ui.js",
      """        url = UI.getSetting('encrypt') ? 'wss' : 'ws';

        url += '://' + host;
        if (port) {
            url += ':' + port;
        }
        url += '/' + path;
""",
      """        // NESOMIC: relative to the page, which the hub serves under /<session uuid>/
        url = new URL(path, window.location.href);
        url.protocol = (window.location.protocol === 'https:') ? 'wss:' : 'ws:';
        url = url.href;
""")

# 2. Keep-alive outside Kasm VDI (Kasm's own keep-alive only runs inside it): a no-op key event every 6 s, so idle
#    proxies (ELB, Traefik, nginx) do not close the WebSocket. Was injected by the hubs' sed until image 2.0.
patch("app/ui.js",
      """        } else {
            document.getElementById('noVNC_status').style.visibility = "visible";
        }
""",
      """        } else {
            document.getElementById('noVNC_status').style.visibility = "visible";
            // NESOMIC keep-alive
            if (!UI._sessionTimeoutInterval) {
                UI._sessionTimeoutInterval = setInterval(function () {
                    if (UI.rfb) { UI.rfb.sendKey(1, null, false); }
                }, 6000);
            }
        }
""")

# 3. No game (relative) pointer mode and no pointer lock: they capture the mouse inside the desktop, which users
#    of a browser tab did not expect. Hidden as in the earlier images.
patch("index.html", "</head>",
      """<style>/* NESOMIC */ #noVNC_game_mode_button, #noVNC_setting_pointer_lock { display: none !important; }
.noVNC_button_div:has(> #noVNC_game_mode_button) { display: none !important; }</style>
</head>""")

print("nesomic_patch: 3 changes applied")
