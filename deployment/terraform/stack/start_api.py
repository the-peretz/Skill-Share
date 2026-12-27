"""Expose the per-installation key as a private in-memory file to the one API process."""
import os

import uvicorn


def main():
    fd = os.memfd_create("gateway", os.MFD_CLOEXEC)
    with os.fdopen(fd, "wb", closefd=False) as stream:
        stream.write(os.environ.pop("FERNET_KEY").encode())
    os.fchmod(fd, 0o400)
    os.environ["MODEL_ENCRYPTION_KEY_FILE"] = f"/proc/self/fd/{fd}"
    try:
        uvicorn.run("app:app", host="0.0.0.0", port=8000, access_log=False)
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
