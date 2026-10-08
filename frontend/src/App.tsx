import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity,
  ArrowDownLeft,
  ArrowUpRight,
  Bell,
  Check,
  ChevronRight,
  CircleHelp,
  Globe2,
  LayoutGrid,
  MapPin,
  Plus,
  Pencil,
  Radio,
  Settings2,
  Shield,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import { eventOptions, activeMatch } from "./data";
import type { AlertRule, Match, Notice, Team } from "./data";

// Read browser-local preferences defensively: old or corrupted data must not break the page.
function readSaved<T>(
  key: string,
  fallback: T,
  valid: (data: unknown) => data is T,
): T {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) || "null");
    return valid(value) ? value : fallback;
  } catch {
    return fallback;
  }
}
const validRules = (value: unknown): value is AlertRule[] =>
  Array.isArray(value) &&
  value.every(
    (v) =>
      v &&
      typeof v.id === "string" &&
      v.matchId === activeMatch.id &&
      eventOptions.includes(v.event) &&
      typeof v.enabled === "boolean",
  );
// Reusable initial badges are placeholders, not official team logos.
function Badge({ team, small = false }: { team: Team; small?: boolean }) {
  return (
    <span
      className={`team-badge ${small ? "small" : ""}`}
      style={{
        color: team.color,
        backgroundColor: `${team.color}16`,
        borderColor: `${team.color}50`,
      }}
      aria-hidden="true"
    >
      <Shield size={small ? 26 : 43} strokeWidth={1.3} />
      <b>{team.code}</b>
    </span>
  );
}

