"""Check malformed scanner responses inside the disposable API container."""
from checks import validate_scan

manifest = {"SKILL.md": "abc", "other": "def"}
good = {p: {"digest": digest, "safe": True} for p, digest in manifest.items()}
assert validate_scan(manifest, good)
for invalid in (None, {}, {"SKILL.md": good["SKILL.md"]},
                dict(good, other={"digest": "abc", "safe": True}),
                dict(good, other={"digest": "def", "safe": 1})):
    try:
        validate_scan(manifest, invalid)
    except ValueError:
        continue
    raise AssertionError("Unexpected scan success")
