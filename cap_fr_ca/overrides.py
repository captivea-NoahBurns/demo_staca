"""Access to the generated Québec overrides (``i18n_overrides/<module>.po``) at runtime.

* Record translations (views, menus, fields, templates…): ``apply_record_overrides`` loads the
  files into the database with Odoo's own ``TranslationImporter``.
* Code translations (Python ``_()`` / JavaScript ``_t``): Odoo reads them only from the owning
  module's own po files, so ``CodeTranslations._get_code_translations`` is wrapped to lay the
  overrides on top for ``fr_CA``. The wrapper is installed when this file is imported, i.e. when
  the module is loaded in a registry of the server; it only ever touches ``fr_CA``.
"""

import logging
import os
import re

from odoo.tools import translate
from odoo.tools.misc import file_open, file_path

_logger = logging.getLogger(__name__)

LANG = 'fr_CA'
MODULE = 'cap_fr_ca'
OVERRIDE_DIR = 'i18n_overrides'


def override_path(module_name):
    """Absolute path of the override file for ``module_name``, or None."""
    try:
        return file_path(os.path.join(MODULE, OVERRIDE_DIR, f'{module_name}.po'))
    except (FileNotFoundError, ValueError):
        return None


def apply_record_overrides(env, module_names):
    """Write the Québec overrides of ``module_names`` into the database (record translations)."""
    importer = translate.TranslationImporter(env.cr, verbose=False)
    loaded = []
    for module_name in module_names:
        path = override_path(module_name)
        if path:
            importer.load_file(path, LANG)
            loaded.append(module_name)
    if loaded:
        # force: also records loaded with noupdate (mail templates, some actions), which a plain
        # overwrite skips. Hand edits of these fr_CA strings are replaced too.
        importer.save(overwrite=True, force_overwrite=True)
        _logger.info('%s: Québec terms applied for %d module(s)', MODULE, len(loaded))
    return loaded


# France terms still visible in a view after the import: the view is a copy Odoo made at runtime
# (website page copies, helpdesk team forms...) so no po reference points at it.
_LEFTOVER_TERMS = (r"devis|e-?mails?|t?chats?|newsletters?|notes? de frais|fiches? de paie|"
                   r"week-?ends?|avoirs?|TVA|acomptes?|lettrage|tickets?|remises?")
_LEFTOVER_SQL = rf"(^|[^[:alnum:]_-])({_LEFTOVER_TERMS})([^[:alnum:]_-]|$)"
_LEFTOVER_RE = re.compile(rf"(?<![\w-])(?:{_LEFTOVER_TERMS})(?![\w-])", re.I)


def apply_view_copies(env, module_names):
    """Give views that no po file targets (runtime copies) the same Québec terms, term by term."""
    terms = {}
    for module_name in module_names:
        path = override_path(module_name)
        if not path:
            continue
        for row in translate.PoFileReader(path):
            if row.get('type') == 'model_terms' and row.get('imd_model') == 'ir.ui.view' and row.get('value'):
                terms[row['src']] = row['value']
    if not terms:
        return 0
    env.cr.execute("SELECT id FROM ir_ui_view WHERE arch_db->>%s ~* %s", [LANG, _LEFTOVER_SQL])
    views = env['ir.ui.view'].browse([row[0] for row in env.cr.fetchall()])
    updated = 0
    for view in views:
        # only the terms still in France French: an English term can have several translations
        # depending on the view it comes from, and Odoo's own wording of other terms stays
        current = view.get_field_translations('arch_db', langs=[LANG])[0]
        updates = {row['source']: terms[row['source']] for row in current
                   if row['source'] in terms and _LEFTOVER_RE.search(row['value'] or '')}
        if not updates:
            continue
        try:
            with env.cr.savepoint():
                view.update_field_translations('arch_db', {LANG: updates})
            updated += 1
        except Exception:  # noqa: BLE001 - one broken copy must not block the others
            _logger.warning('%s: could not update the terms of view %s', MODULE, view.id, exc_info=True)
    if updated:
        _logger.info('%s: Québec terms applied to %d view copies', MODULE, updated)
    return updated


def clear_code_caches():
    """Forget code translations already read, so the next read goes through the wrapper."""
    translate.code_translations.python_translations.clear()
    translate.code_translations.web_translations.clear()


_standard_get_code_translations = translate.CodeTranslations._get_code_translations


def _get_code_translations(module_name, lang, filter_func):
    translations = _standard_get_code_translations(module_name, lang, filter_func)
    if lang != LANG:
        return translations
    path = override_path(module_name)
    if not path:
        return translations
    try:
        with file_open(path, mode='rb') as fileobj:
            overrides = translate.CodeTranslations._read_code_translations_file(fileobj, filter_func)
    except OSError:
        _logger.exception('%s: could not read %s', MODULE, path)
        return translations
    return {**translations, **overrides}


if not getattr(translate.CodeTranslations._get_code_translations, '_cap_fr_ca', False):
    _get_code_translations._cap_fr_ca = True
    translate.CodeTranslations._get_code_translations = staticmethod(_get_code_translations)
    clear_code_caches()
