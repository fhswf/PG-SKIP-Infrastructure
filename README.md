# FH-Server: Setup-Anleitung

> Team 1 – AI Infrastructure & Operations | Stand: 28.06.2026

---

## Voraussetzung

✓ EduVPN aktiv — der Server `gaming` (172.17.204.135) ist nur über EduVPN erreichbar.

---

## Übersicht: Wo laufen welche Befehle?

| Schritt | Wo ausführen |
|---|---|
| Server aktualisieren, Docker stoppen, k3s reset | SSH auf FH-Server |
| Repo klonen, Ansible, kubectl, make | Lokaler Rechner (Terminal) |

> Ansible, kubectl, helm und make werden direkt auf dem lokalen Rechner installiert.
> Es wird kein Docker Container benötigt.

---

## Gesamtablauf

```text
Phase 1:  Lokale Tools installieren
     ↓
Phase 2:  SSH-Zugang einrichten
     ↓
Phase 3:  FH-Server vorbereiten (per SSH)
     ↓
Phase 4:  Repo-Dateien anlegen
          → Makefile, Ansible, ArgoCD, App-Struktur
     ↓
Phase 5:  Bootstrap ausführen
          → make bootstrap     (k3s via Ansible installieren)
          → make kubeconfig    (kubeconfig lokal verfügbar machen)
          → make test          (Cluster-Verbindung prüfen)
          → make argocd-bootstrap  (ArgoCD + App-of-Apps installieren)
          ✓ Cluster ist jetzt GitOps-fähig
     ↓
Phase 6:  GitHub-Repo in ArgoCD registrieren
          → Deploy Key als Secret hinterlegen
          → ArgoCD Applications auf SSH-URL patchen
     ↓
Phase 7:  Traefik deployen
          → Ingress Controller via ArgoCD + HelmChart CRD
          ✓ HTTP/HTTPS Traffic routing aktiv
     ↓
Phase 8:  Harbor deployen
          → Container Registry via ArgoCD + HelmChart CRD
          → containerd auf dem Server für HTTP-Registry konfigurieren
          ✓ Container Images intern pushen und pullen
```

---

## Phase 1 — Lokale Voraussetzungen

### Schritt 1.1 — Tools installieren

**macOS:**

```bash
brew install ansible kubectl helm make git
```

**Ubuntu / Debian:**

```bash
sudo apt update
sudo apt install -y ansible make git curl

# kubectl
curl -LO "https://dl.k8s.io/release/v1.35.0/bin/linux/amd64/kubectl"
sudo install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl
rm kubectl

# helm
curl https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
```

**Windows:**

WSL2 mit Ubuntu installieren, dann wie Ubuntu/Debian vorgehen.

```
1. wsl --install          (in PowerShell als Admin)
2. Ubuntu aus Microsoft Store installieren
3. WSL2-Ubuntu-Terminal öffnen
4. Dann: sudo apt update && sudo apt install -y ansible make git curl
5. kubectl und helm wie Ubuntu oben
```

> **Wichtig für Windows:** Alle nachfolgenden Befehle im WSL2-Ubuntu-Terminal ausführen,
> nicht in CMD oder PowerShell. Das Repo ins WSL2-Dateisystem klonen
> (`~/PG-SKIP-Infrastructure`), nicht ins Windows-Dateisystem (`/mnt/c/...`).

### Schritt 1.2 — Versionen prüfen

```bash
ansible --version
kubectl version --client
helm version
make --version
```

> kubectl sollte dieselbe Minor-Version wie k3s auf dem Server haben: `v1.35.x`

---

## Phase 2 — SSH-Zugang einrichten

### Schritt 2.1 — SSH-Schlüsselpaar generieren

```bash
ssh-keygen -t ed25519 -C "mail@fh-swf.de" -f ~/.ssh/id_ed25519_skip
```

### Schritt 2.2 — Public Key beim Prof hinterlegen

```bash
cat ~/.ssh/id_ed25519_skip.pub
```

Den Inhalt an Prof. Giefers schicken — er trägt den Key auf dem Server ein.

### Schritt 2.3 — SSH-Konfiguration anlegen

In `~/.ssh/config` einfügen:

```text
Host gaming
    HostName 172.17.204.135
    User <eigener-username>
    IdentityFile ~/.ssh/id_ed25519_skip
    IdentitiesOnly yes
```

### Schritt 2.4 — Verbindung testen

```bash
ssh gaming
```

Erwartete Ausgabe:

```
Welcome to Ubuntu 24.04.3 LTS ...
```

> EduVPN muss aktiv sein. Mit `exit` wieder zurück in das lokale Terminal.

---

## Phase 3 — FH-Server vorbereiten (per SSH)

Alle Befehle in dieser Phase direkt auf dem Server ausführen (`ssh gaming`).

### Schritt 3.1 — Server aktualisieren

```bash
sudo apt update && sudo apt upgrade -y
```

### Schritt 3.2 — Docker stoppen und deaktivieren

```bash
sudo systemctl stop docker.service docker.socket
sudo systemctl disable docker.service docker.socket
```

> Docker besteht aus zwei Teilen: `docker.service` (Daemon) und `docker.socket`
> (lauscht auf Verbindungen). Beide müssen gestoppt werden — sonst bleibt der Socket
> aktiv und startet Docker bei Bedarf neu.

Prüfen:

```bash
sudo systemctl status docker.service docker.socket
```

Erwartete Ausgabe: beide `inactive (dead)`

### Schritt 3.3 — k3s deinstallieren

```bash
sudo k3s-uninstall.sh
```

> `k3s-uninstall.sh` liegt unter `/usr/local/bin/` und wird automatisch bei der
> k3s-Installation angelegt. Es entfernt k3s, alle Container, Volumes und den
> gesamten Kubernetes-Zustand sauber.

### Schritt 3.4 — `/opt/skip` anlegen

```bash
sudo mkdir -p /opt/skip
sudo chown -R :sudo /opt/skip
sudo chmod -R 775 /opt/skip
```

### Schritt 3.5 — Deploy Key erstellen und Repo clonen

**Deploy Key erzeugen:**

```bash
sudo mkdir -p /opt/skip/.ssh
sudo ssh-keygen -t ed25519 -C "skip-server-deploy" -f /opt/skip/.ssh/deploy_key
# Passphrase leer lassen
```

**Public Key anzeigen:**

```bash
sudo cat /opt/skip/.ssh/deploy_key.pub
```

**Public Key in GitHub hinterlegen:**

```
GitHub Repo → Settings → Deploy Keys → Add deploy key
Title:              skip-server
Key:                <Inhalt von deploy_key.pub>
Allow write access: NEIN (read-only reicht)
```

**SSH-Config einrichten:**

