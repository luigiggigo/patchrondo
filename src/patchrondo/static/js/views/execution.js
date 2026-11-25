// Execution Center (Phase 2.5, Step 14): what the agents of a task are doing, how much of its frozen budgets is left,
// whether its iterations were verified as progressing, why it paused and what can be done about it.
//
// Everything comes from the read-only execution report (`execreport.build`, GET …/execution): nothing is decided here,
// codes are shown beside their words, unknown stays unknown, and text the engine saved is inserted as text. The page
// polls; it does not stream. Passive reads start nothing: the only writes are the existing Run and Stop paths, each
// behind its own confirmation and the backend's own checks.

import { api } from "../api.js";
import { clear, h, icon, memo, sync } from "../dom.js";
import { ago, clock, duration, fullDate, humanize, plural } from "../format.js";
import { href } from "../router.js";
import { rondoFace } from "../rondo.js";
import { state } from "../store.js";
import { BUDGET_SCOPES, BUDGET_STATES, BUDGET_UNITS, CALL_OUTCOMES, COURSES, ERRORS, EXECUTION_MODES, EXECUTION_PROFILES, LIFECYCLE,
  NOT_CONTINUED, PAUSE_REASONS, PROCESS_STATES, RECONCILIATION, RECORD_EVIDENCE, RESUME_REASONS, SIGNALS, STOP_CODES, STOP_STATUSES, TERMINATIONS,
  WINDOW_CAUSES, agentName } from "../tasks.js";
import { agentChip, badge, busy, button, callout, copyButton, loadingBlock, toast, toastError } from "../ui.js";

const POLL_ACTIVE = 4000;            // fallback while a run is verified active; a change the dashboard hears of comes sooner
const RETRY_FIRST = 800, RETRY_MAX = 30000;
const PAGE = 50;                     // attempts asked for at once when earlier ones are loaded
const WINDOWS_SHOWN = 6;
const ORDER_KEY = "patchrondo.execution.order";
const EXECUTION_KINDS = new Set(["attempt_uncertain", "attempt_reconciled", "attempt_folder_exists", "attempt_limit_reached",
  "execution_unreadable", "execution_record_missing", "execution_policy_missing", "budget_exhausted", "no_progress", "regression",
  "adaptive_unreadable", "resume_unconfirmed", "process_tree_unconfirmed", "adaptive_state_missing", "adaptive_inconsistent"]);
// The pauses of an adaptive record that cannot be relied on (Step 15A): nothing was counted and no agent was called.
const ADAPTIVE_INTEGRITY = new Set(["adaptive_unreadable", "adaptive_state_missing", "adaptive_inconsistent"]);

// A pause of the execution layer (budgets, attempts, records, the adaptive policy): the Execution tab explains it.
export const isExecutionKind = (kind) => EXECUTION_KINDS.has(kind);

const pick = (table, code, fallback) => table[code] || { label: fallback ?? humanize(code || "unknown"), tone: "neutral", icon: "info" };
const roleName = (role) => (role === "reviewer" ? "Reviewer" : role === "developer" ? "Developer" : "Agent");
const phaseName = (phase) => ({ develop: "Develop", test: "Test", review: "Review", validate: "Validate", complete: "Complete" }[phase] || humanize(phase || "unknown"));
const amount = (unit, value) => (value == null ? "unknown" : unit === "seconds" ? duration(value) : value.toLocaleString());

function storedOrder() {
  try { return localStorage.getItem(ORDER_KEY) === "oldest" ? "oldest" : "newest"; } catch { return "newest"; }
}

// --- The feed: one poller per task page ------------------------------------------------------------------------
//
// It asks the backend when the task page heard of a change (`touch` with a new detail stamp), when a view becomes
// visible, and every few seconds while a verified run is active; never while nothing is shown or the tab is hidden.
// One request at a time; one asked for meanwhile follows it. Answers are applied in the order their requests were
// made: each reads the task's one atomically replaced state.json, so an answer to an earlier request is never shown
// after, or instead of, an answer to a later one. `revision` (a digest of the whole view) tells an unchanged view,
// which is not drawn again. A failure keeps the last view, says so, and is asked again later and later; it is never
// read as a failure of an agent.

export function executionFeed(projectId, taskId) {
  const url = `/api/projects/${projectId}/tasks/${taskId}/execution`;
  const listeners = new Set();
  let view = null, failure = null, receivedAt = 0, asked = 0, applied = 0, failures = 0;
  let timer = null, destroyed = false, active = false, stamp = null, inflight = null, follow = null, gone = false;

  const notify = () => { for (const listener of [...listeners]) listener(); };

  function schedule(delay) {
    clearTimeout(timer);
    timer = null;
    if (destroyed || gone || !listeners.size || delay == null) return;
    timer = setTimeout(() => { timer = null; refresh(); }, delay);
  }

  function next() {
    if (failure && failure.status !== 404) schedule(Math.min(RETRY_MAX, RETRY_FIRST * 2 ** Math.max(0, failures - 1)));
    else schedule(active && !document.hidden ? POLL_ACTIVE : null);
  }

  async function ask() {
    const mine = ++asked;
    try {
      const data = await api.get(url);
      if (destroyed || mine < applied) return view;  // a later request was answered first: this answer is older
      applied = mine;
      failures = 0;
      failure = null;
      receivedAt = Date.now();
      view = data;
    } catch (error) {
      if (destroyed || mine < applied) return view;
      applied = mine;
      failures += 1;
      failure = error;
      gone = error.status === 404;
    }
    notify();
    return view;
  }

  // Resolves with the view once an answer to a request made after this call arrived (the last view, if it failed).
  function refresh() {
    if (destroyed || gone) return Promise.resolve(view);
    if (inflight) {
      follow ||= inflight.then(() => { follow = null; return refresh(); });
      return follow;
    }
    inflight = ask().finally(() => {
      inflight = null;
      if (!follow) next();  // a request that follows plans what comes after it
    });
    return inflight;
  }

  const visibility = () => { if (!document.hidden && listeners.size && active) refresh(); else next(); };
  document.addEventListener("visibilitychange", visibility);

  return {
    get view() { return view; },
    get failure() { return failure; },
    get receivedAt() { return receivedAt; },
    get active() { return active; },
    // Called with each task detail the page fetched: a new stamp means the backend saw a change.
    touch(nextStamp, isActive) {
      const was = active;
      active = Boolean(isActive);
      if (!listeners.size) { stamp = nextStamp; return; }
      if (nextStamp !== stamp) { stamp = nextStamp; refresh(); } else if (was !== active && !inflight) next();
    },
    attach(listener) {
      const first = !listeners.size;
      listeners.add(listener);
      if (first && !inflight) refresh();
      else listener();
    },
    detach(listener) { listeners.delete(listener); if (!listeners.size) schedule(null); },
    // A fresh view for a decision (an action): whatever was shown may be out of date.
    fresh: () => refresh(),
    destroy() { destroyed = true; listeners.clear(); clearTimeout(timer); document.removeEventListener("visibilitychange", visibility); },
  };
}

// --- Shared reading of the view --------------------------------------------------------------------------------

const running = (view) => (view?.attempts?.items || []).filter((item) => item.lifecycle === "running").pop() || null;
const actionOf = (view, kind) => (view?.actions || []).find((action) => action.kind === kind) || null;

function mood(view, task) {
  if (view.task.status === "done") return "done";
  if (task?.runtime?.active) return "working";
  if (view.mode === "unavailable" || view.integrity.status === "error") return "error";
  if (view.blocker) return task?.runtime?.activity === "waiting_retry" ? "waiting" : "attention";
  return "idle";
}

function pauseTitle(kind) {
  return ERRORS[kind]?.title || (PAUSE_REASONS[kind] ? humanize(PAUSE_REASONS[kind]) : humanize(kind || "Paused"));
}

