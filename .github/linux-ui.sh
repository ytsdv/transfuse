#!/bin/sh
set -eu
apt-get update
apt-get install -y --no-install-recommends clang-19 unzip curl ca-certificates mesa-vulkan-drivers \
    libwayland-dev libxcb1-dev libxcb-randr0-dev libxkbcommon-dev libfreetype-dev \
    libharfbuzz-dev libfontconfig1-dev libvulkan-dev

case "$(uname -m)" in
    x86_64) sha=95a4d90c071005a98d03eab348beaa6b07e16eb00d1dcdb9f8348f75eb97ec5a ;;
    aarch64) sha=015fcdf1dbae82e614a783cc38017e5399ae0927a889fe9b69c9b664bc61b47a ;;
    *) exit 1 ;;
esac
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL --retry 3 "https://github.com/gfx-rs/wgpu-native/releases/download/v29.0.1.1/wgpu-linux-$(uname -m)-release.zip" -o "$tmp/wgpu.zip"
echo "$sha  $tmp/wgpu.zip" | sha256sum -c -
unzip -q "$tmp/wgpu.zip" -d "$tmp"
cp -R "$tmp/include/webgpu" /usr/local/include/
install -Dm644 "$tmp/lib/libwgpu_native.a" /usr/local/lib/libwgpu_native.a
rm -f /usr/local/lib/libwgpu_native.so*
ldconfig
