{
  description = "FaceUpHarness — TUI-агент с Go-бриджем";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
  inputs.flake-utils.url = "github:numtide/flake-utils";

  outputs = { self, nixpkgs, flake-utils }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs { inherit system; };
        faceup = pkgs.callPackage ./faceup.nix { };
      in {
        packages.default = faceup;
        apps.default = {
          type = "app";
          program = "${faceup}/bin/faceup";
        };
        devShells.default = pkgs.mkShell {
          buildInputs = [ pkgs.python311 pkgs.go ];
        };
      });
}