export default function App() {
  // View state controls what is shown; it does not make backend requests.
  const [page, setPage] = useState<"matches" | "alerts">("matches");
  // One fixture is supplied to every section and every alert: there is no game browser.
  const match = activeMatch;
  // Use separate storage from the earlier multi-game prototype; old preferences stay intact.
  const [rules, setRules] = useState<AlertRule[]>(() =>
    readSaved("pulse-single-game-rules", [], validRules),
  );
  const [notices, setNotices] = useState<Notice[]>([]);
  const [modal, setModal] = useState<"alert" | "notifications" | "help" | null>(
    null,
  );
  const [toast, setToast] = useState("");
  const [draftEvent, setDraftEvent] = useState(eventOptions[0]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [formError, setFormError] = useState("");
  const [testing, setTesting] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  // Persist preferences whenever the user changes them. Storage can be disabled by the browser.
  useEffect(() => {
    try {
      localStorage.setItem("pulse-single-game-rules", JSON.stringify(rules));
    } catch {
      setToast(
        "Your browser could not save preferences. Changes will last for this visit.",
      );
    }
  }, [rules]);
  // Native dialog supplies keyboard focus trapping and Escape-to-close behavior.
  useEffect(() => {
    if (modal) dialog.current?.showModal();
    else dialog.current?.close();
  }, [modal]);
  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(""), 5500);
    return () => clearTimeout(timer);
  }, [toast]);
  function openAlert() {
    setEditingId(null);
    setFormError("");
    setDraftEvent(eventOptions[0]);
    setModal("alert");
  }
  function editRule(rule: AlertRule) {
    setEditingId(rule.id);
    setFormError("");
    setDraftEvent(rule.event);
    setModal("alert");
  }
  // A saved rule is only a preference. Your backend will decide when to deliver alerts.
  function saveRule(e: FormEvent) {
    e.preventDefault();
    if (
      rules.some(
        (r) =>
          r.id !== editingId &&
          r.matchId === match.id &&
          r.event === draftEvent,
      )
    ) {
      setFormError(
        "This match already has that alert. Choose another event or edit the existing alert.",
      );
      return;
    }
    setRules((prev) =>
      editingId
        ? prev.map((r) =>
            r.id === editingId
              ? { ...r, matchId: match.id, event: draftEvent }
              : r,
          )
        : [
            ...prev,
            {
              id: crypto.randomUUID(),
              matchId: match.id,
              event: draftEvent,
              enabled: true,
            },
          ],
    );
    setModal(null);
    setToast("Alert preference saved. Automatic delivery awaits the backend.");
  }
  // Permission is requested only after a click, never on page load.
  // The in-app inbox still works if desktop notifications are denied or unsupported.
  async function testNotification() {
    setTesting(true);
    const title = "Pulse · Test notification";
    const body = "You’re all set. This is a preview of your match alerts.";
    setNotices((prev) => [
      {
        id: crypto.randomUUID(),
        title,
        body,
        time: new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
        }),
      },
      ...prev,
    ]);
    try {
      if (!("Notification" in window)) {
        setToast(
          "Test added to your inbox. This browser does not support desktop notifications.",
        );
        return;
      }
      const permission =
        Notification.permission === "default"
          ? await Notification.requestPermission()
          : Notification.permission;
      if (permission === "granted") {
        const notification = new Notification(title, {
          body,
          icon: "/favicon.svg",
        });
        window.setTimeout(() => notification.close(), 8000);
        setToast("Test sent to your browser and your Pulse inbox.");
      } else
        setToast(
          "Test added to your inbox. Allow notifications in browser settings for desktop alerts.",
        );
    } catch {
      setToast(
        "Test added to your inbox. Desktop notifications are unavailable in this browser.",
      );
    } finally {
      setTesting(false);
    }
  }
  function ruleList() {
    return rules.length ? (
      <div className="rule-list">
        {rules.map((rule) => {
          const fixture = match;
          return (
            <div className="rule" key={rule.id}>
              <span className="rule-icon">
                <Bell size={17} />
              </span>
              <div>
                <strong>{rule.event}</strong>
                <p>
                  {fixture.home.short} vs {fixture.away.short}
                </p>
              </div>
              <button
                className={`switch ${rule.enabled ? "on" : ""}`}
                role="switch"
                aria-checked={rule.enabled}
                aria-label={`${rule.enabled ? "Pause" : "Enable"} ${rule.event} for ${fixture.home.name} vs ${fixture.away.name}`}
                onClick={() =>
                  setRules((prev) =>
                    prev.map((r) =>
                      r.id === rule.id ? { ...r, enabled: !r.enabled } : r,
                    ),
                  )
                }
              >
                <span />
              </button>
              <button
                className="icon-button"
                aria-label={`Edit ${rule.event} for ${fixture.home.name} vs ${fixture.away.name}`}
                onClick={() => editRule(rule)}
              >
                <Pencil size={14} />
              </button>
              <button
                className="icon-button delete"
                aria-label={`Delete ${rule.event} for ${fixture.home.name} vs ${fixture.away.name}`}
                onClick={() =>
                  setRules((prev) => prev.filter((r) => r.id !== rule.id))
                }
              >
                <Trash2 size={15} />
              </button>
            </div>
          );
        })}
      </div>
    ) : (
      <div className="empty-alert">
        <span>
          <Bell size={24} />
        </span>
        <strong>Your next moment starts here.</strong>
        <p>
          Choose the moments in this game
          <br />
          you want to hear about.
        </p>
      </div>
    );
  }

  return (
    <div className="app-shell">
      {/* Navigation is shared by desktop and mobile layouts. */}
      <aside className="sidebar">
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            setPage("matches");
          }}
        >
          <span>
            <Activity size={25} />
          </span>
          pulse<span className="brand-dot">.</span>
        </a>
        <span className="nav-caption">WORKSPACE</span>
        <nav aria-label="Main navigation">
          <button
            aria-label="Your match"
            aria-current={page === "matches" ? "page" : undefined}
            className={page === "matches" ? "active" : ""}
            onClick={() => setPage("matches")}
          >
            <LayoutGrid size={18} />
            <span>Your match</span>
            <ChevronRight size={15} />
          </button>
          <button
            aria-label="My alerts"
            aria-current={page === "alerts" ? "page" : undefined}
            className={page === "alerts" ? "active" : ""}
            onClick={() => setPage("alerts")}
          >
            <Bell size={18} />
            <span>My alerts</span>
            {rules.length > 0 && (
              <span className="nav-count">{rules.length}</span>
            )}
          </button>
        </nav>
        <div className="sidebar-bottom">
          <div className="preview-note">
            <span className="tiny-pulse" /> FRONTEND PREVIEW
            <p>
              A feel for the game.
              <br />
              Powered by demo data.
            </p>
          </div>
          <button className="help-button" onClick={() => setModal("help")}>
            <CircleHelp size={17} /> About this preview
            <ArrowUpRight size={15} />
          </button>
          <div className="profile">
            <span className="avatar">P</span>
            <div>
              <strong>Your workspace</strong>
              <small>Local preferences</small>
            </div>
            <Settings2 size={17} />
          </div>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace <ChevronRight size={13} />
            <span>{page === "matches" ? "Your match" : "My alerts"}</span>
          </div>
          <div className="topbar-right">
            <span className="demo-chip">
              <span /> Demo mode
            </span>
            <span className="topbar-divider" />
            <button
              className="icon-button inbox-button"
              aria-label={`Open notifications, ${notices.length} messages`}
              onClick={() => setModal("notifications")}
            >
              <Bell size={19} />
              {notices.length > 0 && <i />}
            </button>
            <span className="avatar compact">P</span>
          </div>
        </header>
        <main>
          <section className="page-heading">
            <div>
              <div className="eyebrow">THE GAME, IN FOCUS</div>
              <h1>
                {page === "matches"
                  ? "One game. Every moment."
                  : "Your game. Your signals."}
              </h1>
              <p>
                {page === "alerts"
                  ? "A little less noise. More of the moments that matter to you."
                  : "One active match, with its score, momentum, and alerts in one place."}
              </p>
            </div>
            <button className="primary-button" onClick={() => openAlert()}>
              <Plus size={17} /> Create alert
            </button>
          </section>
          {page === "alerts" ? (
            <section className="alerts-page panel">
              <div className="panel-heading">
                <div>
                  <h2>My alert preferences</h2>
                  <p>
                    Saved on this device. Automatic alerts will be connected
                    with the backend.
                  </p>
                </div>
                <Bell size={22} />
              </div>
              {ruleList()}
              <button
                className="secondary-button"
                onClick={testNotification}
                disabled={testing}
              >
                <Zap size={16} />
                {testing ? "Sending…" : "Send a test notification"}
              </button>
            </section>
          ) : (
            <>
              <div className="single-game-summary">
                <span>
                  <Radio size={15} /> ONE ACTIVE GAME
                </span>
                <p>
                  {match.home.name} vs {match.away.name}
                  <span> · Sample match</span>
                </p>
              </div>
              <div className="dashboard-grid">
                <div className="detail-column">
                  <section className="panel featured">
                    <div className="panel-heading">
                      <h2>
                        <Radio size={17} /> Your active match
                      </h2>
                      <span className="subtle-chip">SAMPLE DATA</span>
                    </div>
                    <div className="spotlight-meta">
                      <span>{match.league}</span>
                      <span>•</span>
                      <span>
                        {match.minute ? "Demo matchday" : "Upcoming fixture"}
                      </span>
                    </div>
                    <div className="spotlight-score">
                      <div className="spotlight-team">
                        <Badge team={match.home} />
                        <h3>{match.home.name}</h3>
                        <span>HOME</span>
                      </div>
                      <div className="big-score">
                        <strong>
                          {match.minute
                            ? `${match.score[0]} : ${match.score[1]}`
                            : "vs"}
                        </strong>
                        <span
                          className={match.minute ? "live-label" : "scheduled"}
                        >
                          {match.minute ? (
                            <>
                              <span className="live-dot" />
                              LIVE · {match.minute}′
                            </>
                          ) : (
                            `KICK-OFF ${match.time}`
                          )}
                        </span>
                      </div>
                      <div className="spotlight-team">
                        <Badge team={match.away} />
                        <h3>{match.away.name}</h3>
                        <span>AWAY</span>
                      </div>
                    </div>
                    <p className="venue">
                      <MapPin size={13} />
                      {match.venue}
                    </p>
                    <div className="spotlight-actions">
                      <button
                        className="text-button"
                        onClick={() => openAlert()}
                      >
                        <Bell size={15} /> Set match alert
                        <ChevronRight size={14} />
                      </button>
                    </div>
                  </section>
                  <section className="panel momentum">
                    <div className="panel-heading">
                      <h2>
                        <Activity size={17} /> Momentum
                      </h2>
                      <span className="subtle-chip">ILLUSTRATIVE</span>
                    </div>
                    <div className="momentum-intro">
                      <div>
                        <h3>The rhythm of the match.</h3>
                        <p>
                          A preview of where your momentum tracker will live.
                        </p>
                      </div>
                      <span className="chart-icon">
                        <ArrowUpRight size={23} />
                      </span>
                    </div>
                    {match.minute > 0 ? (
                      <MomentumChart match={match} />
                    ) : (
                      <p className="upcoming-placeholder">
                        Momentum will appear after kick-off.
                      </p>
                    )}
                    <div className="chart-footer">
                      <span>
                        <i className="legend home" />
                        {match.home.name}
                      </span>
                      <span>
                        <i className="legend away" />
                        {match.away.name}
                      </span>
                      <span className="chart-note">
                        Sample visualization · no calculated momentum
                      </span>
                    </div>
                  </section>
                  <section className="panel stats">
                    <div className="panel-heading">
                      <h2>Match statistics</h2>
                      <span className="muted">Demo snapshot</span>
                    </div>
                    {[
                      {
                        label: "Possession",
                        values: match.possession,
                        suffix: "%",
                      },
                      {
                        label: "Shots on target",
                        values: match.shots,
                        suffix: "",
                      },
                      { label: "Corners", values: match.corners, suffix: "" },
                    ].map((stat) => (
                      <div className="stat" key={stat.label}>
                        <div>
                          <strong>
                            {stat.values[0]}
                            {stat.suffix}
                          </strong>
                          <span>{stat.label}</span>
                          <strong>
                            {stat.values[1]}
                            {stat.suffix}
                          </strong>
                        </div>
                        <div className="stat-track">
                          <span
                            style={{
                              width: `${stat.values[0] + stat.values[1] ? (stat.values[0] / (stat.values[0] + stat.values[1])) * 100 : 50}%`,
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </section>
                </div>
                <aside className="right-column">
                  <section className="signal-card">
                    <span className="signal-orbit">
                      <Activity size={39} />
                    </span>
                    <span className="eyebrow">STAY IN THE MOMENT</span>
                    <h2>
                      Watch less.
                      <br />
                      Feel more.
                    </h2>
                    <p>
                      One game to focus on.
                      <br />
                      The alerts you choose.
                    </p>
                    <button onClick={() => openAlert()}>
                      Make it personal
                      <ArrowUpRight size={18} />
                    </button>
                    <div className="signal-art" aria-hidden="true">
                      <span />
                      <span />
                      <span />
                    </div>
                  </section>
                  <section className="panel alerts-panel">
                    <div className="panel-heading">
                      <h2>
                        <Bell size={17} /> Your alerts{" "}
                        <span className="number-chip">{rules.length}</span>
                      </h2>
                      <button
                        className="icon-button"
                        onClick={() => openAlert()}
                        aria-label="Add alert"
                      >
                        <Plus size={18} />
                      </button>
                    </div>
                    {ruleList()}
                    <button
                      className="outline-button"
                      onClick={() => openAlert()}
                    >
                      <Plus size={15} /> Create an alert
                    </button>
                    <div className="backend-note">
                      <span className="status-dot" />
                      Preferences only · backend coming later
                    </div>
                  </section>
                  <section className="panel notification-test">
                    <span className="test-icon">
                      <Zap size={19} />
                    </span>
                    <h3>A little heads-up.</h3>
                    <p>
                      Try a notification to see how a match moment will reach
                      you.
                    </p>
                    <button
                      className="text-button lime"
                      onClick={testNotification}
                      disabled={testing}
                    >
                      {testing ? "Sending…" : "Send test notification"}
                      <ArrowUpRight size={15} />
                    </button>
                  </section>
                </aside>
              </div>
            </>
          )}
          <footer>
            <span>
              <Activity size={14} /> PULSE{" "}
              <span className="footer-dash">/</span> Closer to the game.
            </span>
            <span>
              <Globe2 size={13} /> Frontend preview · All match data is
              simulated
            </span>
          </footer>
        </main>
      </div>
      <dialog
        aria-labelledby="dialog-title"
        ref={dialog}
        onCancel={() => setModal(null)}
        onClick={(e) => {
          if (e.target === e.currentTarget) setModal(null);
        }}
      >
        <div className="dialog-body">
          <button
            className="dialog-close icon-button"
            aria-label="Close dialog"
            onClick={() => setModal(null)}
          >
            <X size={20} />
          </button>
          {modal === "alert" ? (
            <form onSubmit={saveRule}>
              <span className="dialog-symbol">
                <Bell size={23} />
              </span>
              <h2 id="dialog-title">
                {editingId ? "Edit alert" : "Create an alert"}
              </h2>
              <p>Choose the moments you want to follow.</p>
              {/* Alerts always belong to the sole active fixture; no match selection is needed. */}
              <div className="alert-match-context">
                <span>For your active match</span>
                <strong>
                  {match.home.name} vs {match.away.name}
                </strong>
              </div>
              <label>
                Notify me when
                <select
                  value={draftEvent}
                  onChange={(e) => setDraftEvent(e.target.value)}
                >
                  {eventOptions.map((event) => (
                    <option key={event}>{event}</option>
                  ))}
                </select>
              </label>
              <div className="dialog-info">
                These preferences are saved in this browser. Automatic match
                notifications and momentum triggers will be connected when your
                backend is ready.
              </div>
              {formError && (
                <p className="form-error" role="alert">
                  {formError}
                </p>
              )}
              <button className="primary-button full" type="submit">
                <Check size={17} /> Save alert preference
              </button>
            </form>
          ) : modal === "notifications" ? (
            <>
              <span className="dialog-symbol">
                <Bell size={23} />
              </span>
              <h2 id="dialog-title">Your inbox</h2>
              <p>Test notifications from this visit.</p>
              {notices.length ? (
                <>
                  <div className="notice-list">
                    {notices.map((n) => (
                      <article key={n.id}>
                        <div>
                          <strong>{n.title}</strong>
                          <time>{n.time}</time>
                        </div>
                        <p>{n.body}</p>
                      </article>
                    ))}
                  </div>
                  <button
                    className="secondary-button"
                    onClick={() => setNotices([])}
                  >
                    Clear inbox
                  </button>
                </>
              ) : (
                <div className="inbox-empty">
                  <ArrowDownLeft size={25} />
                  <p>No notifications yet. Send a test to try it out.</p>
                  <button
                    className="primary-button"
                    onClick={testNotification}
                    disabled={testing}
                  >
                    Send test notification
                  </button>
                </div>
              )}
            </>
          ) : (
            <>
              <span className="dialog-symbol">
                <Activity size={25} />
              </span>
              <h2 id="dialog-title">Welcome to Pulse.</h2>
              <p>A focused dashboard for one football match.</p>
              <div className="about-copy">
                <p>
                  The fixture, score, statistics, and chart is illustrative.
                  This preview does not fetch live data or calculate momentum.
                </p>
                <p>
                  Alert preferences stay in this browser. Test notifications are
                  real when your browser supports them and you grant permission.
                  Automatic notifications await the backend.
                </p>
              </div>
              <button
                className="primary-button full"
                onClick={() => setModal(null)}
              >
                Explore the match center
                <ArrowUpRight size={16} />
              </button>
            </>
          )}
        </div>
      </dialog>
      {toast && (
        <div className="toast" role="status">
          <Check size={18} />
          <span>{toast}</span>
          <button aria-label="Dismiss message" onClick={() => setToast("")}>
            <X size={16} />
          </button>
        </div>
      )}
    </div>
  );
}

// Decorative sample bars only: this is not the momentum calculation.
// Replace the bars with the backend tracker output when that is ready.
function MomentumChart({ match }: { match: Match }) {
  const bars = Array.from(
    { length: 46 },
    (_, i) => Math.sin(i * 0.61) * 26 + Math.cos(i * 0.24) * 19 + 9,
  );
  return (
    <div className="chart">
      <svg
        viewBox="0 0 640 170"
        role="img"
        aria-label={`Illustrative momentum chart for ${match.home.name} and ${match.away.name}; sample data only`}
      >
        <line x1="22" y1="25" x2="621" y2="25" className="grid-line" />
        <line x1="22" y1="80" x2="621" y2="80" className="center-line" />
        <line x1="22" y1="135" x2="621" y2="135" className="grid-line" />
        {bars.map((v, i) => (
          <rect
            key={i}
            x={26 + i * 12.6}
            y={v > 0 ? 80 - v : 82}
            width="7"
            height={Math.max(Math.abs(v), 3)}
            rx="2"
            fill={v > 0 ? "#c3f46c" : "#858b79"}
            opacity={0.65 + i / 150}
          />
        ))}
        {["0′", "15′", "30′", "45′", "60′", "75′", "90′"].map((t, i) => (
          <text key={t} x={25 + i * 97} y="162">
            {t}
          </text>
        ))}
      </svg>
    </div>
  );
}