```bash
sudo tee /opt/skip/.ssh/config << EOF
Host github.com
    IdentityFile /opt/skip/.ssh/deploy_key
    StrictHostKeyChecking no
EOF
```

**Repo clonen:**

```bash
cd /opt/skip
sudo GIT_SSH_COMMAND="ssh -F /opt/skip/.ssh/config" \
git clone git@github.com:fhswf/PG-SKIP-Infrastructure.git
```

**Verzeichnis für alle Admins freigeben (einmalig pro Admin auf dem Server):**

```bash
git config --global --add safe.directory /opt/skip/PG-SKIP-Infrastructure
```

Server-Session beenden:

```bash
exit
```

---

## Phase 4 — Repo-Dateien anlegen (auf dem Admin-Rechner)

### Schritt 4.1 — GitHub SSH-Zugang einrichten

Damit `git clone` über SSH funktioniert, muss ein eigener SSH-Key bei GitHub hinterlegt sein.
Dieser Schritt ist einmalig pro Rechner — unabhängig vom Server-Key aus Phase 2.

**Schritt 4.0.1 — SSH-Schlüsselpaar generieren:**

```bash
ssh-keygen -t ed25519 -C "mail@fh-swf.de" -f ~/.ssh/id_ed25519_github
```

**Schritt 4.0.2 — Öffentlichen Schlüssel anzeigen:**

```bash
cat ~/.ssh/id_ed25519_github.pub
```

- Auf GitHub.com einloggen
- Rechts oben auf Profilbild klicken → **Settings** → **SSH and GPG keys** → **New SSH key**
- Titel vergeben (z.B. `skip-admin-macbook`) und Key einfügen

**Schritt 4.0.3 — SSH-Konfiguration anlegen:**

In `~/.ssh/config` einfügen:

```text
Host github.com
    HostName github.com
    User git
    IdentityFile ~/.ssh/id_ed25519_github
    IdentitiesOnly yes
```

**Schritt 4.0.4 — Verbindung testen:**

```bash
ssh -T git@github.com
```

Erwartete Ausgabe:

```
Hi <username>! You've successfully authenticated...
```

> **Zwei verschiedene SSH-Keys:** Der Key aus Phase 2 (`id_ed25519_skip`) ist für den
> Zugang zum FH-Server `gaming`. Dieser Key (`id_ed25519_github`) ist für den Zugang
> zu GitHub. Beide müssen separat eingerichtet werden.

### Schritt 4.2 — Repo klonen

```bash
git clone git@github.com:fhswf/PG-SKIP-Infrastructure.git
cd PG-SKIP-Infrastructure
```

> **Tipp:** Falls das Repo bereits über HTTPS geklont wurde, nachträglich auf SSH umstellen:
>
> ```bash
> git remote set-url origin git@github.com:fhswf/PG-SKIP-Infrastructure.git
> ```

### Schritt 4.3 — Verzeichnisstruktur anlegen

```bash
mkdir -p ansible
mkdir -p argocd
mkdir -p apps/core/metallb
mkdir -p apps/core/traefik
mkdir -p apps/core/cert-manager
mkdir -p apps/core/longhorn
mkdir -p apps/services/ollama
mkdir -p apps/services/open-webui
mkdir -p apps/services/qdrant
mkdir -p apps/services/monitoring
```

Ergebnis:

```
PG-SKIP-Infrastructure/
├── Makefile
├── bootstrap.sh
├── .gitignore
├── README.md
├── ansible/
│   ├── site.yml
│   └── inventory.ini.example
├── argocd/
│   └── app-of-apps.yaml
└── apps/
    ├── core/                  # Layer 4 — Infrastruktur-Dienste
    │   ├── metallb/
    │   ├── traefik/
    │   ├── cert-manager/
    │   └── longhorn/
    └── services/              # Layer 5 — KI-Dienste
        ├── ollama/
        ├── open-webui/
        ├── qdrant/
        └── monitoring/
```

### Schritt 4.4 — `.gitignore` anlegen

```bash
cat > .gitignore << 'EOF'
# Lokale Konfigurationsdateien — nicht committen
ansible/inventory.ini
kubeconfig

# SSH-Keys
*.pem
*.key
id_ed25519*
!*.pub

# Umgebungsvariablen
.env
EOF
```

### Schritt 4.5 — `bootstrap.sh` anlegen

```bash
cat > bootstrap.sh << 'EOF'
#!/bin/bash
set -euo pipefail

echo "=== SKIP Bootstrap ==="
echo "Zielserver: $(grep ansible_host ansible/inventory.ini | awk '{print $2}' | cut -d= -f2)"
echo ""

ansible-playbook -i ansible/inventory.ini ansible/site.yml

echo ""
echo "=== Bootstrap abgeschlossen ==="
echo "Nächster Schritt: make kubeconfig"
EOF

chmod +x bootstrap.sh
git update-index --chmod=+x bootstrap.sh
```

> `git update-index --chmod=+x` setzt das Executable-Bit direkt in Git —
> nach jedem `git clone` hat die Datei automatisch die richtigen Rechte.

### Schritt 4.6 — `Makefile` anlegen

```bash
cat > Makefile << 'EOF'
.PHONY: bootstrap kubeconfig test argocd-bootstrap argocd-password argocd-ui

# k3s auf dem Server installieren (via Ansible)
bootstrap:
	./bootstrap.sh

# kubeconfig vom Server holen und lokal verfügbar machen
kubeconfig:
	scp gaming:/etc/rancher/k3s/k3s.yaml ./kubeconfig
	sed -i 's/127.0.0.1/172.17.204.135/g' ./kubeconfig
	@echo "kubeconfig gespeichert. Aktivieren mit:"
	@echo "  export KUBECONFIG=\$$(pwd)/kubeconfig"

# Cluster-Verbindung prüfen
test:
	KUBECONFIG=./kubeconfig kubectl get nodes

# ArgoCD + App-of-Apps installieren
argocd-bootstrap:
	KUBECONFIG=./kubeconfig kubectl create namespace argocd --dry-run=client -o yaml | \
	  KUBECONFIG=./kubeconfig kubectl apply -f -
	KUBECONFIG=./kubeconfig kubectl apply -n argocd \
	  -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml \
	  --server-side
	@echo "Warte bis ArgoCD bereit ist..."
	KUBECONFIG=./kubeconfig kubectl wait --for=condition=available \
	  deployment/argocd-server -n argocd --timeout=300s
	KUBECONFIG=./kubeconfig kubectl apply -f argocd/app-of-apps.yaml
	@echo ""
	@echo "=== ArgoCD Bootstrap abgeschlossen ==="
	@echo "Cluster ist jetzt GitOps-fähig."
	@echo "Passwort abrufen: make argocd-password"

# ArgoCD Admin-Passwort anzeigen
argocd-password:
	@KUBECONFIG=./kubeconfig kubectl -n argocd get secret argocd-initial-admin-secret \
	  -o jsonpath="{.data.password}" | base64 -d
	@echo ""

# ArgoCD Web UI per Port-Forward öffnen
argocd-ui:
	@echo "ArgoCD UI: https://localhost:8080  (User: admin)"
	KUBECONFIG=./kubeconfig kubectl port-forward svc/argocd-server -n argocd 8080:443
EOF
```

