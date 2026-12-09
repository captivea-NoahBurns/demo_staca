"""Rewrite Odoo's France French (``fr``) strings into Québec French (``fr_CA``).

Pure Python, no Odoo import: the offline generator (``tools/build_overrides.py``) and the unit
tests use it. Nothing here runs inside a live Odoo server.

``rewrite(text, english)`` returns ``(new_text, rules, flags)``:

* ``rules``: names of the rules that changed something;
* ``flags``: reasons a human must check the result (agreement the engine could not settle). The
  generator refuses to ship a flagged string without a hand-written entry in
  ``tools/manual_fr_CA.po``.

How it works:

1. Code-like spans (placeholders, HTML tags, ``o-mail``, ``record.email``...) are swapped for
   sentinels so no rule can touch them, and put back at the end.
2. Phrase rules: fixed expressions (``hors taxes`` -> ``avant taxes``...).
3. Noun swaps: a France noun becomes a Québec noun, together with the determiner and adjective in
   front of it and a participle right after it (or after ``est``/``a été``...), so that gender,
   number and elision stay right (``le devis envoyé`` -> ``la soumission envoyée``,
   ``du stock`` -> ``de l'inventaire``).
"""

import re
from dataclasses import dataclass

# --------------------------------------------------------------------------------------------
# 1. Protection of code-like spans
# --------------------------------------------------------------------------------------------

_PROTECT_RE = re.compile(r"""
      <[^<>]*>                                              # HTML / XML tags with attributes
    | &(?:[a-zA-Z]+|\#\d+);                                 # entities
    | %\([^)]*\)[-#0 +]*\d*(?:\.\d+)?[a-zA-Z%]              # %(name)s
    | %[-#0 +]*\d*(?:\.\d+)?[sdifrxXeEgGc%]                 # %s
    | \{\{.*?\}\} | \$\{[^}]*\} | \#\{[^}]*\} | \{[^{}\s]*\}  # {{ }}, ${ }, #{ }, {0}
    | `[^`]*`                                               # `code`
    | (?:https?|ftp)://\S+ | mailto:\S* | www\.\S+          # URLs
    | (?<![\w/.:])/\w[\w/-]*                              # slash commands, URL paths (/ticket)
    | (?<![\w-])[ot][-_][\w-]+                              # o-mail, o_mail, t-esc
    | [\w-]*[_@][\w.@-]*\w                                  # tokens with _ or @
    | \w+(?:\.\w+)+                                         # sale.order, gmail.com
    | (?i:rupture\s+de\s+stocks?)                           # same wording in Québec
    | \b(?:Priority|First[- ]Class|Express|Media|Registered|Certified|Royal|Global)\s+Mail\b  # carrier services
    | \bMail\s+(?:Express|Plugin|Merge|Server|Gateway)\b
""", re.X)

_SENT_OPEN, _SENT_CLOSE = '', ''
_SENTINEL_RE = re.compile(_SENT_OPEN + r'(\d+)' + _SENT_CLOSE)


def _protect(text):
    saved = []

    def keep(match):
        saved.append(match.group(0))
        return f'{_SENT_OPEN}{len(saved) - 1}{_SENT_CLOSE}'

    return _PROTECT_RE.sub(keep, text), saved


def _restore(text, saved):
    return _SENTINEL_RE.sub(lambda m: saved[int(m.group(1))], text)


# --------------------------------------------------------------------------------------------
# Case helpers
# --------------------------------------------------------------------------------------------

def _at_sentence_start(text, pos):
    before = text[:pos].rstrip(' \t ')
    return not before or before[-1] in '.!?\n:' + _SENT_CLOSE + '"«(['


def _match_case(src, dst):
    letters = [c for c in src if c.isalpha()]
    if len(letters) > 1 and all(c.isupper() for c in letters):
        return dst.upper()
    if src[:1].isupper():
        return dst[:1].upper() + dst[1:]
    return dst


def _capitalize(word):
    return word[:1].upper() + word[1:]


# --------------------------------------------------------------------------------------------
# Determiners and adjectives
# --------------------------------------------------------------------------------------------

# surface -> (kind, gender or None, number or None)
_DETS = {
    'le': ('def', 'm', 's'), 'la': ('def', 'f', 's'), "l'": ('def', None, 's'), 'les': ('def', None, 'p'),
    'un': ('ind', 'm', 's'), 'une': ('ind', 'f', 's'), 'des': ('ind', None, 'p'),
    'du': ('de_def', 'm', 's'), 'de la': ('de_def', 'f', 's'), "de l'": ('de_def', None, 's'),
    'au': ('a_def', 'm', 's'), 'à la': ('a_def', 'f', 's'), "à l'": ('a_def', None, 's'),
    'aux': ('a_def', None, 'p'),
    'ce': ('dem', 'm', 's'), 'cet': ('dem', 'm', 's'), 'cette': ('dem', 'f', 's'), 'ces': ('dem', None, 'p'),
    'mon': ('p1', None, 's'), 'ma': ('p1', 'f', 's'), 'mes': ('p1', None, 'p'),
    'ton': ('p2', None, 's'), 'ta': ('p2', 'f', 's'), 'tes': ('p2', None, 'p'),
    'son': ('p3', None, 's'), 'sa': ('p3', 'f', 's'), 'ses': ('p3', None, 'p'),
    'notre': ('keep', None, 's'), 'votre': ('keep', None, 's'), 'leur': ('keep', None, 's'),
    'nos': ('keep', None, 'p'), 'vos': ('keep', None, 'p'), 'leurs': ('keep', None, 'p'),
    'chaque': ('keep', None, 's'), 'plusieurs': ('keep', None, 'p'),
    'de': ('de', None, None), "d'": ('de', None, None),
    'aucun': ('aucun', 'm', 's'), 'aucune': ('aucun', 'f', 's'),
    'quel': ('quel', 'm', 's'), 'quelle': ('quel', 'f', 's'),
    'quels': ('quel', 'm', 'p'), 'quelles': ('quel', 'f', 'p'),
    'tout': ('tout', 'm', 's'), 'toute': ('tout', 'f', 's'),
}
_POSSESSIVE = {'p1': ('mon', 'ma', 'mes'), 'p2': ('ton', 'ta', 'tes'), 'p3': ('son', 'sa', 'ses')}


