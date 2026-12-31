"""A standard-library client for a single Skill-Share deployment."""
import argparse
import hashlib
from http.client import HTTPException
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler, Request
import webbrowser
import zlib
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED

HOME = Path.home() / ".skill-share"
CONFIG = HOME / "session.json"
SKILLS = Path.home() / ".agents" / "skills"
VERSION = "0.4.0"
LOOPBACK = ("localhost", "127.0.0.1", "::1")
ERRORS = (OSError, ValueError, KeyError, TypeError, BadZipFile, RuntimeError,
          HTTPException, EOFError, zlib.error)


def origin(address):
    url = urlsplit(address)
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in LOOPBACK):
        raise ValueError("Use HTTPS or loopback HTTP")
    if (not url.hostname or url.username is not None or url.path not in ("", "/")
            or url.query or url.fragment or re.search(r"[\\\s\x00-\x1f?#]", address) or url.port == 0):
        raise ValueError("Expected a deployment origin without credentials, path or query")
    return address.rstrip("/")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self, address, token=None):
        self.address = origin(address)
        self.token = token
        # A proxy cannot reach this machine's loopback and would see the bearer in clear text.
        direct = [ProxyHandler({})] if urlsplit(self.address).hostname in LOOPBACK else []
        self.http = build_opener(NoRedirect(), *direct)

    def request(self, path, method="GET", body=None, binary=False):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.address + "/api/" + path, data, headers, method=method)
        limit = 2**21 if binary else 2**24
        with self.http.open(req, timeout=15) as response:
            raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Response too large")
        return raw if binary else json.loads(raw)


def save(path, value):
    out = tempfile.NamedTemporaryFile(dir=HOME, mode="w", delete=False)
    try:
        with out:
            json.dump(value, out)
        os.replace(out.name, path)
    except BaseException:
        Path(out.name).unlink(missing_ok=True)
        raise


def login(client, no_browser):
    code = client.request("device", "POST", {"audience": "cli"})
    url = client.address + "/#device"
    print(f"Open {url} and approve CLI code {code['user_code']}", flush=True)
    deadline = time.monotonic() + min(300, code["expires_in"])
    if not no_browser:
        webbrowser.open(url)
    while time.monotonic() + 3 < deadline:
        time.sleep(3)
        try:
            result = client.request("device/token", "POST",
                                    {"audience": "cli", "device_code": code["device_code"]})
        except HTTPError as error:
            if error.code == 428:
                continue
            raise
        save(CONFIG, {"origin": client.address, "token": result["token"], "user": result["user"]["id"]})
        return {"signed_in": result["user"]["email"]}
    raise ValueError("Approval expired")


def slug_name(value):
    if (len(value) > 64 or not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", value)
            or re.fullmatch(r"con|prn|aux|nul|com\d|lpt\d", value)):
        raise ValueError("Invalid skill slug")
    return value


def unpack(dest, hashes, raw):
    if not isinstance(hashes, dict) or "SKILL.md" not in hashes or not 1 <= len(hashes) <= 64:
        raise ValueError("Invalid manifest")
    total = 0
    seen = {}
    with ZipFile(BytesIO(raw)) as archive:
        if len(archive.filelist) != len(hashes) or set(archive.namelist()) != hashes.keys():
            raise ValueError("Manifest mismatch")
        for item in archive.infolist():
            path = item.filename
            parts = path.split("/")
            total += item.file_size
            if (path != item.orig_filename or len(path) > 200 or len(parts) > 8
                    or item.file_size > 262144 or total > 1048576
                    or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or (item.external_attr >> 16) & 0o170000 not in (0, 0o100000)):
                raise ValueError("Unsafe archive entry")
            for index, part in enumerate(parts, 1):
                if (not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,79}", part)
                        or part.endswith(".") or re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", part)):
                    raise ValueError("Unsafe path")
                prefix = "/".join(parts[:index])
                entry = (prefix, index == len(parts))
                if seen.setdefault(prefix.lower(), entry) != entry:
                    raise ValueError("Path collision")
            data = archive.read(item)
            if hashlib.sha256(data).hexdigest() != hashes[path]:
                raise ValueError("Digest mismatch")
            target = dest / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as out:
                out.write(data)


