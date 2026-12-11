# GRH – Gestion du personnel (Angular + Python)

Deux façons de l'utiliser avec le même code : **dans un navigateur** (ci-dessous) ou **application installée** (Windows/Mac, plus bas).

Application de bureau pour Windows et macOS : interface Angular, serveur Python (FastAPI), base SQLite locale,
fenêtre native (pywebview). Modules : tableau de bord, employés, contrats (alertes d'expiration), congés et permissions, rapports Excel et PDF (enregistrés dans Documents/GRH/Rapports).

Les données sont stockées dans le dossier utilisateur (Windows : `%LOCALAPPDATA%\GRH`, macOS : `~/Library/Application Support/GRH`).
Elles ne sont jamais touchées par une mise à jour ; une sauvegarde est faite automatiquement avant chaque mise à jour.

## Utilisation dans un navigateur

### Sur un seul ordinateur (le plus simple)
```
cd backend
python -m venv .venv && source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements-server.txt
python server.py          # ouvre http://127.0.0.1:8000 dans le navigateur
```
Au premier lancement, la page demande de créer le compte administrateur. Les données sont dans le dossier utilisateur
(Windows : `%LOCALAPPDATA%\GRH`, Mac : `~/Library/Application Support/GRH`).

### Sur un serveur, accessible à plusieurs personnes (Docker)
```
docker compose up -d --build        # http://adresse-du-serveur:8000
```
Les données sont dans le volume Docker `grh-data` (à sauvegarder régulièrement).

**Avant d'ouvrir l'application sur Internet, mettez-la derrière HTTPS** (mots de passe et données du personnel). Exemple avec Caddy
(certificat automatique) : fichier `Caddyfile`
```
rh.votre-domaine.com {
    reverse_proxy localhost:8000
}
```
puis mettre `GRH_SECURE_COOKIES: "1"` dans `docker-compose.yml`. Sans HTTPS, limitez l'accès au réseau interne de l'entreprise.

### Comptes et droits
| Profil | Consulter | Modifier les données | Gérer les comptes |
|---|---|---|---|
| Administrateur | oui | oui | oui |
| Responsable RH | oui | oui | non |
| Comptable | oui | non | non |
| Directeur | oui | non | non |

Mots de passe chiffrés (scrypt), session de 12 h, verrouillage 15 min après 5 échecs. Les rapports sont téléchargés par le navigateur.
Dans ce mode il n'y a pas de bouton « Mise à jour » : on met à jour le serveur (`git pull` puis `docker compose up -d --build`) ; la base est migrée sans perte.

## Application installée (Windows / Mac)

## Lancer en développement
```
cd frontend && npm install && npx ng build && cd ..
rm -rf backend/static && cp -r frontend/dist/frontend/browser backend/static      # Windows : copier le dossier à la main
cd backend && python -m venv .venv && source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest -q          # tests
python desktop.py            # ouvre l'application
```

## Publier une version (installateurs Windows + Mac, automatique)
1. Mettre le projet sur GitHub (dépôt **public**).
2. Après vos modifications : `git commit`, puis `git tag v1.1.0` et `git push origin main v1.1.0`.
3. GitHub Actions (fichier `.github/workflows/release.yml`) construit `GRH-Setup-1.1.0.exe` et `GRH-1.1.0-mac-arm64.dmg`
   et les publie dans l'onglet « Releases ». Le dépôt de mise à jour est renseigné automatiquement.

## Bouton « Mise à jour »
Dans le menu latéral : l'application interroge la dernière « Release » GitHub, compare les versions, télécharge l'installateur
(vérification de la somme de contrôle SHA-256), sauvegarde la base, puis :
- Windows : installe en silence et relance l'application ;
- macOS : ouvre l'image disque, glisser GRH dans Applications (remplacer).
Un badge orange « Mise à jour disponible » apparaît dès le démarrage s'il y a une nouvelle version.

## Modifier la base de données dans une future version
Ajouter un nouvel élément **à la fin** de la liste `MIGRATIONS` dans `backend/app/db.py` (ne jamais modifier les anciens) :
les données existantes sont conservées et le schéma est mis à niveau au premier lancement.

## Remarques
- Les applications ne sont pas signées : Windows affiche « Windows a protégé votre ordinateur » (Informations complémentaires →
  Exécuter quand même) ; sur Mac, clic droit → Ouvrir au premier lancement.
- Le workflow produit un Mac Apple Silicon (M1 et suivants) ; un Mac Intel demande une seconde ligne dans le workflow.
- L'application installée demande aussi une connexion (compte administrateur créé au premier lancement).
