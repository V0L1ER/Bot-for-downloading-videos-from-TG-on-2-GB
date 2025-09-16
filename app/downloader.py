from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import yt_dlp

@dataclass
class DownloadResult:
    filepath: Path
    title: str
    filesize: int

YT_OPTS_BASE = {
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "merge_output_format": "mp4",
    "restrictfilenames": True,
}

def download_video(url: str, out_dir: Path) -> DownloadResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(out_dir / "%(title).80s.%(ext)s")
    ydl_opts = {
        **YT_OPTS_BASE,
        "outtmpl": outtmpl,
        "format": "bv*+ba/b",
        "retries": 3,
        "fragment_retries": 3,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
        if not filename.exists():
            filename = Path(ydl.prepare_filename(info))
        title = info.get("title") or "video"
        size = filename.stat().st_size
        return DownloadResult(filepath=filename, title=title, filesize=size)
