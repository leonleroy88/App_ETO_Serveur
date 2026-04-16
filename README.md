# 🌐 Interface Web ETO Controller

Interface web moderne pour contrôler vos molettes ETO à distance via navigateur (iPad, téléphone, ordinateur).

## ✨ Fonctionnalités

- **Contrôle à distance** via navigateur web
- **Temps réel** : Position, température, couple affichés en direct
- **Calibration zéro** pour chaque moteur
- **Limites configurables** ±90° (moteur 3) et ±45° (moteur 4)
- **Intégration Arduino** : Contrôle boutons physiques + interface
- **Responsive** : Fonctionne sur iPad, téléphone, ordinateur

## 📋 Prérequis

```bash
pip install flask flask-socketio pyserial dynamixel-sdk
```

## 🚀 Démarrage

### 1. Structure des fichiers

```
votre_dossier/
├── app.py           # Serveur Flask
├── templates/
│   └── index.html   # Interface web
└── static/
    └── style.css    # Styles
```

### 2. Lancer le serveur

```bash
python app.py
```

### 3. Accéder à l'interface

**Local (même ordinateur) :**
```
http://localhost:5000
```

**Depuis un autre appareil (iPad, téléphone) :**
```
http://192.168.X.X:5000
```

Pour trouver votre adresse IP :
- **Windows** : `ipconfig` → Cherchez "Adresse IPv4"
- **macOS/Linux** : `ifconfig` ou `ip addr`

## 🎮 Utilisation

### Connexion initiale

1. **Ports COM** : Configurez dans le header
   - Port DXL : `COM4` (Dynamixel U2D2)
   - Baud : `57600`
   - Port ARD : `COM5` (Arduino)

2. **Connecter** : Cliquez sur le bouton CONNECTER

3. **Vérification** : Les points verts indiquent les moteurs en ligne

### Calibration

1. **Positionnez physiquement** chaque molette à 0°
2. **Cliquez** "MISE À ZÉRO" sur chaque carte
3. **Validé** : Le status passe à "Calibré @ XXXX ticks"

### Contrôle

**Via l'interface :**
- Déplacez le **curseur** à l'angle souhaité
- Cliquez **"► APPLIQUER"**
- Le potentiomètre visuel tourne en temps réel

**Via Arduino (Moteur 4 uniquement) :**
- **Bouton 1** : Rotation dans un sens
- **Bouton 2** : Rotation dans l'autre sens
- Le curseur suit automatiquement

### Limites de sécurité

1. Modifiez les valeurs min/max dans chaque carte
2. Cliquez sur **✓** pour valider
3. Le curseur s'adapte aux nouvelles limites

### Retour à zéro global

Cliquez sur **"◎ RETOUR À LA POSITION INITIALE"** en bas de page pour ramener les deux moteurs à leur position calibrée.

## 🔧 Configuration avancée

### Ports COM personnalisés

Modifiez dans `app.py` :
```python
ARDUINO_PORT = "COM5"  # Votre port Arduino
```

### Vitesse Arduino

Ajustez la vitesse de rotation avec les boutons :
```python
ARDUINO_VELOCITY = 30  # 0-265 (plus élevé = plus rapide)
```

### Sécurité réseau

Par défaut, le serveur écoute sur `0.0.0.0` (toutes les interfaces). Pour limiter l'accès local uniquement :

```python
socketio.run(app, host='127.0.0.1', port=5000)
```

## 📱 Accès depuis iPad/téléphone

1. **Même réseau WiFi** : L'ordinateur et l'iPad doivent être sur le même réseau
2. **Pare-feu** : Autorisez le port 5000 si nécessaire
3. **URL** : `http://192.168.X.X:5000` (remplacez par votre IP)

### Raccourci iPad

1. Ouvrez Safari et accédez à l'interface
2. Appuyez sur **Partager** (icône ⬆️)
3. Sélectionnez **"Sur l'écran d'accueil"**
4. L'interface sera accessible comme une app native !

## 🐛 Dépannage

### "Erreur DXL: Impossible d'ouvrir COM4"
- Vérifiez que le U2D2 est branché
- Le bon port COM est sélectionné
- Aucune autre application n'utilise le port

### "Mode Simulation"
- Le SDK Dynamixel n'est pas installé
- Installation : `pip install dynamixel-sdk`

### Les moteurs ne bougent pas
1. **Vérifiez la calibration** : Les moteurs doivent être calibrés (MISE À ZÉRO)
2. **Status en ligne** : Le point doit être vert
3. **Console** : Regardez les logs dans le terminal pour les erreurs

### Arduino ne fonctionne pas
- Vérifiez le port COM Arduino
- L'Arduino doit envoyer `btn1,btn2,pot` au format CSV
- Baudrate : 9600

## 📊 Données temps réel

L'interface affiche en continu :
- **Position** : Angle en degrés
- **Température** : En °C
- **Couple** : Pourcentage de charge (CW/CCW)
- **Status Arduino** : STOP / AVANT / ARRIÈRE

## 🔒 Sécurité

- Les **limites angulaires** sont respectées même avec Arduino
- Les commandes nécessitent une **calibration préalable**
- La **déconnexion** désactive automatiquement les moteurs

## 💡 Astuces

- **Mode sombre** : Modifiez les couleurs dans `style.css`
- **Multi-utilisateurs** : Plusieurs personnes peuvent se connecter simultanément
- **Logs** : Tous les événements sont affichés dans le terminal du serveur

## 📝 Notes

- Le serveur doit rester actif pour utiliser l'interface
- Fermez proprement avec `Ctrl+C` pour désactiver les moteurs
- En mode simulation (sans SDK), l'interface fonctionne mais les moteurs ne bougent pas

---

**Créé pour le projet Sonde ETO**  
Interface web moderne + Tkinter = Contrôle complet ! 🚀
