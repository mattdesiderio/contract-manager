# Pilotage des contrats (bêta)

Application web de pilotage des contrats d'occupation domaniale : concessions portuaires d'abord, autorisations d'occupation temporaire et conventions ensuite. Elle est éditée par MJV SARL. La bêta sert d'outil interne pour piloter la concession des ports de commerce de Fécamp et du Tréport, du point de vue de SPC Côte d'Albâtre.

La ligne directrice est la sobriété : peu d'écrans, aucune dépendance lourde, un socle que l'on enrichit par étapes.

![Tableau de bord](docs/captures/tableau-de-bord.png)

## Ce que fait la bêta

Un **contrat** porte une fiche d'identité (parties, sites, dates, mode de remise exigé) et ses **documents contractuels** : contrat signé, annexes, avenants.

Chaque contrat porte des **obligations**. Une obligation est ponctuelle ou périodique (mensuelle, trimestrielle, semestrielle, annuelle). Elle indique l'article du contrat, la partie qui doit fournir, les pièces attendues, la pénalité encourue et l'effort de préparation. L'effort fixe le délai d'alerte : 15, 30 ou 90 jours avant l'échéance. Une obligation peut être marquée « à vérifier » tant qu'elle n'a pas été rapprochée du texte signé.

Chaque obligation génère ses **échéances** sur cinq ans glissants, dans la limite de la fin du contrat. Une échéance reçoit des pièces, puis est marquée remise. Elle affiche l'un des états suivants : à venir, à traiter, remis, en retard, rejeté. Le rejet par le cocontractant est enregistré avec son motif et repasse l'échéance en rouge. Si le contrat exige un envoi papier ou recommandé, la plateforme affiche un avertissement et demande de confirmer l'envoi postal avant de marquer la remise.

Le **tableau de bord** présente quatre blocs : santé des contrats, retards et rejets, échéances des trente prochains jours, avancement des rapports à venir. Le score de santé mesure la part des échéances des douze derniers mois remises à temps ; une remise tardive compte pour moitié. Il se lit en quatre paliers : conforme, vigilance, à risque, critique.

Le **calendrier** liste les échéances par mois, filtrables par contrat et par état.

Le **journal** horodate chaque action (création, dépôt, remise, rejet, modification). Il s'exporte en CSV et sert de preuve en cas de contestation.

Les pièces ne sont jamais servies publiquement : chaque téléchargement vérifie l'organisation de l'utilisateur.

## Connexion sans mot de passe

L'utilisateur saisit son adresse électronique et reçoit un code de huit chiffres, valable dix minutes et utilisable une seule fois. Aucun mot de passe n'est créé ni transmis. L'administration Django (`/admin/`) passe par la même connexion.

Les protections sont les suivantes. Le code est tiré au hasard par le module `secrets` et seule son empreinte HMAC-SHA256 est conservée en base. Cinq essais erronés invalident le code. Un nouveau code invalide le précédent. Un compte ne peut pas demander plus de cinq codes par quart d'heure, une adresse IP pas plus de vingt. La page répond de la même façon qu'un compte existe ou non, ce qui évite de révéler les adresses enregistrées. La redirection après connexion refuse les adresses extérieures au site.

L'administrateur d'une organisation crée les accès depuis la page **Utilisateurs** : adresse, nom et rôle. L'utilisateur reçoit une invitation par courriel et se connecte aussitôt avec son adresse. Une personne déjà inscrite pour une autre organisation est simplement rattachée à la nouvelle, avec un rôle propre. L'organisation garde toujours au moins un administrateur.

