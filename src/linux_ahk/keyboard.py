# src/linux_ahk/keyboard.py
import re

from .base import LinuxAHKBase


class Keyboard(LinuxAHKBase):
    """AutoHotkey-style keyboard control for Linux (X11)."""

    # Maps AHK special key names to X11 keysyms
    _KEY_MAP: dict[str, str] = {
        # Standard Keys
        "enter": "Return",
        "return": "Return",
        "esc": "Escape",
        "escape": "Escape",
        "tab": "Tab",
        "space": "space",
        "backspace": "BackSpace",
        "bs": "BackSpace",
        "delete": "Delete",
        "del": "Delete",
        "insert": "Insert",
        "ins": "Insert",
        "up": "Up",
        "down": "Down",
        "left": "Left",
        "right": "Right",
        "pgup": "Prior",
        "pageup": "Prior",
        "pgdn": "Next",
        "pagedown": "Next",
        "home": "Home",
        "end": "End",
        "capslock": "Caps_Lock",
        "scrolllock": "Scroll_Lock",
        "numlock": "Num_Lock",
        "printscreen": "Print",
        "pause": "Pause",
        "appskey": "Menu",
        # Function keys
        **{f"f{i}": f"F{i}" for i in range(1, 25)},
        # Numpad
        **{f"numpad{i}": f"KP_{i}" for i in range(10)},
        "numpaddot": "KP_Decimal",
        "numpaddel": "KP_Delete",
        "numpadenter": "KP_Enter",
        "numpadins": "KP_Insert",
        "numpadadd": "KP_Add",
        "numpadsub": "KP_Subtract",
        "numpadmult": "KP_Multiply",
        "numpaddiv": "KP_Divide",
        "numpadup": "KP_Up",
        "numpaddown": "KP_Down",
        "numpadleft": "KP_Left",
        "numpadright": "KP_Right",
        "numpadhome": "KP_Home",
        "numpadend": "KP_End",
        "numpadpgup": "KP_Prior",
        "numpadpgdn": "KP_Next",
        "numpadclear": "KP_Begin",
        # Multimedia / Browser
        "volume_mute": "XF86AudioMute",
        "volume_up": "XF86AudioRaiseVolume",
        "volume_down": "XF86AudioLowerVolume",
        "media_next": "XF86AudioNext",
        "media_prev": "XF86AudioPrev",
        "media_play_pause": "XF86AudioPlay",
        "media_stop": "XF86AudioStop",
        "browser_back": "XF86Back",
        "browser_forward": "XF86Forward",
        "browser_refresh": "XF86Reload",
        "browser_stop": "XF86Stop",
        "browser_search": "XF86Search",
        "browser_home": "XF86HomePage",
    }

    # Maps AHK modifier symbols/tokens to X11 modifier keysyms
    _MODIFIER_MAP: dict[str, str] = {
        # Generic
        "^": "ctrl",
        "!": "alt",
        "+": "shift",
        "#": "super",
        # Specific Left
        "<^": "Control_L",
        "<!": "Alt_L",
        "<+": "Shift_L",
        "<#": "Super_L",
        # Specific Right
        ">^": "Control_R",
        ">!": "Alt_R",
        ">+": "Shift_R",
        ">#": "Super_R",
    }

    def _parse_ahk_key_string(self, keys: str) -> str:
        """
        Converts AHK syntax (e.g., '<^>!c', '{Enter}') to xdotool syntax
        (e.g., 'Control_L+Alt_R+c', 'Return').
        """

        # Handle AHK bracket keys like {Enter} or {F5}
        def replace_bracket(match: re.Match[str]) -> str:
            group1 = match.group(1)
            if group1 is None:
                return match.group(0)
            ahk_key = group1.lower()
            return self._KEY_MAP.get(ahk_key, ahk_key)

        keys = re.sub(r"\{([^}]+)\}", replace_bracket, keys)

        # Extract and replace AHK modifiers at the start of the string
        # Regex now captures <^, >!, +, etc., as distinct modifier tokens
        mod_regex = r"^((?:<[\\^!+#]>|[\\^!+#])+)(.*)"
        match = re.match(mod_regex, keys)
        if match:
            # Split the modifier string into individual tokens
            # e.g., "<^>!" -> ["<^", ">!"] or "^!" -> ["^", "!"]
            mod_str, remaining = match.groups()
            mod_tokens = re.findall(r"<[\\^!+#]>|[\\^!+#]", mod_str)

            modifiers = []
            for token in mod_tokens:
                modifiers.append(self._MODIFIER_MAP[token])

            keys = "+".join(modifiers) + "+" + remaining

        return keys

    def _prepare_key_cmd(
        self, action: str, keys: str, batch: list[str] | None = None
    ) -> bool:
        """
        Core helper to build and execute/append key commands.

        Args:
            action: xdotool action ('key', 'keydown', 'keyup').
            keys: AHK or X11 keysym string.
            batch: If provided, appends commands to this list instead of
                   executing.
        """
        if not keys:
            return True

        parsed = self._parse_ahk_key_string(keys)
        # Removed --clearmodifiers. It breaks key_down/key_up sequences
        # by temporarily lifting held keys, causing unpredictable behavior.
        # Scripts should dictate exact key states.
        cmd = [action, parsed]

        if batch is not None:
            batch.extend(cmd)
            return True

        result = self._run(["xdotool"] + cmd)
        return result.returncode == 0

    def send_text(
        self,
        text: str,
        *,
        delay: float | None = None,
        batch: list[str] | None = None,
    ) -> bool:
        """
        Types literal text string character by character.
        Respects the active window's keyboard layout.

        Args:
            text: The string to type.
            delay: Delay between keystrokes in milliseconds.
            batch: If provided, appends commands to this list instead of
                   executing.

        Mirrors AHK SendRaw / Send {Raw}.
        """
        if not text:
            return True

        # --clearmodifiers ensures physical held keys don't interfere
        cmd = ["type", "--clearmodifiers"]

        if delay is not None:
            cmd.extend(["--delay", str(delay)])

        cmd.append(text)

        if batch is not None:
            batch.extend(cmd)
            return True

        result = self._run(["xdotool"] + cmd)
        return result.returncode == 0

    def send_key(self, keys: str, batch: list[str] | None = None) -> bool:
        """
        Presses and releases a key or key combination.

        Args:
            keys: AHK or X11 keysym string (e.g., "^c", "ctrl+c", "Return").
            batch: If provided, appends commands to this list instead of
                   executing.

        Mirrors AHK Send for pure key events.
        """
        return self._prepare_key_cmd("key", keys, batch=batch)

    def key_down(self, keys: str, batch: list[str] | None = None) -> bool:
        """
        Presses and holds a key or key combination.

        Args:
            keys: AHK or X11 keysym string (e.g., "shift", "{Ctrl}").
            batch: If provided, appends commands to this list instead of
                   executing.

        Mirrors AHK Send {Key Down}.
        """
        return self._prepare_key_cmd("keydown", keys, batch=batch)

    def key_up(self, keys: str, batch: list[str] | None = None) -> bool:
        """
        Releases a held key or key combination.

        Args:
            keys: AHK or X11 keysym string (e.g., "shift", "{Ctrl}").
            batch: If provided, appends commands to this list instead of
                   executing.

        Mirrors AHK Send {Key Up}.
        """
        return self._prepare_key_cmd("keyup", keys, batch=batch)

    def send(self, keys: str) -> bool:
        """
        Smart send that mimics AHK's Send behavior.
        Optimized to batch all tokens into a single xdotool call.

        Parses AHK syntax:
        - Modifiers: ^ (Ctrl), ! (Alt), + (Shift), # (Super/Win)
        - Special Keys: {Enter}, {Tab}, {F1}, etc.
        - Raw Text: Anything else is typed literally.

        Examples:
            send("^c")             -> Copies (Ctrl+C)
            send("{Enter}")        -> Presses Enter
            send("Hello World")    -> Types "Hello World"
            send("^s{Enter}")      -> Saves (Ctrl+S) then presses Enter
        """
        # Regex to split the string into AHK tokens:
        # 1. Modifiers+key (e.g., ^c, +a, ^+s)
        # 2. Brackets (e.g., {Enter})
        # 3. Raw text blocks
        tokens = re.findall(r"([\^!+#]+\S|\{[^}]+\}|[^^{]+)", keys)

        if not tokens:
            return True

        batch: list[str] = []
        for token in tokens:
            # Check if it's a modifier/bracket combo or just raw text
            is_special = bool(
                re.match(r"^[\^!+#]", token) or re.match(r"^\{[^}]+\}$", token)
            )

            if is_special:
                self.send_key(token, batch=batch)
            else:
                self.send_text(token, batch=batch)

        # Execute the entire sequence in a single subprocess call
        result = self._run(["xdotool"] + batch)
        return result.returncode == 0