function headline(view, task) {
  const configured = view.configured;
  if (view.mode === "unavailable") {
    return "The execution record of this task cannot be used, so nothing about its agent calls or budgets is shown as if it were known.";
  }
  if (view.mode === "legacy") {
    return configured?.enabled
      ? "This project enables Adaptive Execution, but this task has no execution record yet: it is recorded from its next agent step. Until then nothing about it is adaptive."
      : "This task runs without Adaptive Execution: its agent calls are not recorded as attempts and have no budgets.";
  }
  if (view.task.status === "done") return `Completed. ${plural(view.attempts.total, "agent call")} recorded; the budgets show what they used.`;
  const call = running(view);
  if (call) {
    const how = call.continuation?.is_continuation ? `, an automatic continuation after ${call.continuation.after || "the previous call"}` : "";
    return `${agentName(call.provider)} is working as the ${call.role}: call ${call.id}${how}, iteration ${call.iteration}.`;
  }
  if (task?.runtime?.active) return "A run is active between agent calls: PatchRondo is preparing, testing or checking. The next call appears here when it starts.";
  if (view.blocker) {
    const resume = actionOf(view, "resume");
    return `Paused: ${pauseTitle(view.blocker.kind).toLowerCase()}. ${resume?.available ? "Resume is available." : "A Resume would not start an agent call now."}`;
  }
  return view.task.status === "ready" ? "Ready: no agent call has been made yet." : "Nothing is running.";
}

function stat(label, value, hint, tone, iconName, extra = null) {
  return h("div", { class: `vc-stat tone-${tone}` },
    h("div", { class: "stat-label" }, icon(iconName, "sm"), label),
    h("div", { class: "summary-value" }, value),
    hint ? h("div", { class: "stat-hint" }, hint) : null, extra);
}

function policyFacts(view) {
  const policy = view.policy;
  if (!policy) {
    const configured = view.configured;
    if (view.mode === "legacy" && configured?.enabled) {
      return [`Project: ${EXECUTION_PROFILES[configured.profile] || configured.profile || "?"}`, "Applies from the task's next step; nothing is bound yet", "neutral"];
    }
    return [view.mode === "unavailable" ? "Unknown" : "None", view.mode === "unavailable" ? "The record cannot be read" : "Calls are not recorded", "neutral"];
  }
  if (!policy.bound) return ["Not bound", "Recorded before tasks kept their own policy (schema 1)", "warn"];
  const continuation = view.continuation?.policy?.opted_in;
  const native = policy.native_resume === "off" ? null : "native resume requested (never used for real CLIs before validation)";
  // The task keeps what it was bound to; what the project says now is for tasks recorded afterwards.
  const configured = view.configured;
  const moved = configured?.readable && (!configured.enabled || configured.profile !== policy.profile)
    ? `bound to this task; the project now says ${configured.enabled ? EXECUTION_PROFILES[configured.profile] || configured.profile : "off"}, for tasks recorded afterwards` : null;
  return [EXECUTION_PROFILES[policy.profile] || policy.profile,
    [`adaptive ${policy.adaptive ? "on" : "off"}`, `automatic continuation ${continuation ? "on" : "off"}`, native, moved].filter(Boolean).join(" · "), "accent"];
}

function progressFacts(view) {
  const progress = view.progress;
  if (progress.state === "not_applicable") return ["Not tracked", view.mode === "adaptive_disabled" ? "The adaptive policy is off for this task" : "No adaptive policy", "neutral", "info"];
  if (progress.state === "unavailable") return ["Unknown", "The count cannot be shown: see the integrity problem", "danger", "alert"];
  if (progress.state === "no_window_recorded") return ["Not assessed yet", `No iteration assessed · ${progress.threshold ?? "?"} in a row without verified progress pause the task`, "neutral", "info"];
  const meta = pick(SIGNALS, progress.classification);
  const streak = progress.streak == null ? "count unknown" : `${progress.streak} of ${progress.threshold ?? "?"} without verified progress`;
  return [meta.label, `Latest iteration · ${streak}`, meta.tone, meta.icon];
}

function nextCallFacts(view) {
  const budgets = view.budgets;
  if (budgets.state === "not_applicable") return ["No budget", "Calls of this task are not budgeted", "neutral"];
  if (budgets.state === "unavailable") return ["Unknown", "The budgets cannot be read", "danger"];
  const next = budgets.next_call || {};
  if (!next.checked) return ["Not checked", "The task is not at an agent step", "neutral"];
  if (next.admitted) return ["Fits the budgets", "Every line has room for the next call's limits", "ok"];
  const refusal = next.refusal;
  return ["Refused", refusal ? `The ${BUDGET_SCOPES[refusal.scope] || refusal.scope} budget of ${(BUDGET_UNITS[refusal.unit] || refusal.unit).toLowerCase()} cannot take it` : "A budget cannot take it", "danger"];
}

function freshness(feed) {
  const failure = feed.failure;
  if (!feed.view) return null;
  if (failure) {
    const busyState = failure.status === 409;
    return callout({ tone: "warn", iconName: "refresh", title: busyState ? "PatchRondo is saving this task: showing the last state read" : "Not refreshed: showing the last state read",
      body: [busyState ? "Its state is being replaced right now; the page asks again in a moment." : `${failure.message} The page asks again, less and less often.`,
        h("div", { class: "faint" }, "This is about the page's connection to PatchRondo, not about the agents.")] });
  }
  return null;
}

// --- Overview --------------------------------------------------------------------------------------------------

function overviewCard(view, task) {
  const mode = pick(EXECUTION_MODES, view.mode);
  const policy = policyFacts(view);
  const progress = progressFacts(view);
  const next = nextCallFacts(view);
  const call = running(view);
  const roles = view.roles || {};
  const current = view.current || {};
  const tone = view.mode === "unavailable" || view.integrity.status === "error" ? "danger" : view.blocker ? "warn" : view.task.status === "done" ? "ok" : task?.runtime?.active ? "accent" : "neutral";
  const lastOf = (role) => {
    const last = roles[role]?.last_attempt;
    if (!last) return "no call yet";
    return `last call ${last.id}: ${pick(LIFECYCLE, last.lifecycle).label.toLowerCase()}${last.source === "history" ? " (from the history)" : ""}`;
  };
  const working = call
    ? stat("Working now", `${roleName(call.role)} · ${agentName(call.provider)}`, `Call ${call.id}, iteration ${call.iteration}${call.continuation?.is_continuation ? " · automatic continuation" : ""}`, "accent", "bolt")
    : stat("Working now", task?.runtime?.active ? "Between calls" : "Nobody", current.step ? `Step: ${phaseName(current.step.phase)} of iteration ${current.step.iteration}, ${plural(current.step.attempts, "call")}` : `Phase: ${phaseName(view.task.phase)}`, task?.runtime?.active ? "accent" : "neutral", "user");
  return h("section", { class: `card vc-overview ec-overview tone-${tone}`, "aria-labelledby": "ec-title" },
    h("div", { class: "vc-head" }, rondoFace(mood(view, task), "lg"),
      h("div", { class: "grow" },
        h("h2", { id: "ec-title" }, "Execution Center"),
        h("p", { class: "vc-headline" }, headline(view, task)),
        h("div", { class: "row wrap" },
          badge(mode.label, mode.tone, { iconName: mode.icon, tip: view.words?.modes?.[view.mode] || "" }),
          view.task.iteration != null ? h("span", { class: "chip" }, `Iteration ${view.task.iteration} · ${phaseName(view.task.phase)}`) : null,
          view.blocker ? badge(`Paused: ${pauseTitle(view.blocker.kind).toLowerCase()}`, view.blocker.source === "execution" || view.mode === "unavailable" ? "danger" : "warn", { dot: true }) : null,
          view.integrity.status !== "ok" ? badge(view.integrity.status === "error" ? "Integrity problem" : "Integrity warning", view.integrity.status === "error" ? "danger" : "warn", { iconName: "alert" }) : null))),
    h("div", { class: "grid c4 vc-stats" },
      working,
      stat("Policy", policy[0], policy[1], policy[2], "gauge"),
      stat("Progress", progress[0], progress[1], progress[2], progress[3]),
      stat("Next agent call", next[0], next[1], next[2], "shield")),
    view.mode === "legacy" ? null : h("div", { class: "ec-roles row wrap" },
      ["developer", "reviewer"].map((role) => h("span", { class: "chip ec-role" }, h("span", { class: "faint" }, roleName(role)),
        roles[role]?.provider ? agentChip(roles[role].provider) : "unknown",
        h("span", { class: "faint" }, lastOf(role)),
        current.role === role && (current.model || current.effort) ? h("span", { class: "faint", "data-tip": "As the step was frozen when it started" },
          [current.model, current.effort ? `effort ${current.effort}` : null].filter(Boolean).join(" · ")) : null))));
}

