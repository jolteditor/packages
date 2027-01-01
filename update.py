#!/usr/bin/env python3
"""Makes a list of packages for apt and one for dnf, from the releases of the projects in projects.json.

    ./update.py stable|canary [--check] [--remove]

The lists are files of a release in this repository, `stable` or `canary`, where site/_redirects leads. Nothing happens if
they are up to date. A list that would lose a package is an error, unless it is meant to: --remove.

--check only tells whether there is something to do, and needs nothing but gh. The rest needs gpg with the secret key,
dpkg-deb, rpm, rpmsign and createrepo_c.
"""

import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWNER = "jolteditor"
OURS = "packages"
KEY = HERE / "site" / "jolteditor.asc"
# What a project calls its packages, whatever is in them: jolt-0.2.0-canary.142-linux-x86_64.deb
NAME = re.compile(r"[a-z0-9-]+?-(\d+)\.(\d+)\.(\d+)(?:-canary\.(\d+))?-linux-(x86_64|aarch64)\.(deb|rpm)")
DEBIAN = {"x86_64": "amd64", "aarch64": "arm64"}
# Someone's copy of a list may be this old, and still ask for the files that are in it.
KEEP = datetime.timedelta(days=3)


def run(*command, **options):
    return subprocess.run([str(part) for part in command], check=True, stdout=subprocess.PIPE, **options).stdout


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class GitHub:
    def canary(self, repository):
        # The redirect at updates.jolteditor.com may still be cached after publication.
        data = run("gh", "api", "-H", "Accept: application/vnd.github.raw+json",
                   f"repos/{OWNER}/{repository}/contents/canary.json?ref=canary-feed")
        return json.loads(json.loads(data)["feed"])

    def find(self, repository, tag):
        """The tag and the files of a release, or None if there is no such release."""
        path = f"repos/{OWNER}/{repository}/releases/" + (f"tags/{tag}" if tag else "latest")
        found = subprocess.run(["gh", "api", path], capture_output=True, text=True)
        if found.returncode:
            # Anything else, such as no connection, must not look like a project without packages.
            if "HTTP 404" in found.stderr:
                return None
            sys.exit(f"{path}: {found.stderr}")
        release = json.loads(found.stdout)
        assets = run("gh", "api", "--paginate", f"repos/{OWNER}/{repository}/releases/{release['id']}/assets?per_page=100",
                     "--jq", ".[] | {id, name, digest, state, created_at} | @json", text=True)
        files = [json.loads(line) for line in assets.splitlines()]
        return release["tag_name"], {file["name"]: file for file in files if file["state"] == "uploaded"}

    def create(self, tag):
        run("gh", "release", "create", tag, "--repo", f"{OWNER}/{OURS}", "--latest=false", "--title", f"Lists of {tag}",
            "--notes", "What packages.jolteditor.com offers to apt and dnf. The README tells how to add it.")

    def download(self, repository, tag, name, folder):
        run("gh", "release", "download", tag, "--repo", f"{OWNER}/{repository}", "--pattern", name, "--dir", folder)

    def upload(self, tag, path):
        run("gh", "release", "upload", tag, path, "--repo", f"{OWNER}/{OURS}")

    def rename(self, file, name):
        run("gh", "api", "--method", "PATCH", f"repos/{OWNER}/{OURS}/releases/assets/{file['id']}", "-f", f"name={name}")

    def delete(self, file):
        run("gh", "api", "--method", "DELETE", f"repos/{OWNER}/{OURS}/releases/assets/{file['id']}")


class Folder:
    """Stands in for GitHub in the tests: REPOSITORY/TAG/FILE, and the name of the latest release in REPOSITORY/latest."""

    def __init__(self, root):
        self.root = Path(root)

    def canary(self, repository):
        return json.loads((self.root / repository / "canary.json").read_text())

    def find(self, repository, tag):
        latest = self.root / repository / "latest"
        tag = tag or (latest.read_text().strip() if latest.exists() else "none")
        folder = self.root / repository / tag
        if not folder.is_dir():
            return None
        time = lambda path: datetime.datetime.fromtimestamp(path.stat().st_mtime, datetime.timezone.utc).isoformat()
        return tag, {path.name: {"id": path, "name": path.name, "digest": f"sha256:{sha256(path)}", "created_at": time(path)}
                     for path in folder.iterdir()}

    def create(self, tag):
        (self.root / OURS / tag).mkdir(parents=True)

    def download(self, repository, tag, name, folder):
        shutil.copy(self.root / repository / tag / name, folder)

    def upload(self, tag, path):
        if not path.stat().st_size:
            sys.exit(f"GitHub doesn't take the empty {path.name}")
        shutil.copyfile(path, self.root / OURS / tag / path.name)

    def rename(self, file, name):
        file["id"].rename(file["id"].with_name(name))

    def delete(self, file):
        file["id"].unlink()


