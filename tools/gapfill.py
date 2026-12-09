#!/usr/bin/env python3
"""Strings Odoo has no French for yet: export them for translation, import the translations.

    gapfill.py export MODULES_FILE OUT_DIR [--chunks 8] [--pot DB_EXPORT.pot]
        MODULES_FILE: one Odoo module name per line (e.g. the installed modules of the demo db:
        psql -d <db> -Atc "select name from ir_module_module where state='installed'").
        Writes OUT_DIR/in_<n>.json: [{id, module, msgid, where, fr_po}], strings that are English for a
        fr_CA user (empty in fr.po and fr_CA.po, not already in tools/gapfill_fr_CA.po).
        --pot: a template exported from a database (odoo-bin i18n export -l pot -o x.pot -- <modules>).
        Odoo's own .pot files lag behind its code: strings added since are in no .pot nor fr.po.
        They are taken from this export with their references, which the build needs to place them.

    gapfill.py import OUT_DIR
        Reads OUT_DIR/in_<n>.json + OUT_DIR/out_<n>.json ({"<id>": "<Québec French>"}) and adds the
        entries to tools/gapfill_fr_CA.po (msgctxt = module). Run tools/build_overrides.py afterwards.

Usage (Odoo 20 venv, isolated mode): ~/Odoo/versions/20.0/.venv/bin/python -I tools/gapfill.py ...
"""

import argparse
import functools
import glob
import json
import os
import re
import sys

import polib

HERE = os.path.dirname(os.path.abspath(__file__))
GAPFILL = os.path.join(HERE, 'gapfill_fr_CA.po')
KEEP_L10N = ('l10n_ca',)
# Sample marketing copy and developer docs: not worth translating for demos.
SKIP_MODULES = {'mass_mailing_themes', 'api_doc'}


def translated(path):
    if not os.path.exists(path):
        return set()
    return {e.msgid for e in polib.pofile(path) if e.msgstr or any(e.msgstr_plural.values())}


def wanted(module, entry):
    if not re.search(r'[A-Za-z]{2}', entry.msgid) or entry.msgid_plural:
        return False
    if entry.occurrences and all(o[0].startswith('model:ir.module.module,') for o in entry.occurrences):
        return False  # app store descriptions
    if entry.occurrences and all(o[0].endswith('web/icons.py') for o in entry.occurrences):
        return False  # icon search keywords: Odoo keeps them English (searched in English)
    return True


def own_occurrences(module, entry):
    """References of a multi-module export that belong to ``module`` (its xmlids, its files)."""
    return [(ref, line) for ref, line in entry.occurrences
            if ref.split(':', 2)[-1].startswith(f'{module}.') or f'addons/{module}/' in ref]


def export_db_pot(args, modules, known, items):
    """Strings of a database export that no fr.po / fr_CA.po / .pot of Odoo has (new in the code)."""
    for entry in polib.pofile(args.pot):
        first = (entry.comment or '').split('\n', 1)[0]
        if not first.startswith('module'):
            continue
        for module in re.findall(r'\w+', first.split(':', 1)[1]):
            if (module not in modules or module in SKIP_MODULES
                    or (module.startswith('l10n_') and not module.startswith(KEEP_L10N))):
                continue
            i18n = module_i18n(args.odoo, module)
            if not i18n or (module, entry.msgid) in known or not wanted(module, entry):
                continue
            pot = os.path.join(i18n, f'{module}.pot')
            if entry.msgid in pot_msgids(pot) or entry.msgid in translated(os.path.join(i18n, 'fr_CA.po')):
                continue  # Odoo's .pot has it: the regular export covers it
            occurrences = own_occurrences(module, entry)
            if not occurrences:
                continue
            flags = [line for line in (entry.comment or '').split('\n') if line.startswith('odoo-')]
            items.append({'module': module, 'msgid': entry.msgid,
                          'where': [o[0] for o in occurrences[:2]], 'fr_po': None,
                          'occurrences': occurrences,
                          'comment': '\n'.join([f'module: {module}'] + flags)})
            known.add((module, entry.msgid))


@functools.cache
def pot_msgids(path):
    return {e.msgid for e in polib.pofile(path)} if os.path.exists(path) else set()


@functools.cache
def module_i18n(odoo, module):
    for root in ('odoo/odoo/addons', 'odoo/addons', 'enterprise'):
        path = os.path.join(odoo, root, module, 'i18n')
        if os.path.isdir(path):
            return path
    return None


