{
  description = "hwdict: look up any hardware code, offline first";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
  outputs = { nixpkgs, ... }: {
    packages = nixpkgs.lib.genAttrs [ "x86_64-linux" "aarch64-linux" ]
      (system: {
        default = nixpkgs.legacyPackages.${system}.callPackage ./package.nix { };
      });
  };
}