def _render_det(kind, surface, gender, number, vowel):
    if kind == 'keep':
        return surface
    if kind == 'de':
        return "d'" if vowel else 'de'
    if number == 'p':
        return {'def': 'les', 'ind': 'des', 'de_def': 'des', 'a_def': 'aux', 'dem': 'ces',
                'p1': 'mes', 'p2': 'tes', 'p3': 'ses', 'aucun': 'aucun' if gender == 'm' else 'aucune',
                'quel': 'quels' if gender == 'm' else 'quelles',
                'tout': 'tous' if gender == 'm' else 'toutes'}[kind]
    if kind in _POSSESSIVE:
        masc, fem, _plural = _POSSESSIVE[kind]
        return masc if gender == 'm' or vowel else fem
    if kind == 'def':
        return "l'" if vowel else ('le' if gender == 'm' else 'la')
    if kind == 'ind':
        return 'un' if gender == 'm' else 'une'
    if kind == 'de_def':
        return "de l'" if vowel else ('du' if gender == 'm' else 'de la')
    if kind == 'a_def':
        return "à l'" if vowel else ('au' if gender == 'm' else 'à la')
    if kind == 'dem':
        return 'cette' if gender == 'f' else ('cet' if vowel else 'ce')
    if kind == 'aucun':
        return 'aucun' if gender == 'm' else 'aucune'
    if kind == 'quel':
        return 'quel' if gender == 'm' else 'quelle'
    if kind == 'tout':
        return 'tout' if gender == 'm' else 'toute'
    return surface


# Adjectives that can stand before the noun: (masc sing, masc sing before vowel, fem sing,
# masc plural, fem plural).
_PRE_ADJS = [
    ('nouveau', 'nouvel', 'nouvelle', 'nouveaux', 'nouvelles'),
    ('premier', 'premier', 'première', 'premiers', 'premières'),
    ('dernier', 'dernier', 'dernière', 'derniers', 'dernières'),
    ('seul', 'seul', 'seule', 'seuls', 'seules'),
    ('bon', 'bon', 'bonne', 'bons', 'bonnes'),
    ('meilleur', 'meilleur', 'meilleure', 'meilleurs', 'meilleures'),
    ('prochain', 'prochain', 'prochaine', 'prochains', 'prochaines'),
    ('ancien', 'ancien', 'ancienne', 'anciens', 'anciennes'),
    ('beau', 'bel', 'belle', 'beaux', 'belles'),
    ('petit', 'petit', 'petite', 'petits', 'petites'),
    ('grand', 'grand', 'grande', 'grands', 'grandes'),
    ('futur', 'futur', 'future', 'futurs', 'futures'),
    ('éventuel', 'éventuel', 'éventuelle', 'éventuels', 'éventuelles'),
    ('différent', 'différent', 'différente', 'différents', 'différentes'),
    ('certain', 'certain', 'certaine', 'certains', 'certaines'),
    # same in both genders, listed so the determiner in front still finds the noun
    ('autre', 'autre', 'autre', 'autres', 'autres'),
    ('même', 'même', 'même', 'mêmes', 'mêmes'),
    ('magnifique', 'magnifique', 'magnifique', 'magnifiques', 'magnifiques'),
    ('superbe', 'superbe', 'superbe', 'superbes', 'superbes'),
    ('multiple', 'multiple', 'multiple', 'multiples', 'multiples'),
    ('éventuel', 'éventuel', 'éventuelle', 'éventuels', 'éventuelles'),
]
_PRE_ADJ_INDEX = {}
for _forms in _PRE_ADJS:
    for _i, _form in enumerate(_forms):
        _PRE_ADJ_INDEX.setdefault(_form, (_forms, ('m', 'm', 'f', 'm', 'f')[_i]))


def _render_pre_adj(forms, gender, number, vowel):
    if number == 'p':
        return forms[3] if gender == 'm' else forms[4]
    if gender == 'f':
        return forms[2]
    return forms[1] if vowel else forms[0]