def export(args):
    modules = set(open(args.modules_file).read().split())
    known = {(e.msgctxt, e.msgid) for e in polib.pofile(GAPFILL)} if os.path.exists(GAPFILL) else set()
    items = []
    for root in ('odoo/odoo/addons', 'odoo/addons', 'enterprise'):
        for pot in sorted(glob.glob(os.path.join(args.odoo, root, '*', 'i18n', '*.pot'))):
            module = pot.split(os.sep)[-3]
            if (module not in modules or module in SKIP_MODULES
                    or (module.startswith('l10n_') and not module.startswith(KEEP_L10N))):
                continue
            i18n = os.path.dirname(pot)
            fr_po = os.path.join(i18n, 'fr.po')
            done = translated(fr_po) | translated(os.path.join(i18n, 'fr_CA.po'))
            for entry in polib.pofile(pot):
                if entry.msgid in done or entry.msgid_plural or (module, entry.msgid) in known:
                    continue
                if entry.occurrences and all(o[0].startswith('model:ir.module.module,description')
                                             for o in entry.occurrences):
                    continue  # app store descriptions
                if entry.occurrences and all(o[0].endswith('web/icons.py') for o in entry.occurrences):
                    continue  # icon search keywords: Odoo keeps them English (searched in English)
                if not re.search(r'[A-Za-z]{2}', entry.msgid):
                    continue
                items.append({'module': module, 'msgid': entry.msgid,
                              'where': [o[0] for o in entry.occurrences[:2]],
                              'fr_po': fr_po if os.path.exists(fr_po) else None})
    if args.pot:
        export_db_pot(args, modules, known, items)
    for index, item in enumerate(items):
        item['id'] = index
    os.makedirs(args.out_dir, exist_ok=True)
    words = sum(len(i['msgid'].split()) for i in items)
    target = words / max(args.chunks, 1)
    chunks, size = [[]], 0
    for item in items:
        if size > target and len(chunks) < args.chunks:
            chunks.append([])
            size = 0
        chunks[-1].append(item)
        size += len(item['msgid'].split())
    for n, chunk in enumerate(c for c in chunks if c):
        with open(os.path.join(args.out_dir, f'in_{n}.json'), 'w', encoding='utf-8') as fh:
            json.dump(chunk, fh, ensure_ascii=False, indent=1)
    print(f'{len(items)} string(s), {words} words -> {args.out_dir}/in_*.json')
    return 0


def import_(args):
    po = polib.pofile(GAPFILL, wrapwidth=0) if os.path.exists(GAPFILL) else polib.POFile(wrapwidth=0)
    if not os.path.exists(GAPFILL):
        po.header = ('Québec French for strings Odoo has not translated yet (English in fr.po).\n'
                     'msgctxt = Odoo module. Filled with tools/gapfill.py; read by tools/build_overrides.py.')
        po.metadata = {'Language': 'fr_CA', 'Content-Type': 'text/plain; charset=UTF-8'}
    existing = {(e.msgctxt, e.msgid): e for e in po}
    added = updated = 0
    for in_path in sorted(glob.glob(os.path.join(args.out_dir, 'in_*.json'))):
        out_path = in_path.replace('in_', 'out_')
        if not os.path.exists(out_path):
            print(f'missing {out_path}')
            return 1
        with open(in_path, encoding='utf-8') as fh:
            source = {str(i['id']): i for i in json.load(fh)}
        with open(out_path, encoding='utf-8') as fh:
            result = json.load(fh)
        for key, text in result.items():
            item = source.get(key)
            if not item or not isinstance(text, str) or not text.strip():
                continue
            if item['where'] and all(w.endswith('web/icons.py') for w in item['where']):
                continue  # icon search keywords stay English, see export
            entry = existing.get((item['module'], item['msgid']))
            if entry:
                updated += entry.msgstr != text
                entry.msgstr = text
            else:
                entry = polib.POEntry(msgctxt=item['module'], msgid=item['msgid'], msgstr=text)
                po.append(entry)
                existing[(item['module'], item['msgid'])] = entry
                added += 1
            if item.get('occurrences'):
                # a string Odoo's fr.po does not have yet: the build places it with these references
                entry.occurrences = [tuple(o) for o in item['occurrences']]
                entry.comment = item['comment']
    po.sort(key=lambda e: (e.msgctxt or '', e.msgid))
    po.save(GAPFILL)
    print(f'{added} added, {updated} updated -> {GAPFILL} ({len(po)} entries)')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--odoo', default=os.path.expanduser('~/Odoo/versions/20.0'))
    sub = parser.add_subparsers(dest='command', required=True)
    exp = sub.add_parser('export')
    exp.add_argument('modules_file')
    exp.add_argument('out_dir')
    exp.add_argument('--chunks', type=int, default=8)
    exp.add_argument('--pot', help='template exported from a database, for strings newer than Odoo\'s .pot')
    imp = sub.add_parser('import')
    imp.add_argument('out_dir')
    args = parser.parse_args()
    return export(args) if args.command == 'export' else import_(args)


if __name__ == '__main__':
    sys.exit(main())