### Schritt 4.7 — `ansible/inventory.ini.example` anlegen

```bash
cat > ansible/inventory.ini.example << 'EOF'
# VORLAGE — als ansible/inventory.ini kopieren und anpassen
# ansible/inventory.ini wird NICHT committet (steht in .gitignore)
#
# Jeder Admin trägt hier seinen eigenen Username und SSH-Key-Pfad ein.
# Der Key-Name entspricht dem lokal generierten SSH-Key (Schritt 2.1).

[server]
gaming ansible_host=172.17.204.135 ansible_user=<eigener-username> ansible_ssh_private_key_file=~/.ssh/id_ed25519_skip
EOF
```

### Schritt 4.8 — `ansible/site.yml` anlegen

```yaml
# ansible/site.yml
```

```bash
cat > ansible/site.yml << 'EOF'
---
- name: SKIP Bootstrap — k3s auf FH-Server installieren
  hosts: server
  become: true

  vars:
    k3s_version: "v1.35.4+k3s1"
    k3s_server_ip: "172.17.204.135"

  tasks:

    # --- System vorbereiten ---

    - name: Pakete aktualisieren
      apt:
        update_cache: yes
        upgrade: dist

    - name: Benötigte Pakete installieren
      apt:
        name:
          - curl
          - git
          - jq
          - open-iscsi
          - nfs-common
        state: present

    - name: Swap deaktivieren (sofort)
      command: swapoff -a
      when: ansible_swaptotal_mb > 0

    - name: Swap dauerhaft deaktivieren (fstab)
      replace:
        path: /etc/fstab
        regexp: '^([^#].*\sswap\s.*)$'
        replace: '# \1'

    - name: Kernel-Module laden
      modprobe:
        name: "{{ item }}"
        state: present
      loop:
        - br_netfilter
        - overlay

    - name: Kernel-Module beim Boot laden
      copy:
        dest: /etc/modules-load.d/k3s.conf
        content: |
          br_netfilter
          overlay

    - name: Sysctl-Parameter setzen
      sysctl:
        name: "{{ item.name }}"
        value: "{{ item.value }}"
        state: present
        reload: yes
      loop:
        - { name: "net.bridge.bridge-nf-call-iptables",  value: "1" }
        - { name: "net.bridge.bridge-nf-call-ip6tables", value: "1" }
        - { name: "net.ipv4.ip_forward",                 value: "1" }

    # --- k3s installieren ---

    - name: k3s installieren
      shell: |
        curl -sfL https://get.k3s.io | \
          INSTALL_K3S_VERSION="{{ k3s_version }}" \
          sh -s - server \
          --disable servicelb \
          --disable traefik \
          --write-kubeconfig-mode 0644
      args:
        creates: /usr/local/bin/k3s

    - name: Warten bis k3s API erreichbar ist
      wait_for:
        host: 127.0.0.1
        port: 6443
        delay: 5
        timeout: 120

    - name: k3s-Dienst aktivieren und starten
      systemd:
        name: k3s
        enabled: yes
        state: started

    # --- kubeconfig lokal verfügbar machen ---

    - name: kubeconfig lokal für alle Admins zugänglich machen
      fetch:
        src: /etc/rancher/k3s/k3s.yaml
        dest: "{{ playbook_dir }}/../kubeconfig"
        flat: true

    - name: Server-IP in kubeconfig eintragen
      delegate_to: localhost
      become: false
      replace:
        path: "{{ playbook_dir }}/../kubeconfig"
        regexp: 'https://127.0.0.1:6443'
        replace: "https://{{ k3s_server_ip }}:6443"

    - name: Node-Status ausgeben
      command: k3s kubectl get nodes
      register: node_status
      changed_when: false

    - name: Node-Status anzeigen
      debug:
        msg: "{{ node_status.stdout_lines }}"
EOF
```

> **Hinweis zu `--disable servicelb` und `--disable traefik`:**
> servicelb wird durch MetalLB ersetzt, Traefik wird über ArgoCD als Helm-Chart deployt.
> Beide werden deshalb bei der k3s-Installation deaktiviert.

### Schritt 4.9 — `argocd/app-of-apps.yaml` anlegen

```bash
cat > argocd/app-of-apps.yaml << 'EOF'
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: app-of-apps
  namespace: argocd
spec:
  project: default

  source:
    repoURL: https://github.com/fhswf/PG-SKIP-Infrastructure.git
    targetRevision: main
    path: apps/core

  destination:
    server: https://kubernetes.default.svc
    namespace: argocd

  syncPolicy:
    automated:
      prune: true
      selfHeal: true
    syncOptions:
      - CreateNamespace=true
EOF
```

> Das App-of-Apps-Pattern: ArgoCD verwaltet sich selbst und deployt alle weiteren
> Apps aus `apps/core/` und `apps/services/` automatisch aus Git heraus.

### Schritt 4.10 — Dateien committen

```bash
git add .
git commit -m "feat: Bootstrap-Struktur anlegen (Makefile, Ansible, ArgoCD)"
git push
```

---

## Phase 5 — Bootstrap ausführen (auf dem Admin-Rechner)

> **Hinweis zu "lokal":** Alle Befehle in Phase 5 werden auf dem **eigenen Rechner**
> des jeweiligen Admins ausgeführt (macOS, Linux oder WSL2) — nicht auf dem FH-Server.
> Ansible, kubectl und make verbinden sich von dort aus per SSH bzw. über die kubeconfig
> mit dem Server `gaming` (172.17.204.135).

### Schritt 5.1 — `inventory.ini` befüllen

```bash
cp ansible/inventory.ini.example ansible/inventory.ini
```

Eigenen Username und Key-Pfad eintragen:

```ini
[server]
gaming ansible_host=172.17.204.135 ansible_user=<eigener-username> ansible_ssh_private_key_file=~/.ssh/id_ed25519_skip
```

> Jeder Admin trägt seinen eigenen Username und Key ein.
> `inventory.ini` wird nicht committet — steht in `.gitignore`.

### Schritt 5.2 — Ansible-Verbindung testen

```bash
ansible all -i ansible/inventory.ini -m ping
```

Erwartete Ausgabe:

```
gaming | SUCCESS => { "ping": "pong" }
```

### Schritt 5.3 — Bootstrap ausführen

```bash
make bootstrap
```

Das Ansible-Playbook erledigt folgende Schritte automatisch auf dem Server:

