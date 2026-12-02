"""Regenerates the pinned `sources` list in the Flatpak manifest from
packaging/flatpak/requirements-flatpak.txt, so the build never needs
network access (required for Flathub, nice to have otherwise).

Usage, from the repo root:
    pip download --only-binary=:all: --dest /tmp/pip-vendor \\
        --python-version <X.Y> --implementation cp --abi cp<XY> \\
        --platform manylinux_2_28_x86_64 \\
        -r packaging/flatpak/requirements-flatpak.txt
    python3 packaging/flatpak/gen_sources.py /tmp/pip-vendor

<X.Y>/cp<XY> must match the Python the chosen org.gnome.Platform runtime
ships (check with `flatpak run --command=python3 org.gnome.Sdk//<ver> --version`).
If a package has no wheel for that exact python/platform, pip will
either fail (with --only-binary=:all:) or fall back to building an
sdist from source - the latter is fine for Flathub (compiling during
the build is allowed, only network access during the build isn't), but
pulls in that package's own build-time dependencies too, which then
also need to be vendored. Simplest fix when that happens: drop/bump the
offending pinned version in requirements.txt if there's a newer release
with a matching wheel (that's what happened with pandas - it turned out
to be an unused import, so it got removed entirely instead).

Paste the output's `sources:` list into the manifest's module, in place
of the existing `type: file` entries (keep the `type: dir` one).
"""
import hashlib
import json
import pathlib
import re
import sys
import urllib.request


def sha256_of(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_filename(filename: str):
    """Returns (name, version, match_suffix) - match_suffix is what to
    look for at the end of the real PyPI filename, which handles pip's
    local name normalization (dots/hyphens -> underscores) not matching
    the project's real asset filename."""
    if filename.endswith(".whl"):
        parts = filename[:-4].split("-")
        name, version = parts[0], parts[1]
        suffix = "-" + "-".join(parts[2:]) + ".whl"  # py/abi/platform tags (+ build tag if any)
        return name, version, suffix
    stem = re.sub(r"\.(tar\.gz|zip|tar\.bz2)$", "", filename)
    name, _, version = stem.rpartition("-")
    return name, version, None  # sdists: match on version + packagetype alone


def find_pypi_url(name: str, version: str, suffix) -> str:
    req = urllib.request.Request(
        f"https://pypi.org/pypi/{name}/{version}/json",
        headers={"User-Agent": "ipod-wrapped-packaging-script"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)

    candidates = data.get("urls", [])
    if suffix is not None:
        matches = [e for e in candidates if e["filename"].endswith(suffix)]
    else:
        matches = [e for e in candidates if e["packagetype"] == "sdist"]

    if len(matches) != 1:
        raise RuntimeError(f"expected exactly 1 match for {name} {version} ({suffix}), got {len(matches)}")
    return matches[0]["url"]


def main():
    if len(sys.argv) != 2:
        print("usage: gen_sources.py <vendor-dir>", file=sys.stderr)
        sys.exit(1)

    vendor_dir = pathlib.Path(sys.argv[1])
    files = sorted(vendor_dir.glob("*"))
    if not files:
        print(f"no files found in {vendor_dir}", file=sys.stderr)
        sys.exit(1)

    print("sources:")
    for path in files:
        name, version, suffix = parse_filename(path.name)
        digest = sha256_of(path)
        url = find_pypi_url(name, version, suffix)
        print("  - type: file")
        print(f"    url: {url}")
        print(f"    sha256: {digest}")
        print(f"    dest-filename: {path.name}")


if __name__ == "__main__":
    main()