# Adjectives / participles after the noun, other than the regular -é ones.
# (masc sing, fem sing, masc plural, fem plural)
_POST_ADJS = [
    ('existant', 'existante', 'existants', 'existantes'),
    ('correspondant', 'correspondante', 'correspondants', 'correspondantes'),
    ('restant', 'restante', 'restants', 'restantes'),
    ('suivant', 'suivante', 'suivants', 'suivantes'),
    ('courant', 'courante', 'courants', 'courantes'),
    ('sortant', 'sortante', 'sortants', 'sortantes'),
    ('entrant', 'entrante', 'entrants', 'entrantes'),
    ('manquant', 'manquante', 'manquants', 'manquantes'),
    ('payant', 'payante', 'payants', 'payantes'),
    ('précédent', 'précédente', 'précédents', 'précédentes'),
    ('actif', 'active', 'actifs', 'actives'),
    ('inactif', 'inactive', 'inactifs', 'inactives'),
    ('partiel', 'partielle', 'partiels', 'partielles'),
    ('manuel', 'manuelle', 'manuels', 'manuelles'),
    ('annuel', 'annuelle', 'annuels', 'annuelles'),
    ('mensuel', 'mensuelle', 'mensuels', 'mensuelles'),
    ('éventuel', 'éventuelle', 'éventuels', 'éventuelles'),
    ('global', 'globale', 'globaux', 'globales'),
    ('final', 'finale', 'finaux', 'finales'),
    ('initial', 'initiale', 'initiaux', 'initiales'),
    ('original', 'originale', 'originaux', 'originales'),
    ('commercial', 'commerciale', 'commerciaux', 'commerciales'),
    ('principal', 'principale', 'principaux', 'principales'),
    ('total', 'totale', 'totaux', 'totales'),
    ('ouvert', 'ouverte', 'ouverts', 'ouvertes'),
    ('complet', 'complète', 'complets', 'complètes'),
    ('incomplet', 'incomplète', 'incomplets', 'incomplètes'),
    ('gratuit', 'gratuite', 'gratuits', 'gratuites'),
    ('correct', 'correcte', 'corrects', 'correctes'),
    ('prêt', 'prête', 'prêts', 'prêtes'),
    ('dû', 'due', 'dus', 'dues'),
    ('reçu', 'reçue', 'reçus', 'reçues'),
    ('émis', 'émise', 'émis', 'émises'),
    ('transmis', 'transmise', 'transmis', 'transmises'),
    ('soumis', 'soumise', 'soumis', 'soumises'),
    ('mis', 'mise', 'mis', 'mises'),
    ('inclus', 'incluse', 'inclus', 'incluses'),
    ('choisi', 'choisie', 'choisis', 'choisies'),
    ('défini', 'définie', 'définis', 'définies'),
    ('fourni', 'fournie', 'fournis', 'fournies'),
    ('rempli', 'remplie', 'remplis', 'remplies'),
    ('réussi', 'réussie', 'réussis', 'réussies'),
    ('établi', 'établie', 'établis', 'établies'),
    ('converti', 'convertie', 'convertis', 'converties'),
    ('nouveau', 'nouvelle', 'nouveaux', 'nouvelles'),
    # irregular past participles
    ('vu', 'vue', 'vus', 'vues'),
    ('lu', 'lue', 'lus', 'lues'),
    ('fait', 'faite', 'faits', 'faites'),
    ('pris', 'prise', 'pris', 'prises'),
    ('écrit', 'écrite', 'écrits', 'écrites'),
    ('conclu', 'conclue', 'conclus', 'conclues'),
    ('perdu', 'perdue', 'perdus', 'perdues'),
    ('vendu', 'vendue', 'vendus', 'vendues'),
    ('rendu', 'rendue', 'rendus', 'rendues'),
    ('tenu', 'tenue', 'tenus', 'tenues'),
    ('obtenu', 'obtenue', 'obtenus', 'obtenues'),
    ('retenu', 'retenue', 'retenus', 'retenues'),
    ('prévu', 'prévue', 'prévus', 'prévues'),
    ('revu', 'revue', 'revus', 'revues'),
    ('attendu', 'attendue', 'attendus', 'attendues'),
    ('suspendu', 'suspendue', 'suspendus', 'suspendues'),
    ('maintenu', 'maintenue', 'maintenus', 'maintenues'),
    ('repris', 'reprise', 'repris', 'reprises'),
    ('compris', 'comprise', 'compris', 'comprises'),
    ('acquis', 'acquise', 'acquis', 'acquises'),
    ('requis', 'requise', 'requis', 'requises'),
    ('admis', 'admise', 'admis', 'admises'),
    ('omis', 'omise', 'omis', 'omises'),
    ('remis', 'remise', 'remis', 'remises'),
    ('refait', 'refaite', 'refaits', 'refaites'),
    ('défait', 'défaite', 'défaits', 'défaites'),
    ('satisfait', 'satisfaite', 'satisfaits', 'satisfaites'),
]
_POST_ADJ_INDEX = {}
for _forms in _POST_ADJS:
    for _i, _form in enumerate(_forms):
        _POST_ADJ_INDEX.setdefault(_form, (_forms, ('m', 'f', 'm', 'f')[_i], ('s', 's', 'p', 'p')[_i]))