Le code envoyé par courriel prouve la possession de la boîte de messagerie. Il pourra être complété plus tard par un second facteur (application d'authentification ou clé de sécurité) pour les comptes les plus sensibles.

**Envoi des courriels.** Il se configure par les variables `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` et `DEFAULT_FROM_EMAIL`. Tout service SMTP convient : celui de l'hébergeur, Brevo, Mailjet, Scaleway Transactional Email, etc. Sans configuration, les courriels sont écrits dans les journaux du serveur, ce qui suffit pour un premier démarrage. En secours, une personne ayant accès au serveur peut générer un code avec `python manage.py code_connexion adresse@exemple.fr`.

## Préparé pour la suite, sans être encore ouvert

Toutes les données sont rattachées à une **organisation**. Un utilisateur peut appartenir à plusieurs organisations avec un rôle par organisation : administrateur, contributeur ou lecteur. Le lecteur consulte sans modifier. Ce socle accueillera l'inscription en libre-service, l'abonnement et l'invitation de l'autre partie au contrat sans refonte du modèle de données. Le premier administrateur se crée avec la commande `creer_admin` ; les suivants depuis la page Utilisateurs.

Le champ « origine » des obligations distingue déjà la saisie manuelle de l'extraction automatique, qui viendra avec l'assistant d'intégration des contrats.

## Données de démarrage

La commande `donnees_demo` crée la concession SPC Côte d'Albâtre avec six obligations types : rapport annuel au 1er juin, statistiques mensuelles de trafic, tableau de pilotage mensuel, attestations d'assurance, redevance, programme d'investissements. **Ces données sont provisoires.** Dates, articles, montants et pénalités seront repris du contrat signé et de ses avenants dès leur intégration. Toutes ces obligations portent la mention « à vérifier ».

## Pile technique

Python 3.13, Django 6.1, PostgreSQL (SQLite accepté en développement), Gunicorn et WhiteNoise. Les écrans sont rendus côté serveur, sans chaîne de compilation JavaScript. Le choix suit l'orientation retenue pour l'équipe : Python et PostgreSQL, faciles à reprendre et à héberger partout.

L'application ne dépend d'aucun hébergeur. Toute la configuration passe par des variables d'environnement, décrites dans `.env.example`.

## Lancer en local

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py creer_admin --email prenom.nom@exemple.fr --prenom Matthieu
python manage.py donnees_demo
python manage.py runserver
```

L'application répond sur http://127.0.0.1:8000. En local, le code de connexion s'affiche dans le terminal où tourne le serveur.

Les tests se lancent avec `python manage.py test`. Ils tournent aussi automatiquement sur GitHub à chaque pull request.

## Mettre en ligne

### Option 1 : serveur avec Docker (recommandée)

Sur un VPS ou tout hébergement qui accepte Docker :

```bash
git clone https://github.com/mattdesiderio/contract-manager.git
cd contract-manager
cp .env.example .env      # puis renseigner les valeurs
docker compose up -d --build
```

Au démarrage, le conteneur applique les migrations, crée le compte administrateur décrit dans `.env` (`CM_ADMIN_EMAIL`) et charge les données de démarrage si elles sont absentes. L'application écoute sur le port 8000. Un proxy HTTPS placé devant (Caddy, Nginx, Traefik ou celui de l'hébergeur) la publie sur le nom de domaine retenu.

Deux volumes conservent les données : `donnees_pg` pour la base, `pieces` pour les fichiers déposés. Ce sont eux qu'il faut sauvegarder.

### Option 2 : plateforme d'hébergement Python

Sur une plateforme qui exécute une application Python (Clever Cloud, Scalingo, Alwaysdata, etc.) avec une base PostgreSQL :

1. renseigner les variables de `.env.example` dans la console de l'hébergeur, dont `DATABASE_URL` ;
2. commande de construction : `pip install -r requirements.txt && python manage.py collectstatic --noinput` ;
3. commande de démarrage : `sh docker/demarrage.sh` ;
4. prévoir un stockage persistant monté sur le chemin indiqué par `DJANGO_MEDIA_ROOT` pour les pièces déposées.

### Tâche planifiée

Lancer une fois par mois `python manage.py generer_echeances` pour prolonger le calendrier des obligations périodiques au-delà de l'horizon de cinq ans.

## Organisation du code

```
config/            réglages Django et routes principales
pilotage/models.py organisations, contrats, obligations, échéances, pièces, journal
pilotage/views.py  écrans (tableau de bord, contrats, obligations, échéances, calendrier)
pilotage/management/commands/  creer_admin, donnees_demo, generer_echeances
templates/         gabarits HTML en français
static/            feuille de style unique
docker/            script de démarrage du conteneur
```

## Prochaines étapes envisagées

1. Intégrer le contrat signé de SPC Côte d'Albâtre, ses annexes et ses avenants, puis remplacer les données provisoires.
2. Alertes par courriel (immédiates ou récapitulatif hebdomadaire), en réutilisant la configuration SMTP de la connexion.
3. Assistant d'intégration : extraction des obligations depuis le texte du contrat, avec citation de l'article, score de confiance et file de vérification.
4. Dossier de préparation du rapport annuel, chapitre par chapitre, puis assistant de rédaction.
5. Invitation de l'autre partie au contrat, puis inscription en libre-service.