def newest(files):
    """The newest package for each system and processor."""
    found = {}
    for name in files:
        if match := NAME.fullmatch(name):
            *version, processor, kind = match.groups()
            # A version without a number of canary's comes after those that have one.
            order = [int(part) if part else sys.maxsize for part in version]
            found[kind, processor] = max(found.get((kind, processor), ([], "")), (order, name))
    return {key: name for key, (_, name) in found.items()}


def wanted(host, channel):
    """What should be in the lists."""
    packages = []
    for project in json.loads((HERE / "projects.json").read_text()):
        if channel not in project:
            continue
        repository = project["repository"]
        if channel == "canary":
            feed = host.canary(repository)
            version = feed["version"]
            if feed["channel"] != channel or not re.fullmatch(r"\d+\.\d+\.\d+-canary\.\d+", version):
                sys.exit(f"Invalid Canary feed for {repository}")
            # The migration seed points to the original rolling release.
            tag = "canary-" + version.replace("-canary.", "-")
            root = f"https://github.com/{OWNER}/{repository}/releases/download/"
            url = feed["files"]["linux-x86_64"]["url"]
            if url.startswith(root + "canary/"):
                tag = "canary"
            if not url.startswith(f"{root}{tag}/") or not url.endswith(f"-{version}-linux-x86_64.tar.gz"):
                sys.exit(f"Unexpected Canary URL for {repository}: {url}")
            release = host.find(repository, tag)
            if not release:
                sys.exit(f"Missing release {repository}/{tag}")
            files = {name: asset for name, asset in release[1].items() if f"-{version}-linux-" in name}
            if set(newest(files)) != {(kind, arch) for kind in ("deb", "rpm") for arch in DEBIAN}:
                sys.exit(f"Incomplete release {repository}/{tag}")
        else:
            release = host.find(repository, None)
            if not release:
                continue
            tag, files = release
        for (kind, processor), name in sorted(newest(files).items()):
            packages.append({"name": project[channel], "kind": kind, "processor": processor, "repository": repository,
                             "tag": tag, "file": name, "digest": files[name]["digest"]})
    return packages


def check(package, path):
    """That it is what its name says. A project can only offer packages of its own name."""
    version = re.search(r"-(\d+\.\d+\.\d+(?:-canary\.\d+)?)-linux-", package["file"])[1].replace("-", "~")
    if package["kind"] == "deb":
        fields = run("dpkg-deb", "--show", "--showformat", "${Package} ${Version} ${Architecture}", path, text=True)
        expected = f"{package['name']} {version} {DEBIAN[package['processor']]}"
    else:
        fields = run("rpm", "--query", "--package", "--nosignature", "--queryformat", "%{NAME} %{VERSION} %{ARCH}", path, text=True)
        expected = f"{package['name']} {version} {package['processor']}"
    if fields != expected:
        sys.exit(f"{package['file']} is '{fields}' instead of '{expected}'")


def fetch(host, packages, before, key, folder):
    """Downloads the packages. Fedora wants a signature in each .rpm, so those get one, and are offered from here."""
    signed = {}
    if before and before[1].get("key") == key:
        signed = {old["digest"]: old["signed"] for old in before[1]["packages"] if "signed" in old}
    for package in packages:
        target = folder / package["kind"]
        target.mkdir(exist_ok=True)
        path = target / package["file"]
        # Signing it again would make another file of the same name.
        ours = signed.get(package["digest"])
        if ours and package["file"] in before[0]:
            host.download(OURS, before[2], package["file"], target)
            expected = ours
        else:
            ours = None
            host.download(package["repository"], package["tag"], package["file"], target)
            expected = package["digest"]
        if f"sha256:{sha256(path)}" != expected:
            sys.exit(f"{package['file']} has changed on the way")
        check(package, path)
        if package["kind"] == "rpm":
            if not ours:
                run("rpmsign", "--define", f"_gpg_name {key}", "--addsign", path, stderr=subprocess.DEVNULL)
            package["signed"] = f"sha256:{sha256(path)}"


def list_for_apt(channel, packages, folder, key, out):
    entries = []
    for processor, architecture in DEBIAN.items():
        text = ""
        for package in packages:
            if package["kind"] == "deb" and package["processor"] == processor:
                path = folder / "deb" / package["file"]
                text += run("dpkg-deb", "--field", path, text=True)
                text += f"Filename: pool/{package['repository']}/{package['tag']}/{package['file']}\n"
                text += f"Size: {path.stat().st_size}\nSHA256: {sha256(path)}\n\n"
        for end, content in ("", text.encode()), (".gz", gzip.compress(text.encode(), mtime=0)):
            digest = hashlib.sha256(content).hexdigest()
            # As in Debian, only the compressed one can be downloaded. The other may be empty, which GitHub doesn't take.
            if end:
                (out / f"binary-{architecture}-Packages{end}").write_bytes(content)
                # apt asks for the list by its hash. So one that is replaced while someone reads it does no harm.
                (out / f"sha256-{digest}").write_bytes(content)
            entries.append(f" {digest} {len(content)} main/binary-{architecture}/Packages{end}")
    release = out / "Release"
    release.write_text("\n".join([
        "Origin: jolteditor", "Label: jolteditor", f"Suite: {channel}", f"Codename: {channel}",
        f"Date: {datetime.datetime.now(datetime.timezone.utc):%a, %d %b %Y %H:%M:%S} UTC",
        f"Architectures: {' '.join(DEBIAN.values())}", "Components: main", "Acquire-By-Hash: yes", "SHA256:", *entries, ""]))
    run("gpg", "--batch", "--yes", "--local-user", key, "--digest-algo", "SHA512", "--clearsign", "--output", out / "InRelease", release)
    release.unlink()