// --- Integrity ---------------------------------------------------------------------------------------------------

function integrityBlock(view) {
  const issues = view.integrity.issues || [];
  if (!issues.length && !view.record?.problem) return null;
  return h("div", { class: "stack ec-integrity" },
    issues.map((issue) => callout({ tone: issue.level === "error" ? "danger" : "warn", iconName: "alert",
      title: { ADAPTIVE_STATE_MISSING: "The count of iterations without progress is unknown", ADAPTIVE_WINDOWS_MISSING: "The count of iterations without progress is not trusted",
        ADAPTIVE_WINDOWS_CONTRADICTED: "The count of iterations without progress is not trusted", ADAPTIVE_WINDOW_DUPLICATED: "A progress window is recorded twice",
        ADAPTIVE_ITERATION_MISMATCH: "The adaptive record is of another iteration", ADAPTIVE_POLICY_MISMATCH: "The adaptive record does not match the execution policy",
        ADAPTIVE_START_INCONSISTENT: "The start of the current iteration's window is not on record",
        ADAPTIVE_RECORD_UNREADABLE: "The adaptive record cannot be read", EXECUTION_RECORD_UNREADABLE: "The execution record cannot be read",
        EXECUTION_RECORD_NEWER: "The execution record was written by a newer version", EXECUTION_RECORD_MISSING: "The execution record is missing",
        HISTORY_UNREADABLE: "The history cannot be read", ATTEMPT_END_NOT_IN_HISTORY: "Some earlier calls have no end on record" }[issue.code] || humanize(issue.code),
      body: [h("div", {}, issue.message),
        issue.code === "EXECUTION_RECORD_MISSING" && view.record?.evidence?.length
          ? h("div", { class: "muted" }, `Shown by: ${view.record.evidence.map((code) => RECORD_EVIDENCE[code] || humanize(code)).join("; ")}.`) : null,
        h("div", { class: "row wrap" }, h("span", { class: "chip mono" }, issue.code),
          issue.release_blocking ? badge("Release-blocking", "danger", { outline: true, tip: "A known limitation that must be fixed before Phase 2.5 is complete" }) : null),
        view.record?.problem && issue.code.startsWith("EXECUTION_RECORD") ? h("div", { class: "mono muted break" }, view.record.problem) : null] })));
}

// --- Blocker and recovery ------------------------------------------------------------------------------------------

function established(view) {
  const blocker = view.blocker;
  const facts = [], unknown = [];
  const refusal = blocker.budget || view.budgets?.exhausted?.refusal;
  if (refusal) {
    facts.push(`The ${BUDGET_SCOPES[refusal.scope] || refusal.scope} budget of ${(BUDGET_UNITS[refusal.unit] || refusal.unit).toLowerCase()}: ${amount(refusal.unit, refusal.used)} of ${amount(refusal.unit, refusal.limit)} used; the next call may use ${amount(refusal.unit, refusal.requested)}.`);
    if (refusal.unknown) unknown.push(`${plural(refusal.unknown, "call")} of this budget reported no usage in this unit and ${refusal.unknown === 1 ? "was" : "were"} charged the most allowed.`);
    facts.push("Nothing was started, and nothing raised the budget.");
  }
  const finding = blocker.reconciliation?.finding;
  if (finding && RECONCILIATION[finding]) (finding === "active" || finding === "uncertain" || finding === "corrupt" ? unknown : facts).push(`${blocker.attempt ? `Call ${blocker.attempt}: ` : ""}${RECONCILIATION[finding]}`);
  if (blocker.kind === "attempt_uncertain" && blocker.attempt) facts.push(`No other agent call starts while call ${blocker.attempt} may still run.`);
  const ruling = blocker.adaptive;
  if (ruling) {
    if (ruling.streak != null && ruling.threshold != null) facts.push(`${plural(ruling.streak, "iteration")} in a row verified without verified progress; the task pauses at ${ruling.threshold}.`);
    if (ruling.references?.length) facts.push(`Records: ${ruling.references.join(", ")}.`);
    if (ruling.windows?.length) facts.push(`Iterations: ${ruling.windows.join(", ")}.`);
  }
  const attempt = (view.attempts?.items || []).find((item) => item.id === blocker.attempt) || null;
  if (attempt?.effects_unknown) unknown.push(`What call ${attempt.id} did to the files is not known.`);
  if (["no_progress", "regression"].includes(blocker.kind)) unknown.push("This is no verdict on the code and no result of a criterion.");
  if (ADAPTIVE_INTEGRITY.has(blocker.kind)) {
    facts.push("No agent was called, nothing was counted and nothing replaced the saved records.");
    if (blocker.integrity?.iterations?.length) facts.push(`Iterations concerned: ${blocker.integrity.iterations.join(", ")}.`);
    unknown.push("The count of iterations without verified progress: unknown, not zero.");
  }
  if (blocker.kind === "execution_record_missing") {
    // Step 15B.1: what the engine found, as the pause saved it; the backend decided, the page only words it.
    const shown = (blocker.integrity?.evidence || view.record?.evidence || []).map((code) => RECORD_EVIDENCE[code]).filter(Boolean);
    if (shown.length) facts.push(`Shown by: ${shown.join("; ")}.`);
    if (blocker.integrity?.attempts?.length) facts.push(`Calls on record in the history: ${blocker.integrity.attempts.join(", ")}.`);
    facts.push("No agent was called, no new execution record or budget was opened, and the task is not run as one that was never recorded.");
    unknown.push("The budget the task used and the policy it was bound to: unknown, not zero and not available again.");
  }
  return { facts, unknown };
}

function blockerCard(view, task) {
  const blocker = view.blocker;
  if (!blocker) return null;
  const resume = actionOf(view, "resume");
  const { facts, unknown } = established(view);
  const engine = blocker.message_from === "engine";
  const help = ERRORS[blocker.kind]?.help;
  const tone = blocker.source === "execution" || ["regression"].includes(blocker.kind) ? "danger" : "warn";
  const details = [
    ["Pause code", blocker.kind], ["Source", blocker.source], blocker.provider ? ["Provider", agentName(blocker.provider)] : null,
    blocker.at ? ["Saved", fullDate(blocker.at)] : null, blocker.attempt ? ["Call", blocker.attempt] : null,
    blocker.budget ? ["Refusal", `${blocker.budget.scope}.${blocker.budget.unit}: limit ${blocker.budget.limit}, used ${blocker.budget.used}, unknown ${blocker.budget.unknown}, requested ${blocker.budget.requested}`] : null,
    blocker.reconciliation ? ["Reconciliation", [blocker.reconciliation.finding, ...(blocker.reconciliation.evidence || [])].filter(Boolean).join(" · ")] : null,
    blocker.adaptive ? ["Adaptive ruling", [blocker.adaptive.course, blocker.adaptive.reason, blocker.adaptive.cause].filter(Boolean).join(" · ")] : null,
    blocker.integrity ? ["Integrity", [blocker.integrity.code, ...(blocker.integrity.evidence || [])].filter(Boolean).join(" · ")] : null,
    blocker.retry_at ? ["Provider reset", fullDate(blocker.retry_at)] : null,
  ].filter(Boolean);
  return h("section", { class: `card ec-blocker tone-${tone}`, "aria-labelledby": "ec-blocker" },
    h("div", { class: "card-head" }, h("h2", { id: "ec-blocker" }, pauseTitle(blocker.kind)), badge("Paused", tone, { dot: true })),
    h("div", { class: "card-body stack" },
      help ? h("p", {}, help) : null,
      facts.length ? h("div", {}, h("div", { class: "field-label" }, "What PatchRondo established"), h("ul", { class: "ec-list" }, facts.map((text) => h("li", {}, text)))) : null,
      unknown.length ? h("div", {}, h("div", { class: "field-label" }, "What remains unknown"), h("ul", { class: "ec-list" }, unknown.map((text) => h("li", {}, text)))) : null,
      blocker.adaptive?.recommendation ? h("p", { class: "muted" }, blocker.adaptive.recommendation) : null,
      h("div", { class: `ec-resume tone-${resume?.available ? (view.integrity.status === "error" ? "warn" : "ok") : "neutral"}` }, icon(resume?.available ? "play" : "pause", "sm"),
        h("span", {}, resume?.available
          ? view.integrity.status === "error" ? "Resume is possible, but read the integrity problem above first: the backend would start an agent call with what it can read."
            : "Resume is available: it starts the next agent call, which uses your plan's quota."
          : `Resume would not start an agent call now${resume?.why ? `: ${resume.why}` : ""}.`)),
      blocker.message ? h("details", { class: "technical", open: !help },
        h("summary", {}, engine ? "The message PatchRondo saved" : "What the provider printed (excerpt)"),
        h("pre", { class: "error-message" }, blocker.message)) : null,
      h("details", { class: "technical" }, h("summary", {}, "Technical details"),
        h("dl", { class: "kv tight" }, details.flatMap(([label, value]) => [h("dt", {}, label), h("dd", { class: "mono break" }, value)])))));
}

