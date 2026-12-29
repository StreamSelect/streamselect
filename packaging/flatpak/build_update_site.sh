#!/usr/bin/env bash
# Build the Flatpak update address: a signed repository holding one release.
#
#   packaging/flatpak/build_update_site.sh <StreamSelect.flatpak> <site-dir> <key-id>
#
# Writes <site-dir> (what GitHub Pages serves) and replaces the bundle with one
# that carries the address, so an install from the downloaded file updates too.
# Only the newest release is kept: installed copies fetch just the files that
# changed, and the site stays far below Pages' 1 GB limit. The key comes from
# the current GNUPGHOME. Used by .github/workflows/flatpak-updates.yml.
set -euo pipefail
bundle="${1:?bundle}"; site="${2:?site dir}"; key="${3:?key id}"
app=io.github.streamselect.StreamSelect
url=https://streamselect.github.io/streamselect
home=https://github.com/StreamSelect/streamselect
flathub=https://dl.flathub.org/repo/flathub.flatpakrepo
max_mb=900

if [ -e "$site" ]; then echo "build_update_site: $site already exists" >&2; exit 1; fi
mkdir -p "$site"
ostree init --repo="$site/repo" --mode=archive-z2
flatpak build-import-bundle --no-update-summary --gpg-sign="$key" "$site/repo" "$bundle"
branch="$(ostree refs --repo="$site/repo" --list "app/$app/x86_64" | sed 's|.*/||')"
test -n "$branch"
flatpak build-update-repo --title=StreamSelect --homepage="$home" --default-branch="$branch" \
  --gpg-sign="$key" --generate-static-deltas --prune "$site/repo"

gpg --export "$key" > "$site/streamselect.gpg"
test -s "$site/streamselect.gpg"
public="$(base64 --wrap=0 < "$site/streamselect.gpg")"
cat > "$site/streamselect.flatpakrepo" <<REPO
[Flatpak Repo]
Title=StreamSelect
Url=$url/repo/
Homepage=$home
Comment=StreamSelect releases
GPGKey=$public
REPO
cat > "$site/streamselect.flatpakref" <<REF
[Flatpak Ref]
Title=StreamSelect
Name=$app
Branch=$branch
Url=$url/repo/
SuggestRemoteName=streamselect
Homepage=$home
RuntimeRepo=$flathub
IsRuntime=false
GPGKey=$public
REF
cat > "$site/index.html" <<HTML
<!DOCTYPE html>
<html lang="en"><meta charset="utf-8"><title>StreamSelect for Linux</title>
<p>Install StreamSelect, with updates:</p>
<pre>flatpak install --user $url/streamselect.flatpakref</pre>
<p><a href="$home">StreamSelect on GitHub</a></p></html>
HTML

flatpak build-bundle --repo-url="$url/repo/" --runtime-repo="$flathub" \
  --gpg-keys="$site/streamselect.gpg" --gpg-sign="$key" "$site/repo" "$bundle.new" "$app" "$branch"
mv "$bundle.new" "$bundle"

size="$(du -sm "$site" | cut -f1)"
echo "Update site: ${size} MB, branch $branch"
if [ "$size" -gt "$max_mb" ]; then
  echo "::error::The update site is ${size} MB; GitHub Pages allows 1 GB." >&2; exit 1
fi
