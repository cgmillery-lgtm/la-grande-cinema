# La Grande Cinéma

Application web de consultation des séances et de réservation de places pour le cinéma La Grande Cinéma.

## Branches principales

- `main` : versions stables et prêtes à être déployées.
- `develop` : intégration des fonctionnalités avant stabilisation.

Les fonctionnalités et corrections sont développées dans des branches dédiées, puis intégrées à `develop` par merge request.

## Convention de nommage des branches

Format : `<type>/<description-courte-en-minuscules>`.

| Préfixe | Usage | Exemple |
| --- | --- | --- |
| `feature/` | Nouvelle fonctionnalité | `feature/seat-reservation` |
| `fix/` | Correction d'un bug | `fix/double-booking` |
| `test/` | Ajout ou évolution de tests | `test/reservation-service` |
| `docs/` | Documentation | `docs/api-reservation` |
| `refactor/` | Réorganisation sans changement fonctionnel | `refactor/booking-service` |

Utiliser des mots anglais séparés par des tirets, sans espace ni accent. Les branches de travail partent de `develop` et sont proposées vers `develop` par merge request. Une version validée est ensuite intégrée à `main`.
