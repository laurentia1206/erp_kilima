"""Frais accessoires d'achat des réceptions intersociétés : transport du
groupe provisionné en 408 et dépenses du circuit rattachées, incorporés au
coût d'entrée en stock. Création de table : aucune table existante n'est
reconstruite, les déclencheurs d'audit de la nouvelle table et des
polymorphes sont posés par core/0042."""
import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('groupe', '0001_adoption_modeles'),
    ]
    operations = [
        migrations.CreateModel(
            name='FraisReceptionInter',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False,
                                        primary_key=True, serialize=False)),
                ('reception_id', models.UUIDField()),
                ('societe_id', models.UUIDField()),
                ('source', models.CharField(max_length=16)),
                ('libelle', models.CharField(max_length=255)),
                ('montant_usd', models.DecimalField(decimal_places=2, max_digits=18)),
                ('montant_stock_usd', models.DecimalField(decimal_places=2,
                                                          default=0, max_digits=18)),
                ('course_id', models.UUIDField(blank=True, null=True)),
                ('ordre_id', models.UUIDField(blank=True, null=True)),
                ('statut_fnp', models.CharField(blank=True, max_length=16, null=True)),
                ('ecriture_id', models.UUIDField(blank=True, null=True)),
                ('created_by', models.UUIDField(blank=True, null=True)),
                ('created_at', models.DateTimeField(blank=True, null=True)),
            ],
            options={'db_table': 'frais_reception_inter', 'managed': True},
        ),
    ]