def unchanged(directory, hashes):
    """Check every entry, including untracked empty directories and links."""
    if directory.is_symlink() or not directory.is_dir():
        return False
    found = set()
    pending = [directory]
    while pending:
        for child in pending.pop().iterdir():
            name = child.relative_to(directory).as_posix()
            if child.is_symlink():
                return False
            if child.is_dir() and any(p.startswith(name + "/") for p in hashes):
                pending.append(child)
            elif name in hashes and child.is_file() and child.stat().st_size <= 262144:
                if hashlib.sha256(child.read_bytes()).hexdigest() != hashes[name]:
                    return False
                found.add(name)
            else:
                return False
    return found == hashes.keys()


def file_identity(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return info.st_dev, info.st_ino


def backup_directory():
    return Path(tempfile.mkdtemp(dir=SKILLS.parent, prefix=".skill-share-backup-"))


def discard_unchanged(backup, slug, hashes):
    # Editors can still write to open files while the subscription request runs.
    try:
        if hashes is not None and unchanged(backup / slug, hashes):
            shutil.rmtree(backup)
            return
    except OSError as error:
        print(f"Could not clean up {backup}: {error}", file=sys.stderr)
        return
    print(f"Kept changed files in {backup}", file=sys.stderr)


def update(client, user, slug, action):
    slug_name(slug)
    SKILLS.mkdir(mode=0o700, parents=True, exist_ok=True)
    if SKILLS.is_symlink() or SKILLS.parent.is_symlink():
        raise ValueError("Refusing symlinked install root")
    target = SKILLS / slug
    receipt = HOME / (slug + ".receipt.json")
    exists = target.exists() or target.is_symlink()
    # A receipt without its directory protects nothing and is replaced or removed below.
    old = json.loads(receipt.read_text()) if exists and receipt.exists() else {}
    foreign = bool(old) and (old["origin"], old["user"]) != (client.address, user)
    if foreign and (action != "uninstall" or not unchanged(target, old["files"])):
        hint = (f"Run skill-share uninstall {slug} to remove the unmodified copy"
                if unchanged(target, old["files"]) else "Move the directory elsewhere to keep your changes")
        raise ValueError(f"{target} was installed by another account or deployment "
                         f"(receipt {receipt}). {hint}, then retry")
    if exists and (not old or not unchanged(target, old["files"])):
        raise ValueError(f"Refusing to replace modified or unmanaged directory {target}")

    stage = backup_directory() / slug
    pending = False
    try:
        if action != "uninstall":
            path = "registry/" + slug + "/manifest"
            meta = client.request(path)
            if meta["slug"] != slug:
                raise ValueError("Wrong skill")
            stage.mkdir()
            unpack(stage, meta["files"], client.request(f"skills/{slug}/download", binary=True))
            if meta != client.request(path):
                raise ValueError("Release changed during download")
        # Keep the original receipt on its own filesystem for atomic restoration.
        state = Path(tempfile.mkdtemp(dir=HOME, prefix=".receipt-backup-"))
        previous = state / receipt.name
        keep_receipt = False
        try:
            original = file_identity(receipt)
            if original is not None:
                shutil.copy2(receipt, previous, follow_symlinks=False)
            backup = backup_directory() if exists else None
            if backup:
                target.rename(backup / slug)
            moved = False
            try:
                if backup and not unchanged(backup / slug, old["files"]):
                    raise ValueError(f"Files changed while updating {slug}")
                if action == "uninstall":
                    receipt.unlink(missing_ok=True)
                else:
                    stage.rename(target)
                    moved = True
                    save(receipt, dict(meta, origin=client.address, user=user))
                if action != "sync" and not foreign:
                    client.request("installs/" + slug, "DELETE" if action == "uninstall" else "PUT")
            except BaseException:
                keep_receipt = original is not None
                # Reuse the staging directory even if saving the receipt filled the disk.
                if (moved or action == "uninstall") and (target.exists() or target.is_symlink()):
                    pending = True
                    target.rename(stage)
                if backup:
                    (backup / slug).rename(target)
                # A save can fail on either side of the atomic replacement.
                if (moved or action == "uninstall") and file_identity(receipt) != original:
                    if original is not None:
                        previous.replace(receipt)
                    else:
                        receipt.unlink(missing_ok=True)
                keep_receipt = False
                if backup:
                    backup.rmdir()
                raise
            if backup:
                discard_unchanged(backup, slug, old["files"])
        finally:
            if keep_receipt:
                print(f"Rollback incomplete. Receipt backup saved at {previous}", file=sys.stderr)
            else:
                shutil.rmtree(state)
    finally:
        if pending:
            discard_unchanged(stage.parent, slug, meta["files"] if moved else None)
        else:
            shutil.rmtree(stage.parent)
    return {"slug": slug, "action": action, "path": str(target)}


def render(data):
    return json.dumps(data, indent=2) + "\n"


def npm_lines(registry):
    return ("@skill-share:registry=" + registry + "\n" +
            registry.split(":", 1)[1] + ":_authToken=${SKILL_SHARE_NPM_TOKEN}\n")


def add_lines(text, lines):
    return text + ("\n" if text and not text.endswith("\n") else "") + lines


def drop_lines(text, lines):
    """Remove lines we added. Return None unless every one is still there."""
    rest = text.splitlines(keepends=True)
    for line in lines.splitlines():
        found = [i for i, value in enumerate(rest) if value.rstrip("\r\n") == line]
        if not found:
            return None
        del rest[found[-1]]
    return "".join(rest)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest() if text is not None else None


# The settings key holding our entry in each journal index. Other indexes are npm files.
JSON_KEYS = {0: "mcpServers", 2: "extraKnownMarketplaces"}


def written_values(record, current):
    """What setup wrote. Journals from 0.4.0 lack it, so prove it against their digest."""
    if len(record) > 3:
        return record[3]
    index, before, after = record
    if current is None:
        return []
    if index in JSON_KEYS:
        data = json.loads(current)
        mapping = data.get(JSON_KEYS[index]) if isinstance(data, dict) else None
        if not isinstance(mapping, dict):
            return []
        entry = mapping.get("skill-share")
        original = json.loads(before if before is not None else "{}")
        original.setdefault(JSON_KEYS[index], {})["skill-share"] = entry
        return [entry] if digest(render(original)) == after else []
    prefix = "@skill-share:registry="
    for line in current.splitlines():
        if line.startswith(prefix):
            lines = npm_lines(line[len(prefix):])
            if digest(add_lines(before or "", lines)) == after:
                return [lines]
    return []


def revert(record, current):
    """Return one file without our change, keeping whatever else has changed since."""
    index, before, after = record[:3]
    if current == before or (after and digest(current) == after):
        return before
    if current is None:
        return None
    written = written_values(record, current)
    if index in JSON_KEYS:
        key = JSON_KEYS[index]
        data = json.loads(current)
        if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict):
            raise ValueError("Unexpected client settings")
        if "skill-share" not in data.get(key, {}):
            return current
        if data[key]["skill-share"] not in written:
            raise ValueError("The Skill-Share entry was changed")
        del data[key]["skill-share"]
        if not data[key] and key not in json.loads(before if before is not None else "{}"):
            del data[key]
        return None if before is None and not data else render(data)
    removed = False
    for lines in written:
        rest = drop_lines(current, lines)
        if rest is not None:
            current, removed = rest, True
    # Once our own lines are gone, any other use of the registry or the token is yours.
    if not removed and re.search(r"(?m)^\s*@skill-share:registry\s*=|SKILL_SHARE_NPM_TOKEN", current):
        raise ValueError("The Skill-Share npm lines were changed")
    return None if before is None and not current else current


