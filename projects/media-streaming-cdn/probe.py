"""Bounded HLS checks for the local streaming lab."""
import argparse
import json
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

SCENARIOS = ("healthy", "missing-segment", "bad-mime", "corrupt-segment", "stale-live", "origin-unavailable")
PLAYLIST_TYPES = {"application/vnd.apple.mpegurl", "application/x-mpegurl"}
MAX_RESPONSE = 4 * 1024 * 1024


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return None


def get(url):
    started = time.monotonic()
    with build_opener(ProxyHandler({}), RejectRedirect()).open(url, timeout=3) as response:
        data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            raise ValueError("Response exceeded probe budget")
        return data, response.headers, round((time.monotonic() - started) * 1000, 1)


def parse_playlist(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or lines[0] != "#EXTM3U":
        raise ValueError("Missing HLS playlist signature")
    segments = [line for line in lines if not line.startswith("#")]
    if not segments or any(not item.startswith("segment") or not item.endswith(".ts") or "/" in item
                           or "?" in item or "%" in item for item in segments):
        raise ValueError("Expected local transport-stream segment names")
    if sum(line.startswith("#EXTINF:") for line in lines) != len(segments):
        raise ValueError("Segments require matching EXTINF durations")
    stamps = [line.split(":", 1)[1] for line in lines if line.startswith("#EXT-X-PROGRAM-DATE-TIME:")]
    stamp = datetime.fromisoformat(stamps[-1].replace("Z", "+00:00")) if stamps else None
    if stamp and stamp.utcoffset() is None:
        raise ValueError("Program date requires timezone")
    return segments, "#EXT-X-ENDLIST" in lines, stamp


def media_tracks(data):
    with tempfile.TemporaryDirectory() as folder:
        sample = Path(folder) / "sample.ts"
        sample.write_bytes(data)
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(sample)],
            capture_output=True, timeout=5, check=False,
        )
    return sorted({stream["codec_type"] for stream in json.loads(result.stdout or b"{}").get("streams", [])
                   if "codec_type" in stream}) if result.returncode == 0 else []


def inspect(base, scenario, now=None, stale_seconds=30):
    if scenario not in SCENARIOS:
        raise ValueError("Unknown lab scenario")
    address = urlsplit(base)
    if (address.scheme != "http" or address.hostname not in {"127.0.0.1", "localhost"}
            or address.path not in {"", "/"} or address.username or address.query or address.fragment):
        raise ValueError("Use the local lab HTTP origin")
    url = base.rstrip("/") + "/" + scenario
    result = {"scenario": scenario}
    stage = "playlist"
    try:
        body, headers, elapsed = get(url + "/index.m3u8")
        mime = headers.get_content_type()
        result.update(playlist_ms=elapsed, playlist_type=mime,
                      cache=headers.get("X-Lab-Cache", "not reported"),
                      cache_control=headers.get("Cache-Control", "not reported"))
        if mime not in PLAYLIST_TYPES:
            return result | {"status": "invalid_mime", "evidence": f"Manifest HTTP 200 returned {mime}",
                             "action": "Correct the origin MIME map and invalidate the stale CDN response."}
        segments, vod, stamp = parse_playlist(body.decode())
        result["segments"] = len(segments)
        if not vod and stamp:
            age = ((now or datetime.now(timezone.utc)) - stamp).total_seconds()
            if age > stale_seconds:
                return result | {"status": "stale_live", "evidence": f"Program timestamp exceeds {stale_seconds}s",
                                 "action": "Compare origin and edge sequence advancement, then check the packager and playlist cache TTL."}
        for segment in segments:
            stage = segment
            content, segment_headers, latency = get(url + "/" + segment)
            tracks = media_tracks(content)
            if tracks != ["audio", "video"]:
                return result | {"status": "invalid_media", "evidence": f"{segment} has no valid audio/video track pair",
                                 "action": "Inspect encoder or packager logs and republish the affected segment."}
            result.update(last_segment_ms=latency, tracks=tracks, segment_cache=segment_headers.get("X-Lab-Cache", "not reported"))
        return result | {"status": "healthy", "evidence": f"Validated all {len(segments)} HLS segments and their audio/video tracks",
                         "action": "Compare edge and origin behavior during future playback errors."}
    except HTTPError as exc:
        status = "missing_segment" if stage != "playlist" and exc.code == 404 else "http_error"
        action = ("Check publication order, the segment key and cache error TTL." if status == "missing_segment"
                  else "Compare the edge HTTP status with origin health and logs.")
        return result | {"status": status, "evidence": f"{stage}: HTTP {exc.code}", "action": action}
    except (URLError, TimeoutError, subprocess.TimeoutExpired):
        return result | {"status": "connection_error", "evidence": f"{stage}: local probe could not complete",
                         "action": "Check NGINX listeners, container health and probe timeouts."}
    except (UnicodeError, ValueError):
        return result | {"status": "invalid_playlist", "evidence": f"{stage}: invalid data or unexpected reference",
                         "action": "Inspect the HLS payload and segment URI contract."}


def report(base):
    return [inspect(base, scenario) for scenario in SCENARIOS]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8170")
    parser.add_argument("--scenario", choices=SCENARIOS)
    args = parser.parse_args()
    rows = [inspect(args.base, args.scenario)] if args.scenario else report(args.base)
    print(json.dumps(rows, indent=2))
