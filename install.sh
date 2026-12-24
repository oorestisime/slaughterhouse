#!/bin/sh
# Installs or updates slaughter, the ClickHouse client for the terminal, in ~/.local/bin.
#   curl -fsSL https://raw.githubusercontent.com/oorestisime/slaughterhouse/main/install.sh | sh
# So does `slaughter update`. Another version, or another place:   ... | SLAUGHTER_BIN=/usr/local/bin sh -s v0.7.0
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
  { mkdir -p "$bin" && tmp=$(mktemp -d "$bin/.slaughter.XXXXXX"); } || die "cannot write to $bin"
  trap 'rm -rf "$tmp"' EXIT; trap 'exit 1' HUP INT TERM
  get SHA256SUMS; want=$(awk -v f="$file" '$2 == f { print $1 }' "$tmp/SHA256SUMS")
  if [ -n "$want" ] && [ -x "$bin/slaughter" ] && [ "$(sum "$bin/slaughter")" = "$want" ] && version=$("$bin/slaughter" --version); then
    echo "$version is what you have already, in $bin/slaughter"; return
  fi
  get "$file"
  [ -n "$want" ] && [ "$(sum "$tmp/$file")" = "$want" ] || die "the download is damaged: its checksum is wrong. Nothing was installed"
  chmod 755 "$tmp/$file"; version=$("$tmp/$file" --version) || die "it does not run on this computer. Nothing was installed"
  mv -f "$tmp/$file" "$bin/slaughter"

  echo "Installed $version in $bin/slaughter"
  case ":$PATH:" in *":$bin:"*) ;; *) echo "$bin is not in your PATH yet. Add this to the profile of your shell:"; echo "  export PATH=\"$bin:\$PATH\"" ;; esac
}
get() { curl -fsSL --proto '=https' "$from/$1" -o "$tmp/$1" || die "could not download $from/$1"; }
sum() {
  if command -v sha256sum >/dev/null; then s=$(sha256sum < "$1"); else s=$(shasum -a 256 < "$1"); fi || die "cannot compute a checksum"
  echo "${s%% *}"
}
die() { echo "slaughter: $*" >&2; exit 1; }
main "$@"   # Last, so that half a download of this script does nothing.