def configure_clients(home, address, mode, marketplace=None, client_id=None, callback_port=None):
    """Preview by default. Retain a private undo journal and only touch entries we wrote."""
    home = Path(home)
    root = home / ".skill-share"
    journal = root / "clients-backup.json"
    # Index 1 is where 0.4.0 wrote npm lines. It is only cleaned up now.
    paths = [home / ".claude.json", home / ".npmrc", home / ".claude/settings.json", root / "npmrc"]

    def size_limit(path):
        # Claude Code keeps its own growing state in ~/.claude.json. The journal holds an
        # escaped copy of each original file, so it needs several times that.
        return 2**26 if path == journal else 2**24 if path == paths[0] else 2**20

    def read(path):
        if path.parent.is_symlink() or path.is_symlink():
            raise ValueError(f"Refusing linked configuration at {path}")
        if not path.exists():
            return None
        if not path.is_file() or path.stat().st_size > size_limit(path):
            raise ValueError(f"Unsupported configuration at {path}")
        return path.read_bytes().decode("utf-8")

    def write(path, value):
        if value is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            tmp = Path(output.name)
            try:
                if path.exists():
                    os.fchmod(output.fileno(), path.stat().st_mode & 0o7777)
                output.write(value.encode())
                output.flush()
                os.fsync(output.fileno())
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)

    if root.is_symlink() or (root.exists() and root.stat().st_mode & 0o077):
        raise ValueError("Use a private Skill-Share configuration directory")
    existing = read(journal)
    if mode == "undo":
        if not existing:
            raise ValueError("No client changes to undo")
        restored, left, kept = [], [], []
        for record in json.loads(existing):
            path = paths[record[0]]
            try:
                current = read(path)
                after = revert(record, current)
                if after != current:
                    write(path, after)
                    restored.append(str(path))
            except (OSError, ValueError) as error:
                left.append({"path": str(path), "reason": str(error)})
                kept.append(record)
        if kept:
            write(journal, json.dumps(kept))
        else:
            journal.unlink()
        return {"restored": restored, "left": left}

    base = origin(address)
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+", base):
        raise ValueError("Use a plain deployment hostname")
    if marketplace and not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_-][A-Za-z0-9._-]*", marketplace):
        raise ValueError("Expected a GitHub marketplace owner/repository")
    if client_id is not None or callback_port is not None:
        if not re.fullmatch(r"[A-Za-z0-9._~-]{1,128}", client_id or "") or not 1 <= (callback_port or 0) <= 65535:
            raise ValueError("Provide both a valid OAuth client ID and callback port")
    npm = base + "/api/registry/"
    snippet = npm_lines(npm)
    records = {record[0]: record for record in json.loads(existing or "[]")}
    edits, left = [], []
    if 1 in records:
        try:
            before = read(paths[1])
            after = revert(records[1], before)
            if after != before:
                edits.append((1, before, after))
        except (OSError, ValueError) as error:
            left.append({"path": str(paths[1]), "reason": str(error)})
    moved = 1 in records and not left
    for i in (0, 3, 2) if marketplace else (0, 3):
        path = paths[i]
        before = read(path)
        record = records.get(i)
        written = written_values(record, before) if record else []
        if i == 3:
            text = before or ""
            if snippet in text:
                continue
            for lines in written:
                rest = drop_lines(text, lines)
                text = text if rest is None else rest
            if re.search(r"(?m)^\s*@skill-share:registry\s*=", text) or npm.split(":", 1)[1] + ":" in text:
                raise ValueError("Existing Skill-Share npm configuration differs")
            value, after = snippet, add_lines(text, snippet)
        else:
            key = JSON_KEYS[i]
            value = ({"type": "http", "url": base + "/mcp"} if i == 0 else
                     {"source": {"source": "github", "repo": marketplace}})
            if i == 0 and client_id:
                value["oauth"] = {"clientId": client_id, "callbackPort": callback_port}
            data = json.loads(before if before is not None else "{}")
            if not isinstance(data, dict) or not isinstance(data.setdefault(key, {}), dict):
                raise ValueError(f"Unexpected client settings at {path}")
            if data[key].get("skill-share") == value:
                continue
            if "skill-share" in data[key] and data[key]["skill-share"] not in written:
                raise ValueError(f"Existing Skill-Share entry differs at {path}")
            data[key]["skill-share"] = value
            after = render(data)
        if len(after.encode()) > size_limit(path):
            raise ValueError(f"Updated configuration too large at {path}")
        original, expected = before, digest(after)
        if record and before != record[1]:
            # Keep the first backup. Restore it verbatim only if nothing else changed since.
            original = record[1]
            expected = expected if digest(before) == record[2] else None
        # List the old value too, in case setup stops before this file is written.
        records[i] = [i, original, expected, [v for v in written if v != value] + [value]]
        edits.append((i, before, after))
    if mode == "apply" and (edits or moved):
        write(journal, json.dumps(list(records.values())))
        for i, old, new in edits:
            if read(paths[i]) != old:
                raise ValueError("Client settings changed during setup")
            write(paths[i], new)
        if moved:
            # Forget the old location only after its lines are gone.
            del records[1]
            write(journal, json.dumps(list(records.values())))
    result = {"mode": mode, "origin": base, "marketplace": marketplace,
              "changes": [str(paths[i]) for i, _, _ in edits]}
    return dict(result, left=left) if left else result