// --- Actions -------------------------------------------------------------------------------------------------------

// A requested stop (Step 15B.2): a simple sentence first, the status and reason codes only in the details.
function stopStatus(shown) {
  const known = STOP_STATUSES[shown.status];
  return h("div", { class: `vc-action ec-stop tone-${known.tone}`, "data-stop": shown.status, role: "status" },
    h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, known.label),
      h("div", { class: "muted" }, shown.message || STOP_CODES[shown.code] || ""),
      h("details", { class: "technical" }, h("summary", {}, "Technical details"),
        h("div", { class: "faint" }, `${STOP_CODES[shown.code] || humanize(shown.code || "unknown")} (`, h("code", {}, shown.status), " · ",
          h("code", {}, shown.code || "unknown"), ")"))),
    badge(known.label, known.tone, { iconName: shown.status === "STOPPED" ? "check" : shown.status === "STOP_REQUESTED" ? "stop" : "alert" }));
}

function actionsCard(view, task, ctx) {
  const rows = [];
  const unavailable = [];
  const integrity = view.integrity.status === "error";
  for (const action of view.actions || []) {
    if (action.kind === "resume") {
      if (!action.available) {
        if (view.task.status !== "done") unavailable.push([action.label, action.why]);
        continue;
      }
      const control = button(`${action.label}…`, { variant: integrity ? "" : "primary", iconName: "play", attrs: { "data-action": "resume" },
        onClick: () => ctx.resume(control) });
      rows.push(h("div", { class: `vc-action${integrity ? "" : " main"}` },
        h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, action.label),
          h("div", { class: "muted" }, "Opens the usual confirmation. The task is checked again first; the backend checks once more when you confirm."),
          h("div", { class: "row wrap vc-action-meta" }, badge("Calls the agents · uses plan quota", "warn", { iconName: "bolt" }),
            integrity ? badge("Integrity problem: read it first", "danger", { iconName: "alert" }) : null)), control));
    } else if (action.kind === "stop") {
      // Step 15B.2: where a requested stop stands, as the backend says it; the code only in the details.
      const shown = action.stop_status;
      if (shown && STOP_STATUSES[shown.status]) rows.push(stopStatus(shown));
      if (!task?.runtime?.active) continue;
      if (action.available) {
        const control = button("Stop the run…", { iconName: "stop", attrs: { "data-action": "stop" }, onClick: () => ctx.stop(control) });
        rows.push(h("div", { class: "vc-action" }, h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, "Stop the run"),
          h("div", { class: "muted" }, action.stop_via === "control"
            ? "The run ends its current call and everything it started, then pauses at its last checkpoint; no other call starts."
            : "Interrupts the run like Ctrl+C in its terminal; the task pauses at its last checkpoint.")), control));
      } else if (shown?.status === "STOP_REQUESTED") {
        continue;  // the stop's own row says it
      } else if (action.stop_via === "control") {
        rows.push(h("div", { class: "vc-action ec-no-stop" }, h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, "Stop the run: not available here"),
          h("div", { class: "muted" }, `${action.why || "The backend offers no stop for this run"}.`),
          action.stop_code ? h("details", { class: "technical" }, h("summary", {}, "Technical details"),
            h("div", { class: "faint" }, `${STOP_CODES[action.stop_code] || humanize(action.stop_code)} (`, h("code", {}, action.stop_code), ")")) : null)));
      } else {
        // Shown, not hidden: while a run works, why it cannot be stopped from here is what a person looks for.
        rows.push(h("div", { class: "vc-action ec-no-stop" }, h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, "Stop the run: not available here"),
          h("div", { class: "muted" }, state.about?.platform?.stop_supported === false
            ? "On native Windows an interrupt cannot be delivered safely to a run started in the background. Press Ctrl+C in the run's terminal, or let it reach its next pause."
            : `${action.why || "The backend offers no stop for this run"}.`))));
      }
    } else if (action.kind === "diagnose_attempt") {
      rows.push(h("div", { class: "vc-action" }, h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, action.label),
        h("div", { class: "muted" }, "In a terminal: prints what PatchRondo can show about the call. It reads only."),
        h("div", { class: "row wrap vc-action-meta" }, h("span", { class: "chip mono break" }, action.command), badge("No agent is called", "neutral", { iconName: "check" }))),
      copyButton(action.command, "Copy command")));
    } else if (action.kind === "release_attempt") {
      if (action.available_from_cli) {
        rows.push(h("div", { class: "vc-action" }, h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, `${action.label} from a terminal`),
          h("div", { class: "muted" }, "Only after you checked that no process of this call is left. Releasing is your statement: PatchRondo cannot verify it, and what the call did stays unknown. The dashboard has no button for it."),
          h("div", { class: "row wrap vc-action-meta" }, h("span", { class: "chip mono break" }, action.command))),
        copyButton(action.command, "Copy command")));
      } else unavailable.push([action.label, action.why]);
    } else if (action.kind === "open_verification") {
      if (action.available) rows.push(h("div", { class: "vc-action" }, h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, action.label),
        h("div", { class: "muted" }, "Completion is decided there, by the acceptance gate, never here.")),
      button("Open", { iconName: "shield", href: href("tasks", task.project, task.id, "verification") })));
    } else if (action.kind === "view_logs") {
      if (action.available) rows.push(h("div", { class: "vc-action" }, h("div", { class: "grow" }, h("div", { class: "vc-action-label" }, action.label),
        h("div", { class: "muted" }, "Each call's transcript and output; the timeline below links to them.")),
      button("Open", { iconName: "terminal", href: href("tasks", task.project, task.id, "logs") })));
    } else if (!action.available) {
      unavailable.push([action.label, action.why]);
    }
  }
  return h("section", { class: "card ec-actions", "aria-labelledby": "ec-actions" },
    h("div", { class: "card-head" }, h("h2", { id: "ec-actions" }, "What you can do")),
    h("div", { class: "card-body stack" },
      rows.length ? rows : h("p", { class: "muted" }, "Nothing to do here right now."),
      unavailable.length ? h("details", { class: "technical ec-unavailable" }, h("summary", {}, `Not available here (${unavailable.length})`),
        h("ul", { class: "ec-list" }, unavailable.map(([label, why]) => h("li", {}, h("strong", {}, label), why ? ` — ${why}.`.replace("..", ".") : "")))) : null,
      view.mode !== "legacy" ? h("p", { class: "faint" }, "Budgets and the execution policy are frozen with the task. A change in ",
        h("a", { class: "link", href: href("settings", task.project, "execution") }, "the project's execution settings"), " applies to tasks recorded afterwards, never to this one.") : null));
}

// --- Budgets -------------------------------------------------------------------------------------------------------

