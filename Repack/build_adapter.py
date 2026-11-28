"""Build the x64 SDL2 display adapter for the verified Steam executable."""

import argparse
import json
import os
import re
import struct
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from stage_text import PROJECT, read_json, sha

WORKSPACE = PROJECT.parents[1]
AMEND = PROJECT / "Repack"
SHARED = WORKSPACE / "Projects/avadon-the-black-fortress/Repack/native"
MINHOOK = WORKSPACE / "Tools/native/MinHook"
MINHOOK_COMMIT = "c3fcafdc10146beb5919319d0683e44e3c30d537"
EXPORT = re.compile(r"^\s*(\d+)\s+[\dA-Fa-f]+\s+[\dA-Fa-f]{8}\s+(SDL_[A-Za-z_0-9]+)(?:\s|$)")


def msvc():
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    result = subprocess.check_output([
        str(vswhere), "-latest", "-products", "*", "-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath",
    ], text=True).strip()
    if not result:
        raise FileNotFoundError("MSVC x64 build tools are unavailable")
    vc = Path(result) / "VC"
    version = (vc / "Auxiliary/Build/Microsoft.VCToolsVersion.default.txt").read_text().strip()
    return vc / "Auxiliary/Build/vcvars64.bat", vc / "Tools/MSVC" / version / "bin/Hostx64/x64/dumpbin.exe"


def list_exports(dumpbin, dll):
    result = subprocess.check_output([str(dumpbin), "/nologo", "/exports", str(dll)], text=True)
    exports = {match[2]: int(match[1]) for line in result.splitlines() if (match := EXPORT.match(line))}
    if len(exports) < 300 or "SDL_Init" not in exports:
        raise ValueError(f"Could not enumerate SDL2 exports from {dll}")
    return exports


def prepare(build, exe, sdl, dumpbin):
    layout = read_json(AMEND / "runtime_layout.json")
    if sha(exe) != layout["sha256"]:
        raise ValueError("Unsupported Queen's Wish executable")
    executable = exe.read_bytes()
    pe, = struct.unpack_from("<I", executable, 0x3C)
    section_count, = struct.unpack_from("<H", executable, pe + 6)
    optional_size, = struct.unpack_from("<H", executable, pe + 20)
    image_size, = struct.unpack_from("<I", executable, pe + 24 + 56)
    layout_rva = next(int(row["address"], 16) - 0x140000000 for row in layout["functions"]
                      if row["role"].startswith("Text layout"))
    for index in range(section_count):
        section = pe + 24 + optional_size + 40 * index
        rva, size, pointer = struct.unpack_from("<III", executable, section + 12)
        if rva <= layout_rva and layout_rva + 16 <= rva + size:
            offset = pointer + layout_rva - rva
            break
    else:
        raise ValueError("Verified layout is outside file-backed PE sections")
    signature = executable[offset:offset + 16]
    values = lambda data: ", ".join(f"0x{value:02x}" for value in data)
    (build / "build_signature.hpp").write_text(
        "#pragma once\n#include <array>\n"
        f"constexpr size_t verified_file_size = {len(executable)};\n"
        f"constexpr size_t verified_image_size = {image_size};\n"
        f"constexpr std::array<unsigned char, 32> verified_hash = "
        f"{{{values(bytes.fromhex(layout['sha256']))}}};\n"
        f"constexpr std::array<unsigned char, 16> layout_prologue = {{{values(signature)}}};\n",
        encoding="ascii",
    )
    exports = list_exports(dumpbin, sdl)
    lines = ["LIBRARY SDL2", "EXPORTS"]
    imports = ["LIBRARY SDL2_original.dll", "EXPORTS"]
    declarations, stubs = [], []
    for name, ordinal in sorted(exports.items(), key=lambda item: item[1]):
        if name == "SDL_Init":
            lines.append(f"    {name} @{ordinal}")
            continue
        stub = f"sdl_export_{ordinal}"
        lines.append(f"    {name}={stub} @{ordinal}")
        imports.append(f"    {name} @{ordinal}")
        declarations.append(f"EXTERN __imp_{name}:QWORD")
        stubs.extend((f"{stub} PROC", f"    jmp QWORD PTR [__imp_{name}]", f"{stub} ENDP"))
    (build / "sdl2.def").write_text("\n".join(lines) + "\n", encoding="ascii")
    (build / "original.def").write_text("\n".join(imports) + "\n", encoding="ascii")
    (build / "forwards.asm").write_text(
        "\n".join([*declarations, ".code", *stubs, "END", ""]), encoding="ascii",
    )
    return exports


