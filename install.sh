#!/bin/sh
# FaceUpHarness 0.1.1-beta — автоустановка на Linux/macOS.
# Скачивает готовый архив релиза; если его нет — собирает из исходников.
set -eu

REPO="${FACEUP_REPO:-https://github.com/mark64gs-crypto/FastUpAgent.git}"
TAG="${FACEUP_TAG:-v0.1.1-beta}"
VER="0.1.1"
PREFIX="${FACEUP_PREFIX:-$HOME/.local}"

say() { printf '%s\n' "$*"; }
die() { say "ОШИБКА: $*" >&2; exit 1; }

command -v curl >/dev/null || die "нужен curl"
command -v python3 >/dev/null || die "нужен Python >= 3.11"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' \
    || die "нужен Python >= 3.11"

case "$(uname -s)" in
    Linux) OS=linux ;;
    Darwin) OS=darwin ;;
    *) die "неподдерживаемая ОС: $(uname -s)" ;;
esac
case "$(uname -m)" in
    x86_64|amd64) ARCH=x86_64 ;;
    aarch64|arm64) ARCH=armv8 ;;
    armv7*|armhf) ARCH=armv7 ;;
    i386|i686) ARCH=i386 ;;
    *) die "неподдерживаемая архитектура: $(uname -m)" ;;
esac

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
ASSET="faceup-$VER-$OS-$ARCH.tar.zst"
SLUG="${REPO#https://github.com/}"
SLUG="${SLUG%.git}"
URL="https://github.com/$SLUG/releases/download/$TAG/$ASSET"

say "FaceUpHarness $TAG: $OS/$ARCH"
if curl -fsSL "$URL" -o "$TMP/faceup.tar.zst" 2>/dev/null; then
    command -v zstd >/dev/null || die "для архива нужен zstd"
    mkdir -p "$TMP/pkg"
    zstd -d -q -c "$TMP/faceup.tar.zst" | tar x -C "$TMP/pkg"
    SRC=$(find "$TMP/pkg" -mindepth 1 -maxdepth 1 -type d | head -1)
else
    say "Релиз не найден — собираю из исходников $TAG"
    git clone -q --depth 1 --branch "$TAG" "$REPO" "$TMP/src"
    SRC="$TMP/src"
    command -v go >/dev/null || die "для сборки из исходников нужен Go >= 1.22"
    (cd "$SRC/go/faceup-tools" && go build -o faceup-tools .)
fi

mkdir -p "$PREFIX/bin" "$PREFIX/lib"
cp -R "$SRC/faceup" "$PREFIX/lib/faceup"
cp "$SRC/pyproject.toml" "$PREFIX/lib/pyproject.toml"
[ -f "$SRC/README.md" ] && cp "$SRC/README.md" "$PREFIX/lib/README.md"
[ -f "$SRC/INSTALL.md" ] && cp "$SRC/INSTALL.md" "$PREFIX/lib/INSTALL.md"
[ -d "$SRC/go" ] && cp -R "$SRC/go" "$PREFIX/lib/go"
cat > "$PREFIX/bin/faceup" <<EOF
#!/bin/sh
PYTHONPATH="$PREFIX/lib\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m faceup "\$@"
EOF
chmod +x "$PREFIX/bin/faceup"
[ -f "$SRC/faceup.example.json" ] && \
    cp "$SRC/faceup.example.json" "$PREFIX/lib/faceup.example.json"

say "Готово: $PREFIX/bin/faceup"
case ":$PATH:" in
    *":$PREFIX/bin:"*) ;;
    *) say "Добавьте в PATH: export PATH=\"$PREFIX/bin:\$PATH\"" ;;
esac
say "Настройте провайдера: faceup -> /connect, /model"
