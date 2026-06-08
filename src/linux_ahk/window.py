# src/linux_ahk/window.py
import re
import time

from .base import DependencyError, LinuxAHKBase


class Window(LinuxAHKBase):
    """AutoHotkey-style window management for Linux (X11)."""

    def __init__(self, *, check_deps: bool = True):
        if check_deps:
            self._check_dependency("xdotool")
            self._check_dependency("xprop")

    # ── Core Private Helpers ───────────────────────────────────────────────

    def _ensure_win_id(self, win_id: int | None) -> int | None:
        """Fallback to active window if win_id is not provided."""
        if win_id is not None:
            return win_id
        return self._get_active_window_id()

    def _get_xprop(self, win_id: int, prop: str) -> str | None:
        """Fetch raw output of a specific xprop property efficiently."""
        result = self._run(["xprop", "-id", str(win_id), prop])
        if result.returncode == 0:
            return result.stdout
        return None

    def _get_wm_class(self, win_id: int | None = None) -> tuple[str, str]:
        """Returns (instance, class) tuple from WM_CLASS."""
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return ("", "")
        out = self._get_xprop(wid, "WM_CLASS")
        if not out:
            return ("", "")
        m = re.search(r'WM_CLASS\(STRING\)\s*=\s*"([^"]*)",\s*"([^"]*)"', out)
        if m:
            instance = m.group(1)
            wm_class = m.group(2)
            if instance is not None and wm_class is not None:
                return (instance, wm_class)
        return ("", "")

    def _get_net_wm_states(self, win_id: int | None = None) -> set[str]:
        """Returns a set of all _NET_WM_STATE flags for the window."""
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return set()
        out = self._get_xprop(wid, "_NET_WM_STATE")
        if out:
            return set(out.split())
        return set()

    def _search_windows(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        *,
        only_visible: bool = False,
        exact: bool = False,
        regex: bool = False,
    ) -> list[int]:
        if pid is not None:
            cmd = ["xdotool", "search", "--pid", str(pid)]
            if only_visible:
                cmd.append("--onlyvisible")
            result = self._run(cmd)
            ids = self._parse_int_lines(result.stdout)
            if exact and title:
                ids = [w for w in ids if self.win_get_title(w) == title]
            return ids

        if class_name is not None:
            cmd = ["xdotool", "search"]
            if only_visible:
                cmd.append("--onlyvisible")
            if regex:
                cmd.append("--regex")
            cmd.extend(["--class", class_name])
            result = self._run(cmd)
            ids = self._parse_int_lines(result.stdout)
            if exact and not regex:
                ids = [w for w in ids if self.win_get_class(w) == class_name]
            return ids

        if title is not None:
            cmd = ["xdotool", "search"]
            if only_visible:
                cmd.append("--onlyvisible")
            if regex:
                cmd.append("--regex")
            cmd.extend(["--name", title])
            result = self._run(cmd)
            ids = self._parse_int_lines(result.stdout)
            if exact and not regex:
                ids = [w for w in ids if self.win_get_title(w) == title]
            return ids

        return []

    def _resolve_window_id(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> int | None:
        if win_id is not None:
            return int(win_id)
        wins = self._search_windows(title, class_name, pid, exact=exact, regex=regex)
        if wins:
            return wins[0]
        return None

    def _get_active_window_id(self) -> int | None:
        result = self._run(["xdotool", "getactivewindow"])
        return self._parse_first_int(result.stdout)

    def _get_focused_window_id(self) -> int | None:
        result = self._run(["xdotool", "getwindowfocus"])
        return self._parse_first_int(result.stdout)

    def _set_net_wm_state(self, win_id: int, state: str, enable: bool) -> bool:
        """Helper to add or remove X11 _NET_WM_STATE properties."""
        if not self._has_wmctrl:
            raise DependencyError("wmctrl is required for window state management")
        action = "add" if enable else "remove"
        r = self._run(["wmctrl", "-i", "-r", hex(win_id), "-b", f"{action},{state}"])
        return r.returncode == 0

    def _get_xwininfo(self, win_id: int) -> str | None:
        """Fetch raw output of xwininfo for a specific window."""
        result = self._run(["xwininfo", "-id", str(win_id)])
        if result.returncode == 0:
            return result.stdout
        return None

    # ══════════════════════════════════════════════════════════════════════
    #  EXISTENCE & STATE QUERIES
    # ══════════════════════════════════════════════════════════════════════

    def win_exists(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> int:
        """Returns the window ID if found, else 0. Mirrors AHK WinExist()."""
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is not None:
            return wid
        return 0

    def win_active(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> int:
        """
        Returns the window ID if it is the active window, else 0.
        Mirrors AHK WinActive().
        """
        active_id = self._get_active_window_id()
        if active_id is None:
            return 0
        if not any([title, class_name, pid, win_id]):
            return active_id
        if win_id is not None:
            if active_id == int(win_id):
                return active_id
            return 0
        matching = self._search_windows(
            title, class_name, pid, exact=exact, regex=regex
        )
        if active_id in matching:
            return active_id
        return 0

    def win_focused(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> int:
        """Returns the window ID if it holds keyboard focus, else 0."""
        focused_id = self._get_focused_window_id()
        if focused_id is None:
            return 0
        if not any([title, class_name, pid, win_id]):
            return focused_id
        if win_id is not None:
            if focused_id == int(win_id):
                return focused_id
            return 0
        matching = self._search_windows(
            title, class_name, pid, exact=exact, regex=regex
        )
        if focused_id in matching:
            return focused_id
        return 0

    # ══════════════════════════════════════════════════════════════════════
    #  WINDOW INFORMATION
    # ══════════════════════════════════════════════════════════════════════

    def win_get_title(self, win_id: int | None = None) -> str:
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return ""
        result = self._run(["xdotool", "getwindowname", str(wid)])
        if result.returncode == 0:
            return result.stdout.strip()
        return ""

    def win_get_class(self, win_id: int | None = None) -> str:
        return self._get_wm_class(win_id)[1]

    def win_get_instance(self, win_id: int | None = None) -> str:
        return self._get_wm_class(win_id)[0]

    def win_get_pid(self, win_id: int | None = None) -> int:
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return 0
        result = self._run(["xdotool", "getwindowpid", str(wid)])
        if result.returncode == 0:
            return int(result.stdout.strip())
        return 0

    def win_get_pos(self, win_id: int | None = None) -> tuple[int, int]:
        geo = self._get_geometry(win_id)
        if geo:
            return (geo["x"], geo["y"])
        return (0, 0)

    def win_get_size(self, win_id: int | None = None) -> tuple[int, int]:
        geo = self._get_geometry(win_id)
        if geo:
            return (geo["width"], geo["height"])
        return (0, 0)

    def win_get_rect(self, win_id: int | None = None) -> tuple[int, int, int, int]:
        geo = self._get_geometry(win_id)
        if geo:
            return (geo["x"], geo["y"], geo["width"], geo["height"])
        return (0, 0, 0, 0)

    def win_get_state(self, win_id: int | None = None) -> str:
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return "unknown"

        # Check WM_STATE for minimized
        out = self._get_xprop(wid, "WM_STATE")
        if out and "Iconic" in out:
            return "minimized"

        # Check _NET_WM_STATE for the rest
        states = self._get_net_wm_states(wid)
        if (
            "_NET_WM_STATE_MAXIMIZED_VERT" in states
            and "_NET_WM_STATE_MAXIMIZED_HORZ" in states
        ):
            return "maximized"
        if "_NET_WM_STATE_HIDDEN" in states:
            return "hidden"
        return "normal"

    def win_is_minimized(self, win_id: int | None = None) -> bool:
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return False
        out = self._get_xprop(wid, "WM_STATE")
        return out is not None and "Iconic" in out

    def win_is_maximized(self, win_id: int | None = None) -> bool:
        states = self._get_net_wm_states(win_id)
        return (
            "_NET_WM_STATE_MAXIMIZED_VERT" in states
            and "_NET_WM_STATE_MAXIMIZED_HORZ" in states
        )

    def win_is_hidden(self, win_id: int | None = None) -> bool:
        return "_NET_WM_STATE_HIDDEN" in self._get_net_wm_states(win_id)

    def _get_geometry(self, win_id: int | None = None) -> dict[str, int] | None:
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return None
        result = self._run(["xdotool", "getwindowgeometry", "--shell", str(wid)])
        if result.returncode != 0:
            return None
        geo: dict[str, int] = {}
        for line in result.stdout.strip().splitlines():
            if "=" in line:
                key, val = line.split("=", 1)
                key = key.strip().lower()
                if key in ("x", "y", "width", "height"):
                    geo[key] = int(val.strip())
        if geo:
            return geo
        return None

    # ══════════════════════════════════════════════════════════════════════
    #  WINDOW TREE & PROCESS INFO
    # ══════════════════════════════════════════════════════════════════════

    def win_get_from_mouse(self) -> int | None:
        """
        Returns the exact window ID directly under the cursor (the deep window).
        """
        result = self._run(["xdotool", "getmouselocation", "--shell"])
        if result.returncode != 0:
            return None

        for line in result.stdout.splitlines():
            if line.startswith("WINDOW="):
                val = line.split("=")[1]
                if val is not None:
                    try:
                        return int(val)
                    except ValueError:
                        pass
        return None

    def win_get_process_name(self, win_id: int) -> str | None:
        """
        Pure Python reading of /proc/{pid}/comm to get the process name.
        Returns None if the window has no PID or the process doesn't exist.
        """
        pid = self.win_get_pid(win_id)
        if pid == 0:
            return None

        try:
            with open(f"/proc/{pid}/comm", "r") as f:
                return f.read().strip()
        except FileNotFoundError:
            return None
        except OSError:
            return None

    def win_get_parent(self, win_id: int) -> int | None:
        """
        Uses xwininfo to parse the parent window ID.
        """
        info = self._get_xwininfo(win_id)
        if not info:
            return None

        match = re.search(r"Parent window id:\s*(0x[0-9A-Fa-f]+)", info)
        if match:
            hex_str = match.group(1)
            if hex_str is not None:
                try:
                    return int(hex_str, 16)
                except ValueError:
                    pass
        return None

    def win_get_children(self, win_id: int) -> list[int]:
        """
        Uses xwininfo to parse immediate child window IDs.
        """
        result = self._run(["xwininfo", "-id", str(win_id), "-children"])
        if result.returncode != 0:
            return []

        children: list[int] = []
        # xwininfo lists children with indentation and a hex ID
        for line in result.stdout.splitlines():
            match = re.match(r"^\s+(0x[0-9A-Fa-f]+)\s", line)
            if match:
                hex_str = match.group(1)
                if hex_str is not None:
                    try:
                        children.append(int(hex_str, 16))
                    except ValueError:
                        pass
        return children

    def win_get_active_frame(self) -> int | None:
        """
        Uses xdotool getwindowfocus -f to find the top-level frame window
        of the currently focused window.
        """
        result = self._run(["xdotool", "getwindowfocus", "-f"])
        if result.returncode == 0:
            return self._parse_first_int(result.stdout)
        return None

    def win_get_frame(self, win_id: int) -> int | None:
        """
        Walks up the parent tree to find the top-level frame window
        (the child of the root window) for an arbitrary window ID.
        """
        current = win_id
        prev = None
        for _ in range(64):  # Safety depth limit
            parent = self.win_get_parent(current)
            if parent is None or parent == 0:
                # Current is root or failed, so previous was the frame
                if prev is not None:
                    return prev
                return current

            # Check if parent is root (usually 0x0 or very low ID like 0x26b)
            # The root window's parent is 0 or itself depending on WM.
            # If parent is 0, current is the frame.
            prev = current
            current = parent

        return win_id  # Fallback to the original window

    def win_get_client(self, win_id: int) -> int | None:
        """
        Searches children for the window possessing WM_STATE.
        Performs a BFS to find the true client window.
        """
        queue = [win_id]
        visited = set()

        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            if self._get_xprop(current, "WM_STATE") is not None:
                return current

            children = self.win_get_children(current)
            queue.extend(children)

        # Fallback: return the original window if no WM_STATE found
        return win_id

    def win_get_client_size(self, win_id: int) -> tuple[int, int]:
        """
        Uses xwininfo to get the true interior client dimensions,
        excluding window manager borders.
        """
        result = self._run(["xwininfo", "-id", str(win_id), "-stats"])
        if result.returncode != 0:
            return (0, 0)

        width = 0
        height = 0
        for line in result.stdout.splitlines():
            if "Width:" in line:
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        width = int(parts[1])
                    except ValueError:
                        pass
            elif "Height:" in line:
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        height = int(parts[1])
                    except ValueError:
                        pass

        if width > 0 and height > 0:
            return (width, height)
        return (0, 0)

    # ══════════════════════════════════════════════════════════════════════
    #  WINDOW MANIPULATION
    # ══════════════════════════════════════════════════════════════════════

    def win_activate(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        r = self._run(["xdotool", "windowactivate", "--sync", str(wid)])
        return r.returncode == 0

    def win_close(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return self._run(["xdotool", "windowclose", str(wid)]).returncode == 0

    def win_kill(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return self._run(["xdotool", "windowkill", str(wid)]).returncode == 0

    def win_minimize(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return self._run(["xdotool", "windowminimize", str(wid)]).returncode == 0

    def win_maximize(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        if self._has_wmctrl:
            r = self._run(
                [
                    "wmctrl",
                    "-i",
                    "-r",
                    hex(wid),
                    "-b",
                    "add,maximized_vert,maximized_horz",
                ]
            )
            if r.returncode == 0:
                return True
        self._run(["xdotool", "windowactivate", str(wid)])
        scr = self._run(["xdotool", "getdisplaygeometry"])
        if scr.returncode == 0:
            parts = scr.stdout.strip().split()
            if len(parts) >= 2:
                return (
                    self._run(
                        ["xdotool", "windowsize", str(wid), parts[0], parts[1]]
                    ).returncode
                    == 0
                )
        return False

    def win_restore(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        ok = True
        if self._has_wmctrl:
            r = self._run(
                [
                    "wmctrl",
                    "-i",
                    "-r",
                    hex(wid),
                    "-b",
                    "remove,maximized_vert,maximized_horz",
                ]
            )
            ok = r.returncode == 0
        r2 = self._run(["xdotool", "windowactivate", str(wid)])
        return ok or r2.returncode == 0

    def win_hide(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return self._run(["xdotool", "windowunmap", str(wid)]).returncode == 0

    def win_show(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return self._run(["xdotool", "windowmap", str(wid)]).returncode == 0

    def win_move(
        self,
        x: int,
        y: int,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return (
            self._run(["xdotool", "windowmove", str(wid), str(x), str(y)]).returncode
            == 0
        )

    def win_resize(
        self,
        width: int,
        height: int,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> bool:
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return (
            self._run(
                ["xdotool", "windowsize", str(wid), str(width), str(height)]
            ).returncode
            == 0
        )

    def win_set_always_on_top(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        win_id: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
        enable: bool = True,
    ) -> bool:
        if not self._has_wmctrl:
            raise DependencyError("wmctrl is required for win_set_always_on_top")
        wid = self._resolve_window_id(
            title, class_name, pid, win_id, exact=exact, regex=regex
        )
        if wid is None:
            return False
        return self._set_net_wm_state(wid, "_NET_WM_STATE_ABOVE", enable)

    # ── Extended State & Properties ────────────────────────────────────────

    def win_set_transparent(self, value: int, win_id: int | None = None) -> bool:
        """
        Sets window transparency from 0 (invisible) to 255 (opaque).
        Mirrors AHK WinSetTransparent.
        """
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return False
        if not (0 <= value <= 255):
            raise ValueError(
                "Transparency value must be between 0 (invisible) and 255 (opaque)"
            )
        x11_opacity = int((value / 255) * 0xFFFFFFFF) if value > 0 else 0
        return (
            self._run(
                [
                    "xprop",
                    "-id",
                    str(wid),
                    "-f",
                    "_NET_WM_WINDOW_OPACITY",
                    "32c",
                    "-set",
                    "_NET_WM_WINDOW_OPACITY",
                    str(x11_opacity),
                ]
            ).returncode
            == 0
        )

    def win_get_transparent(self, win_id: int | None = None) -> int:
        """
        Gets window transparency (0-255). Returns 255 if fully opaque.
        Mirrors AHK WinGetTransparent.
        """
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return 255
        out = self._get_xprop(wid, "_NET_WM_WINDOW_OPACITY")
        if not out:
            return 255
        m = re.search(r"=\s*(\d+)", out)
        if m:
            val = m.group(1)
            if val is not None:
                return int((int(val) / 0xFFFFFFFF) * 255)
        return 255

    def win_get_desktop(self, win_id: int | None = None) -> int:
        """
        Gets the virtual desktop number the window is on.
        Returns -1 if the window is sticky (on all desktops).
        """
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return -1
        out = self._get_xprop(wid, "_NET_WM_DESKTOP")
        if not out:
            return 0
        m = re.search(r"=\s*(\d+)", out)
        if m:
            val = m.group(1)
            if val is not None:
                return int(val)
        return 0

    def win_set_desktop(self, desktop: int, win_id: int | None = None) -> bool:
        """Moves the window to the specified virtual desktop number."""
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return False
        if not self._has_wmctrl:
            raise DependencyError("wmctrl is required for virtual desktop management")
        return (
            self._run(["wmctrl", "-i", "-r", hex(wid), "-t", str(desktop)]).returncode
            == 0
        )

    def win_set_shaded(self, enable: bool = True, win_id: int | None = None) -> bool:
        """Rolls up the window into its title bar (Shade) or unrolls it."""
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return False
        return self._set_net_wm_state(wid, "_NET_WM_STATE_SHADED", enable)

    def win_is_shaded(self, win_id: int | None = None) -> bool:
        """Returns True if the window is currently shaded (rolled up)."""
        return "_NET_WM_STATE_SHADED" in self._get_net_wm_states(win_id)

    def win_set_sticky(self, enable: bool = True, win_id: int | None = None) -> bool:
        """Makes the window appear on all virtual desktops (Sticky)."""
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return False
        return self._set_net_wm_state(wid, "_NET_WM_STATE_STICKY", enable)

    def win_is_sticky(self, win_id: int | None = None) -> bool:
        """Returns True if the window is on all desktops (sticky)."""
        return "_NET_WM_STATE_STICKY" in self._get_net_wm_states(win_id)

    def win_set_fullscreen(
        self, enable: bool = True, win_id: int | None = None
    ) -> bool:
        """Puts the window in true fullscreen mode."""
        wid = self._ensure_win_id(win_id)
        if wid is None:
            return False
        return self._set_net_wm_state(wid, "_NET_WM_STATE_FULLSCREEN", enable)

    def win_is_fullscreen(self, win_id: int | None = None) -> bool:
        """Returns True if the window is currently fullscreen."""
        return "_NET_WM_STATE_FULLSCREEN" in self._get_net_wm_states(win_id)

    # ══════════════════════════════════════════════════════════════════════
    #  WAIT FUNCTIONS
    # ══════════════════════════════════════════════════════════════════════

    def win_wait(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
        timeout: float = 5,
    ) -> int:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            wid = self.win_exists(title, class_name, pid, exact=exact, regex=regex)
            if wid:
                return wid
            time.sleep(0.05)
        return 0

    def win_wait_active(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
        timeout: float = 5,
    ) -> int:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            wid = self.win_active(title, class_name, pid, exact=exact, regex=regex)
            if wid:
                return wid
            time.sleep(0.05)
        return 0

    def win_wait_close(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
        timeout: float = 5,
    ) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            wid = self.win_exists(title, class_name, pid, exact=exact, regex=regex)
            if not wid:
                return True
            time.sleep(0.05)
        return False

    def win_wait_not_active(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
        timeout: float = 5,
    ) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            wid = self.win_active(title, class_name, pid, exact=exact, regex=regex)
            if not wid:
                return True
            time.sleep(0.05)
        return False

    # ══════════════════════════════════════════════════════════════════════
    #  WINDOW LISTING
    # ══════════════════════════════════════════════════════════════════════

    def win_list(
        self,
        title: str | None = None,
        class_name: str | None = None,
        pid: int | None = None,
        *,
        exact: bool = False,
        regex: bool = False,
    ) -> list[int]:
        return self._search_windows(title, class_name, pid, exact=exact, regex=regex)

    def get_all_windows(self) -> list[dict[str, int | str]]:
        if not self._has_wmctrl:
            raise DependencyError("wmctrl is required for get_all_windows")
        result = self._run(["wmctrl", "-l", "-p", "-x"])
        if result.returncode != 0:
            return []

        windows: list[dict[str, int | str]] = []
        for line in result.stdout.strip().splitlines():
            if not line.strip():
                continue
            parts = line.split(None, 5)
            if len(parts) < 5:
                continue
            try:
                win_id = int(parts[0], 16)
                desktop = int(parts[1])
                wpid = int(parts[2])
            except ValueError:
                continue
            wclass = parts[4] if len(parts) > 4 else ""
            wtitle = parts[5] if len(parts) > 5 else ""
            windows.append(
                {
                    "id": win_id,
                    "desktop": desktop,
                    "pid": wpid,
                    "class": wclass,
                    "title": wtitle,
                }
            )
        return windows