def list_for_dnf(folder, key, out):
    rpms = folder / "rpm"
    rpms.mkdir(exist_ok=True)
    run("createrepo_c", "--quiet", "--no-database", "--general-compress-type", "gz", rpms)
    shutil.copytree(rpms, out, ignore=shutil.ignore_patterns("repodata"), dirs_exist_ok=True)
    shutil.copytree(rpms / "repodata", out, dirs_exist_ok=True)
    run("gpg", "--batch", "--yes", "--local-user", key, "--digest-algo", "SHA512", "--armor", "--detach-sign", out / "repomd.xml")


def publish(host, channel, out, unused):
    """What has a name of its own first, then what leads there. Files that nobody can need any more go."""
    files = host.find(OURS, channel)[1]
    pointers = ["InRelease", *sorted(path.name for path in out.glob("binary-*")), "repomd.xml.asc", "repomd.xml", "state.json"]
    for path in sorted(out.iterdir()):
        if path.name in pointers:
            continue
        there = files.get(path.name)
        if there and there["digest"] != f"sha256:{sha256(path)}":
            host.delete(there)
            there = None
        if not there:
            host.upload(channel, path)
    # Uploaded under other names, so that each is only away for the moment between the two requests.
    for name in pointers:
        if f"new-{name}" in files:
            host.delete(files[f"new-{name}"])
        host.upload(channel, (out / name).rename(out / f"new-{name}"))
    uploaded = host.find(OURS, channel)[1]
    for name in pointers:
        if name in files:
            host.delete(files[name])
        host.rename(uploaded[f"new-{name}"], name)
    for name, since in unused.items():
        if name in files and not since:
            host.delete(files[name])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("channel", choices=["stable", "canary"])
    parser.add_argument("--remove", action="store_true", help="let packages go that are in the list now")
    parser.add_argument("--check", action="store_true", help="only tell whether there is something to do")
    arguments = parser.parse_args()
    channel = arguments.channel
    host = Folder(os.environ["PACKAGES_TEST"]) if "PACKAGES_TEST" in os.environ else GitHub()

    packages = wanted(host, channel)
    made_with = hashlib.sha256(Path(__file__).read_bytes() + KEY.read_bytes()).hexdigest()
    ours = host.find(OURS, channel)
    before = None
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        if ours and "state.json" in ours[1]:
            host.download(OURS, channel, "state.json", folder)
            before = ours[1], json.loads((folder / "state.json").read_text()), channel
            old = before[1]
            if old["made_with"] == made_with and [{**package, "signed": None} for package in old["packages"]] == [
                    {**package, "signed": None} for package in packages]:
                print(f"{channel}: nothing new")
                return
            place = lambda package: (package["name"], package["kind"], package["processor"])
            lost = {place(package) for package in old["packages"]} - {place(package) for package in packages}
            if lost and not arguments.remove:
                sys.exit(f"{channel} would lose {sorted(lost)}. If it should: --remove")
        if arguments.check:
            print(f"{channel}: needs an update")
            return
        # The key in the site's files is the one that people have.
        key = run("gpg", "--show-keys", "--with-colons", KEY, text=True).split("\nfpr:")[1].split(":")[8]
        fetch(host, packages, before, key, folder)
        out = folder / "out"
        out.mkdir()
        list_for_apt(channel, packages, folder, key, out)
        list_for_dnf(folder, key, out)
        # Since when each file isn't in the lists any more. Those that nobody can need have nothing here, and go.
        now = datetime.datetime.now(datetime.timezone.utc)
        unused = {}
        for name in ours[1] if ours else []:
            if name != "state.json" and not name.startswith("new-") and not (out / name).exists():
                since = before[1]["unused"].get(name) if before else None
                since = since or now.isoformat()
                unused[name] = since if now - datetime.datetime.fromisoformat(since) < KEEP else None
        state = {"made_with": made_with, "key": key, "packages": packages, "unused": {name: since for name, since in unused.items() if since}}
        (out / "state.json").write_text(json.dumps(state, indent=2))
        if not ours:
            host.create(channel)
        publish(host, channel, out, unused)
    print(f"{channel}: " + (", ".join(package["file"] for package in packages) or "no packages yet"))


if __name__ == "__main__":
    main()
