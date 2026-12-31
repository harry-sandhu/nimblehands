"""Find the running desktop session when the MCP client didn't pass it on.

Many clients start servers with only a few variables such as HOME and PATH.
Without the session variables, hyprctl, swaymsg, grim and KWin's D-Bus can't
be reached. This fills in the missing ones from what's running. It never
changes a variable that is set, and when there is more than one candidate it
leaves the variable out rather than guess which desktop to control.
"""

import os
import re
import socket
import sys
from collections.abc import MutableMapping
from pathlib import Path


def _alive(path: Path) -> bool:
    """True if something is listening: a crashed compositor leaves its socket."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        try:
            s.connect(str(path))
        except OSError:
            return False
    return True


def _running(uid: int, proc: Path) -> set[str]:
    """Names of this user's processes."""
    names = set()
    for entry in proc.glob("[0-9]*"):
        try:
            if entry.stat().st_uid == uid:
                names.add((entry / "comm").read_text().strip())
        except OSError:
            continue  # it exited while we were looking
    return names


def _hyprland(runtime: Path) -> list[tuple[str, str]]:
    """(instance signature, its Wayland display) of each live Hyprland."""
    found = []
    for instance in sorted(runtime.glob("hypr/*")):
        if not _alive(instance / ".socket.sock"):
            continue
        try:
            lines = (instance / "hyprland.lock").read_text().split()
        except OSError:
            lines = []
        found.append((instance.name, lines[1] if len(lines) > 1 else ""))
    return found


def fill_environment(
    env: MutableMapping[str, str] = os.environ,
    run_user: Path = Path("/run/user"),
    proc: Path = Path("/proc"),
) -> None:
    if not sys.platform.startswith("linux"):
        return
    uid = os.getuid()
    if not env.get("XDG_RUNTIME_DIR"):
        if not (run_user / str(uid)).is_dir():
            return
        env["XDG_RUNTIME_DIR"] = str(run_user / str(uid))
    runtime = Path(env["XDG_RUNTIME_DIR"])
    if not env.get("DBUS_SESSION_BUS_ADDRESS") and (runtime / "bus").exists():
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={runtime / 'bus'}"

    display = env.get("WAYLAND_DISPLAY", "")
    if not env.get("HYPRLAND_INSTANCE_SIGNATURE") and not env.get("SWAYSOCK"):
        hyprland = _hyprland(runtime)
        if display:  # a nested compositor: take the one the client is on
            hyprland = [h for h in hyprland if h[1] == display]
        sway = [p for p in sorted(runtime.glob(f"sway-ipc.{uid}.*.sock")) if _alive(p)]
        if len(hyprland) == 1 and (display or not sway):
            env["HYPRLAND_INSTANCE_SIGNATURE"] = hyprland[0][0]
            if not display and hyprland[0][1]:
                env["WAYLAND_DISPLAY"] = hyprland[0][1]
        elif len(sway) == 1 and not hyprland:
            env["SWAYSOCK"] = str(sway[0])
        elif not hyprland and not sway and not env.get("XDG_CURRENT_DESKTOP"):
            names = _running(uid, proc)
            if "kwin_wayland" in names:
                env["XDG_CURRENT_DESKTOP"] = "KDE"
            elif "gnome-shell" in names:
                env["XDG_CURRENT_DESKTOP"] = "GNOME"

    if not env.get("WAYLAND_DISPLAY"):
        sockets = [p for p in runtime.glob("wayland-*") if re.fullmatch(r"wayland-\d+", p.name) and _alive(p)]
        if len(sockets) == 1:
            env["WAYLAND_DISPLAY"] = sockets[0].name
