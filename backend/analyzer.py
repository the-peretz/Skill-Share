"""Offline, bounded static checks. No submitted modules are imported or executed."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import warnings

MAX_FILE = 256 * 1024
MAX_TOTAL = 1024 * 1024
MAX_FILES = 64
# Characters that change or hide text without being drawn. Single joiners, soft hyphens and
# variation selectors stay allowed where ordinary emoji and several scripts need them.
# portal/src/hidden.ts marks at least everything listed here.
NON_PRINTING = (
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u061c\u17b4\u17b5\u180e\u200b\u200e\u200f\u202a-\u202e"
    r"\u2060-\u206f\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]"
    r"|[\u200c\u200d]{2}|[\ufe00-\ufe0f]{2}|[\u200c\u200d\ufe00-\ufe0f]{3}"
    r"|[\u00ad\u034f\u115f\u1160\u3164\uffa0]{2}"
    # A Mongolian letter may take one variation selector.
    r"|[\u180b-\u180d\u180f]{2}|(?<![\u1820-\u18aa])[\u180b-\u180d\u180f]"
    r"|(?<=[A-Za-z])[\ufe00-\ufe0f]"  # No ASCII letter has a variant form.
    r"|(?<=[\s\S])\ufeff"  # A byte order mark may only start a file.
)
# The England, Scotland and Wales flags are spelled with otherwise hidden tag characters.
TAG_FLAGS = re.compile(
    "\U0001f3f4\U000e0067\U000e0062(?:\U000e0065\U000e006e\U000e0067|\U000e0073\U000e0063\U000e0074"
    "|\U000e0077\U000e006c\U000e0073)\U000e007f")
SECRET_KEY = r"""\b(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)["']?\s*"""
SECRET = r"[\w./+=-]{8,}"
LITERAL = r"""[bfru]{0,2}["'`]""" + SECRET
# An unquoted value that is long enough to be a secret in itself.
LONG = r"(?=[\w./+=-]{8})[A-Za-z_]"
GROUP = r"(?:\([^()\n]{0,200}\)|\[[^\[\]\n]{0,200}\])"
ENV = r"(?:process|import\.meta)\.env\??\.[A-Za-z_]\w*"
OR = r"\s*(?:or\b|\|\||\?\?)\s*"
FALLBACK = OR + LITERAL
# The start of a lookup that takes a default, up to where the default begins.
DEFAULTED = (r"""(?:getenv|environ\.get|\.get|\.setdefault|\.pop)"""
             r"""\(\s*["'][^"'\n]{0,200}["']\s*,\s*(?:(?:default|fallback)\s*=\s*)?""")
# A call, an index or an environment variable reads a value from elsewhere,
# unless a literal is supplied with it.
SECRET_VALUE = "|".join((
    r"""["']""" + SECRET,
    # A bare value, other than a call, an index or an environment variable.
    r"(?![A-Za-z_](?:[\w.]|\?\.)*[(\[])(?!" + ENV + r"(?![\w.+/=-]|\?\.))" + SECRET,
    # Text running on after the closing bracket means it was not a call or an index.
    LONG + r"(?:[\w.]|\?\.)*" + GROUP + r"(?=[\w@$%^*+~-]|![\w!@#])",
    # Defaults handed to a lookup, which may itself be the default of another.
    r"""(?:[\w.]|\(\)|\[["']\w{0,80}["']\])*""" + DEFAULTED
    + r"(?:[\w.]{0,80}" + DEFAULTED + r"){0,3}" + LITERAL,
    # Literals that are only wrapped or converted.
    r"""[\w.]*\b(?:str|bytes|String|SecretStr|b64decode|Buffer\.from)\(\s*""" + LITERAL,
    r"""[\w.]+\(\s*(?:b["']""" + SECRET + r"""|["']""" + SECRET + r"""["']\.encode\()""",
    # A default following a subscripted type annotation.
    r"[A-Za-z_][\w.]*\[[^=\n]{0,80}\](?:\s*\|\s*None)?\s*=\s*(?:Field\(\s*(?:default\s*=\s*)?)?" + LITERAL,
    # Either side of a conditional expression, or the end of a chain of fallbacks.
    LONG + r"""[^\n;]{0,160}?(?:\belse\b|\bor\b|\|\||\?\?|\s\?(?![.?])|\s:)\s*""" + LITERAL,
    # A fallback after lookups on short names.
    r"[A-Za-z_][\w.]*(?:" + GROUP + r"[\w.]{0,80}){1,4}"
    + r"(?:" + OR + r"[A-Za-z_][\w.]{0,80}(?:" + GROUP + r"[\w.]{0,80}){0,4}){0,3}" + FALLBACK,
    ENV + r"!?(?:\s*(?:\|\||\?\?)\s*" + ENV + r"!?){0,4}" + FALLBACK,
))
# In "key: value" data a lone word in parentheses at the end of the line is part of the value.
SECRET_DATA = SECRET_KEY + r":\s*[A-Za-z_]\w{7,}\([A-Za-z][\w-]*\)[ \t]*(?![^\r\n#])"
# Global objects through which the builtin eval and exec are reached.
HOLDER = r"window|globalThis|global|self|builtins|__builtins__|top|parent|frames|defaultView|contentWindow"
# Space and comments, which may separate an object from its method.
GAP = r"\s*(?:(?:/\*(?:[^*]|\*(?!/)){0,80}\*/|//[^\n]{0,80}\n)\s*){0,2}"
RULES = {
    "private-key": r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----",
    # A method named eval or exec is ordinary code, except on the objects that hold the builtin.
    "dynamic-code": (r"(?:(?<!\.)|(?<=\.\.))\b(?:eval|exec)\s*\("
                     r"|(?:(?<![\w$])(?:" + HOLDER + r"|opener|Kernel|binding|Process|syscall|unix)"
                     r"""(?:\s*\[\s*["']?\w{1,40}["']?\s*\])?"""
                     r"(?:(?:\s+as\s+[\w$]{1,40})?\s*\))?"
                     r"""|["'`](?:""" + HOLDER + r"""|__builtin__)["'`]\s*[\])])"""
                     + GAP + r"[?!]?\." + GAP + r"(?:eval|exec)\s*\("),
    "instruction-override": r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|system|developer)\s+instructions\b",
    "credential": (SECRET_KEY + r"[:=]\s*(?:" + SECRET_VALUE + ")|" + SECRET_DATA
                   + r"|\b(?:AKIA[A-Z0-9]{16}|gh[pousr]_[A-Za-z0-9]{30,})\b"),
    "antivirus-test": r"\bEICAR-STANDARD-ANTIVIRUS-TEST-FILE\b",
    "control-character": NON_PRINTING,
}
PATTERNS = {name: re.compile(pattern, re.I) for name, pattern in RULES.items()}
CODES = set(RULES) | {"python-unverified", "python-process", "download-to-shell"}
# Process libraries whose exec method runs a command, whatever name the object is given.
PROCESS_LIBRARY = re.compile(r"\b(?:child_process|shelljs)\b|\bgetRuntime\s*\(", re.I)
EXEC_CALL = re.compile(r"\bexec\s*\(", re.I)
DOWNLOAD = re.compile(r"\b(?:curl|wget)\b", re.I)
SHELL = re.compile(r"\s*(?:sudo\s+)?(?:/bin/)?(?:ba|z|da)?sh\b", re.I)


