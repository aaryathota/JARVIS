"""What you last copied. Lets you say "explain this code" or "translate this" about anything on screen."""

import os


def text():
    try:
        import pyperclip
        return (pyperclip.paste() or "").strip()
    except Exception as e:
        print(f"[CLIPBOARD] Could not read it: {e}")
        return ""


def set_text(value):
    import pyperclip
    pyperclip.copy(value)


def _grab():
    from PIL import ImageGrab
    try:
        return ImageGrab.grabclipboard()
    except OSError:                                   # another program is using it just now
        return None


def image():
    """A copied picture (or copied picture file) as a PIL image, else None"""
    from PIL import Image
    found = _grab()
    if isinstance(found, list):                       # files copied in File Explorer
        found = next((f for f in found if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"))), None)
        return Image.open(found) if found else None
    return found


def file(extensions):
    """The path of a copied file with one of these extensions, or a path copied as text"""
    found = _grab()
    paths = found if isinstance(found, list) else [text().strip('"')]
    return next((p for p in paths if p.lower().endswith(extensions) and os.path.isfile(p)), None)
