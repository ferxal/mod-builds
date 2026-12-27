import pathlib
import tempfile
import unittest
import zipfile

from native_dependencies import dependency_order, patch_android_native_sdk


class NativeDependencies(unittest.TestCase):
    def package(self, root, filename, mod_id, dependencies=""):
        path = root / filename
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("sunrise-mod.toml", f'id = "{mod_id}"\nversion = "0.4.7"\n{dependencies}')
        return path

    def test_orders_required_dependency_closure_and_skips_unrelated_packages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            target = self.package(root, "auk.smod", "auk", '[dependencies]\ncreature = "^0.4.7"\n')
            creature = self.package(root, "creature.smod", "creature")
            unrelated = self.package(root, "other.smod", "other")

            self.assertEqual(dependency_order(target, [target, unrelated, creature]), [creature, target])

    def test_optional_missing_dependency_is_not_required(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            target = self.package(root, "optional.smod", "optional",
                                  '[dependencies]\nmissing = { version = "^1", optional = true }\n')

            self.assertEqual(dependency_order(target, [target]), [target])

    def test_required_missing_dependency_and_cycles_are_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            target = self.package(root, "auk.smod", "auk", '[dependencies]\ncreature = "^0.4.7"\n')
            with self.assertRaisesRegex(ValueError, "required native dependency 'creature'"):
                dependency_order(target, [target])

            creature = self.package(root, "creature.smod", "creature", '[dependencies]\nauk = "^0.1"\n')
            with self.assertRaisesRegex(ValueError, "auk -> creature -> auk"):
                dependency_order(target, [target, creature])

    def test_sdk_patch_adds_dependency_linkage_and_is_idempotent(self):
        source = "\n".join([
            "import hashlib, json, re, sys",
            "from pathlib import Path",
            'ID = re.compile(r"[a-z0-9][a-z0-9_]{0,63}")',
            "def package_manifest(mod_id: str, version: str, cargo: dict, work: Path | None = None,",
            '                     crate_type: str = "dylib") -> str:',
            '    lines = ["[dependencies]"]',
            '    for name, spec in cargo.get("dependencies", {}).items():',
            '        if name == "sunrise-mod-api" or (isinstance(spec, dict) and spec.get("package") == "sunrise-mod-api"):',
            '            lines.append(f"{name} = \'api\'")',
            '    return "\\n".join(lines) + "\\n"',
            "",
            "",
            "def own_crates(work, cargo):",
            "    pass",
            "",
            "def stage_package(path: Path, folder: Path, template: str, commit: str, release: str, abi: str,",
            "                  built: list, from_horizon: list, mixins: list, check: bool = False) -> None:",
            '    (work / "Cargo.toml").write_text(package_manifest(mod_id, version, cargo, work, "dylib"))',
            '    built_as = f"{commit} {mod_id} {version} {release} {package_digest(path)} none"',
            '    built.append((mod_id, version, f"{built_as} unwind", [(mod_id, path)], False))',
            "    if horizon:",
            "        from_horizon.append(mod_id)",
            "",
            "def mods(out, packages, profile, abi, check=False):",
            "    built, from_horizon, refused, mixins = [], [], {}, []",
            "    for path in packages:",
            "        try:",
            "            stage_package(path, folder, template, commit, release, abi, built, from_horizon, mixins, check)",
            "        except Exception:",
            "            raise",
        ]) + "\n"
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "android_native_sdk.py"
            path.write_text(source)
            patch_android_native_sdk(path)
            patched = path.read_text()
            compile(patched, str(path), "exec")
            namespace = {}
            exec(compile(patched, str(path), "exec"), namespace)
            rendered = namespace["package_manifest"](
                "auk", "0.1.1", {"dependencies": {"creature": "^0.4.7"}},
                native_dependencies={"creature": (path.parent / "creature", "^0.4.7")},
            )
            self.assertIn('creature = { path = ', rendered)
            self.assertIn('version = "^0.4.7"', rendered)
            self.assertIn("NATIVE_MOD_DEPENDENCIES = True", patched)
            patch_android_native_sdk(path)
            self.assertEqual(path.read_text(), patched)


if __name__ == "__main__":
    unittest.main()
