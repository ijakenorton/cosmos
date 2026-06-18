"""Tiny local web viewer for voice_control.log.

Runs an HTTP server (stdlib only) that serves a single page showing the
live tail of voice_control.log via Server-Sent Events. Intended to be left
running in the background, in its own browser tab, so the pipeline's
output is still visible after `restart.sh` detaches main.py from any
terminal.
"""

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 8765
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "voice_control.log")
DICTATION_STATE_PATH = os.path.join(BASE_DIR, "dictation_state.json")
MODE_STATE_PATH = os.path.join(BASE_DIR, "mode_state.json")
TAIL_LINES = 200

PAGE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Voice Control Log</title>
<style>
  * { box-sizing: border-box; }
  body {
    background: #1e1e1e; color: #ddd; font-family: monospace;
    margin: 0; padding: 0;
    display: flex; flex-direction: column; height: 100vh; overflow: hidden;
  }
  #top-bar {
    flex-shrink: 0; padding: 0.4em 0.7em;
    border-bottom: 1px solid #2a2a2a;
  }
  .status { color: #888; font-size: 0.85em; margin-bottom: 0.3em; }
  #mode-indicator {
    display: inline-block;
    padding: 0.25em 0.6em; border-radius: 4px;
    font-size: 0.9em; font-weight: bold; letter-spacing: 0.05em;
    background: #333; color: #666; border: 1px solid #444;
    transition: background 0.15s, color 0.15s;
  }
  #mode-indicator.cosmos { background: #1a3a5c; color: #7bc; border-color: #4a8fc0; }
  #mode-indicator.pilot  { background: #1a3d1a; color: #7d7; border-color: #4a904a; }
  #mode-indicator.draft  { background: #3d2e0a; color: #ca8; border-color: #906a20; }
  #mode-indicator.chisel { background: #2d1a3d; color: #b7a; border-color: #7a4a90; }
  #main {
    display: flex; flex: 1; overflow: hidden;
  }
  #log-panel {
    flex: 1; overflow-y: auto; padding: 0.6em 0.8em;
    white-space: pre-wrap; word-break: break-word; font-size: 0.9em;
  }
  #sidebar {
    width: 50%; flex-shrink: 0;
    overflow-y: auto; padding: 0.4em 0.6em;
    background: #1a1a1a; border-left: 1px solid #2d2d2d;
    font-size: 0.78em;
  }
  .cmd-row { display: flex; gap: 0.4em; padding: 0.14em 0; align-items: baseline; }
  .cmd-phrases { color: #ccc; flex: 0 0 auto; max-width: 10em; word-break: break-word; }
  .cmd-arrow   { color: #555; flex-shrink: 0; }
  .cmd-detail  { color: #888; word-break: break-word; }
  .cmd-template {
    color: #7a9; font-style: italic;
    padding: 0.2em 0; border-bottom: 1px solid #2a2a2a; margin-bottom: 0.3em;
  }
  .cmd-global-header {
    color: #555; font-size: 0.85em; text-transform: uppercase; letter-spacing: 0.05em;
    padding: 0.5em 0 0.2em; margin-top: 0.4em; border-top: 1px solid #2a2a2a;
  }
  .cmd-global { color: #666; padding: 0.1em 0; }
</style>
</head>
<body>
<div id="top-bar">
  <div class="status" id="status">connecting...</div>
  <div id="mode-indicator">● PASSIVE</div>
</div>
<div id="main">
  <div id="log-panel"></div>
  <div id="sidebar"></div>
</div>
<script>
  const logEl = document.getElementById('log-panel');
  const statusEl = document.getElementById('status');
  const modeEl = document.getElementById('mode-indicator');
  const cmdPanel = document.getElementById('sidebar');

  const MODE_LABELS = { cosmos: '✦ COSMOS', pilot: '◈ PILOT', draft: '✎ DRAFT', chisel: '⌿ CHISEL' };

  function renderCommands(state) {
    cmdPanel.innerHTML = '';
    const templates = state.templates || [];
    const commands  = state.commands  || [];
    const globals   = state.global_commands || [];

    templates.forEach(t => {
      const row = document.createElement('div');
      row.className = 'cmd-row cmd-template';
      row.textContent = t;
      cmdPanel.appendChild(row);
    });
    commands.forEach(cmd => {
      const row = document.createElement('div');
      row.className = 'cmd-row';
      const detail = cmd.combo || (Array.isArray(cmd.command) ? cmd.command.join(' ') : cmd.command) || cmd.action;
      row.innerHTML =
        `<span class="cmd-phrases">${cmd.phrases.slice(0,2).join(' / ')}</span>` +
        `<span class="cmd-arrow">→</span>` +
        `<span class="cmd-detail">${detail}</span>`;
      cmdPanel.appendChild(row);
    });

    if (state.buffer) {
      const header = document.createElement('div');
      header.className = 'cmd-global-header';
      header.textContent = 'note buffer';
      cmdPanel.appendChild(header);
      const buf = document.createElement('div');
      buf.style.cssText = 'color:#aaa; white-space:pre-wrap; word-break:break-word; padding:0.2em 0;';
      buf.textContent = state.buffer;
      cmdPanel.appendChild(buf);
    }

    if (globals.length) {
      const header = document.createElement('div');
      header.className = 'cmd-global-header';
      header.textContent = 'always';
      cmdPanel.appendChild(header);
      globals.forEach(g => {
        const row = document.createElement('div');
        row.className = 'cmd-global';
        row.textContent = g;
        cmdPanel.appendChild(row);
      });
    }
  }

  async function pollMode() {
    try {
      const res = await fetch('/mode');
      const state = await res.json();
      const m = state.mode;
      modeEl.className = m || '';
      modeEl.textContent = m ? MODE_LABELS[m] || m.toUpperCase() : '● PASSIVE';
      renderCommands(state);
    } catch (e) { /* ignore */ }
    setTimeout(pollMode, 400);
  }
  pollMode();

  function connect() {
    const es = new EventSource('/stream');
    es.onopen = () => statusEl.textContent = 'connected';
    es.onerror = () => {
      statusEl.textContent = 'disconnected, retrying...';
      es.close();
      setTimeout(connect, 1000);
    };
    es.addEventListener('restart', () => {
      statusEl.textContent = 'pipeline restarted, reloading...';
      setTimeout(() => location.reload(), 800);
    });
    es.onmessage = (e) => {
      logEl.textContent += atob(e.data) + '\\n';
      logEl.scrollTop = logEl.scrollHeight;
    };
  }
  connect();

</script>
</body>
</html>
"""


def tail_lines(path, n):
    if not os.path.exists(path):
        return []
    with open(path, "r", errors="replace") as f:
        lines = f.readlines()
    return [line.rstrip("\n") for line in lines[-n:]]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # silence default request logging

    def do_GET(self):
        if self.path == "/":
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/stream":
            self.stream_log()
        elif self.path == "/dictation":
            self.send_dictation_state()
        elif self.path == "/mode":
            self.send_json_file(MODE_STATE_PATH, {"mode": None})
        else:
            self.send_response(404)
            self.end_headers()

    def send_json_file(self, path, fallback):
        try:
            with open(path) as f:
                body = f.read().encode("utf-8")
        except (OSError, ValueError):
            body = json.dumps(fallback).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_dictation_state(self):
        self.send_json_file(DICTATION_STATE_PATH, {"active": False, "text": "", "preview": ""})

    def stream_log(self):
        import base64

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        def send_line(line):
            data = base64.b64encode(line.encode("utf-8")).decode("ascii")
            self.wfile.write(f"data: {data}\n\n".encode("ascii"))
            self.wfile.flush()

        try:
            for line in tail_lines(LOG_PATH, TAIL_LINES):
                send_line(line)

            # Follow the file for new lines, tolerating truncation/rotation
            # (e.g. when restart.sh starts a fresh run.sh).
            f = open(LOG_PATH, "r", errors="replace") if os.path.exists(LOG_PATH) else None
            if f:
                f.seek(0, os.SEEK_END)
            pos = f.tell() if f else 0

            while True:
                if f is None:
                    if os.path.exists(LOG_PATH):
                        f = open(LOG_PATH, "r", errors="replace")
                        pos = 0
                    else:
                        time.sleep(0.5)
                        continue

                size = os.fstat(f.fileno()).st_size
                if size < pos:
                    # File was truncated/recreated (pipeline restarted).
                    # Tell the browser to reload before we reset, so it picks
                    # up the fresh log from the top.
                    try:
                        self.wfile.write(b"event: restart\ndata: \n\n")
                        self.wfile.flush()
                    except OSError:
                        pass
                    f.close()
                    f = open(LOG_PATH, "r", errors="replace")
                    pos = 0

                line = f.readline()
                if line:
                    pos = f.tell()
                    send_line(line.rstrip("\n"))
                else:
                    time.sleep(0.3)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Voice control log viewer at http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
