import { CatalogProvider } from "./catalog-state";
import { Guide } from "./guide";
import { Groups } from "./groups";
import { BookOpen } from "lucide-react";
import { RepositoryReport } from "./repository";
import { Consent, pendingAuthorization } from "./oauth";
import { IdentityAccess } from "./access";
import { Analytics } from "./analytics";
import { Gateway } from "./gateway";
import { Deliveries } from "./connectors";
import { SingleSignOn } from "./federation";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ChartColumn,
  Cable,
  KeyRound,
  Send,
  Compass,
  Download,
  FilePlus2,
  Globe2,
  FlaskConical,
  Users,
  ShieldCheck,
  ScrollText,
  LogOut,
  MonitorSmartphone,
  Menu,
  X,
  ChevronRight,
  ArrowRight,
  Terminal,
  type LucideIcon,
} from "lucide-react";
import {
  api,
  role,
  type User,
  type Session,
  type Workspace,
  type Group,
} from "./model";
import { Resource, useAction } from "./ui";
import { Account, Admin, Audit, Device } from "./people";
import { Catalog, SkillPage } from "./catalog";
import { Editor, Playground } from "./editor";
import "./styles.css";

function Brand() {
  return (
    <a className="brand" href="#discover">
      <img width="32" height="32" src="/mark.svg" alt="" />
      Skill-Share
    </a>
  );
}
function Login({
  setup,
  enter,
}: {
  setup: boolean;
  enter: (s: Session) => void;
}) {
  const { feedback, busy, run } = useAction();
  const command = "docker compose exec -T api python -m identity";
  return (
    <div className="gate">
      <div className="welcome">
        <Brand />
        <div>
          <div className="layers" aria-hidden="true">
            <i />
            <i />
            <i />
          </div>
          <h1>
            Skills for your <em>whole team.</em>
          </h1>
          <p>
            Discover, review and share versioned AI skills in one private
            workspace.
          </p>
        </div>
        <small>SELF-HOSTED WORKSPACE</small>
      </div>
      <div className="entry">
        <Brand />
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            const body = Object.fromEntries(new FormData(e.currentTarget));
            run(async () =>
              enter(await api()<Session>(setup ? "/setup" : "/login", body)),
            );
          }}
        >
          <div>
            <h2>{setup ? "Create your workspace" : "Welcome back"}</h2>
            <p>
              {setup
                ? "Set up the first administrator account."
                : "Sign in with your local account."}
            </p>
          </div>
          {setup && (
            <>
              <div className="command">
                <p className="row">
                  <Terminal />
                  Run on the host for a 10-minute token
                </p>
                <code>{command}</code>
              </div>
              <label>
                Setup token
                <input
                  type="password"
                  autoComplete="off"
                  name="token"
                  required
                />
              </label>
              <label>
                Full name
                <input
                  required
                  maxLength={100}
                  name="name"
                  autoComplete="name"
                />
              </label>
            </>
          )}
          <label>
            Email
            <input required type="email" name="email" autoComplete="username" />
          </label>
          <label>
            Password
            <input
              required
              minLength={setup ? 12 : 1}
              maxLength={256}
              type="password"
              name="password"
              autoComplete={setup ? "new-password" : "current-password"}
            />
            {setup && <span>Use at least 12 characters.</span>}
          </label>
          {feedback}
          <button disabled={busy} className="primary">
            {setup ? "Create administrator" : "Sign in"}
            <ArrowRight />
          </button>
          {!setup && <SingleSignOn enter={enter} />}
          {setup && (
            <button type="button" onClick={() => location.reload()}>
              Check setup status
            </button>
          )}
        </form>
      </div>
    </div>
  );
}