| Phase | Was passiert |
|---|---|
| System vorbereiten | Pakete aktualisieren, Swap deaktivieren, Kernel-Module, Sysctl |
| Pakete installieren | curl, git, jq, open-iscsi, nfs-common |
| k3s installieren | Version `v1.35.4+k3s1`, servicelb und Traefik deaktiviert |
| Warten | Bis k3s API auf Port 6443 antwortet |
| Abschluss | kubeconfig lesbar machen, Node-Status ausgeben |

> ⚠ **Wichtig:** Nach diesem Schritt ist k3s betriebsbereit,
> aber der Cluster ist noch **nicht GitOps-fähig**.
> ArgoCD fehlt noch — erst nach `make argocd-bootstrap` synchronisiert der Cluster aus Git.

### Schritt 5.4 — kubeconfig aktivieren

Das Ansible-Playbook hat die kubeconfig bereits automatisch geholt und die Server-IP
eingetragen. Die Datei liegt nach dem Bootstrap unter `./kubeconfig` im Repo-Root.

> **Wie es funktioniert:** `fetch` in `site.yml` holt `/etc/rancher/k3s/k3s.yaml`
> vom Server nach `{{ playbook_dir }}/../kubeconfig` — also ins Repo-Root, nicht
> ins `ansible/`-Unterverzeichnis. Danach ersetzt `replace` die interne Adresse
> `127.0.0.1` durch die Server-IP `172.17.204.135` (Variable `k3s_server_ip`).

`make kubeconfig` ist in diesem Fall ein optionaler manueller Fallback falls der
Ansible-Schritt übersprungen wurde:

```bash
make kubeconfig
```

kubeconfig für die aktuelle Shell-Session aktivieren:

```bash
# bash / zsh
export KUBECONFIG=$(pwd)/kubeconfig

# fish
set -x KUBECONFIG (pwd)/kubeconfig
```

Dauerhaft in der Shell-Konfiguration eintragen:

**bash** (`~/.bashrc`):
```bash
echo 'export KUBECONFIG=~/PG-SKIP-Infrastructure/kubeconfig' >> ~/.bashrc
source ~/.bashrc
```

**zsh** (`~/.zshrc`):
```bash
echo 'export KUBECONFIG=~/PG-SKIP-Infrastructure/kubeconfig' >> ~/.zshrc
source ~/.zshrc
```

**fish** (`~/.config/fish/config.fish`):
```bash
echo 'set -x KUBECONFIG ~/PG-SKIP-Infrastructure/kubeconfig' >> ~/.config/fish/config.fish
source ~/.config/fish/config.fish
```

> Die kubeconfig enthält Zugangsdaten für den Cluster und wird **nicht committet**
> — steht in `.gitignore`.

### Schritt 5.5 — Cluster prüfen

```bash
make test
```

Erwartete Ausgabe:

```
NAME     STATUS   ROLES           AGE   VERSION
gaming   Ready    control-plane   Xm    v1.35.4+k3s1
```

### Schritt 5.6 — ArgoCD deployen

```bash
make argocd-bootstrap
```

Dieser Schritt installiert ArgoCD im Namespace `argocd` und deployt die `app-of-apps.yaml`.
Ab diesem Moment übernimmt ArgoCD die Synchronisation — alle weiteren Änderungen
werden über Git deployt.

```
⚠ KRITISCHER SCHRITT:
Erst nach make argocd-bootstrap ist der Cluster GitOps-fähig.
Bis dahin werden Git-Pushes nicht automatisch synchronisiert.
```

### Schritt 5.7 — ArgoCD prüfen

```bash
kubectl get applications -n argocd
```

Erwartete Ausgabe:

```
NAME          SYNC STATUS   HEALTH STATUS
app-of-apps   Synced        Healthy
```

**ArgoCD-Passwort abrufen:**

```bash
make argocd-password
```

**ArgoCD Web UI öffnen:**

```bash
make argocd-ui
```

> **Wie der Zugriff funktioniert:** ArgoCD läuft als Pod auf dem Server `gaming`
> (172.17.204.135) im Kubernetes-Cluster — nicht auf dem lokalen Rechner.
> `make argocd-ui` startet `kubectl port-forward`, der einen temporären Tunnel vom
> Admin-Rechner zum ArgoCD-Service im Cluster aufbaut:
>
> ```
> Browser (Admin-Rechner)
>   → localhost:8080
>   → kubectl port-forward  (Tunnel, läuft lokal)
>   → argocd-server Service im Cluster
>   → Pod auf gaming (172.17.204.135)
> ```
>
> Solange der Befehl läuft, ist die UI erreichbar. Mit `Ctrl+C` wird der Tunnel
> beendet. Später erhält ArgoCD über Traefik einen permanenten Ingress und ist
> direkt über eine URL erreichbar — dann entfällt der Port-Forward.

Im Browser öffnen: `https://localhost:8080` | User: `admin`

> Aktueller Befehl zum Passwort-Abruf (verwendet in `make argocd-password`):
> ```bash
> kubectl -n argocd get secret argocd-initial-admin-secret \
>   -o jsonpath="{.data.password}" | base64 -d
> ```
> Alternativ: `argocd admin initial-password -n argocd`

### Schritt 5.8 — GitOps-Workflow testen

```bash
git add .
git commit -m "test: ArgoCD sync prüfen"
git push
```

Sync beobachten:

```bash
kubectl get applications -n argocd -w
```

---

## Phase 6 — GitHub-Repo in ArgoCD registrieren

ArgoCD kann private GitHub-Repos nicht ohne Credentials lesen.  
Ohne diesen Schritt zeigt ArgoCD folgenden Fehler in der UI:

```
ComparisonError: Failed to load target state: authentication required: Repository not found.
```

### Schritt 6.1 — Deploy Key als Secret hinterlegen

Der Deploy Key liegt auf dem Server unter `/opt/skip/.ssh/pg_skip_deploy`.  
Das Secret wird direkt auf dem Server angelegt:

```bash
ssh gaming

sudo kubectl -n argocd create secret generic pg-skip-repo \
  --from-literal=type=git \
  --from-literal=url=git@github.com:fhswf/PG-SKIP-Infrastructure.git \
  --from-file=sshPrivateKey=/opt/skip/.ssh/pg_skip_deploy

sudo kubectl -n argocd label secret pg-skip-repo \
  argocd.argoproj.io/secret-type=repository
```

Secret prüfen:

```bash
sudo kubectl get secret pg-skip-repo -n argocd
```

> **Wichtig:** Das Secret enthält den privaten SSH-Key — niemals ins Repo committen.

### Schritt 6.2 — ArgoCD Applications auf SSH-URL patchen

