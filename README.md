# packages.jolteditor.com

The packages of [Jolt](https://github.com/jolteditor/jolt) for apt and dnf. Add the repository once, then install and update
them like the packages of your system.

**It isn't online yet.**

Debian 12, Ubuntu 22.04 and newer:

```sh
sudo curl -fsSL -o /etc/apt/sources.list.d/jolteditor.sources https://packages.jolteditor.com/jolteditor.sources
sudo apt update
sudo apt install jolt-canary
```

Fedora:

```sh
sudo curl -fsSL -o /etc/yum.repos.d/jolteditor.repo https://packages.jolteditor.com/jolteditor.repo
sudo dnf install jolt-canary
```

| Package | What it is |
|---|---|
| `jolt` | Jolt. There is no stable version yet |
| `jolt-canary` | The newest builds. It installs beside `jolt`, with settings of its own |

To remove the repository, delete the file that the first command made.

## How it works

There are two lists, `stable` and `canary`, and the file that people add has both. Each is a
[release of this repository](https://github.com/jolteditor/packages/releases) whose files are replaced, and
`site/_redirects` leads there. So a new version changes nothing in `site`.

`lists.yml` looks for new versions every 20 minutes and runs `update.py`, which takes the newest `.deb` and `.rpm` from the
releases of each project in `projects.json`:

- **apt** gets a signed list with the hashes of the packages. These stay in the releases of their project.
- **dnf** gets packages that are signed one by one, as Fedora refuses others. The signed copies are in the releases here. The
  list itself is signed too (`repomd.xml.asc`), but `jolteditor.repo` doesn't ask for that.
- **Files that aren't in a list any more** stay for three days, as someone may still have the list from before.

Each change of a list is committed to `lists`, so that it can be seen what was offered when.

**GitHub turns the schedule off after 60 days without a commit**, which means 60 days without a new version of anything. Turn
it on again with `gh workflow enable lists.yml`, or on the page of the workflow.

The lists offer whatever is in the releases of a project: whoever can change those decides what people get.

## Adding a project

1. Its releases need files with names such as `hangar-1.2.0-linux-x86_64.deb` and `hangar-1.2.0-linux-aarch64.rpm`. Stable
   versions are in the release that GitHub marks as the latest. Canary's are in one release with the tag `canary`, with
   versions such as `1.3.0-canary.7`. In the package itself that is `1.3.0~canary.7`, which sorts before 1.3.0.
2. Add it to `projects.json`, with the name of its package in each list: `{ "repository": "hangar", "stable": "hangar" }`. It
   can't offer packages with other names.

Whoever has the repository can install it from then on.

## Taking something back

- **A bad stable version:** mark it as a pre-release on GitHub, and the one before it is in the list again. apt and dnf don't
  go back by themselves, so those who have the bad one keep it until there is a newer one.
- **A whole package:** remove it from `projects.json`, and run the workflow Lists by hand with "Let packages go". Without
  that, a list that would lose a package is an error.

## Testing

`test/test.sh` makes lists of small packages, and has Debian, Ubuntu and Fedora install and update them. It needs only Docker,
and takes about half a minute.

## To set up once

1. **The key:** `./key.sh new FILE`, and commit the public one that it writes to `site`. The secret one goes in the
   environment `lists`, which is only for the branch `master`, as `PACKAGES_KEY`. Keep a backup outside GitHub: whoever has
   added the repository trusts this key and no other.
2. **Hosting:** a project on Cloudflare Pages with this repository, the production branch `master`, no build command, and
   `site` as the output folder. Its domain is packages.jolteditor.com, with the DNS record set to "DNS only". Cloudflare may
   otherwise ask apt to prove that it is human.

**The addresses have to stay**, as they are in the systems of the people who added them.

## License

Apache 2.0, see [LICENSE](LICENSE).
