from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def build_icon() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Minimalist obsidian monochrome app tile (Precision Industrial aesthetic)
    draw.rounded_rectangle((10, 10, 246, 246), radius=54, fill=(14, 15, 18, 255), outline=(56, 60, 72, 255), width=5)

    # Inner workspace split frame
    draw.rounded_rectangle((36, 44, 220, 186), radius=18, fill=(22, 24, 29, 255), outline=(236, 238, 242, 235), width=5)

    # Vertical split divider (Orca dual-pane motif)
    draw.line((128, 49, 128, 181), fill=(92, 99, 115, 220), width=4)

    # Left pane: Crisp terminal '>' prompt
    draw.line((58, 92, 86, 116), fill=(244, 245, 247, 255), width=9)
    draw.line((86, 116, 58, 140), fill=(244, 245, 247, 255), width=9)
    draw.line((92, 140, 112, 140), fill=(59, 130, 246, 255), width=8)

    # Right pane: Clean remote viewport + pointer motif
    draw.rounded_rectangle((146, 78, 200, 126), radius=7, outline=(180, 186, 198, 230), width=5)
    draw.polygon(
        [(172, 114), (172, 158), (185, 145), (199, 160), (206, 153), (192, 138), (206, 133)],
        fill=(244, 245, 247, 255),
    )

    # Minimalist stand bar
    draw.rounded_rectangle((96, 204, 160, 216), radius=6, fill=(236, 238, 242, 230))
    draw.line((128, 186, 128, 204), fill=(142, 149, 165, 220), width=7)

    png_path = ASSETS / "oh-mytodesk.png"
    ico_path = ASSETS / "oh-mytodesk.ico"
    img.save(png_path, format="PNG")
    img.save(
        ico_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    print(f"Generated {ico_path} ({ico_path.stat().st_size} bytes)")


if __name__ == "__main__":
    build_icon()