ArgoCD matcht Credentials anhand der **exakten URL**. Die `app-of-apps.yaml` und alle
weiteren ArgoCD Applications wurden initial mit HTTPS-URL angelegt, das Secret jedoch
mit SSH-URL. Das führt dazu dass ArgoCD kein passendes Credential findet.

Alle Applications auf SSH-URL patchen:

```bash
# app-of-apps patchen
sudo kubectl patch application app-of-apps -n argocd \
  --type merge \
  -p '{"spec":{"source":{"repoURL":"git@github.com:fhswf/PG-SKIP-Infrastructure.git"}}}'

# weitere Applications (z.B. traefik) ebenfalls patchen
sudo kubectl patch application traefik -n argocd \
  --type merge \
  -p '{"spec":{"source":{"repoURL":"git@github.com:fhswf/PG-SKIP-Infrastructure.git"}}}'
```

Alle Applications auf einmal prüfen:

```bash
sudo kubectl get applications -n argocd
```

### Schritt 6.3 — YAML-Dateien im Repo korrigieren

Damit das Problem nicht bei jeder neuen Application wiederkehrt,
alle ArgoCD YAML-Dateien im Repo auf SSH-URL umstellen:

```bash
# lokal im Repo (auf dem Admin-Rechner)
sed -i 's|https://github.com/fhswf/PG-SKIP-Infrastructure.git|git@github.com:fhswf/PG-SKIP-Infrastructure.git|g' argocd/*.yaml

git add .
git commit -m "fix: use SSH URL for ArgoCD repo references"
git push
```

> **Regel für alle künftigen ArgoCD Application-Manifeste:**  
> Immer SSH-URL verwenden: `git@github.com:fhswf/PG-SKIP-Infrastructure.git`  
> Niemals HTTPS-URL: `https://github.com/fhswf/PG-SKIP-Infrastructure.git`

---

## Phase 7 — Traefik deployen

Traefik ist der Ingress Controller für den SKIP-Cluster und ersetzt ingress-nginx (EOL).  
Traefik läuft als **NodePort** — kein MetalLB erforderlich auf einem Single-Node-Cluster.

| Port | Protokoll | Erreichbar unter |
|------|-----------|-----------------|
| 30080 | HTTP | `http://172.17.204.135:30080` |
| 30443 | HTTPS | `https://172.17.204.135:30443` |

### Schritt 7.1 — Manifeste anlegen

**`apps/core/traefik/namespace.yaml`**

```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: traefik
```

**`apps/core/traefik/helmrelease.yaml`**

```yaml
apiVersion: helm.cattle.io/v1
kind: HelmChart
metadata:
  name: traefik
  namespace: kube-system   # HelmChart CRD muss in kube-system liegen
spec:
  repo: https://helm.traefik.io/traefik
  chart: traefik
  targetNamespace: traefik
  version: "33.2.1"        # aktuelle stabile Version (Traefik v3)
  valuesContent: |-
    deployment:
      replicas: 1

    service:
      type: NodePort

    ports:
      web:
        nodePort: 30080
      websecure:
        nodePort: 30443

    ingressRoute:
      dashboard:
        enabled: true

    logs:
      general:
        level: INFO

    resources:
      requests:
        cpu: 100m
        memory: 128Mi
      limits:
        cpu: 500m
        memory: 256Mi
```

**`argocd/traefik.yaml`**

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: traefik
  namespace: argocd
spec:
  project: default

  source:
    repoURL: git@github.com:fhswf/PG-SKIP-Infrastructure.git
    targetRevision: main
    path: apps/core/traefik

  destination:
    server: https://kubernetes.default.svc
    namespace: traefik

  syncPolicy:
    automated:
      prune: true
      selfHeal: true
    syncOptions:
      - CreateNamespace=true
```

> **Warum `HelmChart` CRD statt `helm` direkt?**  
> K3s bringt die `HelmChart` CRD (`helm.cattle.io/v1`) eingebaut mit. Der k3s-interne
> Helm-Controller übernimmt das Deployment — `helm` muss dafür nicht lokal installiert sein.

### Schritt 7.2 — Pushen und ArgoCD Application anlegen

> Alle Befehle dieses Schritts auf dem **lokalen Rechner** ausführen.

```bash
git add .
git commit -m "feat: Add Traefik ingress controller"
git push
```

Die ArgoCD Application einmalig manuell anlegen (danach übernimmt ArgoCD automatisch):

```bash
export KUBECONFIG=~/PG-SKIP-Infrastructure/kubeconfig
kubectl apply -f argocd/traefik.yaml
```

### Schritt 7.3 — Deployment prüfen

```bash
# ArgoCD Application Status
kubectl get application traefik -n argocd

# Pods prüfen
kubectl get pods -n traefik

# Service und NodePorts prüfen
kubectl get svc -n traefik
```

Erwartete Ausgabe:

```
NAME      SYNC STATUS   HEALTH STATUS
traefik   Synced        Healthy
```

```
NAME      TYPE       PORT(S)
traefik   NodePort   80:30080/TCP,443:30443/TCP
```

### Schritt 7.4 — Erreichbarkeit testen

```bash
curl http://172.17.204.135:30080
```

Eine HTTP 404-Antwort von Traefik bedeutet: Installation erfolgreich —
kein Ingress ist konfiguriert, das ist korrekt.

### Traefik Dashboard aufrufen (optional)

```bash
kubectl port-forward svc/traefik -n traefik 9000:9000
```

Browser: `http://localhost:9000/dashboard/`

### Ingress-Ressourcen für künftige Services

Alle künftigen Ingress-Objekte müssen `ingressClassName: traefik` verwenden:

```yaml
spec:
  ingressClassName: traefik
  rules:
    - host: mein-service.skip.local
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: mein-service
                port:
                  number: 80
```

---

## Bekannte Probleme & Hinweise