function meter(line) {
  const fill = h("span", {});
  const share = line.limit ? Math.min(1, line.charged / line.limit) : 0;
  fill.style.width = `${Math.round(share * 100)}%`;
  // What was used is drawn in the accent color while there is room; amber or red once a line cannot take a call.
  const tone = line.state === "available" ? "accent" : pick(BUDGET_STATES, line.state).tone;
  return h("div", { class: `ec-meter tone-${tone}`, role: "progressbar", "aria-valuemin": "0", "aria-valuemax": String(line.limit),
    "aria-valuenow": String(Math.min(line.charged, line.limit)), "aria-label": BUDGET_UNITS[line.unit] || line.unit,
    "aria-valuetext": `${amount(line.unit, line.charged)} of ${amount(line.unit, line.limit)} charged, ${amount(line.unit, line.remaining)} left` }, fill);
}

function budgetLine(line) {
  const meta = pick(BUDGET_STATES, line.state);
  const unit = BUDGET_UNITS[line.unit] || humanize(line.unit);
  return h("div", { class: "ec-line", "data-unit": line.unit },
    h("div", { class: "ec-line-head" }, h("span", { class: "ec-line-unit" }, unit), badge(meta.label, meta.tone, { dot: true })),
    line.limit == null ? h("div", { class: "muted" }, `${amount(line.unit, line.charged)} charged · no limit in this unit`)
      : [meter(line), h("div", { class: "ec-line-text num" }, `${amount(line.unit, line.charged)} of ${amount(line.unit, line.limit)} charged · `,
        h("strong", {}, `${amount(line.unit, line.remaining)} left`))],
    line.unknown_charges ? h("div", { class: "faint" }, `${plural(line.unknown_charges, "call")} reported no usage in this unit: charged the most allowed, and nothing more is admitted.`) : null,
    line.refuses_next_call ? h("div", { class: "ec-line-refusal" }, icon("alert", "sm"), "The next call needs more than this line has left.") : null);
}

function observedBlock(usage, label) {
  if (!usage) return null;
  const row = (name, item) => {
    if (!item) return null;
    const total = item.calls_observed + item.calls_unknown + item.calls_not_applicable;
    if (!total) return null;
    if (!item.calls_observed && item.calls_not_applicable === total) return h("li", {}, `${name}: not applicable${name === "Claude turns" ? " (Codex calls)" : ""}`);
    const parts = item.calls_observed ? [`${item.observed.toLocaleString()} over ${plural(item.calls_observed, "call")}`]
      : [`not reported by ${item.calls_unknown === 1 ? "the call" : `the ${item.calls_unknown} calls`}: unknown, not zero`];
    if (item.calls_observed && item.calls_unknown) parts.push(`${plural(item.calls_unknown, "call")} without a report`);
    if (item.calls_not_applicable) parts.push(`${item.calls_not_applicable} not applicable`);
    return h("li", {}, `${name}: ${parts.join(" · ")}`);
  };
  const seconds = usage.seconds;
  if (!seconds?.calls_measured && !seconds?.calls_unmeasured) return null;  // no call yet: nothing was observed, nothing to say
  return h("div", { class: "ec-observed" }, h("div", { class: "field-label" }, label),
    h("ul", { class: "ec-list" }, row("Claude turns", usage.claude_turns), row("Tokens", usage.tokens),
      seconds && (seconds.calls_measured || seconds.calls_unmeasured) ? h("li", {}, `Time measured: ${seconds.elapsed == null ? "unknown" : duration(seconds.elapsed)}${seconds.calls_measured ? ` over ${plural(seconds.calls_measured, "call")}` : ""}${seconds.calls_unmeasured ? ` · ${seconds.calls_unmeasured} not measured` : ""}`) : null));
}

function budgetsCard(view) {
  const budgets = view.budgets;
  if (budgets.state === "not_applicable") return null;
  if (budgets.state === "unavailable") {
    return h("section", { class: "card ec-budgets", "aria-labelledby": "ec-budgets" },
      h("div", { class: "card-head" }, h("h2", { id: "ec-budgets" }, "Budgets")),
      h("div", { class: "card-body stack" }, callout({ tone: "danger", iconName: "alert", title: "The budgets cannot be shown", body: budgets.reason || "The execution record cannot be read." }),
        observedBlock(budgets.usage?.task, "Usage the history reports (not charges)")));
  }
  const step = budgets.step;
  const codex = step && step.provider === "codex";
  const column = (title, hint, lines, usage, scope) => h("div", { class: "ec-budget", "data-scope": scope },
    h("h3", {}, title), h("div", { class: "faint" }, hint),
    lines.map(budgetLine),
    scope === "phase" && codex ? h("div", { class: "ec-line muted", "data-unit": "claude_turns" }, "Claude turns: not applicable to Codex, which is budgeted by calls and time.") : null,
    observedBlock(usage, "Observed usage (reported by the CLI, apart from charges)"));
  const next = budgets.next_call || {};
  const refusal = next.refusal;
  return h("section", { class: "card ec-budgets", "aria-labelledby": "ec-budgets" },
    h("div", { class: "card-head" }, h("h2", { id: "ec-budgets" }, "Budgets"),
      next.checked ? badge(next.admitted ? "Next call fits" : "Next call refused", next.admitted ? "ok" : "danger", { dot: true }) : null),
    h("div", { class: "card-body stack" },
      next.checked && !next.admitted && refusal ? h("p", {}, `The next call is refused by the ${BUDGET_SCOPES[refusal.scope] || refusal.scope}'s budget of ${(BUDGET_UNITS[refusal.unit] || refusal.unit).toLowerCase()}: ${amount(refusal.unit, Math.max(0, refusal.limit - refusal.used))} left of ${amount(refusal.unit, refusal.limit)}, and the call may use ${amount(refusal.unit, refusal.requested)}.`) : null,
      h("div", { class: "grid c2 ec-budget-grid" },
        step ? column(`This step · ${roleName(step.role)} · ${agentName(step.provider)}`, `${phaseName(step.phase)} of iteration ${step.iteration}`, step.lines, budgets.usage?.step, "phase")
          : h("div", { class: "ec-budget", "data-scope": "phase" }, h("h3", {}, "This step"), h("p", { class: "muted" }, "No step is on record yet.")),
        column("This task", budgets.usage?.task_attempts_from_history ? `Every recorded call; ${plural(budgets.usage.task_attempts_from_history, "earlier call")} known from the history` : "Every recorded call",
          budgets.task?.lines || [], budgets.usage?.task, "task")),
      h("p", { class: "faint" }, "Each line keeps its own unit; they are never added together. Charges are conservative: a call whose usage is unknown is charged the most it was allowed. Tokens are observed only, never limited.")));
}

// --- Progress ------------------------------------------------------------------------------------------------------

function windowRow(item, words) {
  const meta = pick(SIGNALS, item.classification);
  const cause = item.counted ? null : WINDOW_CAUSES[item.cause] || words?.causes?.[item.cause] || humanize(item.cause || "unknown");
  return h("li", { class: "ec-window" }, badge(meta.label, meta.tone, { dot: true }),
    h("div", { class: "grow" }, h("div", {}, `Iteration ${item.iteration}`, item.regression ? " · a regression" : "", item.files_changed ? " · files changed" : ""),
      h("div", { class: "faint" }, item.counted ? `Counted · ${item.streak} in a row without verified progress after it` : `Not counted: ${cause}`,
        item.progress_records?.length ? ` · progress: ${item.progress_records.join(", ")}` : "",
        item.regression_records?.length ? ` · regression: ${item.regression_records.join(", ")}` : "")));
}