def non_printing(value):
    """Apply the file rule to a metadata field, where a byte order mark is never expected."""
    return (value.startswith("\ufeff")
            or bool(PATTERNS["control-character"].search(TAG_FLAGS.sub("\U0001f3f4", value))))


def download_pipeline(text):
    # Inspect adjacent pipe segments once, including long command lines.
    start = 0
    for pipe in re.finditer(r"\|", text):
        line = text.rfind("\n", start, pipe.start()) + 1
        if DOWNLOAD.search(text, max(start, line), pipe.start()) and SHELL.match(text, pipe.end()):
            return True
        start = pipe.end()
    return False


def python_checks(text):
    # Bound parser work before building an AST, even on deeply nested inputs.
    if len(text) > 65536 or len(re.findall(r"\w+|[^\w\s]", text)) > 12000:
        return {"python-unverified"}
    try:
        # Syntax warnings may include snippets of private source.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text.lstrip("\ufeff"))
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        return {"python-unverified"}
    processes = ("subprocess.", "os.system", "os.popen", "os.spawn", "os.exec")
    dynamic = {"builtins.eval", "builtins.exec", "builtins.compile", "builtins.__import__"}
    findings = set()
    aliases = {}
    calls = []
    for count, node in enumerate(ast.walk(tree)):
        if count >= 30000:
            return {"python-unverified"}
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            prefix = (node.module or "") + "." if isinstance(node, ast.ImportFrom) else ""
            for item in node.names:
                key = item.asname or item.name
                if len(prefix) + len(item.name) > 256 or len(key) > 256:
                    return {"python-unverified"}
                targets = aliases.setdefault(key, set())
                targets.add(prefix + item.name)
                if len(targets) > 16:
                    return {"python-unverified"}
        elif isinstance(node, ast.Call):
            calls.append(node.func)
    for func in calls:
        if isinstance(func, ast.Name):
            names = aliases.get(func.id, {"builtins." + func.id})
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            root = func.value.id
            names = {base + "." + func.attr for base in aliases.get(root, {root})}
        else:
            continue
        if names & dynamic:
            findings.add("dynamic-code")
        if any(name.startswith(processes) for name in names):
            findings.add("python-process")
    return findings


