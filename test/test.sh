#!/bin/sh
# Makes lists of small packages, and has Debian, Ubuntu and Fedora install and update them. Needs only Docker.
set -eu
cd "$(dirname "$0")/.."
name=jolt-packages-test
work=$(mktemp -d "${TMPDIR:-/tmp}/jolt-packages.XXXXXX")
stop() {
    docker ps --all --quiet --filter "label=$name" | xargs docker rm --force > /dev/null 2>&1 || true
    docker network rm $name > /dev/null 2>&1 || true
}
finish() {
    [ "$1" = 0 ] || { echo "FAILED. The server's last lines:"; docker logs --tail 20 $name-server 2>&1; } >&2
    stop
    # On Linux, what the containers have written belongs to root.
    docker run --rm --volume "$work:/work" $name sh -c 'rm -rf /work/*' || true
    rm -rf "$work"
}
trap 'finish $?' EXIT
stop

docker build --quiet --tag $name test > /dev/null
# A copy with a key and addresses for this test.
cp -R projects.json update.py key.sh site test "$work"
sed -i.old 's|https://github.com|http://packages|' "$work/site/_redirects"
rm "$work/site/_redirects.old"
docker network create $name > /dev/null
docker run --detach --label $name --name $name-make --volume "$work:/work" --workdir /work --env PACKAGES_TEST=/work/releases $name sleep 3600 > /dev/null
make() { docker exec $name-make "$@"; }
make sh -euc '
    gpg --batch --quiet --passphrase "" --quick-generate-key Test rsa4096 sign never 2> /dev/null
    gpg --batch --armor --export > site/jolteditor.asc
    ./key.sh public
    sed -i "s|https://packages.jolteditor.com|http://packages|" site/jolteditor.sources site/jolteditor.repo'
canary() {
    tag=$2
    make test/make.sh jolt jolt-canary "$1" "releases/jolt/$tag"
    url="https://github.com/jolteditor/jolt/releases/download/$tag/jolt-$1-linux-x86_64.tar.gz"
    make sh -c 'echo "$1" > releases/jolt/canary.json' sh \
        "$(printf '{"channel":"canary","version":"%s","files":{"linux-x86_64":{"url":"%s"}}}' "$1" "$url")"
    make ./update.py canary
}
fails() {
    if output=$(make "$@" 2>&1); then echo "worked, and should not have: $*" >&2; exit 1; fi
    echo "refused, as it should: $output"
}

echo "== Lists"
make ./update.py stable
canary 0.2.0-canary.9 canary
# An uploaded release is invisible until the feed advances.
make test/make.sh jolt jolt-canary 0.2.0-canary.11 releases/jolt/canary-0.2.0-11
[ "$(make ./update.py canary --check)" = "canary: nothing new" ]
docker run --detach --label $name --name $name-server --network $name --network-alias packages --volume "$work:/work:ro" $name \
    python3 /work/test/server.py /work/site /work/releases > /dev/null

systems="debian:trixie-slim ubuntu:22.04 ubuntu:26.04 fedora:latest"
number=0
for system in $systems; do
    number=$((number + 1))
    docker run --detach --label $name --name "$name-$number" --network $name --volume "$work/site:/site:ro" "$system" sleep 3600 > /dev/null
done
on() { docker exec --env DEBIAN_FRONTEND=noninteractive "$name-$1" sh -euc "$2"; }
# The lists of the system itself aren't needed for this, and take long.
alone='rm -f /etc/apt/sources.list /etc/apt/sources.list.d/* /etc/yum.repos.d/*'
# Runs one command where there is apt and another where there is dnf, in all systems at once.
each() {
    number=0
    running=
    for system in $systems; do
        number=$((number + 1))
        case $system in fedora*) command=$2 ;; *) command=$1 ;; esac
        on $number "$command" > "$work/log-$number" 2>&1 &
        running="$running $!"
    done
    number=0
    for process in $running; do
        number=$((number + 1))
        system=$(echo "$systems" | cut -d ' ' -f $number)
        wait "$process" || { cat "$work/log-$number" >&2; echo "$system failed" >&2; exit 1; }
        echo "$system: $3"
    done
}
# Nor may they complain about anything.
content() {
    if grep -i "warn\|^W:\|^N:\|^E:" "$work"/log-*; then exit 1; fi
}
has() { echo "test \"\$($1)\" = '$1 $2'"; }
echo "== Install"
each "$alone; cp /site/jolteditor.sources /etc/apt/sources.list.d; apt-get update; apt-get install --yes jolt-canary; $(has jolt-canary 0.2.0-canary.9)" \
    "$alone; cp /site/jolteditor.repo /etc/yum.repos.d; dnf install --assumeyes jolt-canary; $(has jolt-canary 0.2.0-canary.9)" installed
content
echo "== Update, with all that the system has. Number 10 has to come after 9"
canary 0.2.0-canary.10 canary-0.2.0-10
each "apt-get update; apt-get upgrade --yes; $(has jolt-canary 0.2.0-canary.10)" \
    "dnf upgrade --refresh --assumeyes; $(has jolt-canary 0.2.0-canary.10)" updated
content

echo "== The first stable version, which installs beside canary"
make test/make.sh jolt jolt 0.2.0 releases/jolt/v0.2.0
make sh -c 'echo v0.2.0 > releases/jolt/latest'
make ./update.py stable
both="$(has jolt 0.2.0); $(has jolt-canary 0.2.0-canary.10)"
each "apt-get update; apt-get install --yes jolt; $both" "dnf install --refresh --assumeyes jolt; $both" "has both"
content

echo "== What must not get into a list"
make sh -c 'mkdir -p kept && mv releases/jolt/canary-0.2.0-10/* kept'
fails ./update.py canary
make test/make.sh jolt bash 0.2.0-canary.10 releases/jolt/canary-0.2.0-10
fails ./update.py canary
make sh -c 'rm releases/jolt/canary-0.2.0-10/* && mv kept/* releases/jolt/canary-0.2.0-10'
make ./update.py canary

echo "== Packages that someone has changed"
make sh -c 'for file in releases/jolt/canary-0.2.0-10/*.deb releases/packages/canary/*.rpm; do printf x >> $file; done'
again="apt-get remove --yes jolt-canary; apt-get clean"
each "$again; ! apt-get install --yes jolt-canary" \
    "dnf remove --assumeyes jolt-canary; dnf clean all; ! dnf install --assumeyes jolt-canary" refused

echo "== A list for apt that someone has changed. dnf goes by the signatures of the packages"
make sed -i 's/^Label: .*/Label: other/' releases/packages/canary/InRelease
each "rm -r /var/lib/apt/lists; ! apt-get update --error-on=any; ! apt-get install --yes jolt-canary" true refused
echo "All good."
