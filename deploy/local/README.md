# Lokale Entwicklungsumgebung

Team 1 stellt den lokalen Cluster und Basisdienste bereit. Team 2 behält
API, UI, Capability-Operator, KRO-/Plattform-Bootstrap und Skaffold.
Productive verwendet weiterhin Ansible/k3s und anschließend ArgoCD.

## Voraussetzungen und Start (WSL/Linux)

Benötigt: Python 3 mit PyYAML, Make, Git, ein lokal erreichbarer Docker-Daemon,
k3d v5, kubectl und Helm. Unter Windows Docker Desktop mit Integration für
die verwendete Ubuntu-WSL-Distribution aktivieren. Die Ports 8080/8443 müssen
frei sein. Team 2 benötigt zusätzlich seine Werkzeuge, insbesondere Skaffold.
Beide Repositories möglichst im WSL-Dateisystem klonen.

1. Im Infrastructure-Repo `.env.example` nach `.env` kopieren, sofern noch keine
   `.env` existiert. `SKIP_ENV=development`, `SKIP_PLATFORM_DIR` und bei Bedarf
   `SKIP_LOCAL_CLUSTER` einstellen. Pfade relativ zum Infrastructure-Repo.
2. In derselben zentralen `.env` den Abschnitt für lokale Basisdienste prüfen.
   Bei einer schon vorhandenen `.env` die neuen Angaben aus `.env.example`
   ergänzen; die Datei wird nicht automatisch überschrieben. Die Vorlage
   enthält bekannte lokale Testwerte. Für echte
   KI-Anfragen `MISTRAL_API_KEY` ergänzen. Ohne diesen Key wird LiteLLM ausdrücklich
   übersprungen; der übrige Aufbau funktioniert weiter.
3. `make preflight-local` prüft Werkzeuge, Docker und den Platform-Pfad.
4. `make bootstrap` erstellt den Cluster, wartet auf Ready, installiert Authentik
   und gegebenenfalls LiteLLM. Wiederholte Aufrufe verwenden denselben eigenen Cluster.

Die k3s-Version wird aus `versions.yml` gelesen, nicht separat gepflegt.
Traefik bleibt im lokalen k3d-Cluster aktiviert, wie bei Team 2. Der produktive
Ansible-Ablauf bleibt unverändert. Es gibt lokal kein ArgoCD und kein Harbor.
Skaffold lädt die gebauten Plattform-Images direkt in den lokalen Cluster.

## Übergabe an das Platform-Repo

Der Bootstrap nennt die absolute lokale kubeconfig. Standard:
`~/PG-SKIP-Infrastructure/.local/skip-development.kubeconfig`.
Die globale kubeconfig und `./kubeconfig` des produktiven Setups werden nicht geändert.

In einem Terminal die genannte Datei explizit aktivieren, dann ins Platform-Repo wechseln:

```bash
export KUBECONFIG="$HOME/PG-SKIP-Infrastructure/.local/skip-development.kubeconfig"
kubectl config current-context   # erwartet: k3d-skip-development
cd ~/PG-SKIP-Platform
make load-env
```

In `deploy/local/.env` des Platform-Repos müssen `AUTHENTIK_API_TOKEN`,
`OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` und `LITELLM_MASTER_KEY` zu den Werten aus
der zentralen Infrastructure `.env` passen. `LITELLM_API_KEY` entsprechend prüfen.
Die übernommenen Dienstwerte stammen vom selben Platform-Stand und passen zunächst zusammen.
Die übrigen Platform-Einstellungen (SKIP_ENV=local, Cluster-DNS und localhost-URLs)
bleiben dort bestehen. Der Platform-Modus `local` bezeichnet dieselbe Umgebung,
während das Infrastructure-Repo sie `development` nennt.

```bash
make bootstrap   # im Platform-Repo: KRO, CRDs/RGDs und lokale Tenant-Fixtures
make dev         # Skaffold, API/UI/Operator; läuft im Vordergrund
```

**Nicht `make init-local` oder `make reset-local` im Platform-Repo ausführen:**
Diese bisherigen Sammelbefehle erstellen selbst einen Cluster und Basisdienste.
Die endgültige Anpassung dieser Befehle wird mit Team 2 abgestimmt. Das
Platform-Repository wird von diesem Prototyp nicht verändert.

