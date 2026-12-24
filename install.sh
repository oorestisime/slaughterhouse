#!/bin/sh
# Installs or updates slaughter, the ClickHouse client for the terminal, in ~/.local/bin.
#   curl -fsSL https://raw.githubusercontent.com/oorestisime/slaughterhouse/main/install.sh | sh
# Another version, or another place:   ... | SLAUGHTER_BIN=/usr/local/bin sh -s v0.6.1
set -eu
main() {
  repo=https://github.com/oorestisime/slaughterhouse; bin=${SLAUGHTER_BIN:-$HOME/.local/bin}
  case "$(uname -sm)" in
    "Linux x86_64") file=slaughter-linux-x86_64 ;;
    "Linux aarch64" | "Linux arm64") file=slaughter-linux-arm64 ;;
    "Darwin arm64") file=slaughter-macos-arm64 ;;
    *) die "there is no build for $(uname -sm), only for Linux and for Macs with Apple silicon" ;;
  esac
  if [ $# -gt 0 ]; then from=$repo/releases/download/v${1#v}; else from=$repo/releases/latest/download; fi

  [ ! -d "$bin/slaughter" ] || die "$bin/slaughter is a directory. Set SLAUGHTER_BIN to install elsewhere"
  mkdir -p "$bin"; tmp=$(mktemp -d "$bin/.slaughter.XXXXXX"); trap 'rm -rf "$tmp"' EXIT; trap 'exit 1' HUP INT TERM
  for f in SHA256SUMS "$file"; do
    curl -fsSL --proto '=https' "$from/$f" -o "$tmp/$f" || die "could not download $from/$f"
  done
  want=$(awk -v f="$file" '$2 == f { print $1 }' "$tmp/SHA256SUMS")
  if command -v sha256sum >/dev/null; then got=$(sha256sum "$tmp/$file"); else got=$(shasum -a 256 "$tmp/$file"); fi
  [ -n "$want" ] && [ "$want" = "${got%% *}" ] || die "the download is damaged: its checksum is wrong. Nothing was installed"
  chmod 755 "$tmp/$file"; version=$("$tmp/$file" --version) || die "it does not run on this computer. Nothing was installed"
  mv -f "$tmp/$file" "$bin/slaughter"

  echo "Installed $version in $bin/slaughter"
  case ":$PATH:" in *":$bin:"*) ;; *) echo "$bin is not in your PATH yet. Add this to the profile of your shell:"; echo "  export PATH=\"$bin:\$PATH\"" ;; esac
}
die() { echo "slaughter: $*" >&2; exit 1; }
main "$@"   # Last, so that half a download of this script does nothing.
