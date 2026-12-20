# Umbriel Snap Assist

Windows-style **Snap Assist** for the [Umbriel](https://github.com/noctalia-dev/umbriel) Wayland compositor's `stacking` layout, powered by [Noctalia](https://noctalia.dev) `dmenu`.

## Features

- **Stacking-only activation:** Triggers exclusively when the active workspace is in `stacking` layout.
- **Automatic snap detection:** Watches `umbriel subscribe windows,workspaces` for a window snapping into `left`, `right`, `top`, or `bottom` (via drop zones or `window-set-region`).
- **Smart guardrails:**
  - Skips prompting if the opposite half already holds a window.
  - Skips prompting if there are no other candidate windows on that workspace.
  - Suppresses self-triggering loops after snapping the second window.
- **Human-friendly app names:** Resolves desktop display names via `Gio.AppInfo` alongside each window's title (e.g. `1. Luciole — rost - Luciole`).

## Requirements

- Umbriel Wayland compositor
- Noctalia Shell (`noctalia dmenu`)
- Python 3 (`python-gobject` optional for friendly `.desktop` app names; falls back to `app_id`)
- systemd user session (`umbriel-session.target` or `graphical-session.target`)

## Installation

```bash
git clone https://github.com/R0STEFAN/umbriel-snap-assist.git
cd umbriel-snap-assist
./install.sh
```

Or manually:
1. Copy `snap-assist.py` to `~/.local/bin/umbriel-snap-assist` (`chmod +x`).
2. Copy `umbriel-snap-assist.service` to `~/.config/systemd/user/`.
3. Enable and start:
   ```bash
   systemctl --user daemon-reload
   systemctl --user enable --now umbriel-snap-assist.service
   ```
