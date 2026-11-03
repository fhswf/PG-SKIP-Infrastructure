# skip-infra (Platform-Infra-Chart)

## LiteLLM-Rollen

Mitglieder der Authentik-Gruppe `skip-admins` werden in LiteLLM `proxy_admin`
und duerfen damit Provider/Modelle in der UI anlegen. Alle anderen SSO-Benutzer
sind `internal_user_viewer`. Die Zuordnung steht in `litellm.envVars`
(`GENERIC_ROLE_MAPPINGS_*`, `apps/core/infrastructure/values*.yaml`) und wird
bei jedem Login neu gesetzt. Nach einer Gruppenaenderung also ab- und wieder
anmelden. In der LiteLLM-UI manuell vergebene Rollen werden dabei
ueberschrieben. Der Benutzer muss in Authentik Mitglied von `skip-admins` sein;
der Blueprint legt nur die Gruppe an.

Die URL-Endpoints liegen in der ConfigMap `skip-litellm-sso`
(`templates/litellm-sso.yaml`). Der LiteLLM-Chart startet den Pod bei
Aenderungen daran nicht neu; danach `litellm.podAnnotations.skip/sso-config-rev`
hochzaehlen oder `kubectl -n skip-infra rollout restart deploy/skip-litellm`.