| Problem | Ursache | Lösung |
|---|---|---|
| Server nicht erreichbar | EduVPN nicht aktiv | VPN verbinden, dann erneut versuchen |
| `ansible: command not found` | Ansible nicht installiert | Lokale Voraussetzungen (Phase 1) nachholen |
| `kubectl: command not found` | kubectl nicht installiert | Phase 1 nachholen |
| `KUBECONFIG` nicht gesetzt | Umgebungsvariable fehlt | bash/zsh: `export KUBECONFIG=<pfad>/kubeconfig` — fish: `set -x KUBECONFIG <pfad>/kubeconfig` — dauerhaft in `~/.config/fish/config.fish` eintragen |
| `Permission denied` SSH | Falscher Key oder Username | `inventory.ini` prüfen |
| `docker.socket` startet Docker neu | Nur `docker.service` gestoppt | Immer beide stoppen: `docker.service docker.socket` |
| kubectl-Version stimmt nicht | Versionskonflikt mit k3s | kubectl Minor-Version muss zu k3s passen (`v1.35.x`) |
| `make kubeconfig` schlägt fehl | kubeconfig noch nicht lesbar | Ansible-Playbook prüfen ob `mode: 0644` gesetzt wurde |
| ArgoCD: `authentication required: Repository not found` | Kein Credential für das private Repo hinterlegt | Deploy Key als Secret anlegen (Phase 6) |
| ArgoCD: Application bleibt `Unknown` nach Secret-Anlage | HTTPS-URL im Secret, SSH-URL in Application (oder umgekehrt) — URLs müssen exakt übereinstimmen | Applications mit `kubectl patch` auf SSH-URL umstellen (Phase 6.2) |
| Neue ArgoCD Application zeigt sofort `Unknown` | `repoURL` in der YAML-Datei verwendet HTTPS statt SSH | In allen `argocd/*.yaml` immer SSH-URL verwenden: `git@github.com:...` |
| `docker push` schlägt fehl mit `404` obwohl curl funktioniert | Docker läuft in eigenem Netzwerk-Namespace und sieht EduVPN-Routen nicht — Traffic wird nicht über VPN geroutet | Push direkt vom Server (`gaming`) ausführen (Phase 8.9) oder CI/CD Pipeline einrichten |
| `docker push` schlägt fehl mit `http: server gave HTTP response to HTTPS client` | containerd akzeptiert keine HTTP-Registry | `registries.yaml` auf dem Server anlegen und k3s neu starten (Phase 8.3) |
| Harbor Pods bleiben in `Pending` | PVCs können nicht gebunden werden | `kubectl get pvc -n harbor` prüfen — StorageClass `local-path` muss verfügbar sein |
| Harbor startet, aber UI nicht erreichbar | Ingress nicht korrekt konfiguriert | `kubectl get ingress -n harbor` und Traefik-Logs prüfen |
| `docker push` schlägt fehl mit `404 page not found` | Harbor-eigener Ingress leitet Docker Push Traffic nicht korrekt weiter — Traefik bricht den Verbindungsfluss beim Folgen relativer Location-URLs ab | Harbor-eigenen Ingress deaktivieren (`expose.type: clusterIP`) und stattdessen Traefik `IngressRoute` verwenden (Phase 8.1) |
| `registry` Key doppelt in `helmrelease.yaml` definiert | YAML überschreibt ersten Eintrag — `relativeurls: true` geht verloren | `registry` nur einmal definieren mit `relativeurls: true` vor `resources` (Phase 8.1) |
| `Ingress invalid: must be a DNS name, not an IP address` | Kubernetes erlaubt keine IP als Ingress-Host | Hostname verwenden — z.B. `harbor.172-17-204-135.sslip.io` statt IP |
| sslip.io nicht auflösbar | Kein Internetzugang | EduVPN prüfen — sslip.io benötigt externen DNS |

---

## Versionen synchron halten

Wenn k3s auf dem Server geupdatet wird, muss kubectl lokal angepasst werden.

```bash
# k3s-Version auf dem Server prüfen
ssh gaming "k3s --version"

# kubectl-Version lokal prüfen
kubectl version --client
```

kubectl manuell aktualisieren (Linux/WSL2):

```bash
curl -LO "https://dl.k8s.io/release/v1.35.0/bin/linux/amd64/kubectl"
sudo install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl
rm kubectl
```

---


> **Hinweis:** Ein `skip-tools` Docker Container für einheitliche Tool-Versionen
> ist als spätere Ergänzung geplant — sobald der Bootstrap-Prozess stabil läuft.

---

## Phase 8 — Harbor deployen

Harbor ist die Container Registry für das SKIP-Projekt. Team 2 kann dort eigene
Images pushen und pullen. Harbor läuft als Helm-Chart mit mehreren Komponenten
(Core, Registry, Portal, PostgreSQL, Redis, Trivy).

| Komponente | Zweck |
|------------|-------|
| Core | API und Geschäftslogik |
| Portal | Web-UI |
| Registry | Eigentliche Image-Speicherung |
| JobService | Async-Jobs (Replikation, Scan) |
| PostgreSQL | Metadaten-Datenbank |
| Redis | Cache und Job-Queue |
| Trivy | Image-Vulnerability-Scanner |

> **Ressourcen:** Harbor benötigt im Leerlauf ca. 3–4 GB RAM.
> Bei 60 GB RAM auf `gaming` ist das kein Problem.

> **Hostname:** Harbor verwendet `sslip.io` als DNS-Dienst — kein Eintrag in
> `/etc/hosts` nötig. `harbor.172-17-204-135.sslip.io` löst automatisch auf
> `172.17.204.135` auf, solange Internetzugang besteht.

### Schritt 8.1 — Manifeste anlegen

> Alle Befehle dieses Schritts auf dem **lokalen Rechner** ausführen.

Folgende Dateien im Repository anlegen:

**`apps/core/harbor/namespace.yaml`**

```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: harbor
```

**`apps/core/harbor/helmrelease.yaml`**

```yaml
apiVersion: helm.cattle.io/v1
kind: HelmChart
metadata:
  name: harbor
  namespace: kube-system   # HelmChart CRD muss in kube-system liegen
spec:
  repo: https://helm.goharbor.io
  chart: harbor
  targetNamespace: harbor
  version: "1.16.0"        # Harbor v2.11.x
  valuesContent: |-
    # --- Externe URL ---
    externalURL: https://harbor.172-17-204-135.sslip.io:30443

    # --- Expose via ClusterIP ---
    # Traefik IngressRoute übernimmt das Routing (siehe ingressroute.yaml)
    # Kein Harbor-eigener Ingress — dieser verursacht Probleme mit Docker Push
    expose:
      type: clusterIP
      tls:
        enabled: false

    # --- Admin-Passwort ---
    # Beim ersten Login ändern!
    harborAdminPassword: "Harbor12345"

    # --- Persistenter Storage ---
    persistence:
      enabled: true
      resourcePolicy: keep
      persistentVolumeClaim:
        registry:
          storageClass: local-path
          size: 20Gi
        jobservice:
          jobLog:
            storageClass: local-path
            size: 1Gi
        database:
          storageClass: local-path
          size: 1Gi
        redis:
          storageClass: local-path
          size: 1Gi
        trivy:
          storageClass: local-path
          size: 5Gi

    # --- Ressourcen ---
    core:
      resources:
        requests:
          memory: 256Mi
          cpu: 100m
        limits:
          memory: 512Mi
          cpu: 500m

    registry:
      relativeurls: true    # Relative Upload-URLs für korrekte Traefik-Weiterleitung
      resources:
        requests:
          memory: 256Mi
          cpu: 100m
        limits:
          memory: 512Mi
          cpu: 500m

    database:
      internal:
        resources:
          requests:
            memory: 256Mi
            cpu: 100m
          limits:
            memory: 512Mi
            cpu: 500m

    redis:
      internal:
        resources:
          requests:
            memory: 64Mi
            cpu: 50m
          limits:
            memory: 256Mi
            cpu: 250m

    trivy:
      enabled: true
      resources:
        requests:
          memory: 256Mi
          cpu: 100m
        limits:
          memory: 512Mi
          cpu: 500m
```

