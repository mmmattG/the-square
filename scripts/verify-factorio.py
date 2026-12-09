#!/usr/bin/env python3
"""Headless Factorio verification for The Square (both vanilla Base and Space Age).

Checks what pure-Lua unit tests and `factorio --create` alone cannot catch:
  1. Factorio data stage loads cleanly with `--check-unused-prototype-data`.
  2. Every graphic file referenced by `the-square-*` prototypes (including
     auto-generated Space Age recycling recipes) exists on disk, and every PNG's
     pixel dimensions cover the prototype's declared icon_size / size / width x height.
  3. Every runtime tile, item, fluid, entity, technology, GUI sprite, rich-text
     icon, and utility sound referenced by `lib/`, `settings.lua`, and `locale/`
     resolves to a real prototype in Factorio's data.raw.
  4. `factorio --create` initializes a fresh save with zero load or control errors.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
MOD_PATH_RE = re.compile(r'^__([^/]+)__/(.+)$')
DISPLAY_SPRITE_RE = re.compile(r'(?:\bsprite|[A-Z_]+_SPRITE)\s*=\s*["\']([^"\']+)["\']')
RICH_ICON_RE = re.compile(r'\[(img|item|fluid|entity|technology|recipe|tile)=([^\]]+)\]')
UTILITY_SOUND_RE = re.compile(r'path\s*=\s*["\']utility/([a-zA-Z0-9_-]+)["\']')
ERROR_LINE_RE = re.compile(
    r'Failed to load mods|Error while loading .* prototype|Error while running event|'
    r'non-recoverable error|stack traceback|Unused prototype data',
    re.I,
)


def discover_factorio() -> tuple[Path | None, Path | None]:
    binary = Path(os.environ['FACTORIO']).expanduser() if os.environ.get('FACTORIO') else None
    if binary is None:
        found = shutil.which('factorio')
        if found:
            binary = Path(found)
        else:
            candidates = [
                Path('/Applications/Factorio.app/Contents/MacOS/factorio'),
                Path.home() / 'Library/Application Support/Steam/steamapps/common/Factorio/factorio.app/Contents/MacOS/factorio',
                Path.home() / '.local/share/Steam/steamapps/common/Factorio/bin/x64/factorio',
                Path.home() / '.steam/steam/steamapps/common/Factorio/bin/x64/factorio',
            ]
            binary = next((p for p in candidates if p.is_file()), None)

    data_dir = Path(os.environ['FACTORIO_DATA_DIR']).expanduser() if os.environ.get('FACTORIO_DATA_DIR') else None
    if data_dir is None and binary is not None:
        for candidate in (
            binary.resolve().parents[2] / 'data',
            binary.resolve().parents[1] / 'data',
        ):
            if (candidate / 'base/info.json').is_file() and (candidate / 'core').is_dir():
                data_dir = candidate
                break

    return binary, data_dir


def read_png_dimensions(path: Path) -> tuple[int, int]:
    header = path.read_bytes()[:24]
    if header[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError(f'Not a valid PNG file: {path}')
    return struct.unpack('>II', header[16:24])


def resolve_mod_asset(reference: str, data_dir: Path, repo: Path, mod_name: str) -> Path | None:
    match = MOD_PATH_RE.fullmatch(reference)
    if not match:
        return None
    owner, relative = match.groups()
    if owner in ('.', '..') or '\\' in owner or '\\' in relative:
        return None
    root = repo if owner == mod_name else data_dir / owner
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()):
        return None
    return target


def validate_prototype_assets(raw: dict, mod_name: str, data_dir: Path, repo: Path) -> list[str]:
    errors: list[str] = []
    prefix = mod_name + '-'
    png_cache: dict[Path, tuple[int, int]] = {}

    def check_file(proto_id: str, field: str, reference: str, bounds: tuple[int, int, int, int] | None):
        target = resolve_mod_asset(reference, data_dir, repo, mod_name)
        if target is None or not target.is_file():
            errors.append(f'{proto_id}.{field}: missing file {reference}')
            return
        if target.suffix.lower() != '.png' or bounds is None:
            return
        if target not in png_cache:
            try:
                png_cache[target] = read_png_dimensions(target)
            except ValueError as exc:
                errors.append(f'{proto_id}.{field}: {exc}')
                return
        img_w, img_h = png_cache[target]
        x, y, req_w, req_h = bounds
        if req_w <= 0 or req_h <= 0 or x < 0 or y < 0 or x + req_w > img_w or y + req_h > img_h:
            errors.append(
                f'{proto_id}.{field}: {reference} is {img_w}x{img_h}, '
                f'cannot satisfy rect ({x}, {y}, {req_w}x{req_h})'
            )

    def extract_sprite_bounds(obj: dict) -> tuple[int, int, int, int] | None:
        size = obj.get('size')
        if isinstance(size, int):
            w = h = size
        elif isinstance(size, list) and len(size) >= 2:
            w, h = int(size[0]), int(size[1])
        elif 'width' in obj and 'height' in obj:
            w, h = int(obj['width']), int(obj['height'])
        else:
            return None
        pos = obj.get('position')
        if isinstance(pos, list) and len(pos) >= 2:
            x, y = int(pos[0]), int(pos[1])
        else:
            x, y = int(obj.get('x', 0)), int(obj.get('y', 0))
        return (x, y, w, h)

    def walk(proto_id: str, obj, path: str = '', inherited_icon_size: int = 64):
        if isinstance(obj, dict):
            current_icon_size = int(obj.get('icon_size', inherited_icon_size))
            if isinstance(obj.get('icon'), str):
                check_file(proto_id, f'{path}icon', obj['icon'], (0, 0, current_icon_size, current_icon_size))
            if isinstance(obj.get('filename'), str):
                check_file(proto_id, f'{path}filename', obj['filename'], extract_sprite_bounds(obj))
            if isinstance(obj.get('filenames'), list):
                bounds = extract_sprite_bounds(obj)
                for idx, fname in enumerate(obj['filenames']):
                    if isinstance(fname, str):
                        check_file(proto_id, f'{path}filenames[{idx}]', fname, bounds)
            for key, value in obj.items():
                walk(proto_id, value, f'{path}{key}.', current_icon_size)
        elif isinstance(obj, list):
            for idx, value in enumerate(obj):
                walk(proto_id, value, f'{path}[{idx}].', inherited_icon_size)

    checked = 0
    for kind, group in sorted(raw.items()):
        for name, prototype in sorted(group.items()):
            if name.startswith(prefix):
                checked += 1
                walk(f'{kind}/{name}', prototype)

    if checked == 0:
        errors.append(f'No prototypes starting with {prefix} found in data-raw-dump.json')

    return errors


def collect_catalog_references(repo: Path) -> list[tuple[str, ...]]:
    lua = os.environ.get('LUA') or shutil.which('luajit') or shutil.which('lua')
    if not lua:
        raise RuntimeError('Expected lua or luajit in PATH to inspect mod catalogs.')
    script = r'''
package.path = "./?.lua;./?/init.lua;" .. package.path
local pc = require("lib.planet_catalog")
local mld = require("lib.managed_line_definitions")
local er = require("lib.expansion_research")
for _, pname in ipairs(pc.SUPPORTED_PLANETS) do
  local p = pc.get(pname)
  if p.floor_tile_name then print("TILE\t" .. pname .. "\t" .. p.floor_tile_name) end
  for _, r in ipairs(p.native_free_resources or {}) do
    print("RES\t" .. pname .. "\t" .. r.kind .. "\t" .. r.resource)
    if r.unlock_technology then print("TECH\t" .. pname .. "\t" .. r.unlock_technology) end
  end
  for _, r in ipairs(p.opt_in_egress_resources or {}) do
    print("RES\t" .. pname .. "\t" .. r.kind .. "\t" .. r.resource)
    if r.unlock_technology then print("TECH\t" .. pname .. "\t" .. r.unlock_technology) end
  end
  for _, t in ipairs(p.starter_research or {}) do
    print("TECH\t" .. pname .. "\t" .. t)
  end
  for _, e in ipairs(p.starter_entities or {}) do
    print("ENTITY\t" .. pname .. "\t" .. e.name)
    for _, it in ipairs(e.items or {}) do
      print("ITEM\t" .. pname .. "\t" .. it.name)
    end
  end
  if p.expansion_research then
    print("SCIPACK\t" .. pname .. "\t" .. p.expansion_research.science_pack)
  end
end
for _, band in ipairs(er.BANDS or {}) do
  for _, ing in ipairs(band.ingredients or {}) do
    print("SCIPACK\tnauvis\t" .. ing[1])
  end
end
for _, u in ipairs(mld.UPGRADE_TECHNOLOGIES) do
  local scope = u.space_age_only and "space-age" or "nauvis"
  print("TECH\t" .. scope .. "\t" .. u.prerequisite)
  if u.belt_item then print("ITEM\t" .. scope .. "\t" .. u.belt_item) end
end
for _, t in ipairs(mld.ITEM_TIERS) do
  local scope = t.space_age_only and "space-age" or "nauvis"
  print("ITEM\t" .. scope .. "\t" .. t.transport_belt)
  print("ITEM\t" .. scope .. "\t" .. t.underground_belt)
end
'''
    output = subprocess.check_output([lua, '-e', script], cwd=repo, text=True)
    return [tuple(line.split('\t')) for line in output.splitlines() if line]


def validate_runtime_references(raw: dict, mode: str, repo: Path) -> list[str]:
    errors: list[str] = []
    item_like = set()
    for group_name in ('item', 'tool', 'capsule', 'module', 'ammo', 'armor', 'gun', 'item-with-entity-data'):
        item_like.update(raw.get(group_name, {}).keys())

    entities = set()
    for group in raw.values():
        for name, proto in group.items():
            if isinstance(proto, dict) and ('collision_box' in proto or 'selection_box' in proto or 'minable' in proto):
                entities.add(name)

    tiles = set(raw.get('tile', {}).keys())
    fluids = set(raw.get('fluid', {}).keys())
    technologies = set(raw.get('technology', {}).keys())
    sprites = set(raw.get('sprite', {}).keys())
    utility_sprites = set(raw.get('utility-sprites', {}).get('default', {}).keys())
    utility_sounds = set(raw.get('utility-sounds', {}).get('default', {}).keys())

    # Background tile setting values
    settings_text = (repo / 'settings.lua').read_text()
    bg_block = settings_text.split('allowed_values')[1].split('}')[0]
    for tile in re.findall(r'"([a-z0-9-]+)"', bg_block):
        if tile != 'checkerboard' and tile not in tiles:
            errors.append(f'settings.lua: missing tile prototype {tile}')

    # Catalog & managed line references
    for entry in collect_catalog_references(repo):
        tag, scope = entry[0], entry[1]
        if mode == 'base' and scope != 'nauvis':
            continue
        if tag == 'TILE' and entry[2] not in tiles:
            errors.append(f'catalog ({scope}): missing tile {entry[2]}')
        elif tag == 'RES':
            kind, resource = entry[2], entry[3]
            if kind == 'item' and resource not in item_like:
                errors.append(f'catalog ({scope}): missing item resource {resource}')
            elif kind == 'fluid' and resource not in fluids:
                errors.append(f'catalog ({scope}): missing fluid resource {resource}')
        elif tag == 'TECH' and entry[2] not in technologies:
            errors.append(f'catalog ({scope}): missing technology {entry[2]}')
        elif tag == 'ENTITY' and entry[2] not in entities:
            errors.append(f'catalog ({scope}): missing entity {entry[2]}')
        elif tag in ('ITEM', 'SCIPACK') and entry[2] not in item_like:
            errors.append(f'catalog ({scope}): missing item {entry[2]}')

    # GUI sprites & sounds in lib/
    for path in sorted((repo / 'lib').glob('*.lua')):
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            if line.lstrip().startswith('--'):
                continue
            for match in DISPLAY_SPRITE_RE.finditer(line):
                ref = match.group(1)
                if ref.endswith(('/', '.')):
                    continue
                if '/' in ref:
                    kind, name = ref.split('/', 1)
                    if kind == 'item' and name not in item_like:
                        errors.append(f'{path.relative_to(repo)}:{lineno}: missing sprite {ref}')
                    elif kind == 'fluid' and name not in fluids:
                        errors.append(f'{path.relative_to(repo)}:{lineno}: missing sprite {ref}')
                    elif kind == 'tile' and name not in tiles:
                        errors.append(f'{path.relative_to(repo)}:{lineno}: missing sprite {ref}')
                    elif kind == 'utility' and name not in utility_sprites:
                        errors.append(f'{path.relative_to(repo)}:{lineno}: missing sprite {ref}')
                elif ref not in sprites:
                    errors.append(f'{path.relative_to(repo)}:{lineno}: missing sprite prototype {ref}')
            for match in UTILITY_SOUND_RE.finditer(line):
                sound = match.group(1)
                if sound not in utility_sounds:
                    errors.append(f'{path.relative_to(repo)}:{lineno}: missing utility sound utility/{sound}')

    # Locale rich-text icons
    for path in sorted((repo / 'locale').rglob('*.cfg')):
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            for match in RICH_ICON_RE.finditer(line):
                tag, value = match.groups()
                ref = value if tag == 'img' else f'{tag}/{value}'
                if '/' in ref:
                    kind, name = ref.split('/', 1)
                    if kind == 'tile' and name not in tiles:
                        errors.append(f'{path.relative_to(repo)}:{lineno}: missing locale icon {ref}')
                    elif kind == 'item' and name not in item_like:
                        errors.append(f'{path.relative_to(repo)}:{lineno}: missing locale icon {ref}')
                    elif kind == 'fluid' and name not in fluids:
                        errors.append(f'{path.relative_to(repo)}:{lineno}: missing locale icon {ref}')

    return errors


def verify_mode(binary: Path, data_dir: Path, artifact: Path, mod_name: str, mode: str) -> list[str]:
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix=f'the-square-verify-{mode}-') as tmp:
        work = Path(tmp)
        mods = work / 'mods'
        mods.mkdir()
        shutil.copy2(artifact, mods)
        mod_names = ['base', 'elevated-rails', 'quality', 'recycler', 'space-age', mod_name]
        (mods / 'mod-list.json').write_text(json.dumps({
            'mods': [
                {'name': name, 'enabled': name in ('base', mod_name) or mode == 'space-age'}
                for name in mod_names
            ]
        }))
        write_data = work / 'write-data'
        write_data.mkdir()
        config = work / 'config.ini'
        config.write_text(f'[path]\nread-data={data_dir.resolve().as_posix()}\nwrite-data={write_data.as_posix()}\n')

        dump = subprocess.run(
            [str(binary), '--dump-data', '--check-unused-prototype-data',
             '--config', str(config), '--mod-directory', str(mods), '--disable-audio'],
            capture_output=True, text=True,
        )
        if dump.returncode != 0:
            errors.append(f'[{mode}] --dump-data exited with {dump.returncode}:\n{dump.stdout}\n{dump.stderr}')
            return errors
        for line in (dump.stdout + '\n' + dump.stderr).splitlines():
            if ERROR_LINE_RE.search(line) and (mod_name in line or 'Failed to load' in line):
                errors.append(f'[{mode}] --dump-data log: {line.strip()}')

        dump_json = write_data / 'script-output/data-raw-dump.json'
        if not dump_json.is_file():
            errors.append(f'[{mode}] Factorio did not produce data-raw-dump.json')
            return errors

        raw = json.loads(dump_json.read_text())
        for issue in validate_prototype_assets(raw, mod_name, data_dir, REPO):
            errors.append(f'[{mode}] {issue}')
        for issue in validate_runtime_references(raw, mode, REPO):
            errors.append(f'[{mode}] {issue}')

        save_path = work / 'verify.zip'
        create = subprocess.run(
            [str(binary), '--create', str(save_path),
             '--config', str(config), '--mod-directory', str(mods), '--disable-audio'],
            capture_output=True, text=True,
        )
        if create.returncode != 0:
            errors.append(f'[{mode}] --create exited with {create.returncode}:\n{create.stdout}\n{create.stderr}')
        for line in (create.stdout + '\n' + create.stderr).splitlines():
            if ERROR_LINE_RE.search(line):
                errors.append(f'[{mode}] --create log: {line.strip()}')

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('base', 'space-age', 'both'), default='both')
    args = parser.parse_args()

    binary, data_dir = discover_factorio()
    if not binary or not binary.is_file():
        print('error: Factorio binary not found; set FACTORIO=/path/to/factorio', file=sys.stderr)
        return 127
    if not data_dir or not (data_dir / 'base/info.json').is_file():
        print('error: Factorio data dir not found; set FACTORIO_DATA_DIR=/path/to/Factorio/data', file=sys.stderr)
        return 127

    mod_name = json.loads((REPO / 'info.json').read_text())['name']
    artifact = Path(subprocess.check_output(['sh', str(REPO / 'scripts/build-mod.sh')], cwd=REPO, text=True).strip())

    modes = ['base', 'space-age'] if args.mode == 'both' else [args.mode]
    if 'space-age' in modes and not (data_dir / 'space-age/info.json').is_file():
        modes.remove('space-age')
        print('note: Space Age DLC not installed; skipping space-age mode')

    all_errors: list[str] = []
    for mode in modes:
        print(f'Verifying {mode}...')
        all_errors.extend(verify_mode(binary, data_dir, artifact, mod_name, mode))

    if all_errors:
        print('FAIL Factorio verification:', file=sys.stderr)
        for err in all_errors:
            print(f'  - {err}', file=sys.stderr)
        return 1

    print(f'PASS Factorio verification ({", ".join(modes)})')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
