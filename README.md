# GTA Vice City Checklist

Checklist du 100 % de **GTA Vice City** (version PC classique), avec une carte interactive.

**[⬇ Télécharger GTAVC_Checklist.exe](https://github.com/Lakio/GTAVC-Checklist/releases/latest/download/GTAVC_Checklist.exe)**. C'est un fichier unique qui fonctionne sans Python. Toutes les versions sont sur la [page des releases](https://github.com/Lakio/GTAVC-Checklist/releases). Le launcher [GTA Checklist](https://github.com/Lakio/GTA-Checklist-Launcher) peut aussi la télécharger et la mettre à jour.

## Ce que l'appli suit (178 éléments, soit les 154 points de progression du jeu)

- **Histoire** : les missions classées par contact, de Ken Rosenberg à « Keep Your Friends Close... ».
- **Autres contacts** :
  - Umberto Robina, Auntie Poulet, Love Fist et Mitch Baker ;
  - les assassinats par cabine téléphonique.
- **Propriétés et entreprises** :
  - les 15 achats ;
  - les missions de l'imprimerie, des studios de cinéma, de Kaufman Cabs, de l'usine de glaces et du chantier naval ;
  - le Pole Position Club ;
  - les courses et les 4 listes d'import de Sunshine Autos.
- **Missions annexes** :
  - taxi, ambulancier, pompier, justicier et livreur de pizzas ;
  - le stade, les checkpoints en hélico et les épreuves ;
  - les voitures télécommandées, le stand de tir et les 15 braquages.
- **Rampages** (35), **Sauts uniques** (36) et **Paquets cachés** (100).

Les règles ont été vérifiées sur des sauvegardes : le total calculé est égal à la progression enregistrée par le jeu.

## D'où viennent les informations

L'appli lit l'état du jeu de deux façons :

1. **En direct**, quand `gta-vc.exe` tourne. Elle lit la mémoire du jeu et ne la modifie jamais.
2. **Depuis la dernière sauvegarde** de `Documents\GTA Vice City User Files`, quand le jeu n'est pas lancé.

Au premier lancement, la carte et toutes les positions sont tirées de **tes fichiers de jeu** :

- la carte radar vient de `models\gta3.img` ;
- les paquets, les rampages, les sauts et les propriétés viennent de `data\main.scm`.

Aucune image du jeu n'est incluse dans le projet. Les données générées sont rangées dans `%APPDATA%\GTAVC_Checklist`.

Tu peux cocher ou décocher un élément à la main avec un clic droit. Ce réglage est enregistré dans `progress.json`.

## Lancer

- Version .exe : [télécharge `GTAVC_Checklist.exe`](https://github.com/Lakio/GTAVC-Checklist/releases/latest/download/GTAVC_Checklist.exe) et lance-le.
- Depuis les sources : `Lancer.bat`. Au premier lancement, il crée l'environnement Python.
- Pour créer un exécutable : `build_exe.bat`, qui produit `dist\GTAVC_Checklist.exe`.

Le launcher **GTA Checklist** trouve ce dossier tout seul.