**`apps/core/harbor/ingressroute.yaml`**

> Traefik IngressRoute statt Harbor-eigenem Ingress — löst Docker Push Probleme
> mit non-standard Ports und relativem Location-Header. `websecure` + `tls: {}`
> stellt Harbor zusätzlich über HTTPS bereit (Traefik terminiert TLS mit seinem
> Default-Zertifikat — ohne `secretName`/`cert-manager` ist das selbstsigniert,
> Browser zeigen daher eine Zertifikatswarnung). Jede Pfad-Route läuft einzeln
> mit `priority: 100`, damit sie vor der Portal-Fallback-Route (`priority: 10`)
> greift.

```yaml
apiVersion: traefik.io/v1alpha1
kind: IngressRoute
metadata:
  name: harbor
  namespace: harbor
spec:
  entryPoints:
    - web
    - websecure
  routes:
    - match: Host(`harbor.172-17-204-135.sslip.io`) && PathPrefix(`/api/`)
      kind: Rule
      priority: 100
      services:
        - name: harbor-core
          port: 80
    - match: Host(`harbor.172-17-204-135.sslip.io`) && PathPrefix(`/service/`)
      kind: Rule
      priority: 100
      services:
        - name: harbor-core
          port: 80
    - match: Host(`harbor.172-17-204-135.sslip.io`) && PathPrefix(`/v2/`)
      kind: Rule
      priority: 100
      services:
        - name: harbor-core
          port: 80
    - match: Host(`harbor.172-17-204-135.sslip.io`) && PathPrefix(`/c/`)
      kind: Rule
      priority: 100
      services:
        - name: harbor-core
          port: 80
    # Portal (Standard-Route)
    - match: Host(`harbor.172-17-204-135.sslip.io`)
      kind: Rule
      priority: 10
      services:
        - name: harbor-portal
          port: 80
  tls: {}
```

**`argocd/harbor.yaml`**

```yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: harbor
  namespace: argocd
spec:
  project: default

  source:
    repoURL: git@github.com:fhswf/PG-SKIP-Infrastructure.git
    targetRevision: main
    path: apps/core/harbor

  destination:
    server: https://kubernetes.default.svc
    namespace: harbor

  syncPolicy:
    automated:
      prune: true
      selfHeal: true
    syncOptions:
      - CreateNamespace=true
```

### Schritt 8.2 — Pushen und ArgoCD Application anlegen

> Alle Befehle dieses Schritts auf dem **lokalen Rechner** ausführen.

```bash
git add .
git commit -m "feat: Add Harbor container registry with Traefik IngressRoute"
git push

# KUBECONFIG muss gesetzt sein (fish shell):
# set -x KUBECONFIG ~/Development/SKIP/PG-SKIP-Infrastructure/kubeconfig

kubectl apply -f argocd/harbor.yaml
```

> **Hinweis fish shell:** `export` funktioniert in fish nicht — stattdessen
> `set -x KUBECONFIG <pfad>` verwenden. Dauerhaft in `~/.config/fish/config.fish` eintragen.

### Schritt 8.3 — containerd für HTTP-Registry konfigurieren

> Dieser Schritt wird auf dem **Server** ausgeführt.

Der Registry-Traffic (`docker push`/`pull`) läuft weiterhin über den `web`
EntryPoint auf Port 30080 ohne TLS (die HTTPS-Route auf 30443 ist nur für die
Web-UI gedacht — Docker müsste sonst dem selbstsignierten Traefik-Zertifikat
vertrauen). containerd verweigert standardmäßig HTTP-Registries.
Auf dem Server eine Ausnahme konfigurieren:

```bash
ssh gaming
sudo nano /etc/rancher/k3s/registries.yaml
```

Inhalt:

```yaml
mirrors:
  "harbor.172-17-204-135.sslip.io:30080":
    endpoint:
      - "http://harbor.172-17-204-135.sslip.io:30080"
```

k3s neu starten:

```bash
sudo systemctl restart k3s
```

Warten bis k3s wieder bereit ist:

```bash
# Vom lokalen Rechner aus prüfen
kubectl get nodes
# Erwartung: gaming   Ready
```

### Schritt 8.4 — Deployment prüfen

> Vom **lokalen Rechner** ausführen.

```bash
kubectl get application harbor -n argocd
kubectl get pods -n harbor -w
```

Erwartete Ausgabe wenn alles läuft:

```
NAME                      READY   STATUS
harbor-core-xxx           1/1     Running
harbor-database-xxx       1/1     Running
harbor-jobservice-xxx     1/1     Running
harbor-portal-xxx         1/1     Running
harbor-redis-xxx          1/1     Running
harbor-registry-xxx       2/2     Running
harbor-trivy-xxx          1/1     Running
```

> Der erste Start dauert ca. 3–5 Minuten — PostgreSQL und Redis müssen
> initialisiert werden.

### Schritt 8.5 — Harbor Web-UI aufrufen

Browser: `https://harbor.172-17-204-135.sslip.io:30443`
(alternativ weiterhin per HTTP erreichbar: `http://harbor.172-17-204-135.sslip.io:30080`)

> Traefik terminiert TLS auf `websecure` mit seinem Default-Zertifikat (kein
> `cert-manager` konfiguriert) — der Browser zeigt daher eine Zertifikatswarnung,
> die einmalig bestätigt werden muss.

| Feld | Wert |
|------|------|
| User | `admin` |
| Passwort | `Harbor12345` (Default — sofort ändern!) |

### Schritt 8.6 — Admin-Passwort ändern

Das Default-Passwort muss nach dem ersten Login geändert werden.
Das neue Passwort dem Team mitteilen — alle Admins brauchen es für `docker login`.

```
Admin (oben rechts) → User Profile → Change Password
```

Anforderungen Harbor:
- Mindestens 8 Zeichen
- Groß- und Kleinbuchstaben sowie Zahlen

> **Niemals das Passwort ins Git-Repo committen.**

### Schritt 8.7 — Docker für HTTP-Registry konfigurieren

> Auf jedem Rechner ausführen der Images pushen oder pullen soll.

Docker versucht standardmäßig HTTPS — für den Registry-Push wird hier aber
weiterhin der unverschlüsselte `web` EntryPoint auf Port 30080 verwendet (die
HTTPS-Route auf 30443 nutzt ein selbstsigniertes Zertifikat, das Docker nicht
vertraut). Docker muss die Registry daher als unsicher (HTTP) konfiguriert werden.

