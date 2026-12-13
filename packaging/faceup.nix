{ lib, python3, go, stdenv }:

stdenv.mkDerivation rec {
  pname = "faceup";
  version = "0.1.0";

  src = ../.;

  nativeBuildInputs = [ python3 go ];

  buildPhase = ''
    (cd go/faceup-tools && go build -o faceup-tools .)
    ${python3.interpreter} -m compileall -q faceup
  '';

  installPhase = ''
    mkdir -p $out/lib/faceup $out/bin
    cp -a faceup pyproject.toml README.md INSTALL.md $out/lib/faceup/
    cp -a go/faceup-tools/faceup-tools $out/lib/faceup/
    cat > $out/bin/faceup <<EOF
    #!/bin/sh
    exec ${python3.interpreter} -m faceup "\$@"
    EOF
    chmod +x $out/bin/faceup
  '';

  meta = with lib; {
    description = "FaceUpHarness — TUI-агент с Go-бриджем";
    license = licenses.mit;
    platforms = platforms.unix;
  };
}
