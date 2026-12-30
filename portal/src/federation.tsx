import { useEffect, useState } from "react";
import { api, type Session, type User, type Workspace } from "./model";
import { Resource, useAction } from "./ui";
import { receiveCode, sendCode } from "./handoff";

type Status = { issuer: string | null };
const proofKey = "oidc-proof";
const testKey = "oidc-test";
const tabKey = "oidc-tab";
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

// In a tab opened by signInInTab, pass the callback back without signing in here.
export function handBack() {
  // Loading anything else means the tab is no longer only there to sign in.
  if (location.pathname !== "/oidc/callback") {
    sessionStorage.removeItem(tabKey);
    return false;
  }
  const name = sessionStorage.getItem(tabKey);
  if (!name) return false;
  sessionStorage.removeItem(tabKey);
  const params = new URLSearchParams(location.hash.slice(1) || location.search);
  history.replaceState(null, "", "/");
  sendCode(name, params);
  window.close();
  return true;
}

// Signs in through another tab so that the current page stays as it is.
async function signInInTab(signal: AbortSignal) {
  const tab = window.open("about:blank", "_blank");
  if (!tab) throw Error("Allow pop-ups to sign in with single sign-on.");
  tab.opener = null;
  tab.document.body.textContent = "Opening single sign-on…";
  const cancelled = () => Error("Single sign-on was cancelled or expired.");
  try {
    const start = await api()<Start>("/oidc/start", {});
    const state = new URL(start.url).searchParams.get("state");
    if (!state || signal.aborted || tab.closed) throw cancelled();
    const name = crypto.getRandomValues(new Uint32Array(6)).join("-");
    tab.sessionStorage.setItem(tabKey, name);
    const received = receiveCode(name, state, signal);
    tab.location.replace(start.url);
    const code = await received;
    const session = await api()<Session>("/oidc/finish", {
      code,
      state,
      proof: start.proof,
    });
    if (signal.aborted) {
      void api(session.token)("/logout", {}).catch(() => {});
      throw cancelled();
    }
    return session;
  } finally {
    tab.close();
  }
}

export function SingleSignOn({
  enter,
  newTab,
}: {
  enter: (s: Session) => void;
  newTab?: boolean;
}) {
  const { busy, feedback, run } = useAction();
  const [attempt, setAttempt] = useState<AbortController>();
  useEffect(() => () => attempt?.abort(), [attempt]);
  const [issuer, setIssuer] = useState<string | null>(null);
  useEffect(() => {
    void api()<Status>("/oidc")
      .then((s) => setIssuer(s.issuer))
      .catch(() => {});
    if (newTab || location.pathname !== "/oidc/callback") return;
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
              if (newTab) {
                const controller = new AbortController();
                // The server forgets an unfinished attempt after five minutes.
                const timer = setTimeout(() => controller.abort(), 300000);
                setAttempt(controller);
                try {
                  enter(await signInInTab(controller.signal));
                } finally {
                  clearTimeout(timer);
                  setAttempt(undefined);
                }
                return;
              }
              const start = await api()<{ url: string; proof: string }>(
                "/oidc/start",
                {},
              );
              sessionStorage.removeItem(tabKey);
              sessionStorage.setItem(proofKey, start.proof);
              location.assign(start.url);
            })
          }
        >
          Sign in with single sign-on
        </button>
      )}
      {attempt && (
        <button type="button" onClick={() => attempt.abort()}>
          Cancel single sign-on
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
                if (link.subject) await w.request(path, link, "DELETE");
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