def run(args):
    HOME.mkdir(mode=0o700, exist_ok=True)
    if HOME.is_symlink() or HOME.stat().st_mode & 0o077:
        raise ValueError(f"Use a private directory (mode 0700) at {HOME}")
    command = args.command
    if command == "configure":
        if args.undo:
            return configure_clients(Path.home(), "", "undo")
        address = args.origin
        if not address and CONFIG.is_file() and not CONFIG.is_symlink():
            address = json.loads(CONFIG.read_text())["origin"]
        if not address:
            raise ValueError("Specify --origin or sign in first")
        return configure_clients(Path.home(), address, "apply" if args.apply else "preview", args.marketplace, args.client_id, args.callback_port)
    if command == "login":
        if not args.origin:
            raise ValueError("Specify --origin or SKILL_SHARE_ORIGIN")
        return login(Client(args.origin), args.no_browser)
    if CONFIG.is_symlink() or not CONFIG.is_file() or CONFIG.stat().st_mode & 0o077:
        raise ValueError("No private session. Run skill-share login")
    session = json.loads(CONFIG.read_text())
    client = Client(session["origin"], session["token"])
    if args.origin and client.address != origin(args.origin):
        raise ValueError("Session belongs to another origin")
    if command == "logout":
        try:
            client.request("logout", "POST")
        except HTTPError as error:
            if error.code != 401:
                raise
        finally:
            CONFIG.unlink(missing_ok=True)
        return {"signed_out": True}
    if command in ("whoami", "status", "doctor"):
        user = client.request("me")
        if command == "whoami":
            return user
        return {"ok": True, "origin": client.address, "email": user["email"],
                "subscriptions": len(client.request("installs")), "directory": str(SKILLS)}
    if command in ("list", "search"):
        term = getattr(args, "query", "").casefold()
        return [{k: s[k] for k in ("slug", "name", "description")} for s in client.request("registry")
                if any(term in s[k].casefold() for k in ("slug", "name", "description"))]
    if command == "sync":
        results = []
        for skill in client.request("installs"):
            try:
                results.append(update(client, session["user"], skill["slug"], command))
            except ERRORS as error:
                results.append({"slug": skill["slug"], "action": command, "ok": False, "error": str(error)})
        return results
    if command in ("install", "uninstall"):
        return update(client, session["user"], args.slug, command)
    skill = client.request("skills/" + slug_name(args.slug))
    return skill if command == "info" else skill["versions"]


