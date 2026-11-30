"""Windows 11 matte dark palette, typography, and tray/app icon generator."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

BG_ROOT: str = "#1E1E1E"
BG_CARD: str = "#252526"
BG_INPUT: str = "#2D2D30"
BG_HOVER: str = "#333337"
BORDER: str = "#3E3E42"

TEXT_PRIMARY: str = "#E6E6E6"
TEXT_SECONDARY: str = "#9D9D9D"

ACCENT: str = "#0078D4"
ACCENT_HOVER: str = "#106EBE"

STATUS_ACTIVE: str = "#2EA043"
STATUS_IDLE: str = "#3B82F6"
STATUS_WARN: str = "#D29922"
STATUS_ERROR: str = "#D13438"
STATUS_ERROR_HOVER: str = "#B02A2E"
STATUS_STOPPED: str = "#6E7681"
WARN_BANNER_BG: str = "#2D2618"

FONT_UI: str = "Segoe UI"
FONT_MONO: str = "Consolas"

WINDOW_WIDTH: int = 580
WINDOW_HEIGHT: int = 680
MIN_WIDTH: int = 540
MIN_HEIGHT: int = 640


def create_status_icon_image(indicator_hex: str, size: int = 64) -> Image.Image:
    """Render a crisp matte dark Windows 11 utility badge with a centered status dot."""
    scale = 2
    canvas_size = size * scale
    img = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = max(2, canvas_size // 16)
    radius = max(4, canvas_size // 5)
    draw.rounded_rectangle(
        [pad, pad, canvas_size - pad - 1, canvas_size - pad - 1],
        radius=radius,
        fill=BG_CARD,
        outline=BORDER,
        width=max(2, scale * 2),
    )

    inner_margin = int(canvas_size * 0.27)
    draw.ellipse(
        [
            inner_margin,
            inner_margin,
            canvas_size - inner_margin - 1,
            canvas_size - inner_margin - 1,
        ],
        fill=indicator_hex,
    )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def save_app_ico(target_path: Path) -> None:
    """Generate a multi-resolution Windows .ico asset for window titlebar and PyInstaller."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    base_img = create_status_icon_image(ACCENT, size=256)
    base_img.save(
        target_path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)],
    )
