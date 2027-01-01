"""
JARVIS Media Handler - download a video or its audio, convert media files, make QR codes

Files go to Downloads\\JARVIS; QR codes to Pictures\\JARVIS QR codes.
"""

import os
import re
import subprocess
import time

import clipboard
from ffmpeg_finder import find_ffmpeg

SAVE_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "JARVIS")
QR_DIR = os.path.join(os.path.expanduser("~"), "Pictures", "JARVIS QR codes")
FORMATS = ("mp3", "wav", "m4a", "flac", "ogg", "mp4", "mkv", "webm", "mov", "avi", "gif")
AUDIO = ("mp3", "wav", "m4a", "flac", "ogg")


class MediaHandler:
    def link(self, command):
        """A link said, typed or copied"""
        for text in (command, clipboard.text()):
            if m := re.search(r"https?://\S+", text):
                return m.group(0)
        return None

    def download(self, url, audio=False):
        """Download one video (or only its sound). Returns what to say when it is done."""
        import yt_dlp
        os.makedirs(SAVE_DIR, exist_ok=True)
        ffmpeg = find_ffmpeg()
        opts = {"outtmpl": os.path.join(SAVE_DIR, "%(title).120B.%(ext)s"), "noplaylist": True, "quiet": True,
                "no_warnings": True, "noprogress": True, "windowsfilenames": True,
                **({"ffmpeg_location": ffmpeg} if ffmpeg else {})}
        if audio:
            opts.update(format="bestaudio/best", postprocessors=[{"key": "FFmpegExtractAudio", "preferredcodec": "mp3"}])
        else:
            opts.update(format="bv*[height<=1080]+ba/b[height<=1080]/b", merge_output_format="mp4")
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                title = ydl.extract_info(url).get("title", "it")
        except Exception as e:
            print(f"[DOWNLOAD ERROR] {e}")
            return "I couldn't download that. The reason is in the log."
        return f"Downloaded {title}. It's in the JARVIS folder inside Downloads."

    def convert(self, command):
        """Convert the copied file, or the newest one in Downloads\\JARVIS"""
        wanted = re.findall(r"\b(" + "|".join(FORMATS) + r")\b", command)
        target = wanted[-1] if wanted else "mp3"
        endings = tuple("." + f for f in FORMATS)
        source = clipboard.file(endings) or self._newest(endings, skip="." + target)
        if not source:
            return f"Copy the file first, in File Explorer, then say convert it to {target}."
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            return "I need ffmpeg to convert files."
        output = self._free_name(os.path.splitext(source)[0], target)
        done = subprocess.run([ffmpeg, "-v", "error", "-n", "-i", source, *(["-vn"] if target in AUDIO else []), output],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        if done.returncode:
            print(f"[CONVERT ERROR] {done.stderr[-500:]}")
            if os.path.exists(output):
                os.remove(output)            # the half-written file made just now
            return f"I couldn't convert {os.path.basename(source)}. The reason is in the log."
        print(f"[CONVERT] {output}")
        return f"Converted {os.path.basename(source)} to {target}. It's next to the original."

    def generate_qr(self, command):
        said = re.sub(r"^.*?\bqr(?: ?code)?\b(?: (?:for|of|with|saying|to))?|\bplease\b", "", command, flags=re.I).strip(" .")
        said = re.sub(r" dot ", ".", said, flags=re.I)
        data = clipboard.text() if said.lower() in ("", "this", "that", "it", "this link", "my clipboard") else said
        if not data:
            return "Copy the link or text first, then say make a QR code."
        import cv2
        from PIL import Image
        try:
            code = cv2.QRCodeEncoder.create().encode(data)
        except cv2.error:
            return "That's too long to fit in a QR code."
        os.makedirs(QR_DIR, exist_ok=True)
        path = os.path.join(QR_DIR, time.strftime("qr_%Y%m%d_%H%M%S.png"))
        picture = Image.fromarray(code)
        margin = Image.new("L", (picture.width + 8, picture.height + 8), 255)      # scanners need a white edge
        margin.paste(picture, (4, 4))
        margin.resize((margin.width * 12, margin.height * 12), Image.NEAREST).save(path)
        os.startfile(path)
        return f"Here's the QR code for {data[:60]}."

    @staticmethod
    def _newest(endings, skip):
        if not os.path.isdir(SAVE_DIR):
            return None
        files = [e.path for e in os.scandir(SAVE_DIR)
                 if e.name.lower().endswith(endings) and not e.name.lower().endswith(skip)]
        return max(files, key=os.path.getmtime, default=None)

    @staticmethod
    def _free_name(stem, ending):
        path, n = f"{stem}.{ending}", 2
        while os.path.exists(path):
            path, n = f"{stem} ({n}).{ending}", n + 1
        return path


media_handler = MediaHandler()
