EAPI=8

PYTHON_COMPAT=( python3_{11..14} )
inherit python-r1

DESCRIPTION="FaceUpHarness — TUI-агент с Go-бриджем"
HOMEPAGE="https://example.invalid/faceup"
SRC_URI="https://example.invalid/faceup/${P}.tar.gz"
LICENSE="MIT"
SLOT="0"
KEYWORDS="~x86 ~amd64 ~arm ~arm64"
REQUIRED_USE="${PYTHON_REQUIRED_USE}"
RDEPEND="${PYTHON_DEPS}"
DEPEND="${PYTHON_DEPS} >=dev-lang/go-1.22"

src_compile() {
    (cd go/faceup-tools && go build -o faceup-tools .) || die
}

src_install() {
    insinto /usr/lib/faceup
    doins -r faceup pyproject.toml README.md INSTALL.md
    doins go/faceup-tools/faceup-tools
    dobin "${FILESDIR}/faceup"
    dodoc README.md INSTALL.md
}