# Words ending in -é that are nouns, not participles.
_E_NOUNS = {
    'employé', 'employés', 'employée', 'employées', 'marché', 'marchés', 'comité', 'comités',
    'café', 'cafés', 'clé', 'clés', 'côté', 'côtés', 'été', 'degré', 'degrés', 'invité', 'invités',
    'délégué', 'délégués', 'salarié', 'salariés', 'congé', 'congés', 'reçu', 'défilé', 'resté',
    'fiscalité', 'idée', 'idées', 'année', 'années', 'journée', 'journées', 'entrée', 'entrées',
    'durée', 'durées', 'donnée', 'données', 'tournée', 'arrivée', 'pensée', 'musée', 'lycée',
    'randonnée', 'poignée', 'cheminée', 'allée', 'portée', 'montée', 'chaussée', 'renommée',
    'été', 'thé', 'pré', 'gré', 'dé', 'bébé', 'cliché', 'résumé', 'résumés', 'curé', 'fossé',
    'procédé', 'procédés', 'traité', 'traités', 'député', 'abonné', 'abonnés', 'accusé',
}
# -té / -tés words that are participles; any other -té word is a noun (société, quantité...).
_TE_PARTICIPLES = {
    'accepté', 'ajouté', 'affecté', 'exporté', 'importé', 'présenté', 'acheté', 'reporté', 'noté',
    'compté', 'complété', 'rejeté', 'quitté', 'testé', 'édité', 'consulté', 'limité', 'apporté',
    'transporté', 'adapté', 'adopté', 'arrêté', 'comptabilisé', 'injecté', 'projeté', 'facturé',
    'sélectionné', 'commenté', 'documenté', 'augmenté', 'implémenté', 'déporté', 'emprunté',
    'inventé', 'monté', 'planté', 'porté', 'protégé', 'récolté', 'remonté', 'resté', 'acquitté',
    'alimenté', 'contesté', 'décrété', 'dupliqué', 'exécuté', 'interprété', 'restitué', 'prêté',
}


def _participle_forms(word):
    """(stem, gender, number) when ``word`` is a regular -é participle, else None."""
    lower = word.lower()
    match = re.fullmatch(r'(\w+?)(é|ée|és|ées)', lower)
    if not match or lower in _E_NOUNS or len(lower) < 4:
        return None
    stem, ending = match.groups()
    if stem.endswith('t') and (stem + 'é') not in _TE_PARTICIPLES:
        return None
    gender = 'f' if ending in ('ée', 'ées') else 'm'
    number = 'p' if ending.endswith('s') else 's'
    return stem, gender, number


def _agreeable(word):
    """(render(gender, number), gender, number) for a word that agrees with a noun, else None."""
    lower = word.lower()
    if lower in _POST_ADJ_INDEX:
        forms, gender, number = _POST_ADJ_INDEX[lower]

        def render(g, n, forms=forms):
            return forms[(0 if g == 'm' else 1) + (2 if n == 'p' else 0)]
        return render, gender, number
    found = _participle_forms(word)
    if found:
        stem, gender, number = found

        def render(g, n, stem=stem):
            return stem + 'é' + ('e' if g == 'f' else '') + ('s' if n == 'p' else '')
        return render, gender, number
    return None


# Verb groups that put a participle in agreement with the subject noun (être, or avoir + été).
_COPULA = (r"(?:n['’]|ne\s+)?(?:est|sont|était|étaient|sera|seront|serait|seraient|soit|soient|"
           r"a|ont|avait|avaient|aura|auront|doit|doivent|peut|peuvent|pourra|pourront|semble|semblent|"
           r"reste|restent|devient|deviennent|demeure|demeurent)(?![\w'’-])"
           r"(?:\s+(?:pas|plus|déjà|bien|automatiquement|toujours|jamais|encore|maintenant|été|être|"
           r"entièrement|partiellement|correctement|immédiatement|alors|ensuite|aussi|également)(?![\w'’-]))*")
_AVOIR_AUX = re.compile(r"(?:^|\s)(?:a|ont|avait|avaient|aura|auront)(?:\s|$)")

_WORD = r"[^\W\d_]+(?:['’-][^\W\d_]+)*"


# --------------------------------------------------------------------------------------------
# 2. Phrase rules
# --------------------------------------------------------------------------------------------

@dataclass
class Phrase:
    name: str
    pattern: str
    repl: str
    english: str = None        # rule only applies when the English msgid matches this regex
    skip_if: str = None        # rule never applies when the French matches this regex
    acronym: bool = False      # source is an acronym: case follows sentence position
    flags: int = re.I

    def __post_init__(self):
        self.regex = re.compile(r'(?<![\w-])(?:' + self.pattern + r')(?![\w-])', self.flags)
        self.english_re = re.compile(self.english, re.I) if self.english else None
        self.skip_re = re.compile(self.skip_if, re.I) if self.skip_if else None

    def apply(self, text, english):
        if self.english_re and not self.english_re.search(english or ''):
            return text, False
        if self.skip_re and self.skip_re.search(text):
            return text, False

        def sub(match):
            repl = match.expand(self.repl)
            if self.acronym:
                return _capitalize(repl) if _at_sentence_start(match.string, match.start()) else repl
            return _match_case(match.group(0), repl)

        new = self.regex.sub(sub, text)
        return new, new != text


_EU_VAT = r'intracommunautaire|\bOSS\b|\bVIES\b|\bUE\b|\bIOSS\b|européen|\bTVA\s+(?:belge|française|luxembourgeoise|suisse)'

