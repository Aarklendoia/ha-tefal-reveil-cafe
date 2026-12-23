# Protocole Bluetooth de la Tefal Réveil Café

Relevé par analyse statique de l'application Android officielle « Réveil Café » 1.2.23 (`com.groupeseb.fcmconnect`), retirée des stores. Ce document décrit ce que fait l'application. Les points marqués **à vérifier** n'ont pas encore été observés sur une vraie machine.

## Connexion

| Rôle | UUID |
| --- | --- |
| Service, présent dans l'annonce | `86aeb3e0-5849-11e3-86a9-0002a5d5c51b` |
| Commandes (écriture) | `8f8d35e0-5849-11e3-aaf2-0002a5d5c51b` |
| Réponses (notifications) | `99c183e0-5849-11e3-a1d4-0002a5d5c51b` |
| Code d'accès (écriture) | `672b49c0-d053-11e3-ad6e-0002a5d5c51b` |

1. Première association : débrancher et rebrancher la machine, puis appui court sur **Prog** (la lumière bleue clignote).
2. Se connecter, attendre 1,5 s, puis écrire le code d'accès `SEBCoffeeConnect` (16 octets ASCII, identique pour toutes les machines).
3. L'application n'active les notifications qu'une fois l'appairage Bluetooth terminé. Aucun serveur n'intervient.

## Trames

`00 <longueur> <type> <données> <CRC>` : la longueur compte le type et les données. Le CRC est un CRC-16/XMODEM (polynôme `0x1021`, valeur initiale 0), octet de poids fort en premier. `06` est un ACK, `15` un NACK, sur un seul octet sans CRC. Vérifié : un arrêt demandé alors que la machine est déjà en veille reçoit un NACK.

Observé sur une vraie machine juste après la connexion : `01 02 01 01 3B C4`, même structure avec `01` en tête. Son rôle est inconnu, il est ignoré.

Observé sur une vraie machine juste après la connexion : `01 02 01 01 3B C4`, même structure avec `01` en tête. Son rôle est inconnu, il est ignoré.

| Commande | Trame sans CRC |
| --- | --- |
| Demander l'état | `00 01 01` |
| Lancer le café | `00 01 02` |
| Arrêter | `00 01 03` |
| Mettre à l'heure | `00 05 04 <jour> <heure> <minute> <seconde>` (lundi = 0) |
| Écrire les programmes 1 / 2 | `00 0F 05 …` / `00 0F 07 …` |
| Lire les programmes 1 / 2 | `00 01 06` / `00 01 08` |
| Remettre à zéro le compteur de détartrage | `00 01 0A` |

## État (type `81`)

| Octet des données | Contenu |
| --- | --- |
| 0 | 0 veille, 1 chauffe, 2 jumelage (confirmé après un appui sur Prog) |
| 1-2 | secondes avant l'arrêt automatique |
| 3-6 | jour, heure, minute, seconde (`FF` après une coupure de courant) |
| 7 | 1 si un programme existe |
| 8 | utilisations depuis le détartrage |
| 9-10 | utilisations au total |

Vérifié sur une vraie machine : le lancement met le compteur à 2400 s (`09 60`) et la machine s'arrête seule 40 min plus tard. Elle envoie aussi son état d'elle-même après chaque commande. L'application affiche « café en cours » au-dessus de 1980 s restantes, puis « café prêt » : c'est une estimation (7 min de préparation), le café finit de couler peu après.

## Programmes (types `85` et `87`)

Sept paires heure/minute, de lundi à dimanche. `FF FF` : pas de programme. Heure + `0x20` : une seule fois. Les deux trames donnent au plus deux cafés par jour.
