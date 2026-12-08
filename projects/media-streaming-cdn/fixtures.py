"""Encode a short original HLS clip and derive controlled failure cases."""
import argparse
import shutil
import subprocess
from pathlib import Path

FILENAMES = ("segment000.ts", "segment001.ts", "segment002.ts", "segment003.ts")


def generate(root):
    ready = root / "healthy"
    ready.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
        "-t", "8", "-c:v", "libx264", "-threads", "2", "-preset", "veryfast",
        "-pix_fmt", "yuv420p", "-g", "48", "-sc_threshold", "0", "-c:a", "aac",
        "-f", "hls", "-hls_time", "2", "-hls_playlist_type", "vod",
        "-hls_segment_filename", str(ready / "segment%03d.ts"), str(ready / "index.m3u8"),
    ], check=True)
    playlist = (ready / "index.m3u8").read_text()
    for name in ("missing-segment", "bad-mime", "corrupt-segment", "stale-live"):
        target = root / name
        target.mkdir(exist_ok=True)
        for segment in FILENAMES:
            output = target / segment
            if name == "missing-segment" and segment == FILENAMES[0]:
                output.unlink(missing_ok=True)
            elif name == "corrupt-segment" and segment == FILENAMES[0]:
                output.write_bytes(b"intentionally invalid transport stream")
            else:
                shutil.copyfile(ready / segment, output)
        content = playlist
        if name == "stale-live":
            content = content.replace("#EXT-X-PLAYLIST-TYPE:VOD\n", "").replace("#EXT-X-ENDLIST\n", "")
            content = content.replace("#EXTINF:", "#EXT-X-PROGRAM-DATE-TIME:2000-01-01T00:00:00Z\n#EXTINF:", 1)
        (target / "index.m3u8").write_text(content)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    generate(parser.parse_args().output.resolve())