def main():
    parser = argparse.ArgumentParser(prog="skill-share")
    parser.add_argument("--version", action="version", version="%(prog)s " + VERSION)
    parser.add_argument("--origin", default=os.getenv("SKILL_SHARE_ORIGIN"))
    commands = parser.add_subparsers(dest="command", required=True)
    configure = commands.add_parser("configure", help="Preview Claude Code and scoped npm settings")
    configure.add_argument("--marketplace", metavar="OWNER/REPO")
    configure.add_argument("--client-id")
    configure.add_argument("--callback-port", type=int)
    apply_mode = configure.add_mutually_exclusive_group()
    apply_mode.add_argument("--apply", action="store_true")
    apply_mode.add_argument("--undo", action="store_true")
    login_parser = commands.add_parser("login")
    login_parser.add_argument("--no-browser", action="store_true")
    login_parser.add_argument("--origin", default=argparse.SUPPRESS)
    for name in ("logout", "status", "whoami", "list", "sync"):
        commands.add_parser(name)
    commands.add_parser("doctor").add_argument("--json", action="store_true")
    commands.add_parser("search").add_argument("query")
    for name in ("info", "versions", "install", "uninstall"):
        commands.add_parser(name).add_argument("slug")
    args = parser.parse_args()
    try:
        result = run(args)
        print(json.dumps(result, indent=2))
        if ((args.command == "sync" and not all(item.get("ok", True) for item in result))
                or (args.command == "configure" and args.undo and result["left"])):
            return 1
    except ERRORS as error:
        result = {"ok": False, "error": str(error)}
        print(json.dumps(result), file=sys.stdout if getattr(args, "json", False) else sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
