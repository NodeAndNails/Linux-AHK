# src/linux_ahk/core.py
from .keyboard import Keyboard
from .mouse import Mouse
from .screen import Screen
from .window import Window


class LinuxAHK(Window, Mouse, Keyboard, Screen):
    """
    The main AutoHotkey-like automation class for Linux.

    Inherits all methods from feature classes like Window, Mouse, Keyboard,
    and Screen.
    """

    pass
