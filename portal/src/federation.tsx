import { useEffect, useState } from "react";
import { api, type Session, type User, type Workspace } from "./model";
import { Resource, useAction } from "./ui";

type Status = { issuer: string | null };
const proofKey = "oidc-proof";
const testKey = "oidc-test";
type Start = { url: string; proof: string };

export async function testSignIn(
  w: Workspace,
  body: unknown,
  signal: AbortSignal,
) {
  const tab = window.open("about:blank", "_blank");
  if (!tab) throw Error("Allow pop-ups to test sign-in.");
  tab.opener = null;
  tab.document.body.textContent = "Checking the provider…";
  const name = crypto.getRandomValues(new Uint32Array(6)).join("-");
  const channel = new BroadcastChannel(name);
  try {
    const start = await w.request<Start>("/access/provider/test", body);
    const state = new URL(start.url).searchParams.get("state");
    if (!state || signal.aborted || tab.closed) throw Error("Test cancelled.");
    tab.sessionStorage.setItem(testKey, name);
    const code = await new Promise<string>((resolve, reject) => {
      signal.addEventListener(
        "abort",
        () => reject(Error("Test cancelled or expired.")),
        { once: true },
      );
      channel.onmessage = ({ data }) => {
        if (
          data?.state !== state ||
          typeof data.code !== "string" ||
          !data.code
        )
          reject(Error("Test sign-in did not complete."));
        else resolve(data.code);
      };
      tab.location.replace(start.url);
    });
    return { state, code, proof: start.proof };
  } finally {
    channel.close();
    tab.close();
  }
}

export function SingleSignOn({ enter }: { enter: (s: Session) => void }) {
  const { busy, feedback, run } = useAction();
  const [issuer, setIssuer] = useState<string | null>(null);
  useEffect(() => {
    void api()<Status>("/oidc")
      .then((s) => setIssuer(s.issuer))
      .catch(() => {});
    if (location.pathname !== "/oidc/callback") return;
    const params = new URLSearchParams(
      location.hash.slice(1) || location.search,
    );
    history.replaceState(null, "", "/");
    void run(async () => {
      const name = sessionStorage.getItem(testKey);
      sessionStorage.removeItem(testKey);
      if (name) {
        const channel = new BroadcastChannel(name);
        channel.postMessage({
          state: params.get("state"),
          code: params.has("error") ? null : params.get("code"),
        });
        channel.close();
        window.close();
        return;
      }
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
              {link.subject &&
                " Unlinking permanently retires this subject. It cannot be linked again."}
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