**Linux:**

```bash
sudo nano /etc/docker/daemon.json
```

Falls die Datei bereits Einträge enthält, `insecure-registries` ergänzen:

```json
{
  "bip": "192.168.200.1/24",
  "default-address-pools": [
    { "base": "192.168.200.0/20", "size": 24 }
  ],
  "insecure-registries": ["harbor.172-17-204-135.sslip.io:30080"]
}
```

Falls die Datei leer ist:

```json
{
  "insecure-registries": ["harbor.172-17-204-135.sslip.io:30080"]
}
```

Docker neu starten:

```bash
sudo systemctl restart docker
```

**macOS (Docker Desktop):**

Docker Desktop → Settings → Docker Engine → JSON ergänzen:

```json
{
  "insecure-registries": ["harbor.172-17-204-135.sslip.io:30080"]
}
```

Apply & Restart klicken.

### Schritt 8.8 — Projekte für SKIP anlegen

In der Harbor UI drei Projekte anlegen:

```
Projects → New Project → Name: skip_core         Access: Private
Projects → New Project → Name: skip_platform     Access: Private
Projects → New Project → Name: skip_applications Access: Private
```

| Projekt | Zweck |
|---------|-------|
| `skip_core` | Basis-Images, Infrastruktur-Tools |
| `skip_platform` | Platform-Services (Harbor, Traefik, etc.) |
| `skip_applications` | KI-Anwendungen (Ollama, Open WebUI, Qdrant, etc.) |

### Schritt 8.9 — Image pushen und pullen (Test)

> **Wichtig:** Docker auf lokalen Admin-Rechnern kann Harbor nicht direkt erreichen
> wenn EduVPN aktiv ist. Docker läuft in einem eigenen Netzwerk-Namespace und sieht
> die VPN-Routen des Host-Systems nicht. Der Push muss daher direkt vom Server
> (`gaming`) aus erfolgen.

**Push vom Server aus (empfohlen):**

```bash
ssh gaming

# Docker für Harbor als insecure-registry konfigurieren
sudo nano /etc/docker/daemon.json
```

Inhalt:

```json
{
  "insecure-registries": ["harbor.172-17-204-135.sslip.io:30080"]
}
```

```bash
sudo systemctl restart docker

# Login
sudo docker login harbor.172-17-204-135.sslip.io:30080
# User: admin | Passwort: <neues Passwort>

# Test-Image holen
sudo docker pull hello-world

# Image taggen
sudo docker tag hello-world harbor.172-17-204-135.sslip.io:30080/skip_applications/hello-world:latest

# Image pushen
sudo docker push harbor.172-17-204-135.sslip.io:30080/skip_applications/hello-world:latest
```

Image in Harbor UI prüfen:

```
Browser: http://harbor.172-17-204-135.sslip.io:30080
Projects → skip_applications → Repositories
```

**Hintergrund — warum Push vom lokalen Rechner nicht funktioniert:**

Docker auf lokalen Rechnern mit EduVPN nutzt einen eigenen Netzwerk-Namespace.
Die VPN-Route (`172.17.204.135 dev eduVPN`) ist nur im Host-Namespace sichtbar,
nicht im Docker-Namespace. Docker schickt den Traffic daher nicht über VPN,
sondern ins Leere. Dies lässt sich mit `ip route get 172.17.204.135` prüfen —
wenn die Route `dev eduVPN` zeigt aber `docker run alpine nslookup` den Server
nicht erreicht, liegt dieses Problem vor.

---

## Nächste Schritte — Produktive CI/CD Pipeline

Da Docker Push vom lokalen Rechner aufgrund des EduVPN-Netzwerk-Namespace-Problems
nicht funktioniert, wird eine serverseitige CI/CD Pipeline benötigt.

### Option A — GitHub Actions mit Self-Hosted Runner (empfohlen)

Ein GitHub Actions Runner läuft direkt auf `gaming` und hat nativen Zugriff auf Harbor:

```yaml
# .github/workflows/build-push.yml
name: Build and Push Image

on:
  push:
    branches: [main]

jobs:
  build:
    runs-on: self-hosted   # läuft auf gaming
    steps:
      - uses: actions/checkout@v4

      - name: Login to Harbor
        run: |
          echo "${{ secrets.HARBOR_PASSWORD }}" | \
          docker login harbor.172-17-204-135.sslip.io:30080 \
            -u admin --password-stdin

      - name: Build and Push
        run: |
          docker build -t harbor.172-17-204-135.sslip.io:30080/skip_applications/myapp:latest .
          docker push harbor.172-17-204-135.sslip.io:30080/skip_applications/myapp:latest
```

Runner auf dem Server installieren:

```bash
ssh gaming

# GitHub Actions Runner herunterladen
mkdir -p /opt/skip/actions-runner && cd /opt/skip/actions-runner
curl -o actions-runner-linux-x64-2.321.0.tar.gz -L \
  https://github.com/actions/runner/releases/download/v2.321.0/actions-runner-linux-x64-2.321.0.tar.gz
tar xzf ./actions-runner-linux-x64-2.321.0.tar.gz

# Runner registrieren (Token aus GitHub → Repository → Settings → Actions → Runners)
./config.sh --url https://github.com/fhswf/PG-SKIP-Infrastructure \
  --token <RUNNER_TOKEN>

# Als systemd Service installieren
sudo ./svc.sh install
sudo ./svc.sh start
```

### Option B — Kaniko im Cluster (GitOps-konform)

Kaniko baut Docker Images direkt im Kubernetes Cluster ohne Docker-Daemon:

```yaml
# kubernetes/jobs/kaniko-build.yaml
apiVersion: batch/v1
kind: Job
metadata:
  name: kaniko-build
spec:
  template:
    spec:
      containers:
        - name: kaniko
          image: gcr.io/kaniko-project/executor:latest
          args:
            - "--context=git://github.com/fhswf/PG-SKIP-Infrastructure"
            - "--destination=harbor.172-17-204-135.sslip.io:30080/skip_applications/myapp:latest"
            - "--insecure"
      restartPolicy: Never
```

### Option C — n8n oder Flowise Workflow (Low-Code)

Wenn n8n später deployt wird, kann ein Workflow den Build-Prozess triggern
und per SSH-Befehl auf `gaming` Images bauen und pushen lassen.

---

### Empfehlung für SKIP

**Kurzfristig:** Manueller Push direkt vom Server (Schritt 8.9) — funktioniert sofort.

**Mittelfristig:** GitHub Actions mit Self-Hosted Runner (Option A) — einfach einzurichten,
bekannte Technologie, kein zusätzliches Tool nötig.

**Langfristig:** Kaniko im Cluster (Option B) — vollständig GitOps-konform,
kein externer Runner nötig, Images werden direkt im Cluster gebaut.