function progressCard(view, task) {
  const progress = view.progress;
  if (view.mode === "legacy" && progress.state === "not_applicable") return null;
  const meta = progress.classification ? pick(SIGNALS, progress.classification) : null;
  const windows = [...(progress.windows || [])].reverse();
  const decision = progress.last_decision;
  const streakKnown = progress.streak != null && progress.threshold != null;
  const fill = h("span", {});
  if (streakKnown) fill.style.width = `${Math.round(100 * Math.min(1, progress.streak / Math.max(1, progress.threshold)))}%`;
  let body;
  if (progress.state === "not_applicable") {
    body = [h("p", { class: "muted" }, view.mode === "adaptive_disabled" ? "The adaptive policy is off for this task: iterations are not counted, and nothing pauses it for a lack of progress." : "Not tracked for this task.")];
  } else if (progress.state === "unavailable") {
    body = [callout({ tone: "danger", iconName: "alert", title: "No count can be shown",
      body: [progress.problem || "The adaptive record is missing or does not hold the iterations the history recorded.", h("div", {}, "The count is unknown, not zero.")] })];
  } else {
    body = [
      meta ? h("div", { class: "row wrap" }, badge(meta.label, meta.tone, { iconName: meta.icon }), h("span", { class: "muted" }, meta.help))
        : h("p", { class: "muted" }, "No iteration has been assessed yet."),
      h("div", { class: "ec-streak" },
        h("div", { class: "ec-line-head" }, h("span", { class: "ec-line-unit" }, "Iterations in a row without verified progress"),
          h("strong", { class: "num" }, streakKnown ? `${progress.streak} of ${progress.threshold}` : "unknown")),
        streakKnown ? h("div", { class: `ec-meter tone-${progress.streak >= progress.threshold ? "danger" : progress.streak ? "warn" : "ok"}`, role: "progressbar",
          "aria-valuemin": "0", "aria-valuemax": String(progress.threshold), "aria-valuenow": String(Math.min(progress.streak, progress.threshold)),
          "aria-label": "Iterations in a row without verified progress", "aria-valuetext": `${progress.streak} of ${progress.threshold}` }, fill) : null,
        h("div", { class: "faint" }, "At the threshold the task pauses between two iterations. Verified progress starts the count again; an iteration that could not be judged neither counts nor resets it.")),
      progress.last_verified_progress ? h("div", { class: "muted" }, `Last verified progress: iteration ${progress.last_verified_progress.iteration}`,
        progress.last_verified_progress.records?.length ? ` (${progress.last_verified_progress.records.join(", ")})` : "") : null,
      progress.window_under_way ? h("div", { class: "muted" }, `Iteration ${progress.window_under_way.iteration} is under way: ${plural(progress.window_under_way.calls_kept, "developer call")} kept for its assessment.`) : null,
      windows.length ? h("ul", { class: "ec-windows" }, windows.slice(0, WINDOWS_SHOWN).map((item) => windowRow(item, view.words))) : null,
      windows.length > WINDOWS_SHOWN ? h("details", { class: "technical" }, h("summary", {}, `${windows.length - WINDOWS_SHOWN} earlier iterations`),
        h("ul", { class: "ec-windows" }, windows.slice(WINDOWS_SHOWN).map((item) => windowRow(item, view.words)))) : null,
    ];
  }
  const stale = progress.stale_evidence?.checks || [];
  return h("section", { class: "card ec-progress", "aria-labelledby": "ec-progress" },
    h("div", { class: "card-head" }, h("h2", { id: "ec-progress" }, "Progress"),
      progress.threshold != null ? h("span", { class: "muted" }, `pauses at ${progress.threshold}`) : null),
    h("div", { class: "card-body stack" }, body,
      decision ? h("div", { class: "ec-decision" }, h("div", { class: "field-label" }, "Last decision of the adaptive policy"),
        h("div", {}, COURSES[decision.course] || humanize(decision.course), decision.iteration != null ? ` · iteration ${decision.iteration}` : "",
          decision.at ? h("span", { class: "faint", "data-tip": fullDate(decision.at) }, ` · ${ago(decision.at)}`) : null),
        decision.recommendation ? h("div", { class: "muted" }, decision.recommendation) : null,
        h("div", { class: "row wrap" }, h("span", { class: "chip mono" }, decision.course), h("span", { class: "chip mono" }, decision.reason))) : null,
      stale.length ? h("div", { class: "muted" }, `Evidence of ${plural(stale.length, "check")} no longer counts (${stale.map((item) => item.check).join(", ")}): `,
        h("a", { class: "link", href: href("tasks", task.project, task.id, "verification") }, "see the Verification Center")) : null,
      h("p", { class: "faint" }, "Progress is what records that count show about the task; budgets are what its calls used. Changed files are activity, never proof that criteria are met, and a review asking for changes is the workflow working, not a failed call.")));
}

// --- Timeline of agent calls -----------------------------------------------------------------------------------------

function kindOf(item, decisions) {
  if (item.purpose === "test_draft") return ["Request for tests", "flask"];
  const continuation = item.continuation || {};
  if (continuation.is_continuation) {
    const after = continuation.after ? ` after ${continuation.after}` : "";
    const resumed = decisions.get(item.id)?.resumed ? " · carried out at a later Resume" : "";
    if (continuation.mode === "native_resume") return [`Automatic continuation${after} · native resume of the same session${resumed}`, "repeat"];
    return [`Automatic continuation${after} · checkpoint resume with a brief${resumed}`, "repeat"];
  }
  if (item.ordinal > 1) return ["New call of the step, after a pause (a Resume or a quota retry)", "play"];
  if (item.ordinal === 1) return ["First call of the step", "play"];
  return ["Agent call", "play"];
}

const BASIS = { call: "one call", not_started: "nothing started", observed: "as reported", turn_limit: "its turn limit: usage unknown",
  elapsed: "time measured", timeout: "its timeout: no end recorded" };

function attemptRow(item, view, task, decisions, ctx) {
  const life = pick(LIFECYCLE, item.lifecycle);
  const [kind, kindIcon] = kindOf(item, decisions);
  const outcome = item.outcome ? CALL_OUTCOMES[item.outcome] : null;
  const process = pick(PROCESS_STATES, item.process);
  const history = item.source === "history";
  const turns = item.usage?.claude_turns, tokens = item.usage?.tokens;
  const usage = [turns?.availability === "observed" ? `${turns.value} turns` : turns?.availability === "unknown" ? "turns unknown" : null,
    tokens?.availability === "observed" ? `${tokens.value.toLocaleString()} tokens` : tokens?.availability === "unknown" ? "tokens unknown" : null].filter(Boolean).join(" · ");
  const time = item.lifecycle === "running" && item.started_at ? `running since ${clock(item.started_at)}` : item.elapsed_seconds != null ? duration(item.elapsed_seconds) : "";
  const warnings = [];
  if (item.process === "unresolved") warnings.push(["danger", "What it started may still run"]);
  else if (item.effects_unknown && item.lifecycle !== "running") warnings.push(["warn", "What it did is unknown"]);
  const native = item.continuation?.native_resume;
  const charges = item.charges ? Object.entries(item.charges).map(([unit, charge]) => `${amount(unit, charge.amount)} ${unit === "provider_calls" ? (charge.amount === 1 ? "call" : "calls") : unit === "claude_turns" ? "turns" : ""} (${BASIS[charge.basis] || charge.basis})`.replace("  ", " ")) : null;
  const facts = [
    ["Role", `${roleName(item.role)} · ${agentName(item.provider)}`],
    ["Kind", kind],
    ["Outcome", outcome ? `${humanize(outcome[0])}${item.failure_kind ? ` (${item.failure_kind})` : ""}` : item.lifecycle === "running" ? "Not ended yet" : "No outcome on record"],
    ["Process", `${process.label}${TERMINATIONS[item.termination] ? ` · ${TERMINATIONS[item.termination]}` : ""}`],
    item.started_at ? ["Started", fullDate(item.started_at)] : null,
    item.ended_at ? ["Ended", fullDate(item.ended_at)] : null,
    item.elapsed_seconds != null ? ["Duration", duration(item.elapsed_seconds)] : null,
    ["Limits", [item.limits?.claude_turns != null ? `${item.limits.claude_turns} turns` : item.provider === "codex" ? "no Claude turns (Codex)" : null,
      item.limits?.seconds != null ? `timeout ${duration(item.limits.seconds)}` : null].filter(Boolean).join(" · ") || "Not on record"],
    ["Usage reported", usage || (history ? "Not in the history" : "None reported")],
    ["Charged", charges ? charges.join(" · ") : "No charges known: earlier steps keep theirs in the task's budget"],
    item.files ? ["Files", { changed: "Changed (activity, not verified progress)", unchanged: "Left unchanged", not_measured: "Effect not measured" }[item.files] || item.files] : null,
    native ? ["Native resume", native.selected === "native_resume" ? `Used (CLI help: ${native.capability})` : `Not used: ${RESUME_REASONS[native.fallback_reason] || humanize(native.fallback_reason || "unknown")} · checkpoint resume instead`] : null,
    item.session_kept != null ? ["Session", item.session_kept ? "Kept privately for a resume; never shown" : "None kept"] : null,
  ].filter(Boolean);
  const details = h("details", { class: `ec-attempt tone-${life.tone}${history ? " history" : ""}`, "data-attempt": item.id },
    h("summary", { tabindex: "0" },
      h("span", { class: "chip mono" }, item.id),
      h("span", { class: "ec-attempt-who" }, item.provider ? agentChip(item.provider) : h("span", { class: "faint" }, "?"), h("span", { class: "faint" }, roleName(item.role))),
      h("span", { class: "ec-attempt-main" },
        h("span", { class: "ec-attempt-kind" }, icon(kindIcon, "sm"), kind),
        h("span", { class: "row wrap ec-attempt-meta" }, badge(life.label, life.tone, { dot: true, live: item.lifecycle === "running" }),
          outcome && item.lifecycle !== "answer_received" ? h("span", { class: "faint" }, outcome[0]) : null,
          time ? h("span", { class: "faint num" }, time) : null, usage ? h("span", { class: "faint num" }, usage) : null,
          warnings.map(([tone, text]) => badge(text, tone, { iconName: "alert" })),
          history ? badge("From the history · limited details", "neutral", { outline: true, tip: "Earlier steps leave the execution record: this call is shown from the workflow history, without charges or file changes." }) : null)),
      icon("chevronDown", "ec-chevron")),
    h("div", { class: "ec-attempt-body" },
      h("dl", { class: "kv tight" }, facts.flatMap(([label, value]) => [h("dt", {}, label), h("dd", {}, value)])),
      item.logs?.length ? h("div", { class: "row wrap" }, h("span", { class: "field-label" }, "Logs"),
        item.logs.map((log) => button(log.label || log.id.split("/").pop(), { size: "sm", variant: "ghost", iconName: "terminal",
          attrs: { "aria-label": `Open log ${log.label || log.id} of ${item.id}` }, onClick: () => ctx.openLog(log.id) }))) : history ? null : h("div", { class: "faint" }, "No log of this call is listed.")));
  return details;
}

