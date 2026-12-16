# Ajout de `commande.depot_reception_id` : le dépôt qui recevra la
# marchandise (null = dépôt central), choisi à la commande et confirmé à la
# réception. Un dépôt « transit » trace les ventes directes intersociétés.
#
# Sous SQLite l'AddField reconstruit `commande`, ce qui réécrirait vers la
# table temporaire les corps des triggers d'audit qui la lisent (la fille
# ligne_commande et les polymorphes piece_jointe / validation résolvent leur
# société via `commande`) puis la supprimerait. On retire donc ces triggers
# AVANT l'AddField ; core/0041_audit_commande_depot les régénère juste après.
from django.db import migrations, models


TABLES_AUDIT = ('commande', 'ligne_commande', 'piece_jointe', 'validation')


def _retirer_triggers(apps, editor):
    from core.migrations import _audit_schema_v1 as schema
    for table in TABLES_AUDIT:
        for name in schema.names({'table': table}).values():
            editor.execute(f'DROP TRIGGER IF EXISTS {schema.quote(name)}'
                           + ('' if editor.connection.vendor == 'sqlite'
                              else ' ON ' + schema.quote(table)))
            if editor.connection.vendor != 'sqlite':
                editor.execute(f'DROP FUNCTION IF EXISTS {schema.quote(name)}()')


def _noop(apps, editor):
    # Le retour arrière est pris en charge par core/0041 qui régénère les
    # triggers (version précédente) après avoir défait cette colonne.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('commercial', '0005_tarif_regle'),
    ]

    operations = [
        migrations.RunPython(_retirer_triggers, _noop),
        migrations.AddField(
            model_name='commande',
            name='depot_reception_id',
            field=models.UUIDField(blank=True, null=True),
        ),
        migrations.RunPython(_noop, _retirer_triggers),
    ]
