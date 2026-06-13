# SKIP Dev-Tool-Container
# Enthält alle Tools um den gaming-Server (K3s) zu verwalten
# Nutzung: siehe unten

FROM ubuntu:26.04

ARG KUBECTL_VERSION=v1.32.0
ARG HELM_VERSION=v3.17.0

ENV DEBIAN_FRONTEND=noninteractive

# Basis-Tools
RUN apt-get update && apt-get install -y \
    curl \
    wget \
    git \
    make \
    openssh-client \
    ansible \
    python3 \
    python3-pip \
    vim \
    jq \
    bash-completion \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# kubectl
RUN curl -fsSL "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
    -o /usr/local/bin/kubectl && \
    chmod +x /usr/local/bin/kubectl

# helm
RUN curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | \
    DESIRED_VERSION=${HELM_VERSION} bash

# k9s (Kubernetes TUI)
RUN curl -fsSL https://github.com/derailed/k9s/releases/latest/download/k9s_Linux_amd64.tar.gz \
    | tar -xz -C /usr/local/bin k9s

# Argo CLI
RUN curl -sSL -o argocd-linux-amd64 https://github.com/argoproj/argo-cd/releases/latest/download/argocd-linux-amd64
RUN install -m 555 argocd-linux-amd64 /usr/local/bin/argocd
RUN rm argocd-linux-amd64

# Argonaut
RUN curl -sSL https://raw.githubusercontent.com/darksworm/argonaut/main/install.sh | sh

# Arbeitsverzeichnis
WORKDIR /workspace

# kubeconfig Verzeichnis vorbereiten
RUN mkdir -p /root/.kube

# bash completion für kubectl
RUN echo 'source /usr/share/bash-completion/bash_completion' >> /root/.bashrc && \
    echo 'source <(kubectl completion bash)' >> /root/.bashrc && \
    echo 'alias k=kubectl' >> /root/.bashrc

CMD ["/bin/bash"]
