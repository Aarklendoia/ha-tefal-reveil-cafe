# Tefal Réveil Café pour Home Assistant

Pilote en local, par Bluetooth, la cafetière Tefal Réveil Café dont l'application officielle a été retirée. Projet indépendant, sans lien avec Tefal ni le Groupe SEB.

> **Version 0.2.** Association, lecture de l'état, mise à l'heure et lancement vérifiés sur une vraie machine.

## Attention

Le lancement à distance fait chauffer la machine sans vérifier l'eau, le café ni la verseuse. Ne lancez un café que si tout est prêt.

## Entités

- **Café** : interrupteur qui lance et arrête la machine
- **État** : veille, café en cours, maintien au chaud, association
- **Arrêt automatique dans**, **Prochain café programmé**
- **Détartrage à faire** (au-delà de 40 utilisations, comme l'application), compteurs d'utilisations
- Boutons **Mettre à l'heure** et **Remettre à zéro le compteur de détartrage**

Les programmes de la machine sont lus, pas modifiés. L'horloge est remise à l'heure automatiquement, comme le faisait l'application, car la machine la perd à chaque coupure de courant.

## Tester sans Home Assistant

Depuis un ordinateur Linux avec Bluetooth, près de la cafetière :

```bash
uv run --with bleak --with bleak-retry-connector tools/probe.py scan
uv run --with bleak --with bleak-retry-connector tools/probe.py state -v   # ne fait que lire
uv run --with bleak --with bleak-retry-connector tools/probe.py start -v   # demande confirmation
```

Pour la première association, débranchez et rebranchez la cafetière, faites un appui court sur **Prog**, puis lancez `state` aussitôt.

## Installer

1. Il faut un adaptateur Bluetooth reconnu par Home Assistant, ou un proxy Bluetooth ESPHome avec connexions actives. Les relais Bluetooth des Shelly ne suffisent pas.
2. Copiez `custom_components/tefal_reveil_cafe` dans le dossier `custom_components` de Home Assistant, puis redémarrez.
3. La cafetière est proposée dans **Paramètres > Appareils et services**.

La machine reste connectée à Home Assistant.

## Développer

```bash
pip install -r requirements_test.txt ruff
pytest
ruff check . && ruff format --check .
```

Le protocole est décrit dans [docs/PROTOCOL.md](docs/PROTOCOL.md).
