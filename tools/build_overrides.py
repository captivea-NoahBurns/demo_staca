#!/usr/bin/env python3
"""Build cap_fr_ca/i18n_overrides/<module>.po from Odoo's own French translations.

For every module of the Odoo source tree (community + enterprise), take each ``fr.po`` entry,
rewrite it with ``cap_fr_ca/lib/fr_ca_rules.py`` and compare it with what a ``fr_CA`` user sees
today (``fr.po`` overlaid with the module's ``fr_CA.po``). Whenever they differ, the entry goes into
``cap_fr_ca/i18n_overrides/<module>.po`` with its original references and comments, so the runtime
can apply it to records (``model``/``model_terms``) and to Python/JS code strings.

Strings Odoo has not translated yet (English in ``fr.po``) take their French from
``tools/gapfill_fr_CA.po`` (``msgctxt`` = module), then go through the same rules. Gap-fill entries
with references are strings newer than Odoo's ``.pot`` (no ``fr.po`` entry at all): they ship with
those references while ``fr.po`` still lacks them.

Hand-written entries in ``tools/manual_fr_CA.po`` (``msgctxt`` = module name, or ``*`` for every
module) win over the rules. A string the rules flag as ambiguous must have a manual entry: the build
writes the candidates to ``tools/flagged_fr_CA.po`` and stops.

Usage (Odoo 20 venv, isolated mode):
    ~/Odoo/versions/20.0/.venv/bin/python -I tools/build_overrides.py [--odoo ~/Odoo/versions/20.0]
"""

import argparse
import csv
import glob
import os
import re
import shutil
import sys

import polib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
MODULE_DIR = os.path.join(REPO, 'cap_fr_ca')
OUT_DIR = os.path.join(MODULE_DIR, 'i18n_overrides')
MANUAL = os.path.join(HERE, 'manual_fr_CA.po')
GAPFILL = os.path.join(HERE, 'gapfill_fr_CA.po')
FLAGGED = os.path.join(HERE, 'flagged_fr_CA.po')
REPORT = os.path.join(HERE, 'report.csv')

sys.path.insert(0, os.path.join(MODULE_DIR, 'lib'))
from fr_ca_rules import rewrite  # noqa: E402

# Localizations Québec users run; every other country's l10n module keeps Odoo's French.
KEEP_L10N = ('l10n_ca',)

# Chart of accounts records (taxes, tax groups, accounts...) are created per company when the chart
# loads; their xmlids carry the company id of the database Odoo exported the po from (account.21_...),
# so the record translation never matches. The chart loader looks the English up in the module's
# Python translations instead (account.chart.template._get_field_translation): offer them there too.
CHART_REF_RE = re.compile(r'^model:account\.[\w.]+,\w+:\w+\.\d+_')
CHART_MODULES = ('account', 'l10n_ca')


def is_chart_entry(module, entry):
    return (module.startswith(CHART_MODULES)
            and any(CHART_REF_RE.match(ref) for ref, _line in entry.occurrences))


PLACEHOLDER_RE = re.compile(r'%\([^)]*\)[a-zA-Z]|%[sdif]|\{\{.*?\}\}|\$\{[^}]*\}|\{[^{}\s]*\}')
TAG_RE = re.compile(r'</?[a-zA-Z][^<>]*>')
# attribute values a translator may (and should) translate inside a tag
TRANSLATABLE_ATTR_RE = re.compile(r'''\b(title|alt|aria-label|placeholder|data-tooltip)=("[^"]*"|'[^']*')''')


def tag_skeleton(text):
    return [TRANSLATABLE_ATTR_RE.sub(r'\1=""', tag) for tag in TAG_RE.findall(text)]


def module_po_dirs(odoo_root):
    roots = [os.path.join(odoo_root, 'odoo', 'odoo', 'addons'),
             os.path.join(odoo_root, 'odoo', 'addons'),
             os.path.join(odoo_root, 'enterprise')]
    for root in roots:
        for fr_po in sorted(glob.glob(os.path.join(root, '*', 'i18n', 'fr.po'))):
            i18n_dir = os.path.dirname(fr_po)
            yield os.path.basename(os.path.dirname(i18n_dir)), i18n_dir


def load_po(path):
    """{(module or '*', msgid): msgstr} of a hand-kept po file (msgctxt = module)."""
    if not os.path.exists(path):
        return {}
    return {(e.msgctxt or '*', e.msgid): e.msgstr for e in polib.pofile(path) if not e.obsolete and e.msgstr}


def load_gapfill_new(path):
    """{module: [entry]}: gap-fill entries carrying their own references (see gapfill.py --pot)."""
    result = {}
    if os.path.exists(path):
        for entry in polib.pofile(path):
            if entry.msgstr and entry.occurrences and not entry.obsolete:
                result.setdefault(entry.msgctxt, []).append(entry)
    return result


def new_po(module):
    po = polib.POFile(wrapwidth=0)
    po.metadata = {
        'Project-Id-Version': 'Odoo 20.0 / cap_fr_ca',
        'Language': 'fr_CA',
        'MIME-Version': '1.0',
        'Content-Type': 'text/plain; charset=UTF-8',
        'Content-Transfer-Encoding': '8bit',
        'Plural-Forms': 'nplurals=2; plural=(n > 1);',
        'X-Generated-By': f'tools/build_overrides.py (module {module})',
    }
    return po