PHRASES = [
    # --- taxes -----------------------------------------------------------------------------
    Phrase('ttc', r'toutes\s+taxes\s+comprises|TTC', 'taxes incluses', acronym=True, flags=0),
    Phrase('ttc', r'toutes\s+taxes\s+comprises', 'taxes incluses'),
    Phrase('taxes-comprises', r'taxes\s+comprises', 'taxes incluses'),
    Phrase('taxes-comprises', r'taxe\s+comprise', 'taxe incluse'),
    Phrase('ht', r'hors\s+taxes?|hors\s+TVA', 'avant taxes', skip_if=_EU_VAT),
    Phrase('ht', r'HT', 'avant taxes', acronym=True, flags=0),
    Phrase('tva-incluse', r'TVA\s+(?:incluse|comprise)', 'taxes incluses', skip_if=_EU_VAT),
    Phrase('tva-numero', r"(?:numéro|n°|no|nº)\s*(?:de\s+)?TVA", 'numéro de taxe', skip_if=_EU_VAT),
    # --- accounting ------------------------------------------------------------------------
    Phrase('exercice', r'exercice\s+(?:fiscal|comptable)', 'exercice financier'),
    Phrase('exercice', r'exercices\s+(?:fiscaux|comptables)', 'exercices financiers'),
    Phrase('exercice', r"exercice(?!\s+(?:financier|fiscal|comptable))", 'exercice financier',
           english=r'fiscal\s+year'),
    Phrase('exercice', r"exercices(?!\s+(?:financiers|fiscaux|comptables))", 'exercices financiers',
           english=r'fiscal\s+years'),
    Phrase('profits-pertes', r'profits\s+et\s+pertes', 'état des résultats',
           english=r'profit\s*(?:and|&)\s*loss'),
    Phrase('delettrage', r'délettrage', 'annulation du rapprochement'),
    Phrase('delettrer', r'délettrer', 'annuler le rapprochement'),
    Phrase('lettrer', r'lettrer', 'rapprocher'),
    Phrase('lettrer', r'lettrez', 'rapprochez'),
    Phrase('lettrer', r'lettr(é|ée|és|ées)', r'rapproch\1'),
    Phrase('lettrer', r'délettr(é|ée|és|ées)', r'non rapproch\1'),
    Phrase('lettrer', r'lettrables?', 'rapprochable'),
    Phrase('frais-port', r'frais\s+de\s+port', "frais d'expédition"),
    Phrase('frais-port', r'frais\s+de\s+livraison\s+et\s+de\s+port', "frais de livraison"),
    # --- communication ----------------------------------------------------------------------
    Phrase('spam', r'anti-?spams?', 'antipourriel'),
    Phrase('mail', r'par\s+mail', 'par courriel'),
    Phrase('mobile', r'(?:téléphone|tél\.?)\s+(?:mobile|portable)', 'téléphone cellulaire'),
    Phrase('mobile', r'numéro\s+de\s+(?:mobile|portable)', 'numéro de cellulaire'),
    Phrase('mobile', r'n°\s+(?:de\s+)?(?:mobile|portable)', 'n° de cellulaire'),
    Phrase('mobile', r'sur\s+(?:son|votre|leur|le)\s+(?:mobile|portable)(?=\W)', r'sur \g<0>'),
]
# The last rule above is a placeholder that keeps text unchanged; drop it (kept out on purpose).
PHRASES = [p for p in PHRASES if p.repl != r'sur \g<0>']

# Full-string labels (a field label "Mobile" is the phone number).
LABELS = {
    'mobile': 'Cellulaire',
    'portable': 'Cellulaire',
    'tél. mobile': 'Cellulaire',
    'téléphone mobile': 'Cellulaire',
    'téléphone portable': 'Cellulaire',
    'mobile :': 'Cellulaire :',
}

# --------------------------------------------------------------------------------------------
# 3. Noun swaps
# --------------------------------------------------------------------------------------------


