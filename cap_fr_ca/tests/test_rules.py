from odoo.tests import BaseCase, tagged

from odoo.addons.cap_fr_ca.lib.fr_ca_rules import rewrite


@tagged('post_install', '-at_install')
class TestQuebecRules(BaseCase):
    """The offline rules that turn Odoo's France French strings into Québec French."""

    def assertRewrite(self, french, english, expected):
        new, _rules, flags = rewrite(french, english)
        self.assertEqual(new, expected)
        self.assertFalse(flags, f'unexpected flags {flags}')

    def test_devis_becomes_feminine_soumission_with_agreement(self):
        self.assertRewrite('Le devis a été envoyé.', 'The quotation has been sent.',
                           'La soumission a été envoyée.')
        self.assertRewrite('Nouveau devis', 'New Quotation', 'Nouvelle soumission')
        self.assertRewrite("La société d'un devis existant", 'quotation',
                           "La société d'une soumission existante")
        self.assertRewrite('Devis vu par le client %s', 'Quotation viewed by customer %s',
                           'Soumission vue par le client %s')

    def test_invariant_noun_takes_its_number_from_english(self):
        self.assertRewrite('Devis', 'Quotations', 'Soumissions')
        self.assertRewrite('Devis', 'Quotation', 'Soumission')

    def test_avoir_noun_changes_but_verb_stays(self):
        self.assertRewrite('Créer un avoir', 'Create credit note', 'Créer une note de crédit')
        self.assertRewrite('Avoir annulé', 'Cancelled Credit Note', 'Note de crédit annulée')
        self.assertRewrite('Vous devez avoir les droits.', 'You must have rights on credit notes.',
                           'Vous devez avoir les droits.')
        # Odoo's own typo in the English source must not hide the noun
        self.assertRewrite('Émettre des avoirs', 'Issue credits notes', 'Émettre des notes de crédit')

    def test_avoir_auxiliary_does_not_agree(self):
        self.assertRewrite('Le devis a expiré', 'The quotation expired', 'La soumission a expiré')

    def test_email_becomes_courriel_with_elision(self):
        self.assertRewrite("L'e-mail %(email)s est invalide", 'Email %(email)s is invalid',
                           'Le courriel %(email)s est invalide')
        self.assertRewrite('Envoyer par e-mail', 'Send by Email', 'Envoyer par courriel')
        self.assertRewrite('E-mail Marketing', 'Email Marketing', 'Marketing par courriel')

    def test_code_and_markup_are_never_touched(self):
        self.assertRewrite('Tapez <b>/ticket</b> pour créer des tickets', 'Type /ticket to create tickets',
                           'Tapez <b>/ticket</b> pour créer des billets')
        self.assertRewrite("Créer un ticket (/ticket titre du ticket)", 'Create a ticket (/ticket ticket title)',
                           "Créer un billet (/ticket titre du billet)")
        self.assertRewrite('<span class="o-mail-Thread" t-esc="email">E-mail</span>', 'Email',
                           '<span class="o-mail-Thread" t-esc="email">Courriel</span>')
        self.assertRewrite('Voir sale.order et %(stock)s', 'See sale.order', 'Voir sale.order et %(stock)s')
        self.assertRewrite('E4 - Priority Mail Express Enveloppe', 'E4', 'E4 - Priority Mail Express Enveloppe')

    def test_stock_becomes_inventaire_but_rupture_de_stock_stays(self):
        self.assertRewrite('Mouvements de stock', 'Stock moves', "Mouvements d'inventaire")
        self.assertRewrite('Valorisation du stock', 'Stock valuation', "Valorisation de l'inventaire")
        self.assertRewrite('En rupture de stock', 'Out of stock', 'En rupture de stock')

    def test_taxes_wording(self):
        self.assertRewrite('Montant HT', 'Untaxed Amount', 'Montant avant taxes')
        self.assertRewrite('Montant toutes taxes comprises', 'Total', 'Montant taxes incluses')
        self.assertRewrite('Numéro de TVA', 'Tax ID', 'Numéro de taxe')
        self.assertRewrite('TVA intracommunautaire', 'Intra-community VAT', 'TVA intracommunautaire')

    def test_taxes_comprises_and_report_names(self):
        self.assertRewrite('Taxes comprises', 'Tax Included', 'Taxes incluses')
        self.assertRewrite('Taxe comprise dans le prix', 'Tax included in price', 'Taxe incluse dans le prix')
        self.assertRewrite('Balance comptable', 'Trial Balance', 'Balance de vérification')
        self.assertRewrite("Configurer les digests d'e-mails", 'Configure Digest Emails',
                           'Configurer les résumés de courriels')

    def test_remise_depends_on_the_english_meaning(self):
        self.assertRewrite('la remise est appliquée', 'discount applied', 'le rabais est appliqué')
        self.assertRewrite('Remise (%)', 'Discount (%)', 'Rabais (%)')

    def test_other_quebec_terms(self):
        self.assertRewrite('Notes de frais', 'Expenses', 'Comptes de dépenses')
        self.assertRewrite('Le week-end', 'weekend', 'La fin de semaine')
        self.assertRewrite('Fiche de paie', 'Payslip', 'Talon de paie')
        self.assertRewrite('Chat en direct', 'Live chat', 'Clavardage en direct')
        self.assertRewrite('Créez des pistes depuis le Livechat.', 'Live Chat',
                           'Créez des pistes depuis le clavardage en direct.')
        self.assertRewrite("Facture d'acompte", 'Down payment invoice', 'Facture de dépôt')
        self.assertRewrite('Exercice', 'Fiscal Year', 'Exercice financier')
        self.assertRewrite('Le lettrage est terminé', 'Reconciliation done', 'Le rapprochement est terminé')
        self.assertRewrite('Mobile', 'Mobile', 'Cellulaire')
        self.assertRewrite('Application mobile', 'Mobile app', 'Application mobile')

    def test_ambiguous_agreement_is_flagged(self):
        _new, _rules, flags = rewrite('Ce devis que vous avez envoyé', 'This quotation you sent')
        self.assertTrue(flags)
        _new, _rules, flags = rewrite('actions de relance automatisées', 'automated follow-up actions')
        self.assertTrue(flags)
