"""Static text checks only. This service never executes submitted content."""
import re

from fastapi import FastAPI

from storage import manifest

app = FastAPI()
rules = [
    re.compile(pattern, re.I) for pattern in (
        r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
        r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:/bin/)?(?:ba|z|da)?sh\b",
        r"\b(?:eval|exec)\s*\(",
        r"\bignore\s+(?:all\s+)?previous\s+instructions\b",
        r"\bEICAR-STANDARD-ANTIVIRUS-TEST-FILE\b",
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069]",
    )
]


@app.post("/scan")
def scan(files: dict[str, str]):
    return {name: {"digest": digest, "safe": not any(rule.search(files[name]) for rule in rules)}
            for name, digest in manifest(files).items()}
