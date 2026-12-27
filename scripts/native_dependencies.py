"""Order native .smod inputs and adapt the checked-out SDK for native dependencies."""
import pathlib
import tomllib
import zipfile


def patch_android_native_sdk(path: pathlib.Path) -> None:
    text = path.read_text(encoding="utf-8")
    if "NATIVE_MOD_DEPENDENCIES = True" in text:
        return

    def replace_once(old: str, new: str) -> None:
        nonlocal text
        if text.count(old) != 1:
            raise RuntimeError(f"android_native_sdk.py no longer matches dependency patch anchor: {old[:80]!r}")
        text = text.replace(old, new, 1)

    replace_once(
        'def package_manifest(mod_id: str, version: str, cargo: dict, work: Path | None = None,\n'
        '                     crate_type: str = "dylib") -> str:',
        'def package_manifest(mod_id: str, version: str, cargo: dict, work: Path | None = None,\n'
        '                     crate_type: str = "dylib", native_dependencies: dict[str, tuple[Path, str]] | None = None) -> str:',
    )
    replace_once(
        '    for name, spec in cargo.get("dependencies", {}).items():\n'
        '        if name == "sunrise-mod-api" or (isinstance(spec, dict) and spec.get("package") == "sunrise-mod-api"):',
        '    for name, spec in cargo.get("dependencies", {}).items():\n'
        '        if name in (native_dependencies or {}):\n'
        '            dep_path, requirement = (native_dependencies or {})[name]\n'
        '            lines.append(f\'{name} = {{ path = {json.dumps(dep_path.as_posix())}, package = "smod-{name}", version = {json.dumps(requirement)} }}\')\n'
        '        elif name == "sunrise-mod-api" or (isinstance(spec, dict) and spec.get("package") == "sunrise-mod-api"):',
    )
    replace_once(
        '    return "\\n".join(lines) + "\\n"\n\n\ndef own_crates',
        '    for name, (dep_path, requirement) in (native_dependencies or {}).items():\n'
        '        if name not in cargo.get("dependencies", {}):\n'
        '            lines.append(f\'{name} = {{ path = {json.dumps(dep_path.as_posix())}, package = "smod-{name}", version = {json.dumps(requirement)} }}\')\n'
        '    return "\\n".join(lines) + "\\n"\n\n\ndef own_crates',
    )
    replace_once(
        '                  built: list, from_horizon: list, mixins: list, check: bool = False) -> None:',
        '                  built: list, from_horizon: list, mixins: list, check: bool = False,\n'
        '                  available: dict[str, tuple[Path, str]] | None = None) -> None:',
    )
    replace_once(
        '    (work / "Cargo.toml").write_text(package_manifest(mod_id, version, cargo, work, "dylib"))',
        '    linked = {}\n'
        '    for name, requirement in manifest.get("dependencies", {}).items():\n'
        '        dependency = (available or {}).get(name)\n'
        '        optional = isinstance(requirement, dict) and requirement.get("optional", False)\n'
        '        if dependency is None:\n'
        '            if optional:\n'
        '                continue\n'
        '            sys.exit(f"{mod_id}: required native dependency {name!r} was not staged first")\n'
        '        version_requirement = requirement if isinstance(requirement, str) else requirement.get("version")\n'
        '        if not isinstance(version_requirement, str):\n'
        '            sys.exit(f"{mod_id}: native dependency {name!r} has no version requirement")\n'
        '        linked[name] = (dependency[0], version_requirement)\n'
        '    (work / "Cargo.toml").write_text(package_manifest(mod_id, version, cargo, work, "dylib", linked))',
    )
    replace_once(
        '    built_as = f"{commit} {mod_id} {version} {release} {package_digest(path)} none"',
        '    linked_field = ",".join(f"{name}={hashlib.sha256((available or {})[name][1].encode()).hexdigest()}"\n'
        '                            for name in sorted(linked)) or "none"\n'
        '    built_as = f"{commit} {mod_id} {version} {release} {package_digest(path)} {linked_field}"',
    )
    replace_once(
        '    built.append((mod_id, version, f"{built_as} unwind", [(mod_id, path)], False))\n'
        '    if horizon:',
        '    built.append((mod_id, version, f"{built_as} unwind", [(mod_id, path)], False))\n'
        '    if available is not None:\n'
        '        available[mod_id] = (work, f"{built_as} unwind")\n'
        '    if horizon:',
    )
    replace_once(
        '    built, from_horizon, refused, mixins = [], [], {}, []\n'
        '    for path in packages:',
        '    built, from_horizon, refused, mixins = [], [], {}, []\n'
        '    available = {}\n'
        '    for path in packages:',
    )
    replace_once(
        '            stage_package(path, folder, template, commit, release, abi, built, from_horizon, mixins, check)',
        '            stage_package(path, folder, template, commit, release, abi, built, from_horizon, mixins, check, available)',
    )
    marker = 'ID = re.compile(r"[a-z0-9][a-z0-9_]{0,63}")\n'
    if text.count(marker) != 1:
        raise RuntimeError("android_native_sdk.py no longer has the native mod ID anchor")
    text = text.replace(marker, marker + "NATIVE_MOD_DEPENDENCIES = True\n", 1)
    path.write_text(text, encoding="utf-8")


def manifest(path: pathlib.Path) -> dict:
    with zipfile.ZipFile(path) as archive:
        name = "sunrise-mod.toml" if "sunrise-mod.toml" in archive.namelist() else "horizon-mod.toml"
        return tomllib.loads(archive.read(name).decode("utf-8"))


def dependency_order(target: pathlib.Path, packages: list[pathlib.Path]) -> list[pathlib.Path]:
    by_id, manifests = {}, {}
    target_manifest = manifest(target)
    for path in packages:
        package = target_manifest if path == target else manifest(path)
        mod_id = package["id"]
        if mod_id in by_id:
            raise ValueError(f"duplicate mod id {mod_id!r}")
        by_id[mod_id] = path
        manifests[mod_id] = package

    ordered, complete, active = [], set(), []

    def visit(mod_id: str) -> None:
        if mod_id in complete:
            return
        if mod_id in active:
            cycle = active[active.index(mod_id):] + [mod_id]
            raise ValueError(f"native dependency cycle: {' -> '.join(cycle)}")
        active.append(mod_id)
        for dependency, requirement in sorted(manifests[mod_id].get("dependencies", {}).items()):
            if dependency not in by_id:
                optional = isinstance(requirement, dict) and requirement.get("optional", False)
                if optional:
                    continue
                raise ValueError(f"{mod_id}: required native dependency {dependency!r} is missing from inputs")
            visit(dependency)
        active.pop()
        complete.add(mod_id)
        ordered.append(by_id[mod_id])

    visit(target_manifest["id"])
    return ordered
