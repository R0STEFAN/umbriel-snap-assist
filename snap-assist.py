#!/usr/bin/env python3
"""Snap Assist for Umbriel stacking mode via Noctalia dmenu."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

try:
    from gi.repository import Gio
except Exception:
    Gio = None

OPPOSITE_REGION = {
    "left": "right",
    "right": "left",
    "top": "bottom",
    "bottom": "top",
}

PROMPTS = {
    "right": "Снеп праворуч:",
    "left": "Снеп ліворуч:",
    "bottom": "Снеп униз:",
    "top": "Снеп угору:",
}

SUPPRESS_SECONDS = 2.5
_APP_NAME_CACHE: dict[str, str] = {}


def resolve_app_name(app_id: str) -> str:
    raw = (app_id or "").strip()
    if not raw:
        return "Window"
    if raw in _APP_NAME_CACHE:
        return _APP_NAME_CACHE[raw]

    name = raw
    if Gio is not None:
        try:
            key = raw.lower()
            base = key.split("-")[0].split(".")[0]
            apps = Gio.AppInfo.get_all()
            matched = None
            for app in apps:
                did = (app.get_id() or "").removesuffix(".desktop").lower()
                wm = (app.get_string("StartupWMClass") or "").lower() if hasattr(app, "get_string") else ""
                if key == did or (wm and key == wm):
                    matched = app
                    break
            if matched is None:
                for app in apps:
                    did = (app.get_id() or "").removesuffix(".desktop").lower()
                    wm = (app.get_string("StartupWMClass") or "").lower() if hasattr(app, "get_string") else ""
                    if did == base or wm == base or key in did or did in key:
                        matched = app
                        break
            if matched is not None:
                display = matched.get_display_name() or matched.get_name()
                if display and display.strip():
                    name = display.strip()
        except Exception:
            pass

    _APP_NAME_CACHE[raw] = name
    return name


def normalize_region(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        v = value.strip().lower()
        return v or None
    if isinstance(value, dict):
        for k in ("region", "side", "kind", "name", "type"):
            v = value.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip().lower()
    return None


def format_candidate(index: int, win: dict) -> str:
    app_id = (win.get("app_id") or "window").strip()
    app_name = resolve_app_name(app_id)
    title = (win.get("title") or "").replace("\n", " ").strip()
    if len(title) > 70:
        title = title[:67] + "..."
    if title and title.lower() != app_name.lower():
        return f"{index}. {app_name} — {title}"
    return f"{index}. {app_name}"


def prompt_and_snap(
    target_region: str,
    candidates: list[dict],
    suppressed_until: dict[str, float],
    lock: threading.Lock,
    active_flag: list[bool],
) -> None:
    """Open Noctalia dmenu to pick a second window and snap it to target_region."""
    try:
        entries = [(format_candidate(i + 1, win), win) for i, win in enumerate(candidates)]
        menu_input = "\n".join(label for label, _ in entries) + "\n"
        prompt = PROMPTS.get(target_region, f"Snap {target_region}:")

        res = subprocess.run(
            ["noctalia", "dmenu", "-p", prompt],
            input=menu_input,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0:
            return
        selected = res.stdout.strip()
        if not selected:
            return

        chosen = next((win for label, win in entries if label == selected), None)
        if chosen is None:
            return

        chosen_id = chosen["id"]
        with lock:
            suppressed_until[chosen_id] = time.monotonic() + SUPPRESS_SECONDS

        subprocess.run(["umbriel", "msg", "window-focus", chosen_id], capture_output=True, text=True, timeout=3)
        subprocess.run(["umbriel", "msg", "window-set-region", target_region], capture_output=True, text=True, timeout=3)
    except Exception as exc:
        print(f"snap-assist: prompt error: {exc}", file=sys.stderr)
    finally:
        with lock:
            active_flag[0] = False


def find_snap_trigger(
    windows: list[dict],
    workspaces: dict[str, dict],
    prev_regions: dict[str, str | None],
    suppressed_until: dict[str, float],
    now: float,
) -> tuple[str, list[dict]] | None:
    """Detect a newly snapped window in an active stacking workspace and collect candidates."""
    for w in windows:
        wid = w.get("id")
        if not wid:
            continue
        new_reg = normalize_region(w.get("region"))
        old_reg = prev_regions.get(wid)

        if new_reg == old_reg or new_reg not in OPPOSITE_REGION:
            continue
        if now < suppressed_until.get(wid, 0.0):
            continue
        if w.get("minimized") or w.get("tab_hidden") or not w.get("visible", True):
            continue

        ws_id = w.get("workspace")
        ws = workspaces.get(ws_id)
        if not ws or not ws.get("active") or ws.get("layout") != "stacking":
            continue

        target_region = OPPOSITE_REGION[new_reg]

        # Skip if another visible window on this workspace already occupies the opposite region.
        occupied = any(
            other.get("id") != wid
            and other.get("workspace") == ws_id
            and not other.get("minimized")
            and not other.get("tab_hidden")
            and other.get("visible", True)
            and normalize_region(other.get("region")) == target_region
            for other in windows
        )
        if occupied:
            continue

        candidates = [
            c
            for c in windows
            if c.get("id") != wid
            and c.get("workspace") == ws_id
            and not c.get("minimized")
            and not c.get("tab_hidden")
            and (c.get("scratchpad") or "") == ""
        ]
        if candidates:
            return (target_region, candidates)

    return None


def run_loop() -> None:
    lock = threading.Lock()
    suppressed_until: dict[str, float] = {}
    active_flag = [False]

    while True:
        workspaces: dict[str, dict] = {}
        prev_regions: dict[str, str | None] = {}
        initialized_windows = False

        try:
            proc = subprocess.Popen(
                ["umbriel", "subscribe", "windows,workspaces"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue

                ev = msg.get("event")
                if ev == "workspaces":
                    workspaces = {
                        ws["id"]: ws for ws in msg.get("data", []) if isinstance(ws, dict) and ws.get("id")
                    }
                    continue

                if ev != "windows":
                    continue

                windows = msg.get("data", [])
                now = time.monotonic()

                if initialized_windows and workspaces:
                    with lock:
                        busy = active_flag[0]
                    if not busy:
                        trigger = find_snap_trigger(windows, workspaces, prev_regions, suppressed_until, now)
                        if trigger is not None:
                            target_region, candidates = trigger
                            with lock:
                                active_flag[0] = True
                            threading.Thread(
                                target=prompt_and_snap,
                                args=(target_region, candidates, suppressed_until, lock, active_flag),
                                daemon=True,
                            ).start()

                prev_regions = {
                    w["id"]: normalize_region(w.get("region"))
                    for w in windows
                    if isinstance(w, dict) and w.get("id")
                }
                initialized_windows = True

            proc.wait()
        except Exception as exc:
            print(f"snap-assist: stream error: {exc}", file=sys.stderr)

        time.sleep(1.0)


if __name__ == "__main__":
    os.environ.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    run_loop()