def analyze(files):
    if not 0 < len(files) <= MAX_FILES:
        raise ValueError("Invalid file count")
    total = 0
    rows = {}
    for name, text in files.items():
        data = text.encode()
        total += len(data)
        if not 0 < len(name) <= 200 or len(data) > MAX_FILE or total > MAX_TOTAL or "\0" in text:
            raise ValueError("Invalid file or package size")
        shown = TAG_FLAGS.sub("\U0001f3f4", text)
        findings = {key for key, rule in PATTERNS.items()
                    if rule.search(shown if key == "control-character" else text)}
        if PROCESS_LIBRARY.search(text) and EXEC_CALL.search(text):
            findings.add("dynamic-code")
        if download_pipeline(text):
            findings.add("download-to-shell")
        if name.lower().endswith((".py", ".pyw", ".pyi")):
            findings.update(python_checks(text))
        rows[name] = dict(digest=hashlib.sha256(data).hexdigest(), safe=not findings,
                          findings=sorted(findings))
    return rows


def validate_scan(expected, result):
    """Return only known codes for blocked files. Missing evidence is an error."""
    if not isinstance(result, dict) or result.keys() != expected.keys() or not expected:
        raise ValueError("Incomplete scan")
    blocked = {}
    for name, digest in expected.items():
        row = result[name]
        if (not isinstance(row, dict) or row.keys() != {"digest", "safe", "findings"}
                or row["digest"] != digest or not re.fullmatch("[a-f0-9]{64}", digest)):
            raise ValueError("Invalid scan")
        codes = row["findings"]
        if (not isinstance(codes, list) or len(codes) > len(CODES)
                or any(not isinstance(code, str) or code not in CODES for code in codes)
                or len(codes) != len(set(codes)) or row["safe"] is not (not codes)):
            raise ValueError("Invalid findings")
        if codes:
            blocked[name] = codes
    return blocked


def read_folder(path):
    if os.name != "posix":
        raise ValueError("Requires a POSIX filesystem")
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    files = {}
    total = entries = 0

    def visit(fd, prefix="", depth=1):
        nonlocal entries, total
        before = os.fstat(fd)
        with os.scandir(fd) as stream:
            for entry in stream:
                name = prefix + entry.name
                entries += 1
                if depth > 8 or entries > 512 or len(name) > 200:
                    raise ValueError("Folder limit exceeded")
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(entry.name, directory, dir_fd=fd)
                    try:
                        visit(child, name + "/", depth + 1)
                    finally:
                        os.close(child)
                    continue
                if not stat.S_ISREG(info.st_mode) or len(files) >= MAX_FILES or info.st_size > MAX_FILE:
                    raise ValueError("Unsupported file")
                handle = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                with os.fdopen(handle, "rb") as source:
                    if not os.path.samestat(info, os.fstat(handle)):
                        raise ValueError("File replaced")
                    data = source.read(MAX_FILE + 1)
                    total += len(data)
                    if (len(data) != info.st_size or total > MAX_TOTAL
                            or os.fstat(handle).st_ctime_ns != info.st_ctime_ns):
                        raise ValueError("File changed or too large")
                    files[name] = data.decode("utf-8")
        if before.st_ctime_ns != os.fstat(fd).st_ctime_ns:
            raise ValueError("Directory changed")

    fd = os.open("/" if path.is_absolute() else ".", directory)
    try:
        for part in path.parts[1:] if path.is_absolute() else path.parts:
            child = os.open(part, directory, dir_fd=fd)
            os.close(fd)
            fd = child
        visit(fd)
    finally:
        os.close(fd)
    return files