function timelineCard(ctx) {
  const list = h("div", { class: "ec-attempts" });
  const head = h("div", { class: "card-head" });
  const status = h("div", { class: "muted ec-timeline-status" });
  const decided = h("div", {});
  const earlierButton = button("Show earlier calls", { size: "sm", iconName: "up", attrs: { "data-action": "earlier" }, onClick: () => loadEarlier() });
  const el = h("section", { class: "card ec-timeline", "aria-labelledby": "ec-timeline" }, head,
    h("div", { class: "card-body stack" }, status, decided, earlierButton, list));
  const opened = new Set();
  const earlier = new Map();      // attempts of earlier pages, by ID
  let order = storedOrder(), view = null, task = null, loadedFrom = null, loading = false, known = 0, turn = 0, drawn = "";

  list.addEventListener("toggle", (event) => {
    const item = event.target.closest?.(".ec-attempt");
    if (!item) return;
    if (item.open) opened.add(item.dataset.attempt); else opened.delete(item.dataset.attempt);
  }, true);

  function all() {
    const shown = new Map(earlier);
    for (const item of view.attempts.items) shown.set(item.id, item);  // the view's own items are the newest reading
    return [...shown.values()].sort((a, b) => a.number - b.number);
  }

  async function loadEarlier() {
    if (loading || !view) return;
    const total = view.attempts.total;
    const from = loadedFrom ?? total - view.attempts.items.length;
    if (from <= 0) return;
    loading = true;
    const mine = ++turn;
    const offset = Math.max(0, from - PAGE);
    await busy(earlierButton, async () => {
      try {
        const page = await api.get(`/api/projects/${task.project}/tasks/${task.id}/execution/attempts?offset=${offset}&limit=${from - offset}`);
        if (mine !== turn) return;
        for (const item of page.items) if (!earlier.has(item.id)) earlier.set(item.id, item);
        loadedFrom = offset;
      } catch (error) {
        if (mine === turn) toastError(error, "Earlier calls could not be loaded: ");
      } finally { loading = false; }
    });
    render();
  }

  function render() {
    if (!view) return;
    // Nothing to draw again while the view, the pages read, the order and the roles are as they were.
    const key = JSON.stringify([view.revision, earlier.size, order, task?.developer, task?.reviewer]);
    if (key === drawn) return;
    drawn = key;
    const total = view.attempts.total;
    if (total < known) { earlier.clear(); loadedFrom = null; turn++; drawn = ""; }   // a replaced state: pages read before no longer apply
    known = total;
    const items = all();
    const decisions = new Map((view.continuation?.history || []).filter((entry) => entry.attempt).map((entry) => [entry.attempt, entry]));
    const fromHistory = view.attempts.from_history;
    memo(head, [total, items.length, order, fromHistory], () => [
      h("h2", { id: "ec-timeline" }, "Agent calls"),
      total ? button(order === "newest" ? "Newest first" : "Oldest first", { size: "sm", variant: "ghost", iconName: order === "newest" ? "up" : "down",
        tip: "Change the order", attrs: { "data-action": "order" }, onClick: () => { order = order === "newest" ? "oldest" : "newest"; try { localStorage.setItem(ORDER_KEY, order); } catch { /* kept for this page */ } render(); } }) : null]);
    status.textContent = total ? `${plural(total, "call")} recorded · showing ${items.length}${fromHistory ? ` · ${fromHistory} known from the history, with limited details` : ""}` : "";
    // Why the workflow went on, or did not, after the last call that could have been followed.
    const last = view.continuation?.last;
    memo(decided, [last, view.continuation?.policy], () => {
      if (!last) return view.continuation?.policy ? h("div", { class: "faint" }, view.continuation.policy.opted_in
        ? "Automatic continuation is on for this task: a developer's call that reached its turn limit may be followed by further calls while its budgets admit them and the files change, and a review that could not be read by one new review."
        : "Automatic continuation is off for this task: a call that reaches its turn limit, or a review that cannot be read, pauses it.") : null;
      if (last.event === "continuation_started") {
        return h("div", { class: "ec-decision-line" }, icon("repeat", "sm"), `Last automatic decision: call ${last.attempt || "?"} started as a continuation of ${last.after || "the previous call"}`,
          last.resumed ? ", carried out at a later Resume" : "", ".");
      }
      return h("div", { class: "ec-decision-line" }, icon("pause", "sm"), `Last automatic decision: not continued after ${last.after || "the previous call"} — `,
        NOT_CONTINUED[last.reason] || last.words || humanize(last.reason || "no reason recorded"), ".");
    });
    earlierButton.hidden = items.length >= total;
    earlierButton.lastChild.textContent = `Show earlier calls (${total - items.length} more)`;
    if (!total) {
      sync(list, [{ key: "empty", sig: view.mode, render: () => h("p", { class: "muted" }, view.mode === "legacy"
        ? "Calls of this task are not recorded as attempts." : "No agent call has been recorded yet. Each call appears here when it starts.") }]);
      return;
    }
    const ordered = order === "newest" ? [...items].reverse() : items;
    const rows = [];
    let iteration;
    for (const item of ordered) {
      if (item.iteration !== iteration) {
        iteration = item.iteration;
        rows.push({ key: `i-${iteration}-${item.id}`, sig: String(iteration), render: () => h("div", { class: "ec-iteration" }, iteration == null ? "Iteration unknown" : `Iteration ${iteration}`) });
      }
      rows.push({ key: item.id, sig: [item, task.developer, task.reviewer, decisions.get(item.id)?.resumed], render: () => attemptRow(item, view, task, decisions, ctx) });
    }
    sync(list, rows);
    for (const node of list.querySelectorAll(".ec-attempt")) node.open = opened.has(node.dataset.attempt);
  }

  return { el, update(nextView, nextTask) { view = nextView; task = nextTask; render(); } };
}

