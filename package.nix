{ lib, python3Packages }:
python3Packages.buildPythonApplication {
  pname = "hwdict-cli";
  # One version number for the whole project: the one in the Python package.
  version = builtins.head (builtins.match ".*__version__ = \"([^\"]+)\".*"
    (builtins.readFile ./src/hwdict/__init__.py));
  pyproject = true;
  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [ ./src ./tests ./pyproject.toml ./README.md ./LICENSE ./NOTICE ];
  };
  build-system = [ python3Packages.setuptools ];
  nativeCheckInputs = [ python3Packages.unittestCheckHook ];
  unittestFlags = [ "-s" "tests" ];
  pythonImportsCheck = [ "hwdict" ];
  meta = {
    description = "Look up any hardware code, offline first: MAC, USB, PCI, chips, EAN";
    homepage = "https://github.com/johlem/hwdict-cli";
    license = lib.licenses.asl20;
    mainProgram = "hwdict";
  };
}
