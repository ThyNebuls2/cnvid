import os, glob, shutil, tempfile
from urllib.parse import quote, urlparse
from flask import Flask, request, send_file, jsonify, after_this_request
from flask_cors import CORS
import yt_dlp

app = Flask(__name__)
# Replace with your GitHub Pages origin, e.g. https://yourname.github.io
CORS(app, origins=["https://YOURNAME.github.io"], expose_headers=["X-Filename"])

ALLOWED_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
AUDIO = {"mp3", "m4a", "opus", "ogg", "flac", "wav"}
VIDEO = {"mp4", "webm", "mkv"}
CODEC = {"ogg": "vorbis"}  # yt-dlp name for OGG Vorbis

@app.post("/convert")
def convert():
    d = request.get_json(force=True, silent=True) or {}
    url = d.get("url", "")
    if urlparse(url).hostname not in ALLOWED_HOSTS:
        return jsonify(error="Invalid YouTube link."), 400

    kind, fmt = d.get("kind"), d.get("format")
    if (kind == "audio" and fmt not in AUDIO) or (kind == "video" and fmt not in VIDEO) or kind not in ("audio", "video"):
        return jsonify(error="Unsupported format."), 400

    tmp = tempfile.mkdtemp()
    opts = {
        "outtmpl": os.path.join(tmp, "%(title).100s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "postprocessors": [],
    }
    ffmpeg_args = []

    if kind == "audio":
        opts["format"] = "bestaudio/best"
        pp = {"key": "FFmpegExtractAudio", "preferredcodec": CODEC.get(fmt, fmt)}
        if fmt not in ("flac", "wav") and d.get("bitrate"):
            pp["preferredquality"] = str(int(d["bitrate"]))
        opts["postprocessors"].append(pp)
        if d.get("sampleRate"): ffmpeg_args += ["-ar", str(int(d["sampleRate"]))]
        if d.get("channels"):   ffmpeg_args += ["-ac", str(int(d["channels"]))]
    else:
        h = int(d.get("quality") or 1080)
        opts["format"] = f"bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
        opts["merge_output_format"] = fmt

    if d.get("normalize"):
        ffmpeg_args += ["-af", "loudnorm"]
    if ffmpeg_args:
        opts["postprocessor_args"] = {"ffmpeg": ffmpeg_args}

    if d.get("embedMeta"):
        opts["postprocessors"].append({"key": "FFmpegMetadata"})
    if d.get("embedThumb") and fmt in ("mp3", "m4a", "flac", "opus", "ogg"):
        opts["writethumbnail"] = True
        opts["postprocessors"].append({"key": "EmbedThumbnail"})

    start, end = d.get("start"), d.get("end")
    if start is not None or end is not None:
        opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(start or 0, end or float("inf"))])
        opts["force_keyframes_at_cuts"] = True

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])
        files = [f for f in glob.glob(os.path.join(tmp, f"*.{fmt}"))]
        if not files:
            raise RuntimeError("No output file was produced.")
        path = files[0]
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error=f"Failed: {str(e)[:200]}"), 500

    name = (d.get("filename") or os.path.splitext(os.path.basename(path))[0]) + f".{fmt}"

    @after_this_request
    def cleanup(resp):
        shutil.rmtree(tmp, ignore_errors=True)
        return resp

    resp = send_file(path, as_attachment=True, download_name=name)
    resp.headers["X-Filename"] = quote(name)
    return resp

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
