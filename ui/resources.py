import sys, os
from PyQt5.QtGui import QIcon


def resource_path(relative_path):
    """Get absolute path to resource (works in dev and PyInstaller exe)"""
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)


def get_resource_path(relative_path):

    if getattr(sys, "frozen", False):
        # Path if running as .exe (PyInstaller)
        base_path = os.path.dirname(sys.executable)
    else:
        # Path if running as .py
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


def make_qicon(icon):
    """Return a QIcon handling either a QIcon instance or a relative path string.

    If a string is provided, resolve it via resource_path so installed
    bundles find the file next to the executable.
    """
    try:
        if isinstance(icon, QIcon):
            return icon
    except Exception:
        pass

    if isinstance(icon, str):
        return QIcon(resource_path(icon))

    # Fallback — let QIcon try to coerce the value
    return QIcon(icon)
