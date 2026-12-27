import { useState, useEffect, useRef } from "react";
import { testSignIn } from "./federation";
import { permission, type Rule } from "./mappings";
import type { Workspace } from "./model";
import { useAction } from "./ui";

const guidance = {
  JumpCloud:
    "Register an OIDC application and assign users. For group-based access without SCIM, include a group attribute in the ID token.",
  Okta: "Create a web application and use the issuer of your chosen authorization server. Configure an ID token groups claim for OIDC-only mappings.",
  "Entra ID":
    "Use a tenant-specific v2.0 issuer. Map group object IDs in OIDC-only mode. Group overage prevents access when claims are incomplete.",
  Keycloak:
    "Use the realm issuer and a confidential client with standard flow. Match group paths exactly as emitted by the group membership mapper.",
  "Generic OIDC":
    "Use a confidential web client with authorization code flow, PKCE and signed ID tokens.",
};
const inputs = {
  issuer: "Issuer",
  client_id: "Client ID",
  authorization_url: "Authorization URL",
  token_url: "Token URL",
  jwks_url: "JWKS URL",
  scopes: "Scopes",
};
type Config = Record<
  keyof typeof inputs | "response_mode" | "auth_method",
  string
>;
export type ProviderStatus = {
  read_only: boolean;
  enabled: boolean;
  callback: string;
  config: Config | null;
};
type Report = {
  mode: string;
  prospective: boolean;
  grants: Rule[];
  matched: string[];
  issues: string[];
  claims: Record<string, boolean>;
  binding_verified: boolean;
  ticket?: string;
};
export function Provider({
  w,
  status,
}: {
  w: Workspace;
  status: ProviderStatus;
}) {
  const path = "/access/provider";
  const [guide, select] = useState<keyof typeof guidance>("JumpCloud");
  const [report, show] = useState<Report>();
  const [waiting, wait] = useState(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const { busy, feedback, run } = useAction();
  const config = status.config;
  const readOnly = status.read_only;
  function change(enable: boolean) {
    if (
      !confirm(
        (enable ? "Activate this provider?" : "Disable single sign-on?") +
          " Linked and OIDC-managed accounts will be signed out.",
      )
    )
      return;
    run(async () => {
      if (enable)
        await w.request(path + "/activate", { ticket: report?.ticket });
      else await w.request(path, undefined, "DELETE");
      w.refresh();
    });
  }
  return (
    <form
      className="stack"
      onChange={() => show(undefined)}
      onSubmit={(e) => {
        e.preventDefault();
        const body = Object.fromEntries(new FormData(e.currentTarget));
        run(async () => {
          show(undefined);
          if (new URL(status.callback).origin !== location.origin)
            throw Error(
              "Open this portal at the configured callback origin before testing.",
            );
          const c = new AbortController();
          controller.current = c;
          const timer = window.setTimeout(() => c.abort(), 300000);
          wait(true);
          try {
            const callback = await testSignIn(w, body, c.signal);
            wait(false);
            show(await w.request<Report>(path + "/finish", callback));
          } finally {
            wait(false);
            window.clearTimeout(timer);
          }
        });
      }}
    >
      <section className="panel stack">
        <div className="between">
          <h2>OpenID Connect</h2>
          <code>{status.enabled ? "Enabled" : "Disabled"}</code>
        </div>
        <label>
          Setup guide
          <select
            value={guide}
            onChange={(e) => select(e.target.value as keyof typeof guidance)}
          >
            {Object.keys(guidance).map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
        <p>
          {guidance[guide]} Register the exact callback below. Copy the
          endpoints from issuer discovery metadata. Configure group claim paths
          in Mappings.
        </p>
        {status.callback ? (
          <label>
            Callback URL
            <input
              className="mono"
              readOnly
              value={status.callback}
              onFocus={(e) => e.target.select()}
            />
          </label>
        ) : (
          <p>Set PUBLIC_ORIGIN before testing this provider.</p>
        )}
      </section>
      <section className="panel stack">
        <h2>Client settings</h2>
        {readOnly && (
          <p>The environment controls this provider. Settings are read-only.</p>
        )}
        <fieldset disabled={readOnly || busy} className="pair">
          {(Object.keys(inputs) as (keyof typeof inputs)[]).map((k) => (
            <label key={k}>
              {inputs[k]}
              <input
                required
                name={k}
                type={k === "issuer" || k.endsWith("_url") ? "url" : "text"}
                defaultValue={
                  config?.[k] ?? (k === "scopes" ? "openid profile email" : "")
                }
              />
            </label>
          ))}
          <label>
            Client authentication
            <select
              name="auth_method"
              defaultValue={config?.auth_method ?? "client_secret_post"}
            >
              <option value="client_secret_post">
                Client secret in POST body
              </option>
              <option value="client_secret_basic">HTTP Basic</option>
            </select>
          </label>
          <label>
            Callback mode
            <select
              name="response_mode"
              defaultValue={config?.response_mode ?? "fragment"}
            >
              <option value="fragment">Fragment</option>
              <option value="query">Query</option>
            </select>
          </label>
          {!readOnly && (
            <label>
              Client secret
              <input
                name="client_secret"
                type="password"
                required={!status.enabled}
                autoComplete="new-password"
              />
              {status.enabled && (
                <span>
                  Leave blank to reuse the secret with unchanged endpoints and
                  client ID.
                </span>
              )}
            </label>
          )}
        </fieldset>
        <label>
          Binding claim to test (optional)
          <input name="binding_claim" disabled={busy} maxLength={128} />
          <span>
            For automatic binding, test an immutable signed ID against SCIM
            externalId.
          </span>
        </label>
        <p>
          Test sign-in opens in a separate window. It checks metadata, keys and
          claims without changing accounts or permissions.
        </p>
        {feedback}
        <div className="row">
          <button className="primary" disabled={busy || !status.callback}>
            Test connection
          </button>
          {waiting && (
            <button type="button" onClick={() => controller.current?.abort()}>
              Cancel test
            </button>
          )}
          {!readOnly && status.enabled && (
            <button type="button" disabled={busy} onClick={() => change(false)}>
              Disable provider
            </button>
          )}
        </div>
      </section>
      {report && (
        <section className="panel stack" role="status">
          <h2>Test sign-in verified</h2>
          <p>Current policy · {report.mode}</p>
          <div>
            {Object.entries(report.claims).map(([k, v]) => (
              <div key={k} className="between line">
                <strong>{k}</strong>
                <code>{v ? "Yes" : "No"}</code>
              </div>
            ))}
          </div>
          {report.binding_verified && (
            <strong>Signed ID matches a SCIM externalId</strong>
          )}
          <div>
            <h3>Matched groups</h3>
            <p>{report.matched.join(", ") || "None"}</p>
          </div>
          <div>
            <h3>
              {report.prospective
                ? "Prospective permissions only"
                : "Proposed permissions"}
            </h3>
            {report.prospective && (
              <p>This identity has no current managed access.</p>
            )}
            {report.grants.length ? (
              report.grants.map((r, i) => (
                <p key={i}>
                  {r.group} · {permission(w, r)}
                </p>
              ))
            ) : (
              <p>No mapped grants</p>
            )}
          </div>
          {report.issues.map((issue) => (
            <div key={issue} className="notice">
              {issue}
            </div>
          ))}
          {!readOnly && report.ticket && (
            <button
              type="button"
              disabled={busy}
              className="primary"
              onClick={() => change(true)}
            >
              Activate provider
            </button>
          )}
        </section>
      )}
    </form>
  );
}
