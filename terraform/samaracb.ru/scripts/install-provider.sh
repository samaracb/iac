#!/usr/bin/env bash
# Print only the path for TF_CLI_CONFIG_FILE. Never use a global dev override.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
version=1.0.3
sha256=f65f5ffe09d26d404ce6644280abe1b2da59b4e8d3daf970681afb38f33b1f9c
[[ $(uname -s -m) == "Linux x86_64" ]] || { echo "Требуется Linux x86_64" >&2; exit 1; }
mirror="$PWD/.terraform/mirror"
dest="$mirror/registry.terraform.io/samaracb/regru"
archive="terraform-provider-regru_${version}_linux_amd64.zip"
mkdir -p "$dest"
verify() {
  printf '%s  %s\n' "$sha256" "$1" | sha256sum --check --status
}
if [[ ! -f "$dest/$archive" ]] || ! verify "$dest/$archive"; then
  tmp=$(mktemp "$dest/.download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT
  curl -fsSL --proto '=https' --proto-redir '=https' --retry 3 --max-time 120 \
    "https://github.com/samaracb/terraform-provider-regru/releases/download/v$version/$archive" -o "$tmp"
  verify "$tmp" || { echo "Не совпала контрольная сумма провайдера" >&2; exit 1; }
  mv "$tmp" "$dest/$archive"
fi
config="$PWD/.terraform/regru.tfrc"
cat > "$config" <<CONFIG
provider_installation {
  filesystem_mirror {
    path = $(jq -Rn --arg path "$mirror" '$path')
    include = ["registry.terraform.io/samaracb/regru"]
  }
}
CONFIG
printf '%s\n' "$config"
