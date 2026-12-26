#!/bin/sh
# Makes small packages that stand in for a project's, for both processors:
#
#   make.sh FILES PACKAGE VERSION OUT
#
# FILES is the start of the files' names. The program only tells its version.
set -eu
umask 022
files=$1 package=$2 version=$3 out=$4
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$out" "$work/root/usr/bin"
printf '#!/bin/sh\necho "%s %s"\n' "$package" "$version" > "$work/root/usr/bin/$package"
chmod 755 "$work/root/usr/bin/$package"
packaged=$(echo "$version" | tr - '~')
for processor in x86_64 aarch64; do
    case $processor in x86_64) architecture=amd64 ;; *) architecture=arm64 ;; esac
    rm -rf "$work/deb" && mkdir -p "$work/deb/DEBIAN" && cp -R "$work/root/usr" "$work/deb"
    printf 'Package: %s\nVersion: %s\nArchitecture: %s\nMaintainer: Test <test@localhost>\nDescription: Test\n Of the lists.\n' \
        "$package" "$packaged" "$architecture" > "$work/deb/DEBIAN/control"
    dpkg-deb --root-owner-group --build "$work/deb" "$out/$files-$version-linux-$processor.deb" > /dev/null
    printf '%%define __os_install_post %%{nil}\nName: %s\nVersion: %s\nRelease: 1\nSummary: Test\nLicense: Apache-2.0\n%%description\nTest\n%%install\ncp -a %s/usr %%{buildroot}\n%%files\n/usr/bin/%s\n' \
        "$package" "$packaged" "$work/root" "$package" > "$work/test.spec"
    rpmbuild -bb --quiet --target "$processor" --define "_topdir $work/rpm" --define "_rpmdir $work/rpms" "$work/test.spec"
    mv "$work/rpms/$processor/"*.rpm "$out/$files-$version-linux-$processor.rpm"
done
