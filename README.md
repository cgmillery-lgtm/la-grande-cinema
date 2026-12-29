# La Grande Cinéma

Prototype simple de réservation de places avec Python, Flask et SQLite.

## Fonctions

- Consulter les films, les séances et les places disponibles.
- Créer un compte et réserver une ou plusieurs places.
- Voir ou annuler un billet numérique.
- Administrer les séances et consulter le remplissage.
- Consulter l’API et sa documentation Swagger.

## Démarrer

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py init-demo
python app.py create-admin
python app.py
```

Ouvrir `http://127.0.0.1:5000`. La documentation de l’API est sur `/api/docs/`.

La commande `init-demo` crée quelques films, salles, places et séances. `create-admin` demande un identifiant et un mot de passe dans le terminal. Les places d’une salle doivent correspondre à sa capacité.

Pour un déploiement, définir `SECRET_KEY` avec une valeur secrète et `DATABASE_PATH` avec un chemin de base de données persistant. Le serveur intégré de Flask sert au développement ; un hébergement de production doit utiliser un serveur WSGI.

## Déploiement de démonstration

Le fichier `render.yaml` prépare un déploiement gratuit sur Render. Après avoir lié le dépôt GitHub à Render, choisir la branche `develop` et créer le service avec ce fichier. L’application ajoute les films et séances de démonstration au démarrage.

La formule gratuite peut redémarrer et son stockage local n’est pas permanent. Les comptes et réservations de démonstration peuvent donc être réinitialisés. Ce réglage convient pour présenter le prototype, pas pour conserver de vraies réservations.

## Tests et couverture

```powershell
python -m pip install -r requirements-dev.txt
python -m coverage run --source=app -m unittest discover -s tests -v
python -m coverage report -m
```

## Branches Git

- `main` : version stable.
- `develop` : intégration.
- `feature/nom-court` : nouvelle fonctionnalité.
- `fix/nom-court` : correction.
- `docs/nom-court` : documentation.

Écrire les noms en minuscules, avec des tirets. Les branches de travail partent de `develop` et sont proposées vers `develop` par merge request.