def compile_adapter(build, environment, enhancement=False):
    def quote(path):
        return f'"{path}"'

    objects = []
    commands = [
        f"call {quote(environment)} >nul",
        "lib /nologo /def:original.def /machine:x64 /out:original.lib",
        "ml64 /nologo /c /Foforwards.obj forwards.asm",
    ]
    for source in ("buffer", "hook", "trampoline", "hde/hde64"):
        obj = build / (Path(source).name + ".obj")
        file = MINHOOK / "src" / (source + ".c")
        commands.append(f"cl /nologo /c /O2 /MT /TC /I{quote(MINHOOK / 'include')} "
                        f"{quote(file)} /Fo{quote(obj)}")
        objects.append(quote(obj))
    includes = " ".join("/I" + quote(path) for path in (build, MINHOOK / "include", SHARED))
    defines = ""
    if enhancement:
        source = quote(AMEND / "native/enhancement_movement.asm")
        commands.append(f"ml64 /nologo /c /Foenhancement_movement.obj {source}")
        objects.append("enhancement_movement.obj")
        defines = "/DQUEEN_WISH_ENHANCEMENT"
    adapter = quote(AMEND / "native/adapter.cpp")
    commands.append(f"cl /nologo /std:c++17 /utf-8 /O2 /MT /EHsc {defines} {includes} {adapter} "
                    f"/LD {' '.join(objects)} forwards.obj original.lib "
                    "/link /DEF:sdl2.def /OUT:SDL2.dll")
    script = build / "compile.cmd"
    script.write_text("@echo off\n" + "".join(command + "\nif errorlevel 1 exit /b 1\n"
                                               for command in commands), encoding="utf-8")
    result = subprocess.run(["cmd.exe", "/d", "/c", str(script)], cwd=build, capture_output=True)
    if result.returncode:
        details = (result.stdout + result.stderr).decode("utf-8", errors="replace")
        lines = details.splitlines()
        raise RuntimeError("\n".join(lines[:12] + lines[-4:] if len(lines) > 16 else lines))


def build_adapter(output, reference_trial=None, enhancement=False):
    game = (PROJECT / "Game").resolve()
    sdl = game / "SDL2.dll"
    if reference_trial is not None:
        reference = read_json(reference_trial / "TEST_MANIFEST.json")
        sdl = game / "SDL2_original.dll"
        if sha(sdl) != reference["adapter"]["original_sdl_sha256"]:
            raise ValueError("Original SDL library differs from the reference trial")
    output = output.resolve()
    if output.exists() or output.is_relative_to(game):
        raise ValueError("Expected a new build directory outside the installed game")
    if subprocess.check_output(["git", "-C", str(MINHOOK), "rev-parse", "HEAD"],
                               text=True).strip() != MINHOOK_COMMIT:
        raise ValueError("MinHook source differs from the known revision")
    environment, dumpbin = msvc()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".qw-adapter-", dir=output.parent) as temporary:
        build = Path(temporary)
        expected = prepare(build, game / "Queen's Wish.exe", sdl, dumpbin)
        compile_adapter(build, environment, enhancement)
        actual = list_exports(dumpbin, build / "SDL2.dll")
        if expected != actual:
            raise ValueError(f"Forwarder exports differ: {sorted(expected.keys() ^ actual.keys())}")
        binary = build / "SDL2.dll"
        data = binary.read_bytes()
        pe, = struct.unpack_from("<I", data, 0x3C)
        if struct.unpack_from("<H", data, pe + 4) != (0x8664,):
            raise ValueError("Adapter DLL was not built for x64")
        report = dict(status="build_verified", export_count=len(actual),
                      original_sdl_sha256=sha(sdl), adapter_sha256=sha(binary))
        if enhancement:
            report["enhancement"] = True
        payload = build / "payload"
        payload.mkdir()
        binary.rename(payload / binary.name)
        (payload / "adapter_build.json").write_text(json.dumps(report, indent=2) + "\n",
                                                   encoding="utf-8")
        payload.rename(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--reference-trial", type=Path)
    parser.add_argument("--enhancement", action="store_true")
    args = parser.parse_args()
    print(json.dumps(build_adapter(args.out, args.reference_trial, args.enhancement)))
