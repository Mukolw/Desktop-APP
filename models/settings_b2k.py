# python init_b2k\models\settings_b2k.py
import os, json
from pathlib import Path
from typing import Dict, Any
from PyQt5 import sip
from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,QApplication,
    QFontComboBox, QSpinBox, QSlider, QWidget, QMessageBox,QMdiSubWindow
)
from PyQt5.QtGui import QFont, QIcon
from PyQt5.QtCore import Qt


# Location for persisted settings
_APP_DIR = Path.home() / ".vstb2k"
_SETTINGS_PATH = _APP_DIR / "settings.json"

# Default appearance settings
DEFAULT_SETTINGS: Dict[str, Any] = {
    "font_family": "Arial",
    "font_size": 12,
    "theme": "light",           # options: "light", "dark", "high_contrast"
    "brightness": 90 ,           # 0 - 100
    "warmth":0,
    "contrast":100
}


def _ensure_app_dir():
    _APP_DIR.mkdir(parents=True, exist_ok=True)


def load_settings() -> Dict[str, Any]:
    _ensure_app_dir()
    if not _SETTINGS_PATH.exists():
        return DEFAULT_SETTINGS.copy()
    try:
        with open(_SETTINGS_PATH, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        # Merge with defaults to ensure missing keys
        merged = DEFAULT_SETTINGS.copy()
        merged.update(cfg or {})
        return merged
    except Exception:
        return DEFAULT_SETTINGS.copy()


def save_settings(settings: Dict[str, Any]) -> None:
    _ensure_app_dir()
    try:
        with open(_SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)
    except Exception as e:
        QMessageBox.warning(None, "Save Settings", f"Could not save settings:\n{e}")

def clamp(v):
    return max(0, min(255, int(v)))


def apply_warmth(r, g, b, warmth):
    # warmth: -100 (cool) to +100 (warm)
    return (
        clamp(r + warmth),
        g,
        clamp(b - warmth)
    )


def apply_contrast(r, g, b, contrast):
    # contrast: 100 = normal
    factor = (259 * (contrast + 255)) / (255 * (259 - contrast))

    def f(c):
        return clamp(factor * (c - 128) + 128)

    return f(r), f(g), f(b)


def apply_brightness(r, g, b, brightness):
    factor = brightness / 100.0
    return clamp(r * factor), clamp(g * factor), clamp(b * factor)


def apply_appearance_settings(settings: Dict[str, Any], app: QApplication = None) -> None:
    """
    Apply appearance settings globally:
      - set application font (family + size)
      - set a simple stylesheet for theme + brightness

    Keep this function idempotent and callable at app startup.
    """
    if app is None:
        app = QApplication.instance()
    if app is None:
        return

    # Apply font
    try:
        font = QFont(settings.get("font_family", DEFAULT_SETTINGS["font_family"]),
                     int(settings.get("font_size", DEFAULT_SETTINGS["font_size"])))
        app.setFont(font)
    except Exception:
        pass

    # Compute basic colors using brightness (0..100)
    # --- Advanced color control ---
    try:
        br = int(settings.get("brightness", DEFAULT_SETTINGS["brightness"]))
        warmth = int(settings.get("warmth", 0))
        contrast = int(settings.get("contrast", 100))
    except Exception:
        br, warmth, contrast = 100, 0, 100

    theme = settings.get("theme", "light").lower()

    # Base colors
    if theme == "dark":
        r, g, b = 40, 40, 40
        fg = (230, 230, 230)
        accent = (70, 130, 180)

    elif theme == "high_contrast":
        r, g, b = 0, 0, 0
        fg = (255, 255, 0)
        accent = (255, 255, 0)

    else:  # light
        r, g, b = 240, 240, 240
        fg = (0, 0, 0)
        accent = (0, 120, 215)

    # Apply transformations
    r, g, b = apply_brightness(r, g, b, br)
    r, g, b = apply_warmth(r, g, b, warmth)
    r, g, b = apply_contrast(r, g, b, contrast)

    bg = f"{r},{g},{b}"
    fg_str = f"{fg[0]},{fg[1]},{fg[2]}"
    accent_str = f"{accent[0]},{accent[1]},{accent[2]}"

    stylesheet = f"""
    QWidget {{
        background-color: rgb({bg});
        color: rgb({fg_str});
        selection-background-color: rgb({accent_str});
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
        background-color: rgba(255,255,255,0.03);
        color: rgb({fg});
        border: 1px solid rgba(0,0,0,0.12);
    }}
    QPushButton {{
        background-color: rgba({accent_str}, 0.12);
        border: 1px solid rgba({accent_str}, 0.25);
        padding: 4px 8px;
        border-radius: 6px;
    }}

    QPushButton:hover {{
        background-color: rgba({accent_str}, 0.20);
    }}
    QHeaderView::section {{
        background-color: rgba({accent},0.12);
    }}
    """

    try:
        app.setStyleSheet(stylesheet)
    except Exception:
        pass

def open_appearance_settings(self):

    main_window = self.window()
    mdi_area = getattr(main_window, "mdi_area", None)

    existing = getattr(main_window, "appearance_settings_window", None)

    try:
        if existing and not sip.isdeleted(existing) and existing.isVisible():
            mdi_area.setActiveSubWindow(existing)
            existing.widget().raise_()
            existing.widget().activateWindow()
            return
    except Exception:
        main_window.appearance_settings_window = None

    dialog = AppearanceSettingsDialog(main_window)

    sub = QMdiSubWindow()
    sub.setWidget(dialog)
    sub.setWindowTitle("Appearance Settings")
    sub.setAttribute(Qt.WA_DeleteOnClose, True)
    sub.setFixedSize(700, 350)

    mdi_area.addSubWindow(sub)
    sub.show()

    main_window.appearance_settings_window = sub

    def on_close(event):
        main_window.appearance_settings_window = None
        event.accept()

    sub.closeEvent = on_close


class AppearanceSettingsDialog(QDialog):
    """
    Small dialog to choose font family, size, theme and brightness.
    Saves settings to ~/.vstb2k/settings.json and applies them immediately.
    """

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self.setWindowTitle("Appearance Settings")
        self.setModal(True)
        self.settings = load_settings()
        self._build_ui()
        self._load_values()
        self._connect_signals()
        # preview initial
        self._update_preview()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # Font selection
        font_h = QHBoxLayout()
        font_h.addWidget(QLabel("Font:"))
        self.font_combo = QFontComboBox()
        font_h.addWidget(self.font_combo)
        font_h.addWidget(QLabel("Size:"))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(8, 36)
        font_h.addWidget(self.size_spin)
        layout.addLayout(font_h)

        # Theme
        theme_h = QHBoxLayout()
        theme_h.addWidget(QLabel("Theme:"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["light", "dark", "high_contrast"])
        theme_h.addWidget(self.theme_combo)
        layout.addLayout(theme_h)

        # Warmth
        warm_h = QHBoxLayout()
        warm_h.addWidget(QLabel("Warmth:"))
        self.warm_slider = QSlider(Qt.Horizontal)
        self.warm_slider.setRange(-100, 100)  # cool (-) to warm (+)
        warm_h.addWidget(self.warm_slider)
        layout.addLayout(warm_h)

        # Contrast
        contrast_h = QHBoxLayout()
        contrast_h.addWidget(QLabel("Contrast:"))
        self.contrast_slider = QSlider(Qt.Horizontal)
        self.contrast_slider.setRange(50, 150)  # 100 = normal
        contrast_h.addWidget(self.contrast_slider)
        layout.addLayout(contrast_h)

        # Brightness
        bright_h = QHBoxLayout()
        bright_h.addWidget(QLabel("Brightness:"))
        self.bright_slider = QSlider(Qt.Horizontal)
        self.bright_slider.setRange(0, 100)
        bright_h.addWidget(self.bright_slider)
        layout.addLayout(bright_h)

        # Preview label
        self.preview = QLabel("Beyond 2000 sacco.")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedHeight(80)
        layout.addWidget(self.preview)

        # Buttons
        btn_h = QHBoxLayout()
        self.btn_reset = QPushButton("🔄 Reset")
        self.btn_save = QPushButton("💾 Save")
        self.btn_cancel = QPushButton("❌ Cancel")
        btn_h.addWidget(self.btn_reset)
        btn_h.addStretch()
        btn_h.addWidget(self.btn_save)
        btn_h.addWidget(self.btn_cancel)
        layout.addLayout(btn_h)

    def _load_values(self):
        self.font_combo.setCurrentFont(QFont(self.settings.get("font_family", DEFAULT_SETTINGS["font_family"])))
        self.size_spin.setValue(int(self.settings.get("font_size", DEFAULT_SETTINGS["font_size"])))
        theme = self.settings.get("theme", DEFAULT_SETTINGS["theme"])
        idx = max(0, self.theme_combo.findText(theme))
        self.theme_combo.setCurrentIndex(idx)
        self.warm_slider.setValue(int(self.settings.get("warmth", 0)))
        self.contrast_slider.setValue(int(self.settings.get("contrast", 100)))
        self.bright_slider.setValue(int(self.settings.get("brightness", DEFAULT_SETTINGS["brightness"])))


    def _connect_signals(self):
        self.font_combo.currentFontChanged.connect(self._on_change)
        self.size_spin.valueChanged.connect(self._on_change)
        self.theme_combo.currentTextChanged.connect(self._on_change)
        self.warm_slider.valueChanged.connect(self._on_change)
        self.contrast_slider.valueChanged.connect(self._on_change)
        self.bright_slider.valueChanged.connect(self._on_change)
        self.btn_save.clicked.connect(self._on_save)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_reset.clicked.connect(self._on_reset)

    def _on_change(self, *_):
        # update in-memory settings and preview (do not persist yet)
        self.settings["font_family"] = self.font_combo.currentFont().family()
        self.settings["font_size"] = int(self.size_spin.value())
        self.settings["theme"] = self.theme_combo.currentText()
        self.settings["warmth"] = int(self.warm_slider.value())
        self.settings["contrast"] = int(self.contrast_slider.value())
        self.settings["brightness"] = int(self.bright_slider.value())
        self._update_preview()
        # transiently apply preview to app for immediate feedback
        apply_appearance_settings(self.settings)

    def _update_preview(self):
        try:
            f = QFont(self.settings.get("font_family"), int(self.settings.get("font_size")))
            self.preview.setFont(f)
        except Exception:
            pass

    def _on_save(self):
        save_settings(self.settings)
        apply_appearance_settings(self.settings)
        QMessageBox.information(self, "Appearance", "Settings saved and applied.")
        

    def _on_reset(self):
        self.settings = DEFAULT_SETTINGS.copy()
        self._load_values()
        self._on_change()


if __name__ == "__main__":  # simple local test
    import sys
    from PyQt5.QtWidgets import QApplication
    app = QApplication(sys.argv)
    dlg = AppearanceSettingsDialog()
    dlg.exec_()
    sys.exit(0)
