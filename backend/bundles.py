"""Parse .skill and ZIP files in memory. The preview endpoint also validates Package."""
from io import BytesIO
import re
import stat
import struct
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
import zlib

MAX_ARCHIVE = 2 * 1024 * 1024


def unpack(data: bytes) -> dict[str, str]:
    if len(data) > MAX_ARCHIVE:
        raise ValueError("Archive too large")
    files = {}
    seen = {}
    explicit = set()
    total = 0
    try:
        with ZipFile(BytesIO(data)) as archive:
            if len(archive.infolist()) > 64 * 8:
                raise ValueError("Too many entries")
            for item in archive.infolist():
                directory = item.is_dir()
                path = item.filename.removesuffix("/")
                kind = stat.S_IFMT(item.external_attr >> 16)
                if (item.orig_filename != item.filename or item.flag_bits & (1 | 64)
                        or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                        or kind not in (0, stat.S_IFDIR if directory else stat.S_IFREG)
                        or item.external_attr & 0x400 or path in explicit):
                    raise ValueError("Unsupported entry")
                explicit.add(path)
                parts = path.split("/")
                if len(path) > 200 or len(parts) > 8:
                    raise ValueError("Path too long")
                for index, part in enumerate(parts, 1):
                    if (not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,79}", part)
                            or part.endswith(".") or re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", part)):
                        raise ValueError("Unsafe path")
                    prefix = "/".join(parts[:index])
                    entry = (prefix, directory or index < len(parts))
                    if seen.setdefault(prefix.lower(), entry) != entry:
                        raise ValueError("Path collision")
                total += item.file_size
                if (item.file_size > 262144 or total > 1048576
                        or (directory and item.file_size) or (not directory and len(files) >= 64)):
                    raise ValueError("Package limit exceeded")
                with archive.open(item) as stream:
                    content = stream.read(item.file_size + 1)
                if len(content) != item.file_size or b"\0" in content:
                    raise ValueError("Invalid file")
                if not directory:
                    files[path] = content.decode("utf-8")
    except (BadZipFile, EOFError, OSError, RuntimeError, struct.error, zlib.error) as error:
        raise ValueError("Invalid ZIP") from error
    if not files.get("SKILL.md", "").strip():
        raise ValueError("Missing SKILL.md")
    return files
