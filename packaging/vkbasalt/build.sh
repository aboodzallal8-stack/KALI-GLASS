#!/bin/bash
# Builds vkBasalt, unchanged, as the flatpak extension Sober needs, for a runtime Flathub has no build for.
#   packaging/vkbasalt/build.sh [branch]        needs: git meson ninja g++ glslang-tools libx11-dev spirv-headers flatpak
# Leave out -static-libstdc++: with a second copy of that library inside, the layer crashes while reading a colour table.
set -euo pipefail
here="$(dirname "$(readlink -f "$0")")"
branch="${1:-26.08}"
commit=4f97f09ffe91900e6ca136cc26cf7966f8f6970d
name=org.freedesktop.Platform.VulkanLayer.vkBasalt
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git clone -q "${VKBASALT_SOURCE:-https://github.com/DadSchoorse/vkBasalt}" "$tmp/src"
git -C "$tmp/src" checkout -q "$commit"
meson setup "$tmp/src/build" "$tmp/src" --buildtype=release >/dev/null
ninja -C "$tmp/src/build" >/dev/null
f="$tmp/ext/files"
mkdir -p "$f/lib/x86_64-linux-gnu" "$f/share/vulkan/implicit_layer.d" "$f/share/licenses/vkBasalt"
install -s "$tmp/src/build/src/libvkbasalt.so" "$f/lib/x86_64-linux-gnu/"
cp "$tmp/src/LICENSE" "$f/share/licenses/vkBasalt/"
sed 's|"library_path": *"[^"]*"|"library_path": "/usr/lib/extensions/vulkan/vkBasalt/lib/x86_64-linux-gnu/libvkbasalt.so"|' "$tmp/src/build/config/vkBasalt.json" > "$f/share/vulkan/implicit_layer.d/vkBasalt.x86_64.json"
cat > "$tmp/ext/metadata" <<EOF
[Runtime]
name=$name
runtime=org.freedesktop.Platform/x86_64/$branch
sdk=org.freedesktop.Sdk/x86_64/$branch

[ExtensionOf]
ref=runtime/org.freedesktop.Platform/x86_64/$branch
runtime=org.freedesktop.Platform/x86_64/$branch
EOF
ostree init --repo="$tmp/repo" --mode=archive-z2
ostree config --repo="$tmp/repo" set core.min-free-space-size 50MB
flatpak build-export --runtime --arch=x86_64 "$tmp/repo" "$tmp/ext" "$branch" >/dev/null
flatpak build-bundle --runtime --arch=x86_64 "$tmp/repo" "$here/../../kaliglass/assets/vkBasalt-$branch.flatpak" "$name" "$branch"
sha256sum "$here/../../kaliglass/assets/vkBasalt-$branch.flatpak"
