import type { User, Workspace } from "./model";
import { Resource, useAction } from "./ui";

const key = "mcp-authorization";

// Preserve only public request parameters across the identity provider round trip.
function pending() {
  if (location.pathname === "/oauth/authorize") {
    const query = location.search.slice(1);
    sessionStorage.setItem(key, query);
    return query;
  }
  if (location.pathname === "/oidc/callback")
    return sessionStorage.getItem(key);
  sessionStorage.removeItem(key);
  return null;
}
export const pendingAuthorization = pending();

type Review = { client: string; callback: string; scopes: string[] };

export function Consent({
  query,
  user,
  request,
}: {
  query: string;
  user: User;
  request: Workspace["request"];
}) {
  const { busy, feedback, run } = useAction();
  function decide(allow: boolean) {
    void run(async () => {
      const result = await request<{ redirect_uri: string }>("/oauth/consent", {
        query,
        allow,
      });
      sessionStorage.removeItem(key);
      location.replace(result.redirect_uri);
    });
  }
  return (
    <main className="entry">
      <Resource load={() => request<Review>("/oauth/request?" + query)}>
        {({ client, callback, scopes }) => (
          <section className="panel stack">
            <h1>Connect {client} to Skill-Share?</h1>
            <p>
              Signed in as {user.email}. Only continue if you started this
              connection.
            </p>
            <p>This client can act as you for up to one hour.</p>
            <ul>
              <li>Read your profile and accessible skills through MCP</li>
              <li>Subscribe or unsubscribe your account from skills</li>
              {scopes.includes("author") && (
                <li>
                  Submit, inspect and retry skill versions and use configured
                  model assistance
                </li>
              )}
              {scopes.includes("reviewer") && (
                <li>Approve or reject submissions and read the audit log</li>
              )}
            </ul>
            <p>
              Return to <code>{callback}</code>
            </p>
            {feedback}
            <button disabled={busy} onClick={() => decide(false)}>
              Deny
            </button>
            <button
              disabled={busy || (scopes.includes("reviewer") && !user.is_admin)}
              onClick={() => decide(true)}
            >
              Allow access
            </button>
          </section>
        )}
      </Resource>
    </main>
  );
}
