import { useEffect, useState } from "react";
import { api, type Session, type User, type Workspace } from "./model";
import { Resource, useAction } from "./ui";

type Status = { issuer: string | null };
const proofKey = "oidc-proof";

export function SingleSignOn({ enter }: { enter: (s: Session) => void }) {
  const { busy, feedback, run } = useAction();
  const [issuer, setIssuer] = useState<string | null>(null);
  useEffect(() => {
    void api()<Status>("/oidc")
      .then((s) => setIssuer(s.issuer))
      .catch(() => {});
    if (location.pathname !== "/oidc/callback") return;
    const params = new URLSearchParams(location.hash.slice(1));
    history.replaceState(null, "", "/");
    void run(async () => {
      const proof = sessionStorage.getItem(proofKey);
      sessionStorage.removeItem(proofKey);
      const code = params.get("code"),
        state = params.get("state");
      if (!proof || !code || !state || params.has("error"))
        throw Error("Single sign-on did not complete. Please try again.");
      enter(await api()<Session>("/oidc/finish", { code, state, proof }));
    });
  }, []);
  return (
    <>
      {feedback}
      {issuer && (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            run(async () => {
              const start = await api()<{ url: string; proof: string }>(
                "/oidc/start",
                {},
              );
              sessionStorage.setItem(proofKey, start.proof);
              location.assign(start.url);
            })
          }
        >
          Sign in with single sign-on
        </button>
      )}
    </>
  );
}

export function IdentityLink({ w, user }: { w: Workspace; user: User }) {
  const { busy, feedback, run } = useAction();
  const path = "/users/" + user.id + "/oidc";
  return (
    <Resource
      load={async () => {
        const status = await w.request<Status>("/oidc");
        return status.issuer
          ? w.request<{ issuer: string; subject: string | null }>(path)
          : null;
      }}
    >
      {(link) =>
        link && (
          <form
            className="panel stack"
            onSubmit={(event) => {
              event.preventDefault();
              const subject = new FormData(event.currentTarget).get("subject");
              run(async () => {
                if (link.subject) await w.request(path, undefined, "DELETE");
                else
                  await w.request(
                    path,
                    { issuer: link.issuer, subject },
                    "PUT",
                  );
                if (user.id === w.user.id) w.logout();
                else w.refresh();
              });
            }}
          >
            <h3>Single sign-on for {user.email}</h3>
            <p>
              Issuer <code>{link.issuer}</code>
            </p>
            {link.subject ? (
              <p>
                Linked subject <code>{link.subject}</code>
              </p>
            ) : (
              <label>
                Verified subject (sub)
                <input
                  name="subject"
                  required
                  maxLength={255}
                  autoComplete="off"
                />
              </label>
            )}
            <label className="row">
              <input required type="checkbox" />I verified this identity. This
              change signs the account out everywhere.
            </label>
            {feedback}
            <button disabled={busy}>
              {link.subject ? "Unlink identity" : "Link identity"}
            </button>
          </form>
        )
      }
    </Resource>
  );
}
