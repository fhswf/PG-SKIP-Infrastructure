.PHONY: bootstrap

bootstrap:
	./bootstrap.sh

test:
	kubectl get nodes