@dataclass
class Noun:
    name: str
    src_s: str                 # regex, singular form(s)
    src_p: str                 # regex, plural form(s) (same as src_s when invariant)
    src_gender: str
    dst_s: str
    dst_p: str
    dst_gender: str
    english: str = None        # rule applies only when the English msgid matches this regex
    skip_if: str = None        # never applies when the French matches this regex
    en_s: str = None           # English singular, to pick the number of an invariant noun
    en_p: str = None           # English plural
    acronym: bool = False      # case follows the sentence, not the source (TVA, Livechat)
    need_det: bool = False     # lowercase bare noun is ignored (avoir: the verb)
    flag_dets: tuple = ()      # determiners that always need a human look (d'avoir)
    force_number: str = None   # 'p' for nouns whose target only exists in the plural
    context: str = None        # regex lookahead the noun must be followed by

    def __post_init__(self):
        self.dst_vowel = bool(re.match(r"[aeiouyhàâäéèêëîïôöùûüœ]", self.dst_s, re.I))
        self.invariant = self.src_s == self.src_p
        dets = sorted(_DETS, key=len, reverse=True)
        det_alt = '|'.join(d.replace("'", "['’]").replace(' ', r'\s+') for d in dets)
        adj_alt = '|'.join(sorted(_PRE_ADJ_INDEX, key=len, reverse=True))
        noun = rf"(?P<noun_p>{self.src_p})|(?P<noun_s>{self.src_s})"
        if self.invariant:
            noun = rf"(?P<noun_s>{self.src_s})"
        context = rf"(?={self.context})" if self.context else ''
        self.regex = re.compile(
            rf"(?<![\w-])"
            rf"(?:(?P<pre>tous|toutes)\s+)?"
            rf"(?:(?P<det>{det_alt})(?:(?<=['’])|\s+))?"
            rf"(?:(?P<adj>{adj_alt})\s+)?"
            rf"(?:{noun})(?![\w-]){context}"
            rf"(?:(?P<cop_sp>\s+)(?P<cop>{_COPULA}))?"
            rf"(?:(?P<post_sp>\s+)(?P<post>{_WORD}))?",
            re.I,
        )
        self.english_re = re.compile(self.english, re.I) if self.english else None
        self.skip_re = re.compile(self.skip_if, re.I) if self.skip_if else None
        self.en_s_re = re.compile(rf'\b(?:{self.en_s})\b', re.I) if self.en_s else None
        self.en_p_re = re.compile(rf'\b(?:{self.en_p})\b', re.I) if self.en_p else None

    # number of an invariant noun when nothing in the French tells it
    def _english_number(self, english):
        if not (self.en_s_re and self.en_p_re and english):
            return None
        plural = bool(self.en_p_re.search(english))
        singular = bool(self.en_s_re.search(english))
        if plural and not singular:
            return 'p'
        if singular and not plural:
            return 's'
        return None

    def apply(self, text, english, flags):
        if self.english_re and not self.english_re.search(english or ''):
            return text, False
        if self.skip_re and self.skip_re.search(text):
            return text, False
        changed = False
        out, last = [], 0
        for match in self.regex.finditer(text):
            new = self._rewrite(match, text, english, flags)
            if new is None:
                continue
            out.append(text[last:match.start()])
            out.append(new)
            last = match.end()
            changed = True
        if not changed:
            return text, False
        out.append(text[last:])
        return ''.join(out), True

    def _rewrite(self, match, text, english, flags):
        g = match.groupdict()
        noun_src = g['noun_p'] if g.get('noun_p') else g['noun_s']
        det_src = g['det']
        det_key = None
        if det_src:
            det_key = re.sub(r'\s+', ' ', det_src.lower().replace('’', "'"))
        if self.need_det and not det_src and not g['adj'] and not g['pre']:
            if self.need_det == 'strict' or not (noun_src[:1].isupper() or g.get('noun_p')):
                return None

        # --- number -----------------------------------------------------------------------
        number = None
        if self.force_number:
            number = self.force_number
        elif g.get('noun_p') and not self.invariant:
            number = 'p'
        elif not self.invariant:
            number = 's'
        else:
            det_number = _DETS[det_key][2] if det_key else None
            adj_number = None
            if g['adj']:
                forms, _gender = _PRE_ADJ_INDEX[g['adj'].lower()]
                adj_number = 'p' if g['adj'].lower() in (forms[3], forms[4]) else 's'
            post_number = None
            post_info = _agreeable(g['post']) if g['post'] else None
            if post_info and post_info[1] == self.src_gender:
                post_number = post_info[2]
            number = det_number or adj_number or post_number or self._english_number(english)
            if number is None:
                number = 's'
                if not det_src and not g['adj'] and self.dst_s != self.dst_p:
                    flags.append(f'{self.name}: number unknown')

        gender = self.dst_gender
        noun_dst = self.dst_p if number == 'p' else self.dst_s

        # --- post participle / adjective (agrees with the noun) ----------------------------
        post_dst = g['post']
        consumed_post = avoir_aux = False
        if g['post']:
            info = _agreeable(g['post'])
            avoir_aux = bool(g['cop'] and _AVOIR_AUX.search(' ' + g['cop'].lower() + ' ')
                             and 'été' not in g['cop'].lower())
            bare_de = det_key in ('de', "d'") and self.src_gender != self.dst_gender
            if info and bare_de and info[1] == self.src_gender:
                # "actions de relance automatisées": the participle may belong to the noun before
                flags.append(f'{self.name}: agreement « {g["post"]} » after « de »')
                avoir_aux = True
            elif info and not avoir_aux and info[1] == self.src_gender:
                render, _g, post_number = info
                post_dst = _match_case(g['post'], render(gender, post_number if not self.force_number else number))
                consumed_post = True
        if self.src_gender != self.dst_gender:
            self._flag_agreement(text, match, consumed_post or avoir_aux, flags)

        # --- adjective before the noun -----------------------------------------------------
        adj_dst = None
        if g['adj']:
            forms, _gender = _PRE_ADJ_INDEX[g['adj'].lower()]
            adj_dst = _match_case(g['adj'], _render_pre_adj(forms, gender, number, self.dst_vowel))
        next_vowel = bool(re.match(r"[aeiouyhàâäéèêëîïôöùûüœ]", adj_dst or noun_dst, re.I))

        # --- determiner --------------------------------------------------------------------
        det_dst = None
        if det_src:
            kind, _dg, _dn = _DETS[det_key]
            if det_key in self.flag_dets:
                flags.append(f"{self.name}: check « {det_src}{noun_src} »")
            det_dst = _render_det(kind, det_key, gender, number, next_vowel)
            det_dst = _match_case(det_src, det_dst)
            if det_src[-1] in "’" and det_dst.endswith("'"):
                det_dst = det_dst[:-1] + '’'
        pre_dst = None
        if g['pre']:
            pre_dst = _match_case(g['pre'], 'tous' if gender == 'm' else 'toutes')

        # --- case of the noun --------------------------------------------------------------
        if self.acronym:
            first_word_is_noun = not (det_src or g['adj'] or g['pre'])
            if first_word_is_noun and _at_sentence_start(text, match.start()):
                noun_out = _capitalize(noun_dst)
            else:
                noun_out = noun_dst
        else:
            noun_out = _match_case(noun_src, noun_dst)
            if noun_src[:1].isupper() and not noun_src.isupper():
                noun_out = _capitalize(noun_dst)
        whole = match.group(0)
        if (det_src or g['adj']) and len(noun_src) > 1 and noun_src.isupper() and not self.acronym:
            noun_out = noun_dst.upper()

        parts = []
        if pre_dst:
            parts.append(pre_dst + ' ')
        if det_dst:
            parts.append(det_dst if det_dst.endswith(("'", '’')) else det_dst + ' ')
        if adj_dst:
            parts.append(adj_dst + ' ')
        parts.append(noun_out)
        if g['cop']:
            parts.append(g['cop_sp'] + g['cop'])
        if g['post']:
            parts.append(g['post_sp'] + (post_dst if consumed_post else g['post']))
        result = ''.join(parts)
        return result if result != whole else whole

    def _flag_agreement(self, text, match, post_settled, flags):
        """After a gender change, look for words further on that may still agree with the old noun."""
        start = match.end()
        if match.group('post') and not post_settled:
            start = match.start('post')
        tail = text[start:]
        tail = re.split(r'[.!?;\n' + _SENT_OPEN + ']', tail, maxsplit=1)[0]
        words = re.findall(_WORD, tail)[:6]
        for word in words:
            info = _agreeable(word)
            if info and info[1] == self.src_gender:
                flags.append(f'{self.name}: agreement « {word} »')
                break
        pronoun = r'\b(?:il|ils)\b' if self.src_gender == 'm' else r'\b(?:elle|elles)\b'
        if re.search(pronoun, ' '.join(re.findall(_WORD, tail)), re.I):
            flags.append(f'{self.name}: pronoun after the noun')


