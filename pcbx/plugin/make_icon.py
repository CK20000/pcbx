"""
Draws the toolbar icon of the plugin: pcbx/plugin/pcbx_kicad/icon.png, 24 x 24 pixels (KiCad's size for the
button of an action plugin). Run it again only when the picture is to change:

    .venv\\Scripts\\python.exe pcbx/plugin/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw


def main() -> None:
    scale = 8                                             # drawn large, then reduced: smooth edges
    size = 24 * scale
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((scale, scale, size - scale, size - scale), radius=4 * scale, fill=(16, 96, 56, 255))
    copper = (236, 190, 70, 255)
    width = 2 * scale
    # two tracks with a 45 degree bend and their vias: a routed board in three strokes
    draw.line([(5 * scale, 7 * scale), (11 * scale, 7 * scale), (17 * scale, 13 * scale), (19 * scale, 13 * scale)],
              fill=copper, width=width, joint="curve")
    draw.line([(5 * scale, 17 * scale), (13 * scale, 17 * scale)], fill=copper, width=width)
    for x, y in ((5, 7), (19, 13), (5, 17), (13, 17)):
        draw.ellipse(((x - 2) * scale, (y - 2) * scale, (x + 2) * scale, (y + 2) * scale), fill=copper)
        draw.ellipse(((x - 0.8) * scale, (y - 0.8) * scale, (x + 0.8) * scale, (y + 0.8) * scale), fill=(16, 96, 56, 255))
    target = Path(__file__).resolve().parent / "pcbx_kicad" / "icon.png"
    image.resize((24, 24), Image.LANCZOS).save(target)
    print("wrote", target)


if __name__ == "__main__":
    main()