// --- Legacy ------------------------------------------------------------------------------------------------------

function legacyCard(view, task) {
  const configured = view.configured;
  return h("section", { class: "card pad ec-legacy stack" },
    h("p", {}, view.words?.modes?.legacy || ""),
    configured?.enabled
      ? h("p", { class: "muted" }, `The project's profile is ${EXECUTION_PROFILES[configured.profile] || configured.profile}${configured.adaptive ? ", with the adaptive policy" : ""}. It is bound to this task when its next agent step starts, and kept until the task ends.`)
      : h("p", { class: "muted" }, "Nothing changes for this task: it runs, pauses and resumes as before."),
    h("div", { class: "row wrap" }, h("a", { class: "link", href: href("settings", task.project, "execution") }, "Project execution settings"),
      h("a", { class: "link", href: href("tasks", task.project, task.id, "activity") }, "The task's timeline")));
}

// --- Panel -------------------------------------------------------------------------------------------------------

export function executionPanel(feed, { openLog, run, stop }) {
  const el = h("div", { class: "stack execution" });
  const parts = { note: h("div", {}), integrity: h("div", {}), overview: h("div", {}), legacy: h("div", {}), blocker: h("div", {}), actions: h("div", {}),
    budgets: h("div", {}), progress: h("div", {}), foot: h("div", { class: "ec-fresh" }) };
  const announce = h("div", { class: "sr-only", role: "status", "aria-live": "polite" });
  let task = null, said = null, attached = false;
  const ctx = {
    openLog,
    resume: (control) => busy(control, async () => {
      let fresh;
      try { fresh = await feed.fresh(); } catch (error) { toastError(error, "The task could not be checked again: "); return; }
      const action = actionOf(fresh, "resume");
      if (feed.failure || !action?.available) {
        toast(feed.failure ? `The task could not be checked again: ${feed.failure.message}` : `Resume is not available any more${action?.why ? `: ${action.why}` : ""}.`, { tone: "warn" });
        return;
      }
      run({ warning: fresh.integrity.status === "error" ? (fresh.integrity.issues[0]?.message || "The execution record has an integrity problem.") : null });
    }),
    stop: (control) => busy(control, async () => { await stop(); feed.fresh(); }),
  };
  const timeline = timelineCard(ctx);
  const refresh = button("Refresh", { size: "sm", variant: "ghost", iconName: "refresh", attrs: { "data-action": "refresh" }, onClick: () => busy(refresh, () => feed.fresh()) });
  el.append(announce, parts.note, parts.integrity, parts.overview, parts.legacy, parts.blocker, parts.actions, parts.budgets, parts.progress,
    timeline.el, parts.foot);
  clear(parts.overview, loadingBlock("Reading the execution of this task…"));

  function render() {
    const view = feed.view;
    if (!view) {
      if (feed.failure) clear(parts.overview, callout({ tone: "danger", iconName: "alert", title: "The Execution Center could not be loaded", body: [feed.failure.message,
        h("div", { class: "faint" }, "This is about the page's connection to PatchRondo, not about the agents.")],
      actions: [button("Try again", { size: "sm", onClick: () => feed.fresh() })] }));
      return;
    }
    if (!task) return;
    const runtime = [task.runtime?.active, task.runtime?.activity, task.runtime?.can_start, task.runtime?.can_stop,
      task.runtime?.stop?.run_id, task.runtime?.stop?.status?.status, task.runtime?.stop?.status?.code];
    memo(parts.note, [feed.failure?.message, feed.failure?.status], () => freshness(feed));
    memo(parts.integrity, [view.integrity, view.record], () => integrityBlock(view));
    memo(parts.overview, [view.revision, runtime, task.developer, task.reviewer], () => overviewCard(view, task));
    memo(parts.legacy, [view.mode, view.configured], () => (view.mode === "legacy" ? legacyCard(view, task) : null));
    memo(parts.blocker, [view.blocker, view.actions, view.integrity.status, view.attempts.items.map((item) => [item.id, item.effects_unknown])], () => blockerCard(view, task));
    memo(parts.actions, [view.actions, view.mode, view.task.status, view.integrity.status, runtime, state.about?.platform?.stop_supported], () => actionsCard(view, task, ctx));
    memo(parts.budgets, [view.budgets], () => budgetsCard(view));
    memo(parts.progress, [view.progress, view.mode, ago(view.progress.last_decision?.at)], () => progressCard(view, task));
    timeline.update(view, task);
    const age = feed.receivedAt ? clock(feed.receivedAt) : "";
    memo(parts.foot, [age, feed.active, Boolean(feed.failure)], () => [
      h("span", { class: "faint num" }, feed.receivedAt ? `Read at ${age}. Updated when the task changes${feed.active ? " and every few seconds while it runs" : ""}; this view polls the backend, it is not a live stream.` : ""),
      refresh]);
    // One polite sentence when what matters changes: who works, a pause, an integrity problem. Never every refresh.
    const call = running(view);
    const key = JSON.stringify([call?.id, view.blocker?.kind, view.integrity.status, view.task.status]);
    if (said !== null && key !== said) {
      announce.textContent = call ? `${roleName(call.role)} ${agentName(call.provider)} started call ${call.id}.`
        : view.blocker ? `Paused: ${pauseTitle(view.blocker.kind)}.` : view.task.status === "done" ? "Task completed." : "No agent call is running.";
    }
    said = key;
  }

  return {
    el,
    update(detail, nextTask) {
      task = nextTask;
      feed.touch(detail.stamp, nextTask?.runtime?.active);
      render();
    },
    show() { if (!attached) { attached = true; feed.attach(render); } },
    hide() { if (attached) { attached = false; feed.detach(render); } },
  };
}

// --- The card on the task's Overview -----------------------------------------------------------------------------
//
// Only for a task that has, or should have, an execution record: a task that was never recorded keeps its overview.

export function executionShown(detail) {
  const error = detail?.state?.last_error;
  return Boolean(detail?.state && (Object.prototype.hasOwnProperty.call(detail.state, "execution") || (error && typeof error === "object" && EXECUTION_KINDS.has(error.kind))));
}

export function executionCard(feed) {
  const el = h("a", { class: "card pad summary-card tone-neutral ec-summary" });
  let task = null, attached = false;
  function render() {
    const view = feed.view;
    if (!task) return;
    el.setAttribute("href", href("tasks", task.project, task.id, "execution"));
    memo(el, [view?.revision, Boolean(feed.failure), task.runtime?.active], () => {
      let value = "Reading…", hint = "", tone = "neutral";
      if (view) {
        const call = running(view);
        const next = nextCallFacts(view);
        tone = view.mode === "unavailable" || view.integrity.status === "error" ? "danger" : view.blocker?.source === "execution" ? "warn" : call ? "accent" : "neutral";
        value = view.mode === "unavailable" ? "Record unavailable" : call ? `${roleName(call.role)} working · ${call.id}`
          : view.blocker && EXECUTION_KINDS.has(view.blocker.kind) ? humanize(PAUSE_REASONS[view.blocker.kind] || view.blocker.kind) : pick(EXECUTION_MODES, view.mode).label;
        hint = view.integrity.status === "error" ? "Integrity problem: open the Execution Center" : `${plural(view.attempts.total, "call")} · next call: ${next[0].toLowerCase()}`;
      } else if (feed.failure) { value = "Not read"; hint = "The execution view could not be loaded"; }
      el.className = `card pad summary-card tone-${tone} ec-summary`;
      return [h("div", { class: "stat-top" }, h("span", { class: "stat-icon" }, icon("gauge")), h("span", { class: "stat-label" }, "Execution")),
        h("div", { class: "summary-value" }, value), h("div", { class: "stat-hint" }, hint)];
    });
  }
  return {
    el,
    update(detail, nextTask) { task = nextTask; feed.touch(detail.stamp, nextTask?.runtime?.active); render(); },
    show() { if (!attached) { attached = true; feed.attach(render); } },
    hide() { if (attached) { attached = false; feed.detach(render); } },
  };
}
