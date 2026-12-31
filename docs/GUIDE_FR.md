# Guide de compréhension

À lire avant un entretien : vous devez pouvoir expliquer chaque point sans le document.

## Le sujet en une minute

Un BMS surveille la batterie d'un véhicule. Si une mesure devient dangereuse, il ouvre les **contacteurs** et coupe le courant. Ici, le BMS, la batterie et le véhicule sont simulés sur PC : c'est du **software-in-the-loop (SIL)**.

## Le vocabulaire utile

| Terme | Sens |
|---|---|
| Tension de cellule | Environ 3,0 V vide et 4,2 V pleine |
| SOC | Niveau de charge, de 0 à 100 % |
| CAN | Réseau du véhicule : des trames de 8 octets |
| CRC | Octet de contrôle qui révèle une trame abîmée |
| Compteur « alive » | Augmente à chaque trame ; s'il est figé, l'émetteur est bloqué |
| DTC | Code défaut mémorisé par le calculateur |
| UDS | Protocole pour lire ou effacer ces codes |
| Débounce | Attendre qu'une anomalie dure avant de réagir |

## Le chemin d'un test

1. L'exigence : « au-dessus de 60 °C, ouvrir en moins de 500 ms » (`REQ-010`).
2. Le test démarre le banc, chauffe la batterie à 61 °C et mesure le temps d'ouverture.
3. Le marqueur `req` relie le test à l'exigence dans `reports/traceability.html`.
4. Un ECU défectueux qui attend 600 ms doit faire échouer ce test.

## Questions probables en entretien

**Pourquoi pas une coupure immédiate à 60 °C ?** Un parasite de quelques millisecondes arrêterait le véhicule. On attend 300 ms.

**Pourquoi -40 °C est-il un défaut ?** C'est la valeur lue quand le fil du capteur est coupé. La croire serait dangereux : la batterie pourrait surchauffer sans être vue.

**Pourquoi tester une seule cellule haute ?** Avec la moyenne des 12 cellules, une cellule dangereuse passerait inaperçue.

**Pourquoi les contacteurs ne se referment-ils pas seuls ?** Le conducteur ne s'y attend pas. Il faut une nouvelle demande volontaire.

**Quel bug avez-vous trouvé ?** Un faux contact à -40 °C pendant 150 ms arrêtait la charge. Voir le README.

**Différence entre SIL et HIL ?** En SIL, tout est logiciel. En HIL, le vrai calculateur est branché à un simulateur, ce qui vérifie aussi l'électronique et le temps réel.

## Pour se l'approprier

1. Changez `over_temperature` à 65 dans `ecu.py` et regardez quels tests échouent.
2. Ajoutez une exigence `REQ-015` (alerte à 55 °C), son code et son test.
3. Ajoutez un ECU défectueux dans `mutants.py` et vérifiez qu'il est attrapé.
