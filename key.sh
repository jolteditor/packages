#!/bin/sh
# Makes the key that signs the packages, with Docker, as few Macs have gpg:
#
#   ./key.sh new FILE    writes the secret key to FILE, and the public one to site
#   ./key.sh public      writes site/jolteditor.sources again, from site/jolteditor.asc
#
# Whoever adds the repository trusts this one key, and nothing tells them of another. So the secret one needs a backup.
set -eu
cd "$(dirname "$0")"

sources() {
    {
        echo "Types: deb"
        echo "URIs: https://packages.jolteditor.com/apt"
        echo "Suites: stable canary"
        echo "Components: main"
        echo "Architectures: amd64 arm64"
        echo "Signed-By:"
        # An empty line would end the entry.
        sed -e 's/^$/./' -e 's/^/ /' site/jolteditor.asc
    } > site/jolteditor.sources
}

case "${1-}" in
new)
    file=${2:?"the file to write"}
    [ ! -e "$file" ] || { echo "$file is there already" >&2; exit 1; }
    umask 077
    # apt and dnf both know RSA, also in their older versions.
    docker run --rm debian:trixie-slim sh -euc '
        { apt-get update && apt-get install --yes --no-install-recommends gnupg; } > /dev/null 2>&1
        gpg --batch --quiet --passphrase "" --quick-generate-key "Jolt packages (packages.jolteditor.com)" rsa4096 sign never 2> /dev/null
        gpg --batch --armor --export-secret-keys' > "$file" || { rm -f "$file"; exit 1; }
    umask 022
    docker run --rm --interactive debian:trixie-slim sh -euc '
        { apt-get update && apt-get install --yes --no-install-recommends gnupg; } < /dev/null > /dev/null 2>&1
        gpg --batch --quiet --import 2> /dev/null
        gpg --batch --armor --export' < "$file" > site/jolteditor.asc
    sources
    echo "The secret key is in $file. The public one is in site/jolteditor.asc and site/jolteditor.sources."
    ;;
public) sources ;;
*) sed -n '2,7s/^# \{0,1\}//p' "$0" >&2; exit 1 ;;
esac