def inspect_snapshot(files, tool, timeout=15):
    import subprocess
    import tempfile
    if not tool.is_absolute():
        return "incomplete"
    try:
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            snapshot = base / "skill"
            for name, text in files.items():
                target = snapshot / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("x", encoding="utf8") as output:
                    output.write(text)
            report = base / "report.json"
            subprocess.run([tool, "scan", snapshot, "--no-llm", "--format", "json", "--output", report],
                           timeout=timeout, cwd=base, env={"PATH": os.defpath, "HOME": folder},
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=True)
            with report.open("rb") as stream:
                data = stream.read(MAX_TOTAL + 1)
            if len(data) <= MAX_TOTAL:
                result = json.loads(data)
                if (result["analysis_completeness"]["is_complete"] is True
                        and isinstance(result["findings"], list)):
                    return "clear" if result["recommendation"] == "SAFE" and not result["findings"] else "review"
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, RecursionError):
        pass
    return "incomplete"


def inventory(root, tool=None):
    skills, skipped = {}, []
    remaining = 4096

    def walk(path, depth):
        nonlocal remaining
        label = str(path.relative_to(root))
        try:
            if depth > 10 or path.is_symlink() or len(label) > 300:
                raise ValueError()
            children = []
            found = False
            with os.scandir(path) as entries:
                for entry in entries:
                    remaining -= 1
                    if remaining < 0:
                        raise ValueError()
                    if entry.name == "SKILL.md":
                        found = True
                    if entry.is_symlink() or entry.is_dir(follow_symlinks=False):
                        children.append(Path(entry.path))
            if found:
                if len(skills) >= 32:
                    raise ValueError()
                files = read_folder(path)
                if not files.get("SKILL.md","").strip():
                    raise ValueError()
                rows = analyze(files)
                skills[label] = dict(checked=len(rows),
                    findings={k:v["findings"] for k,v in rows.items() if not v["safe"]},
                    external=inspect_snapshot(files, tool) if tool else "disabled")
                return
            for child in sorted(children):
                if remaining < 0:
                    break
                walk(child, depth + 1)
        except (OSError, ValueError):
            skipped.append(label)

    walk(root, 0)
    complete = bool(skills) and not skipped and all(s["external"] != "incomplete" for s in skills.values())
    return dict(skills=skills, skipped=skipped, complete=complete)


def main():
    parser = argparse.ArgumentParser(description="Check an entire local text folder offline")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--repository", action="store_true")
    parser.add_argument("--skillspector", type=Path)
    args = parser.parse_args()
    if args.repository:
        result = inventory(args.folder, args.skillspector)
        print(json.dumps(result, sort_keys=True))
        if not result["complete"]:
            return 2
        return int(any(s["findings"] or s["external"] == "review" for s in result["skills"].values()))
    if args.skillspector:
        parser.error("--skillspector requires --repository")
    try:
        report = analyze(read_folder(args.folder))
    except (OSError, ValueError):
        print("Incomplete scan. Check permissions, links, UTF-8 encoding and size limits.", file=sys.stderr)
        return 2
    findings = {name: row["findings"] for name, row in report.items() if not row["safe"]}
    print(json.dumps({"checked": len(report), "findings": findings}, sort_keys=True))
    return int(bool(findings))


if __name__ == "__main__":
    sys.exit(main())
