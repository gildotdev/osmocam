"""Apply orientation once for both preview and camera output."""
from PIL import Image


def orient(frame, settings, portrait):
    image = frame.to_image()
    mode = settings.get("mode", "auto")
    # PyAV exposes counterclockwise display rotation. Avoid a second turn
    # when a camera already sends upright 9:16 pixels.
    degrees = frame.rotation if mode == "auto" else 0
    if degrees:
        image = image.rotate(degrees, expand=True)
    if mode == "portrait" or (mode == "auto" and portrait and not degrees):
        if image.width > image.height:
            image = image.transpose(Image.Transpose.ROTATE_270)
    elif mode == "landscape" and image.height > image.width:
        image = image.transpose(Image.Transpose.ROTATE_90)
    turns = settings.get("turns", 0) % 4
    if turns:
        image = image.rotate(-90 * turns, expand=True)
    if settings.get("mirror"):
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    shape = "Portrait" if image.height > image.width else "Landscape"
    if image.size != (1280, 720):
        scale = min(1280 / image.width, 720 / image.height)
        size = round(image.width * scale), round(image.height * scale)
        canvas = Image.new("RGB", (1280, 720))
        canvas.paste(image.resize(size, Image.Resampling.BILINEAR),
                     ((1280 - size[0]) // 2, (720 - size[1]) // 2))
        image = canvas
    return image, shape