def same_placeholders(source, target):
    return sorted(PLACEHOLDER_RE.findall(source)) == sorted(PLACEHOLDER_RE.findall(target))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--odoo', default=os.path.expanduser('~/Odoo/versions/20.0'),
                        help='folder holding odoo/ and enterprise/ (default: %(default)s)')
    args = parser.parse_args()

    manual = load_po(MANUAL)
    used_manual = set()
    gapfill = load_po(GAPFILL)
    gapfill_new = load_gapfill_new(GAPFILL)
    used_gapfill = set()
    flagged = polib.POFile(wrapwidth=0)
    flagged.metadata = {'Content-Type': 'text/plain; charset=UTF-8', 'Language': 'fr_CA'}
    report_rows = []
    outputs = {}
    errors = []

    for module, i18n_dir in module_po_dirs(args.odoo):
        if module.startswith('l10n_') and not module.startswith(KEEP_L10N):
            continue  # other countries' localizations: TVA, fiche de paie... are their legal terms
        fr = polib.pofile(os.path.join(i18n_dir, 'fr.po'))
        pot_path = os.path.join(i18n_dir, f'{module}.pot')
        if os.path.exists(pot_path):
            # like Odoo's PoFileReader: references and comments come from the .pot, msgids the
            # .pot no longer has become obsolete
            fr.merge(polib.pofile(pot_path))
        ca_path = os.path.join(i18n_dir, 'fr_CA.po')
        current_ca = {}
        if os.path.exists(ca_path):
            current_ca = {e.msgid: e.msgstr for e in polib.pofile(ca_path) if e.msgstr}
        out = None
        known = {entry.msgid for entry in fr}
        for extra in gapfill_new.get(module, ()):
            if extra.msgid not in known and extra.msgid not in current_ca:
                # newer than Odoo's .pot: no fr.po entry, English on screen
                fr.append(polib.POEntry(msgid=extra.msgid, msgstr='', comment=extra.comment,
                                        occurrences=list(extra.occurrences)))
        for entry in fr:
            if entry.obsolete or entry.msgid_plural:
                continue
            if not re.match(r'modules?: \w+', entry.comment or ''):
                continue  # Odoo's reader cannot place it either
            french, source = entry.msgstr, 'rules'
            if not french:
                # Odoo has no French for it yet (English on screen): our own Québec translation
                french = gapfill.get((module, entry.msgid))
                if not french or entry.msgid in current_ca:
                    continue
                used_gapfill.add((module, entry.msgid))
                source = 'gapfill'
            seen_today = current_ca.get(entry.msgid, entry.msgstr)
            new, rules, flags = rewrite(french, entry.msgid)
            key = next((k for k in ((module, entry.msgid), ('*', entry.msgid)) if k in manual), None)
            if key:
                new, source, flags = manual[key], 'manual', []
                used_manual.add(key)
            elif source == 'rules' and seen_today != entry.msgstr and new == entry.msgstr:
                source = 'reset-stale-fr_CA'
            if flags:
                flagged.append(polib.POEntry(
                    msgctxt=module, msgid=entry.msgid, msgstr=new, flags=['fuzzy'],
                    comment=f'was: {entry.msgstr}\nflags: {"; ".join(flags)}'))
                report_rows.append([module, entry.msgid, entry.msgstr, new, ' '.join(rules), '; '.join(flags)])
                continue
            chart = is_chart_entry(module, entry)
            if new == seen_today and source != 'manual' and not chart:
                continue  # manual entries always ship: they also repair databases built earlier
            if not same_placeholders(entry.msgid, new) and same_placeholders(entry.msgid, french):
                errors.append(f'{module}: placeholders changed in {entry.msgid!r} -> {new!r}')
                continue
            if source == 'gapfill' and (not same_placeholders(entry.msgid, new)
                                        or tag_skeleton(entry.msgid) != tag_skeleton(new)):
                errors.append(f'{module}: gap-fill must keep the placeholders and tags of {entry.msgid!r}')
                continue
            if out is None:
                out = outputs[module] = new_po(module)
            comment, occurrences = entry.comment, list(entry.occurrences)
            if chart and 'odoo-python' not in (comment or ''):
                comment = f'{comment}\nodoo-python'
                occurrences.append((f'code:addons/{module}/models/chart_template.py', '0'))
            out.append(polib.POEntry(
                msgid=entry.msgid, msgstr=new, msgctxt=entry.msgctxt,
                comment=comment, tcomment=entry.tcomment,
                occurrences=occurrences, flags=[f for f in entry.flags if f != 'fuzzy']))
            report_rows.append([module, entry.msgid, seen_today, new,
                                source if source != 'rules' else ' '.join(rules), ''])

    unused = sorted(set(manual) - used_manual)
    if unused:
        print(f'warning: {len(unused)} manual entries match no fr.po string, e.g. {unused[:3]}')
    unused = sorted(set(gapfill) - used_gapfill)
    if unused:
        print(f'note: {len(unused)} gap-fill entries unused (Odoo translated them since, or the msgid changed)')
    with open(REPORT, 'w', newline='', encoding='utf-8') as fh:
        writer = csv.writer(fh)
        writer.writerow(['module', 'msgid', 'fr_CA today', 'fr_CA new', 'rules', 'flags'])
        writer.writerows(sorted(report_rows))
    if errors:
        print('\n'.join(errors[:50]))
        print(f'{len(errors)} placeholder/tag error(s): fix the rules or the gap-fill file')
        return 2
    if len(flagged):
        flagged.save(FLAGGED)
        print(f'{len(flagged)} flagged string(s) need a manual entry: review {FLAGGED}, '
              f'copy the fixed ones into {MANUAL} (drop the fuzzy flag) and run again')
        return 1
    if os.path.exists(FLAGGED):
        os.remove(FLAGGED)

    shutil.rmtree(OUT_DIR, ignore_errors=True)
    os.makedirs(OUT_DIR)
    total = 0
    for module, po in sorted(outputs.items()):
        po.save(os.path.join(OUT_DIR, f'{module}.po'))
        total += len(po)
    print(f'{total} override(s) in {len(outputs)} module file(s) -> {OUT_DIR}; report {REPORT}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