const links: [string, string, LucideIcon][] = [
  ["discover", "Discover", Compass],
  ["groups", "Groups", Users],
  ["guide", "Guide", BookOpen],
  ["installs", "My installs", Download],
  ["submit", "Submit skill", FilePlus2],
  ["community", "Community", Globe2],
  ["playground", "Playground", FlaskConical],
  ["device", "Authorize device", MonitorSmartphone],
];
const management: [string, string, LucideIcon][] = [
  ["analytics", "Analytics", ChartColumn],
  ["review", "Review queue", ShieldCheck],
  ["access", "Identity & Access", KeyRound],
  ["admin", "Administration", Users],
  ["gateway", "LLM gateway", Cable],
  ["deliveries", "Deliveries", Send],
  ["audit", "Audit log", ScrollText],
];
function Portal(w: Workspace) {
  const [hash, navigate] = useState(location.hash),
    [open, toggle] = useState(false);
  useEffect(() => {
    function change() {
      navigate(location.hash);
      toggle(false);
      window.scrollTo(0, 0);
      document.getElementById("content")?.focus();
    }
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  const [route = "discover", slug, source] = hash
    .slice(1)
    .split("/")
    .filter(Boolean);
  const user = w.user;
  const allowed = management.filter(
    ([key]) =>
      (user.is_admin &&
        (key !== "admin" || (user.managed_by ?? "local") === "local")) ||
      (key === "review" && role(user) === "Manager"),
  );
  function nav(items: typeof links) {
    return items.map(([key, name, Icon]) => (
      <a
        key={key}
        aria-current={route === key ? "page" : undefined}
        href={"#" + key}
        onClick={() => toggle(false)}
      >
        <Icon />
        {name}
      </a>
    ));
  }
  function page() {
    if (
      management.some(([k]) => k === route) &&
      !allowed.some(([k]) => k === route)
    )
      return <p role="alert">Administrator access required.</p>;
    switch (route) {
      case "groups":
        return <Groups w={w} />;
      case "guide":
        return <Guide w={w} />;
      case "discover":
      case "review":
      case "installs":
        return <Catalog w={w} mode={route} />;
      case "skill":
      case "edit":
        if (slug && /^[a-z0-9-]+$/.test(slug)) {
          return (
            <SkillPage
              w={w}
              slug={slug}
              edit={route === "edit"}
              source={source}
            />
          );
        }
        break;
      case "submit":
      case "community":
        return (
          <>
            <Editor w={w} community={route === "community"} />
            <RepositoryReport />
          </>
        );
      case "playground":
        return <Playground w={w} />;
      case "device":
        return <Device w={w} />;
      case "account":
        return <Account w={w} />;
      case "analytics":
        return <Analytics w={w} />;
      case "access":
        return <IdentityAccess w={w} />;
      case "admin":
        return <Admin w={w} />;
      case "gateway":
        return <Gateway w={w} />;
      case "deliveries":
        return <Deliveries w={w} />;
      case "audit":
        return <Audit w={w} />;
    }
    return (
      <p>
        Page unavailable. <a href="#discover">Back to Discover</a>
      </p>
    );
  }
  return (
    <div
      className="layout"
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          toggle(false);
          document.getElementById("menu")?.focus();
        }
      }}
    >
      <aside>
        <div className="between">
          <Brand />
          <button
            id="menu"
            className="mobile"
            aria-expanded={open}
            aria-label="Navigation"
            onClick={() => toggle(!open)}
          >
            {open ? <X /> : <Menu />}
          </button>
        </div>
        <div className={"drawer " + (open ? "opened" : "")}>
          <nav>
            <small>Workspace</small>
            {nav(links)}
            {allowed.length > 0 && (
              <>
                <small>Manage</small>
                {nav(allowed)}
              </>
            )}
          </nav>
          <div className="profile">
            <a href="#account" onClick={() => toggle(false)}>
              <b>{user.name[0]}</b>
              <div>
                <strong>{user.name}</strong>
                <p>{role(user)}</p>
              </div>
            </a>
            <button
              className="quiet"
              title="Sign out"
              aria-label="Sign out"
              onClick={w.logout}
            >
              <LogOut />
            </button>
          </div>
        </div>
      </aside>
      <main id="content" tabIndex={-1}>
        <div className="crumb">
          <a href="#discover">Workspace</a>
          <ChevronRight />
          {[...links, ...management].find(([k]) => k === route)?.[1] ||
            (
              {
                __proto__: null,
                skill: "Skill details",
                edit: "New version",
                account: "My account",
              } as Record<string, string | null>
            )[route]}
        </div>
        <div key={hash} className="page">
          {page()}
        </div>
      </main>
    </div>
  );
}
function App() {
  const [session, set] = useState<Session>(),
    [revision, reset] = useState(0);
  if (!session)
    return (
      <Resource key="login" load={() => api()<{ required: boolean }>("/setup")}>
        {(s) => <Login setup={s.required} enter={set} />}
      </Resource>
    );
  const expire = () =>
    set((current) => (current === session ? undefined : current));
  const request = api(session.token, expire);
  if (pendingAuthorization !== null)
    return (
      <Consent
        query={pendingAuthorization}
        request={request}
        user={session.user}
      />
    );
  function logout() {
    void request("/logout", {}).catch(() => {});
    location.hash = "discover";
    expire();
  }
  return (
    <CatalogProvider>
      <Resource
        key={revision}
        load={() =>
          Promise.all([
            request<Group[]>("/teams"),
            request<Group[]>("/departments"),
            request<Workspace["capabilities"]>("/capabilities"),
            request<User>("/me"),
          ])
        }
      >
        {([teams, departments, capabilities, user]) => (
          <Portal
            {...{
              teams,
              departments,
              capabilities,
              user,
              request,
              logout,
              refresh: () => reset((n) => n + 1),
            }}
          />
        )}
      </Resource>
    </CatalogProvider>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
