# GCP-Versionstest (25.09.2026)

Diese Konfiguration ist nur fuer die VM `skip-versionstest` gedacht:
IP `35.198.176.146`, Git-Branch `feature/versionierung`.
Sie wird vom normalen Bootstrap nicht ausgewaehlt.

## Trennung vom bestehenden Cluster

- `bootstrap/core-apps.yaml` startet die Test-Applications.
- Alle Applications unter `applications/` lesen `feature/versionierung`.
- Die Overlays unter `components/` verwenden die bestehenden ArgoCD- und
  Harbor-Manifeste und ersetzen ausschliesslich die Test-Adressen.
- Harbor erhaelt `externalURL` ueber `spec.set` mit hoeherer Prioritaet als
  `valuesContent` (siehe https://docs.k3s.io/add-ons/helm).
- Chart-Versionen und Container-Images bleiben aus den normalen Manifesten
  geerbt; `versions.yaml` und `make versions-sync` gelten weiterhin.
- Die normalen Dateien unter `argocd/` und `apps/` bleiben unveraendert.
  Dieser Testordner darf nicht versehentlich fuer gaming verwendet werden.

Bei neuer VM-IP die beiden Komponenten-Overlays aktualisieren. Bei anderem
Branch alle sieben `targetRevision`-Angaben in bootstrap/ und applications/
anpassen. Auch die lokale kubeconfig, das Inventar und .env muessen zur VM passen.

## Gemeinsamer Testablauf

1. Testdateien committen und nach GitHub pushen. Lokale Aenderungen allein
   werden von ArgoCD nicht gelesen.
2. Im lokalen WSL-Repository mit `make test` sicherstellen, dass die kubeconfig
   auf `skip-versionstest` zeigt.
3. `make argocd-install` installiert nur ArgoCD in der zentral festgelegten
   Version und wartet auf das Server-Deployment.
4. Den Git-Lesezugang fuer
   `git@github.com:fhswf/PG-SKIP-Infrastructure.git` in diesem ArgoCD einrichten
   (z. B. eigener GitHub-Deploy-Key mit ausschliesslichem Lesezugriff).
   Private Schluessel und Tokens niemals committen.
5. Die benoetigten Test-Secrets fuer MinIO und LiteLLM separat bereitstellen.
   Ohne sie koennen deren Pods nicht vollstaendig starten. Bestehende
   Produktions-Secrets werden nicht automatisch kopiert.
6. Erst danach die Test-Applications starten:

   ```bash
   make argocd-bootstrap ARGOCD_APPLICATIONS=environments/gcp-versionstest/bootstrap
   ```

   Dieser Aufruf wendet auch die ArgoCD-Installation erneut an, richtet die
   Applications ein und startet wie bisher den ArgoCD-Server neu.
   Die Applications synchronisieren anschliessend automatisch.
   Die Root-Application `Synced` allein bestaetigt noch nicht, dass alle
   untergeordneten Dienste bereit sind.
7. Fuer Browserzugriff TCP 30443 von der eigenen Verwaltungs-IP zur Test-VM
   freigeben (TCP 30080 nur bei benoetigtem HTTP-Zugriff).
   Die GCP-Haken fuer HTTP/HTTPS allein decken diese NodePorts nicht ab.

Test-Adressen:
- https://argocd.35-198-176-146.sslip.io:30443
- https://harbor.35-198-176-146.sslip.io:30443

Die TLS-/Passwort-Einstellungen der Basiskonfiguration bleiben bestehen;
ein oeffentlich vertrauenswuerdiges Zertifikat wird hier nicht eingerichtet.
Harbors voreingestelltes Admin-Passwort vor weiterer Nutzung aendern.

## Lokale Vorbereitung

Die beiden Overlays wurden nur lokal mit `kubectl kustomize` gerendert.
Es wurden weder Applications angewendet noch Secrets oder Firewall-Regeln
angelegt. Git-Lesezugang, Secrets und Installation pruefen wir gemeinsam.
