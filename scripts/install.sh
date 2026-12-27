#!/bin/sh
# Rendered by release.py. Use a fresh prefix. An optional second argument supplies an offline wheel.
set -eu
umask 077
version='@VERSION@'
digest='@SHA256@'
[ "${#digest}" = 64 ] || { echo "Use the generated release installer" >&2; exit 1; }
prefix=${1:-"$HOME/.local/share/skill-share/$version"}
python=${PYTHON:-python3}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
name="skill_share_client-$version-py3-none-any.whl"
if [ "$#" = 2 ]; then
  cp "$2" "$tmp/$name"
else
  curl --proto '=https' --proto-redir '=https' --max-time 90 -fsSL "https://github.com/the-peretz/Skill-Share/releases/download/v$version/$name" -o "$tmp/$name"
fi
"$python" -I -c 'import hashlib,sys
if hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest()!=sys.argv[2]: sys.exit("Wheel checksum mismatch")' "$tmp/$name" "$digest"
mkdir -p "$(dirname "$prefix")"
mkdir "$prefix"
"$python" -I -m venv "$prefix"
"$prefix/bin/python" -I -m pip --isolated install --no-index --no-deps "$tmp/$name"
[ "$("$prefix/bin/skill-share" --version)" = "skill-share $version" ]
printf 'Installed %s/bin/skill-share\n' "$prefix"
