.PHONY: bootstrap kubeconfig test argocd-bootstrap argocd-password argocd-port-forward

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

# ArgoCD + GitOps-Applications installieren
argocd-bootstrap:
	KUBECONFIG=./kubeconfig kubectl create namespace argocd --dry-run=client -o yaml | \
	  KUBECONFIG=./kubeconfig kubectl apply -f -
	KUBECONFIG=./kubeconfig kubectl apply -n argocd \
	  -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml \
	  --server-side
	@echo "Warte bis ArgoCD bereit ist..."
	KUBECONFIG=./kubeconfig kubectl wait --for=condition=available \
	  deployment/argocd-server -n argocd --timeout=300s
	KUBECONFIG=./kubeconfig kubectl apply -f argocd/

	@echo "Warte, bis die ArgoCD-Application synchronisiert ist..."
	KUBECONFIG=./kubeconfig kubectl wait \
	  --for=jsonpath='{.status.sync.status}'=Synced \
	  application/core-apps -n argocd --timeout=300s

	KUBECONFIG=./kubeconfig kubectl rollout restart \
	  deployment/argocd-server -n argocd

	KUBECONFIG=./kubeconfig kubectl rollout status \
	  deployment/argocd-server -n argocd --timeout=300s

	@echo ""
	@echo "=== ArgoCD Bootstrap abgeschlossen ==="
	@echo "Cluster ist jetzt GitOps-fähig."
	@echo "Passwort abrufen: make argocd-password"

# ArgoCD Admin-Passwort anzeigen
argocd-password:
	@KUBECONFIG=./kubeconfig kubectl -n argocd get secret argocd-initial-admin-secret \
	  -o jsonpath="{.data.password}" | base64 -d
	@echo ""

# ArgoCD Web UI per Port-Forward öffnen (Debug/Fallback)
argocd-port-forward:
	@echo "ArgoCD UI: http://localhost:8080  (User: admin)"
	KUBECONFIG=./kubeconfig kubectl port-forward svc/argocd-server -n argocd 8080:80