NOUNS = [
    # --- sales -----------------------------------------------------------------------------
    Noun('devis', r'devis', r'devis', 'm', 'soumission', 'soumissions', 'f',
         en_s=r'quotation|quote|estimate', en_p=r'quotations|quotes|estimates'),
    Noun('remise→escompte', r'remise', r'remises', 'f', 'escompte', 'escomptes', 'm',
         context=r"\s+(?:pour|sur|de)\s+paiement\s+anticipé"),
    Noun('remise→dépôt', r'remise', r'remises', 'f', 'dépôt', 'dépôts', 'm', english=r'deposit'),
    Noun('remise→rabais', r'remise', r'remises', 'f', 'rabais', 'rabais', 'm', english=r'discount|rebate'),
    Noun('bon-réduction', r'bon\s+de\s+réduction', r'bons\s+de\s+réduction', 'm', 'coupon', 'coupons', 'm'),
    Noun('ticket-caisse', r'ticket\s+de\s+caisse', r'tickets\s+de\s+caisse', 'm', 'reçu', 'reçus', 'm'),
    Noun('ticket→reçu', r'ticket', r'tickets', 'm', 'reçu', 'reçus', 'm', english=r'receipt'),
    Noun('ticket→billet', r'ticket', r'tickets', 'm', 'billet', 'billets', 'm', english=r'ticket'),
    Noun('e-commerce', r'e-?commerce', r'e-?commerce', 'm', 'commerce électronique',
         'commerce électronique', 'm', acronym=True),
    # --- accounting ------------------------------------------------------------------------
    Noun("facture d'avoir", r"facture\s+d['’]avoir", r"factures\s+d['’]avoirs?", 'f',
         'note de crédit', 'notes de crédit', 'f'),
    Noun('avoir', r'avoir', r'avoirs', 'm', 'note de crédit', 'notes de crédit', 'f',
         english=r'credits?\s*notes?|refunds?|reversals?|credit\s*memos?|reversed|refunded',
         need_det=True, flag_dets=("d'",)),
    Noun('acompte', r'acompte', r'acomptes', 'm', 'dépôt', 'dépôts', 'm'),
    Noun('tva', r'TVA', r'TVA', 'f', 'taxe', 'taxes', 'f', acronym=True, skip_if=_EU_VAT,
         en_s=r'tax|VAT', en_p=r'taxes'),
    Noun('balance âgée', r'balance\s+âgée', r'balances\s+âgées', 'f', 'âge des comptes',
         'âges des comptes', 'm'),
    Noun('balance comptable', r'balance\s+comptable', r'balances\s+comptables', 'f',
         'balance de vérification', 'balances de vérification', 'f', english=r'trial\s+balance'),
    Noun('balance générale', r'balance\s+générale', r'balances\s+générales', 'f',
         'balance de vérification', 'balances de vérification', 'f'),
    Noun('digest', r'digest', r'digests', 'm', 'résumé', 'résumés', 'm', english=r'digest'),
    Noun('compte de résultat', r'compte\s+de\s+résultats?', r'comptes\s+de\s+résultats?', 'm',
         'état des résultats', 'états des résultats', 'm'),
    Noun('lettrage', r'lettrage', r'lettrages', 'm', 'rapprochement', 'rapprochements', 'm'),
    Noun('relance', r'relance', r'relances', 'f', 'rappel', 'rappels', 'm',
         english=r'follow[- ]?ups?|reminders?|dunning'),
    Noun('prélèvement source', r'prélèvement\s+à\s+la\s+source', r'prélèvements\s+à\s+la\s+source', 'm',
         'retenue à la source', 'retenues à la source', 'f'),
    Noun('prélèvement', r'prélèvement(?:\s+automatique)?', r'prélèvements(?:\s+automatiques)?', 'm',
         'débit préautorisé', 'débits préautorisés', 'm'),
    Noun('rib', r'RIB', r'RIB', 'm', 'coordonnées bancaires', 'coordonnées bancaires', 'f',
         acronym=True, force_number='p'),
    # --- communication ---------------------------------------------------------------------
    Noun('live chat', r'live\s*chat', r'live\s*chats', 'm', 'clavardage en direct',
         'clavardages en direct', 'm', acronym=True),
    Noun('chatbot', r'chatbot', r'chatbots', 'm', 'agent conversationnel', 'agents conversationnels', 'm',
         acronym=True),
    Noun('chat', r't?chat', r't?chats', 'm', 'clavardage', 'clavardages', 'm'),
    Noun('e-mail', r'e-?mail|courrier\s+électronique', r'e-?mails|courriers\s+électroniques', 'm',
         'courriel', 'courriels', 'm'),
    Noun('mail', r'mail', r'mails', 'm', 'courriel', 'courriels', 'm', need_det='strict'),
    Noun('newsletter', r'newsletter', r'newsletters', 'f', 'infolettre', 'infolettres', 'f'),
    Noun('mailing', r'mailing(?:\s+de\s+masse)?', r'mailings(?:\s+de\s+masse)?', 'm', 'envoi massif',
         'envois massifs', 'm'),
    Noun('spam', r'spam', r'spams', 'm', 'pourriel', 'pourriels', 'm'),
    Noun('blog', r'blog', r'blogs', 'm', 'blogue', 'blogues', 'm'),
    Noun('login', r'login', r'logins', 'm', 'identifiant', 'identifiants', 'm'),
    Noun('sms', r'SMS', r'SMS', 'm', 'texto', 'textos', 'm', acronym=True,
         en_s=r'SMS|text\s+message', en_p=r'text\s+messages'),
    Noun('smartphone', r'smartphone', r'smartphones', 'm', 'téléphone intelligent',
         'téléphones intelligents', 'm'),
    # --- inventory -------------------------------------------------------------------------
    Noun('stock', r'stock', r'stocks', 'm', 'inventaire', 'inventaires', 'm'),
    # --- HR / payroll ----------------------------------------------------------------------
    Noun('note de frais', r'note\s+de\s+frais', r'notes\s+de\s+frais', 'f', 'compte de dépenses',
         'comptes de dépenses', 'm'),
    Noun('fiche de paie', r'(?:fiche|feuille)\s+de\s+(?:paie|paye|salaire)',
         r'(?:fiches|feuilles)\s+de\s+(?:paie|paye|salaire)', 'f', 'talon de paie', 'talons de paie', 'm'),
    Noun('bulletin de paie', r'bulletin\s+de\s+(?:paie|paye|salaire)', r'bulletins\s+de\s+(?:paie|paye|salaire)',
         'm', 'talon de paie', 'talons de paie', 'm'),
    Noun('congés payés', r'congé\s+payé', r'congés\s+payés', 'm', 'vacances', 'vacances', 'f',
         force_number='p'),
    Noun('arrêt maladie', r'arrêt\s+(?:de\s+)?maladie', r'arrêts\s+(?:de\s+)?maladie', 'm',
         'congé de maladie', 'congés de maladie', 'm'),
    Noun('salarié', r'salarié', r'salariés', 'm', 'employé', 'employés', 'm'),
    Noun('salariée', r'salariée', r'salariées', 'f', 'employée', 'employées', 'f'),
    Noun('mutuelle', r'mutuelle', r'mutuelles', 'f', 'assurance collective', 'assurances collectives', 'f',
         english=r'insurance|mutual|health'),
    Noun('planning', r'planning', r'plannings', 'm', 'planification', 'planifications', 'f'),
    # --- misc ------------------------------------------------------------------------------
    Noun('week-end', r'week-?end', r'week-?ends', 'm', 'fin de semaine', 'fins de semaine', 'f'),
    Noun('parking', r'parking', r'parkings', 'm', 'stationnement', 'stationnements', 'm'),
]


