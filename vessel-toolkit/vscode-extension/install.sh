#!/usr/bin/env bash
# Install this extension where VS Code will load it, until it's published.
#
#   vscode-extension/install.sh                here: link it into ~/.vscode/extensions (once; edits show on reload)
#   vscode-extension/install.sh ssh://… [...]  on each server: copy it into ~/.vscode-server/extensions, replacing
#                                              the copy there (a vessel's `home` works too: its folder is ignored)
#
# Then reload the VS Code window (⇧⌘P → "Developer: Reload Window") to run the new version.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
version="$(python3 -c 'import json,sys; p=json.load(open(sys.argv[1])); print(p["publisher"] + "." + p["name"] + "-" + p["version"])' "$here/package.json")"
files=(package.json extension.js media)

if [ $# -eq 0 ]; then
	dest="$HOME/.vscode/extensions/$version"
	if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$here" ]; then
		echo "here: already linked ($dest → $here)"
	elif [ -L "$dest" ]; then   # a link to where it used to be (the folder moved): point it here
		ln -sfn "$here" "$dest"
		echo "here: relinked $dest → $here"
	elif [ -e "$dest" ]; then
		echo "here: $dest exists and isn't a link to $here: move it away first" >&2; exit 1
	else
		mkdir -p "$(dirname "$dest")" && ln -s "$here" "$dest"
		echo "here: linked $dest → $here"
	fi
	exit 0
fi

for url in "$@"; do
	[[ "$url" =~ ^ssh://([^/]+) ]] || { echo "$url: expected ssh://user@host" >&2; exit 1; }
	host="${BASH_REMATCH[1]}"
	# Unpacked next to its place, then swapped in, so VS Code never sees half an extension.
	tar -C "$here" -cf - "${files[@]}" | ssh "$host" "set -e
		d=\"\$HOME/.vscode-server/extensions/$version\"
		rm -rf \"\$d.new\" && mkdir -p \"\$d.new\" && tar -C \"\$d.new\" -xf -
		rm -rf \"\$d.old\"; [ -e \"\$d\" ] && mv \"\$d\" \"\$d.old\"; mv \"\$d.new\" \"\$d\" && rm -rf \"\$d.old\""
	echo "$host: installed $version ($(git -C "$here" log -1 --format=%h -- . 2>/dev/null || echo '?')$(git -C "$here" status --porcelain -- . 2>/dev/null | grep -q . && echo '+changes'))"
done
