#!/bin/sh
# Cross-build librespot (Spotify Connect) for the board, outside bitbake.
#
# PetaLinux 2025.1 ships Rust 1.75; librespot needs 1.85 or newer. So build
# it with a rustup toolchain on the host, linking against the board's own
# glibc and alsa-lib from the PetaLinux build tree (build/tmp/
# sysroots-components) with PetaLinux's ARM cross gcc. The binary lands in
# the librespot recipe's files/, which installs it (not tracked by git).
#
# Needs: a finished petalinux-build (for the sysroot components), rustup
# with the armv7-unknown-linux-gnueabihf target, git, pkg-config.
#
#   tools/build-librespot.sh [tag]     default tag: v0.8.0
set -eu

TAG=${1:-v0.8.0}
TOP=$(cd "$(dirname "$0")/.." && pwd)
COMP=$TOP/build/tmp/sysroots-components
OUT=$TOP/project-spec/meta-user/recipes-multimedia/librespot/files/librespot
WORK=${WORK:-$TOP/build/librespot}
TARGET=armv7-unknown-linux-gnueabihf
FEATURES=alsa-backend,with-avahi,rustls-tls-webpki-roots

[ -d "$COMP/x86_64/gcc-cross-arm" ] || {
    echo "no $COMP/x86_64/gcc-cross-arm: run petalinux-build first" >&2; exit 1; }
export PATH=$HOME/.cargo/bin:$PATH
command -v cargo >/dev/null || { echo "install rustup first" >&2; exit 1; }
rustup target list --installed | grep -qx $TARGET || rustup target add $TARGET

# Sysroot: the board's C library, libgcc, kernel headers and alsa-lib
SYSROOT=$WORK/sysroot
rm -rf "$SYSROOT"; mkdir -p "$SYSROOT"
for c in glibc libgcc gcc-runtime linux-libc-headers alsa-lib; do
    cp -a "$COMP/cortexa9t2hf-neon/$c/." "$SYSROOT/"
done
rm -rf "$SYSROOT/sysroot-providers"

# Cross compiler/linker wrapper: ARMv7-A, NEON, hard float (cc-rs adds its
# own -march/-mfpu after these; -mcpu would conflict with them)
BIN=$COMP/x86_64/gcc-cross-arm/usr/bin/arm-amd-linux-gnueabi
CC=$WORK/arm-cc
# gcc runs plain "as"/"ld": point -B at unprefixed links to the ARM binutils
BU=$COMP/x86_64/binutils-cross-arm/usr/bin/arm-amd-linux-gnueabi
mkdir -p "$WORK/bu"
for t in as ld ld.bfd ar nm objcopy strip; do
    ln -sf "$BU/arm-amd-linux-gnueabi-$t" "$WORK/bu/$t"
done
cat > "$CC" <<EOF
#!/bin/sh
exec $BIN/arm-amd-linux-gnueabi-gcc -B$WORK/bu/ -march=armv7-a -mfpu=neon -mfloat-abi=hard --sysroot=$SYSROOT "\$@"
EOF
chmod +x "$CC"

# Source
if [ ! -d "$WORK/src/.git" ]; then
    git clone -q https://github.com/librespot-org/librespot.git "$WORK/src"
fi
git -C "$WORK/src" fetch -q --tags
git -C "$WORK/src" -c advice.detachedHead=false checkout -q -f "$TAG"
# local fixes (tools/librespot-patches), e.g. discovery on an IPv4-only kernel
for p in "$TOP"/tools/librespot-patches/*.patch; do
    [ -e "$p" ] && git -C "$WORK/src" apply "$p"
done

T=$(echo $TARGET | tr a-z- A-Z_)
export CARGO_TARGET_${T}_LINKER=$CC
export CC_$(echo $TARGET | tr - _)=$CC
export AR_$(echo $TARGET | tr - _)=$COMP/x86_64/binutils-cross-arm/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-ar
export PKG_CONFIG_ALLOW_CROSS=1
export PKG_CONFIG_SYSROOT_DIR=$SYSROOT
export PKG_CONFIG_LIBDIR=$SYSROOT/usr/lib/pkgconfig
export CARGO_TARGET_DIR=$WORK/target

cd "$WORK/src"
cargo build --release --locked --target $TARGET \
    --no-default-features --features $FEATURES

mkdir -p "$(dirname "$OUT")"
"$COMP/x86_64/binutils-cross-arm/usr/bin/arm-amd-linux-gnueabi/arm-amd-linux-gnueabi-strip" \
    -o "$OUT" "$WORK/target/$TARGET/release/librespot"
echo "$TAG $(git -C "$WORK/src" rev-parse HEAD)" > "$OUT.version"
ls -l "$OUT"
