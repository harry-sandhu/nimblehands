import os
import socket
import sys
import tempfile
from pathlib import Path

import pytest

from nimblehands._session import fill_environment

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")


@pytest.fixture
def session():
    """A fake /run/user with real listening sockets. Under /tmp because Unix
    socket paths are limited to 108 characters."""
    with tempfile.TemporaryDirectory(prefix="nh-", dir="/tmp") as tmp:
        root = Path(tmp)
        runtime = root / "run" / str(os.getuid())
        runtime.mkdir(parents=True)
        (root / "proc").mkdir()
        open_sockets = []

        class Session:
            path = runtime

            def listen(self, name):
                (runtime / name).parent.mkdir(parents=True, exist_ok=True)
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.bind(str(runtime / name))
                s.listen()
                open_sockets.append(s)

            def hyprland(self, signature, display, alive=True):
                if alive:
                    self.listen(f"hypr/{signature}/.socket.sock")
                else:
                    (runtime / "hypr" / signature).mkdir(parents=True)
                (runtime / "hypr" / signature / "hyprland.lock").write_text(f"123\n{display}\n")

            def process(self, pid, name):
                (root / "proc" / str(pid)).mkdir()
                (root / "proc" / str(pid) / "comm").write_text(name + "\n")

            def fill(self, **env):
                fill_environment(env, run_user=root / "run", proc=root / "proc")
                return env

        yield Session()
        for s in open_sockets:
            s.close()


def test_hyprland_is_found_and_a_crashed_instance_ignored(session):
    session.hyprland("dead", "wayland-0", alive=False)
    session.hyprland("live", "wayland-1")
    session.listen("bus")
    env = session.fill()
    assert env["XDG_RUNTIME_DIR"] == str(session.path)
    assert env["HYPRLAND_INSTANCE_SIGNATURE"] == "live"
    assert env["WAYLAND_DISPLAY"] == "wayland-1"
    assert env["DBUS_SESSION_BUS_ADDRESS"] == f"unix:path={session.path / 'bus'}"


def test_two_hyprlands_are_not_guessed_between(session):
    session.hyprland("a", "wayland-1")
    session.hyprland("b", "wayland-2")
    assert "HYPRLAND_INSTANCE_SIGNATURE" not in session.fill()
    assert session.fill(WAYLAND_DISPLAY="wayland-2")["HYPRLAND_INSTANCE_SIGNATURE"] == "b"


def test_sway_is_found(session):
    session.listen(f"sway-ipc.{os.getuid()}.5.sock")
    session.listen("wayland-1")
    env = session.fill()
    assert env["SWAYSOCK"] == str(session.path / f"sway-ipc.{os.getuid()}.5.sock")
    assert env["WAYLAND_DISPLAY"] == "wayland-1"


@pytest.mark.parametrize(("process", "desktop"), [("kwin_wayland", "KDE"), ("gnome-shell", "GNOME")])
def test_desktops_without_a_socket_are_found_by_process(session, process, desktop):
    session.process(7, process)
    assert session.fill()["XDG_CURRENT_DESKTOP"] == desktop


def test_variables_that_are_set_are_left_alone(session):
    session.hyprland("live", "wayland-1")
    env = session.fill(SWAYSOCK="/mine", WAYLAND_DISPLAY="wayland-9", DBUS_SESSION_BUS_ADDRESS="mine")
    assert env == {
        "SWAYSOCK": "/mine",
        "WAYLAND_DISPLAY": "wayland-9",
        "DBUS_SESSION_BUS_ADDRESS": "mine",
        "XDG_RUNTIME_DIR": str(session.path),
    }


def test_no_session_changes_nothing(tmp_path):
    env: dict[str, str] = {}
    fill_environment(env, run_user=tmp_path / "missing", proc=tmp_path)
    assert env == {}