# --------------------------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------------------------

def rewrite(text, english=''):
    """Return ``(new_text, rules, flags)`` for one France French string."""
    if not text:
        return text, [], []
    stripped = text.strip()
    label = LABELS.get(stripped.lower())
    if label and english.strip().lower() in ('mobile', 'mobile phone', 'mobile:', 'cell phone'):
        return text.replace(stripped, label), ['label'], []

    work, saved = _protect(text)
    rules, flags = [], []
    for phrase in PHRASES:
        work, changed = phrase.apply(work, english)
        if changed:
            rules.append(phrase.name)
    for noun in NOUNS:
        work, changed = noun.apply(work, english, flags)
        if changed:
            rules.append(noun.name)
    # follow-ups that read better once nouns are swapped
    work = re.sub(r'(âge des comptes) des (clients|fournisseurs)', r'\1 \2', work, flags=re.I)
    # "E-mail Marketing" / "SMS Marketing" kept the English word order
    work = re.sub(r'(?<![\w-])(courriels?|textos?) marketing(?![\w-])',
                  lambda m: _match_case(m.group(0), f'marketing par {m.group(1).lower().rstrip("s")}'),
                  work, flags=re.I)
    result = _restore(work, saved)
    if result == text:
        return text, [], []
    return result, sorted(set(rules)), sorted(set(flags))
