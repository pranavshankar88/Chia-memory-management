"""Compact, searchable simulation artifact helpers."""

from __future__ import annotations

import gzip
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CompressedArtifact:
    path: str
    original_bytes: int
    compressed_bytes: int

    @property
    def saved_bytes(self) -> int:
        return self.original_bytes - self.compressed_bytes

    @property
    def compression_ratio(self) -> float:
        return self.compressed_bytes / self.original_bytes if self.original_bytes else 1.0


def compress_text_log(path: str | os.PathLike[str], *, level: int = 6) -> CompressedArtifact:
    """Gzip a text log while retaining the original file.

    Gzip is stream-decompressible and searchable with standard tools such as
    ``zgrep``. The original is retained so existing result consumers continue
    to work; callers may remove it after uploading the compressed artifact.
    """

    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(source)
    destination = source.with_suffix(source.suffix + ".gz")
    original_bytes = source.stat().st_size
    with source.open("rb") as src, gzip.open(destination, "wb", compresslevel=level) as dst:
        shutil.copyfileobj(src, dst)
    return CompressedArtifact(str(destination), original_bytes, destination.stat().st_size)


def convert_vcd_to_fst(
    path: str | os.PathLike[str],
    *,
    converter: str = "vcd2fst",
    remove_source: bool = False,
) -> CompressedArtifact:
    """Convert a VCD to FST using the GTKWave converter when installed."""

    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(source)
    if shutil.which(converter) is None:
        raise FileNotFoundError(
            f"{converter!r} is required for FST conversion; install GTKWave"
        )
    destination = source.with_suffix(".fst")
    subprocess.run(
        [converter, str(source), str(destination)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if not destination.is_file():
        raise RuntimeError(f"{converter} completed without creating {destination}")
    result = CompressedArtifact(str(destination), source.stat().st_size, destination.stat().st_size)
    if remove_source:
        source.unlink()
    return result
