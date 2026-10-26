{{/*
Gemeinsame Blueprint-Eintraege fuer die OIDC-Provider (skip-platform, litellm).
Authentik gleicht ueber die identifiers ab, mehrfaches Anwenden ist unkritisch.
*/}}

{{/* Gruppe skip-admins (Plattform-Admins); Mitglieder werden in Authentik gepflegt. */}}
{{- define "skip.sso.adminGroup" -}}
- model: authentik_core.group
  identifiers:
    name: skip-admins
{{- end }}

{{/* Gruppen des Benutzers in den Token schreiben (Scope "groups") */}}
{{- define "skip.sso.groupsScope" -}}
- model: authentik_providers_oauth2.scopemapping
  id: skip-groups-scope
  identifiers:
    name: "Scope: groups"
  attrs:
    scope_name: groups
    description: Gruppen des Benutzers
    expression: |
      return {
          "groups": [group.name for group in request.user.groups.all()]
      }
{{- end }}