Portal: http://localhost:8080; Authentik: http://auth.localhost:8080.
Lokale Testzugänge aus dem übernommenen Blueprint: `akadmin` / `AdminPw`
und `max.mustermann` / `Start123!`. Nur für die lokale Entwicklungsumgebung.
Provider-Keys werden beim API-Aufruf an den konfigurierten Provider verwendet.

## Tägliche Nutzung und Tests

Im Infrastructure-Repo bei `SKIP_ENV=development`:

- `make start-local` / `make stop-local`: Cluster starten/stoppen, Daten bleiben.
- `make test` oder `make status-local`: Nodes und Pods anzeigen.
- `make kubeconfig`: ausschließlich den eigenen lokalen Clusterzugang exportieren.
- `make install-local-services`: Basisdienste erneut anwenden, etwa nach Eintragen
  eines Provider-Keys. Änderungen bestehender Secret-Werte können Pod-Neustarts
  erfordern; eine Änderung des PostgreSQL-Passworts migriert die Datenbank nicht.
- `make delete-local`: den benannten eigenen lokalen Cluster einschließlich seiner
  Daten löschen. Anschließend `make bootstrap` für einen Neuaufbau.
- `make render-local`: aufgelöste Clusterdefinition ohne Docker-Zugriff anzeigen.
- `make check-offline`: Tests ohne produktiven Clusterzugriff.

Live-Abnahme: Bootstrap erfolgreich; Nodes Ready; Authentik erreichbar; Plattform
startet; Login und App-Katalog funktionieren; eine App ist erreichbar; eine
Codeänderung wird über Skaffold übernommen; Stop/Start erhält die lokalen Daten.
KI-Funktion zusätzlich mit Provider-Key testen. Das ist noch kein Nachweis für
den Gesamtprototyp mit dem JupyterHub-Paket von Team 3.

Lokale Befehle verwenden immer explizite kubeconfig und Kontext. Fremde bereits
vorhandene Cluster gleichen Namens werden nicht übernommen. Geänderte
Clusterdefinitionen erfordern einen bewussten Neuaufbau. Bei Namens-/Pfadwechsel
zunächst mit den alten Einstellungen den alten lokalen Cluster löschen.

## Herkunft, Annahmen und offene Abstimmung

Basis: PG-SKIP-Platform Commit `f6d5aa6`, insbesondere
`deploy/local/dependencies/{authentik,litellm}` und dessen `.env.example`.
Die Dienstdateien sind für die erste Übergabe kopiert; die Teams müssen künftig
eine gemeinsame Pflegequelle festlegen, damit die Kopien nicht auseinanderlaufen.
Die lokale LiteLLM-Chart-Version steht zentral unter
`development.litellm.chart_version` in `versions.yml`. Der Development-Installer
liest sie direkt; `versions-check` und `versions-sync` validieren den Eintrag,
ohne ihn in produktive Manifeste zu übertragen. Authentik-/Datenbank-Images
bleiben wie in den übernommenen Manifesten.

- Authentik und optional LiteLLM bilden den ersten Umfang; MinIO ist nicht enthalten.
- Ports 8080/8443 sind zunächst fest, damit OIDC-Redirects und Platform-URLs passen.
- Der Template-Mount zeigt auf das Platform-Repo, auch wenn der Cluster aus
  Infrastructure erstellt wird.
- KRO und plattformeigene Definitionen installiert vorläufig Team 2s Bootstrap.
- Die endgültige Aufteilung von Authentik-Blueprint, Versionspflege und
  Platform-Sammelbefehlen wird mit Team 2 abgestimmt.

Der Live-Test wird separat unter Windows/WSL mit Docker Desktop durchgeführt.

Die einzige Infrastructure-Vorlage ist `.env.example` im Repo-Hauptordner.
Alle lokalen Befehle über Make ausführen: Make lädt diese `.env` und exportiert
die Einstellungen an den Installer. Eine frühere `deploy/local/.env` wird nicht
mehr gelesen; gegebenenfalls eigene Dienstwerte einmalig in die zentrale `.env`
übertragen. Die separate Konfiguration im Platform-Repo bleibt bestehen.
