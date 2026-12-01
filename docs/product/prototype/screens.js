/* AgentOS design prototype: screen renderers. Each screen returns { main, side } HTML strings.
   All dynamic text passes through esc(). Sample data only. */
(function () {
  "use strict";
  var AOS = (window.AOS = window.AOS || {});
  var U = (AOS.ui = {});

  var esc = (U.esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  });

  var P = {
    dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    command: '<path d="M4 17l6-5-6-5"/><path d="M12 19h8"/>',
    runs: '<path d="M3 12h5l2-6 4 12 2-6h5"/>',
    approvals: '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="M9 12l2 2 4-4"/>',
    memory: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6"/><path d="M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
    integrations: '<path d="M9 7V3M15 7V3"/><rect x="6" y="7" width="12" height="6" rx="2"/><path d="M12 13v3a5 5 0 0 1-5 5"/>',
    audit: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4 6h1M4 12h1M4 18h1"/>',
    settings: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    half: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor"/>',
    circle: '<circle cx="12" cy="12" r="8"/>',
    retry: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/>',
    skip: '<circle cx="12" cy="12" r="9"/><path d="M6.5 17.5l11-11"/>',
    warn: '<path d="M12 3.5l9.5 17h-19z"/><path d="M12 10v4.5M12 17.5v.01"/>',
    lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    shield: '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
    bell: '<path d="M6 16v-5a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 21h4"/>',
    partial: '<circle cx="12" cy="12" r="9"/><path d="M12 3v9h9"/>',
    eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    pen: '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
    bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    spark: '<path d="M12 3v5M12 16v5M3 12h5M16 12h5"/>',
    panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
    up: '<path d="M7 11v9H4v-9zM7 11l4-8a2 2 0 0 1 3 2l-1 5h6a2 2 0 0 1 2 2l-2 7a2 2 0 0 1-2 1H7"/>'
  };
  var icon = (U.icon = function (n, extra) {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"' +
      (extra || "") + ">" + (P[n] || "") + "</svg>";
  });

  var STEP = {
    pending: ["st-pending", "Waiting", "circle"], blocked: ["st-blocked", "Waiting", "circle"],
    running: ["st-running", "Working", "half"], awaiting: ["st-awaiting", "Needs your approval", "clock"],
    executing: ["st-executing", "Doing it now", "half"], verifying: ["st-verifying", "Checking it worked", "half"],
    retrying: ["st-retrying", "Retrying (1 of 2)", "retry"], succeeded: ["st-succeeded", "Done · verified", "check"],
    failed: ["st-failed", "Failed", "x"], rejected: ["st-rejected", "Rejected by you", "x"],
    expired: ["st-expired", "Expired", "clock"], skipped: ["st-skipped", "Skipped", "skip"], cancelled: ["st-cancelled", "Cancelled", "skip"]
  };
  U.stepPill = function (st) {
    var s = STEP[st.status] || STEP.pending;
    var label = s[1];
    if (st.status === "succeeded" && (st.tier === "read" || st.tier === "none")) label = "Done";
    if (st.status === "blocked") label = "Waiting for " + st.deps.join(", ");
    return '<span class="pill ' + s[0] + '">' + icon(s[2]) + esc(label) + "</span>";
  };
  var RUN = {
    planning: ["st-planning", "Planning", "half"], ready: ["st-pending", "Plan ready", "circle"],
    running: ["st-running", "Running", "half"], awaiting: ["st-awaiting", "Waiting for your approval", "clock"],
    attention: ["st-failed", "Needs your attention", "warn"], succeeded: ["st-succeeded", "Succeeded", "check"],
    partial: ["st-partial", "Partially succeeded", "partial"], failed: ["st-failed", "Failed", "x"], cancelled: ["st-cancelled", "Cancelled", "skip"]
  };
  U.runPill = function (status, extra) {
    var s = RUN[status] || RUN.running;
    return '<span class="pill ' + s[0] + '">' + icon(s[2]) + esc(s[1] + (extra || "")) + "</span>";
  };
  U.risk = function (tier) {
    if (tier === "read") return '<span class="risk">' + icon("eye") + "Read</span>";
    if (tier === "write") return '<span class="risk risk-write">' + icon("pen") + "Write</span>";
    if (tier === "high") return '<span class="risk risk-high">' + icon("bolt") + "High-impact</span>";
    if (tier === "write/high") return '<span class="risk risk-write">' + icon("pen") + "Write</span> <span class=\"small muted\">High-impact with attendees</span>";
    if (tier === "blocked") return '<span class="risk risk-blocked">' + icon("lock") + "Blocked</span>";
    return '<span class="small muted">no tool</span>';
  };
  U.agent = function (key) {
    var a = AOS.AGENTS[key];
    return '<span class="agent"><i>' + esc(a.glyph) + "</i>" + esc(a.name) + "</span>";
  };
  function countdown(a) {
    return '<span class="mono num" data-countdown="' + a.expires + '">' + esc(AOS.fmtLeft(a.expires)) + "</span>";
  }
  function stateOf(S) { return S.screenState[S.route] || "normal"; }
  function loading(title) {
    return '<div class="panel live"><div class="panel-body" aria-busy="true"><span class="label">' + esc(title) + '</span>' +
      '<div class="skeleton w80"></div><div class="skeleton w60"></div><div class="skeleton w40"></div><div class="skeleton w80"></div></div></div>';
  }
  function empty(title, body, actions) {
    return '<div class="panel empty"><h2>' + esc(title) + "</h2><p>" + esc(body) + '</p><div class="row">' + (actions || "") + "</div></div>";
  }
  function callout(kind, ico, html) {
    return '<div class="callout callout-' + kind + '" role="' + (kind === "danger" ? "alert" : "status") + '">' + icon(ico) + "<div>" + html + "</div></div>";
  }
  function head(title, sub, actions) {
    return '<div class="screen-head"><div><h1 class="screen-title">' + esc(title) + "</h1>" +
      (sub ? '<div class="screen-sub">' + sub + "</div>" : "") + "</div>" +
      (actions ? '<div class="head-actions">' + actions + "</div>" : "") + "</div>";
  }
  U.head = head;
  var go = function (route, label, cls) {
    return '<button class="btn ' + (cls || "") + '" data-action="go" data-route="' + route + '">' + esc(label) + "</button>";
  };

  var S_ = (AOS.screens = {});

  /* ---------- SCR-01 Dashboard ---------- */
  S_.dashboard = function (S) {
    var st = stateOf(S);
    var h = head("Dashboard", "Mon 30 Nov 2026 · signed in as " + esc(AOS.PROFILES[S.role].name));
    if (st === "loading") return { main: h + loading("Loading your runs and approvals") };
    if (st === "empty") return { main: h + empty("Nothing has run yet.",
      "Describe a goal and AgentOS will plan it, show you the plan, and ask before anything is sent or deleted.",
      go("command", "Open Command Center", "btn-primary") + go("integrations", "Connect apps")) };
    if (st === "error") return { main: h + callout("danger", "warn", "<b>Couldn't load the dashboard.</b> The local AgentOS service isn't responding. Your data is safe on this device. <button class=\"link\" data-action=\"state\" data-state=\"normal\">Try again</button>") };

    var pend = S.approvals.filter(function (a) { return a.status === "pending"; });
    var dec = pend.length ? pend.map(function (a) {
      return '<div class="row" style="justify-content:space-between"><div class="row">' + U.risk("high") +
        "<div><b>" + esc(a.action) + "</b> · " + esc(a.integration) + '<div class="small muted">' + esc(a.runId) + " · " + esc(a.stepId) + " · expires in " + countdown(a) + "</div></div></div>" +
        '<button class="btn" data-action="open-approval" data-id="' + a.id + '">Review</button></div>';
    }).join("") : '<p class="muted small" style="margin:0">No decisions waiting. When an agent wants to send, post, invite or delete, it will ask here first.</p>';

    var r = S.run, runHtml;
    if (r) {
      var done = r.steps.filter(function (s) { return ["succeeded", "rejected", "expired", "skipped", "failed", "cancelled"].indexOf(s.status) > -1; }).length;
      runHtml = '<div class="stack"><div class="row"><span class="mono">' + r.id + "</span><b>Atlas sync + agenda</b></div>" +
        U.runPill(r.status, r.status === "awaiting" ? " (" + pend.length + ")" : "") +
        '<div class="small muted num">' + done + " of " + r.steps.length + " steps finished</div>" + go("run", "Open run") + "</div>";
    } else {
      runHtml = '<p class="muted small" style="margin:0">No runs in progress.</p>' + go("command", "Open Command Center", "btn-primary");
    }
    var recs = S.recommendations.map(function (x) {
      return '<div class="stack"><div class="small muted">' + esc(x.text) + "</div><b>" + esc(x.ask) + '</b><div class="row">' +
        '<button class="btn" data-action="prepare-rec" data-id="' + x.id + '">Prepare</button><button class="btn btn-ghost" data-action="dismiss-rec" data-id="' + x.id + '">Not now</button></div></div>';
    }).join("") || '<p class="muted small" style="margin:0">No suggestions right now.</p>';
    var ints = S.integrations.map(function (i) {
      var ok = i.status === "connected";
      return '<div class="row" style="justify-content:space-between"><span>' + esc(i.name) + "</span>" +
        '<span class="pill ' + (ok ? "st-connected" : "st-expired") + '">' + icon(ok ? "check" : "warn") + (ok ? "Connected" : "Token expired") + "</span></div>";
    }).join("") + '<div class="row"><span class="soon">Microsoft 365 · not in MVP</span></div>';
    var act = AOS.activity(S).slice(0, 6).map(function (e) {
      return '<div class="row small"><span class="mono num">' + esc(e.time) + '</span><span class="mono muted">' + esc(e.run || "Policy") + "</span><span>" + esc(e.summary) + "</span></div>";
    }).join("");
    return { main: h + '<div class="grid">' +
      '<section class="panel span-8"><div class="panel-head"><h2>Needs your decision</h2>' + (pend.length ? '<span class="nav-badge">' + pend.length + "</span>" : "") +
      '</div><div class="panel-body">' + dec + (pend.length ? go("approvals", "Review all", "btn-primary") : "") + "</div></section>" +
      '<section class="panel span-4"><div class="panel-head"><h2>Active run</h2></div><div class="panel-body">' + runHtml + "</div></section>" +
      '<section class="panel span-8"><div class="panel-head">' + icon("spark", ' width="18" height="18"') + "<h2>Suggested for you</h2></div><div class=\"panel-body divide\">" + recs + "</div></section>" +
      '<section class="panel span-4"><div class="panel-head"><h2>Integrations</h2></div><div class="panel-body">' + ints + go("integrations", "Manage") + "</div></section>" +
      '<section class="panel span-12"><div class="panel-head"><h2>Recent activity</h2></div><div class="panel-body">' + act + "</div></section></div>" };
  };

  /* ---------- SCR-02 Command Center ---------- */
  S_.command = function (S) {
    var st = stateOf(S), c = S.cmd, aud = S.role === "Auditor";
    var runActive = c.phase === "started" && S.run && ["succeeded", "partial", "failed", "cancelled"].indexOf(S.run.status) < 0;
    var h = head("Command Center", "Describe the outcome you want. AgentOS shows the plan before anything runs.");
    var composer = '<div class="composer"><label class="sr-only" for="goal">Goal</label>' +
      '<textarea id="goal" rows="3" maxlength="2000" ' + (aud ? "disabled" : "") + ' placeholder="Describe a goal, e.g. Summarize #atlas-dev from this week">' + esc(S.goal) + "</textarea>" +
      '<div class="composer-foot"><span class="small muted num" id="goal-count">' + S.goal.length + ' / 2000</span><span style="flex:1"></span>' +
      '<button class="btn" data-action="clear-goal" ' + (aud ? "disabled" : "") + '>Clear</button>' +
      '<button class="btn btn-primary" data-action="plan" ' + (aud || !S.goal.trim() || c.phase === "planning" || runActive ? "disabled" : "") + '>Plan <span class="kbd">Ctrl+Enter</span></button></div>' +
      (runActive ? '<p class="small muted" style="margin:0">' + esc(S.run.id) + " is still running. Cancel it or let it finish before planning a new goal.</p>" : "") + "</div>";
    var body = "";
    if (aud) body += callout("info", "lock", "Auditors can view runs and the audit log, but can't submit goals.");
    if (st === "loading" || c.phase === "planning") {
      body += '<div class="panel live"><div class="panel-body" aria-busy="true"><b>Supervisor is reading your goal and checking memory…</b><div class="skeleton w80"></div><div class="skeleton w60"></div><div class="skeleton w80"></div></div></div>';
    } else if (st === "error") {
      body += callout("danger", "warn", "<b>The AI model isn't responding right now.</b> Nothing was sent and no plan was made. <button class=\"link\" data-action=\"state\" data-state=\"normal\">Retry</button>");
    } else if (c.phase === "denied") {
      body += callout("danger", "lock", "<b>This plan can't run.</b> Your goal needs a financial action (payment), which is blocked by policy in this version. " +
        '<div class="row" style="margin-top:8px"><button class="btn" data-action="clear-goal">Edit goal</button>' + go("governance", "View policy") + "</div>");
    } else if (c.phase === "ready" || c.phase === "started") {
      body += planPreview(S);
    } else {
      body += '<div class="stack"><span class="label">Try</span><div class="row">' +
        ['Summarize #atlas-dev from this week and the notes in Q3-notes', AOS.GOAL_W01.slice(0, 64) + "…", "Pay invoice #42 to Northwind"].map(function (t, i) {
          return '<button class="chip" data-action="example" data-i="' + i + '">' + esc(t) + "</button>";
        }).join("") + "</div></div>";
    }
    return { main: h + '<div class="stack" style="max-width:880px;gap:16px">' + composer + body + "</div>" };
  };

  function planPreview(S) {
    var r = S.run, steps = r.steps;
    var chips = ['<b>Alex Chen</b> · London GMT', '<b>Sam Patel</b> · Bengaluru IST', "Next week · 7–11 Dec", "30 min", "#atlas-dev", "Q3-notes/", "Email", "Slack post"]
      .map(function (t) { return '<span class="chip">' + t + "</span>"; }).join("");
    var rows = steps.map(function (s) {
      return "<tr" + (s.tier === "high" ? ' class="hi"' : "") + '><td class="mono">' + s.id + "</td><td>" + U.agent(s.agent) + "</td><td>" + esc(s.title) +
        '<div class="small muted mono">' + esc(s.tool || "LLM only") + "</div></td><td>" + U.risk(s.tier) + '</td><td class="small muted">' +
        (s.deps.length ? (s.afterAny ? "after " + s.deps[0] + "–" + s.deps[s.deps.length - 1] : "after " + s.deps.join(", ")) : "—") + "</td></tr>";
    }).join("");
    var started = S.cmd.phase === "started";
    return '<div class="stack"><span class="label">Understood as</span><div class="row">' + chips +
      '<button class="link small" data-action="go" data-route="memory">Context used: 4 memories</button></div></div>' +
      '<div class="stack"><div class="row"><b>Plan · <span class="mono">' + r.id + '</span> · 9 steps</b><span class="pill st-awaiting">' + icon("clock") + "3 approvals needed</span></div>" +
      '<div class="table-wrap"><table><thead><tr><th>Step</th><th>Agent</th><th>What it will do</th><th>Risk</th><th>Runs</th></tr></thead><tbody>' + rows + "</tbody></table></div>" +
      '<p class="small" style="margin:0">S2, S3 and S4 run at the same time. <b>Nothing is sent until you approve S6, S7 and S8.</b></p>' +
      (S.goal.trim() !== AOS.GOAL_W01 ? '<p class="small muted" style="margin:0">Prototype: every goal is planned as the scripted W-01 sample plan.</p>' : "") +
      '<div class="row" style="justify-content:flex-end">' + (started ? go("run", "Open running plan", "btn-primary") :
        '<button class="btn" data-action="cancel-plan">Cancel</button><button class="btn btn-primary" data-action="run-plan">Run plan</button>') + "</div></div>";
  }

  /* ---------- SCR-03 Task Execution Workspace ---------- */
  S_.run = function (S) {
    var r = S.run;
    if (!r || stateOf(S) === "empty") return { main: head("Runs") + empty("No run selected.", "Start one from the Command Center.", go("command", "Open Command Center", "btn-primary")) };
    if (stateOf(S) === "loading") return { main: head("Runs") + loading("Loading run") };
    var pend = S.approvals.filter(function (a) { return a.status === "pending"; }).length;
    var fin = ["succeeded", "partial", "failed", "cancelled"].indexOf(r.status) > -1;
    var doneCount = r.steps.filter(function (s) { return s.status === "succeeded"; }).length;
    var h = '<div class="run-head"><span class="mono">' + r.id + '</span><h1 class="screen-title">Atlas sync + agenda</h1>' +
      U.runPill(r.status, r.status === "awaiting" ? " (" + pend + ")" : "") + '<span style="flex:1"></span>' + go("graph", "Graph view") +
      (fin ? "" : '<button class="btn btn-danger" data-action="cancel-run">Cancel run</button>') + "</div>" +
      '<div class="small muted num">' + (r.startedAt ? "Started " + esc(r.startedAt) : "Not started yet. Review the plan in the Command Center.") + " · " + doneCount + " of " + r.steps.length + " steps done" + (r.recoveries ? " · " + r.recoveries + " recoveries" : "") + "</div>";
    var out = fin ? outcome(S) : "";
    var tl = '<div class="panel live"><div class="timeline" aria-live="polite">' +
      evRow(r.events[0]) + evRow(r.events[1]) + stepRow(S, r.steps[0]) +
      '<div class="parallel"><span class="label">In parallel</span>' + stepRow(S, r.steps[1]) + errCard(S, r.steps[1]) + stepRow(S, r.steps[2]) + stepRow(S, r.steps[3]) + "</div>" +
      stepRow(S, r.steps[4]) +
      '<div class="parallel"><span class="label">Each needs your approval</span>' + stepRow(S, r.steps[5]) + stepRow(S, r.steps[6]) + stepRow(S, r.steps[7]) + "</div>" +
      stepRow(S, r.steps[8]) + (r.events[2] ? evRow(r.events[2]) : "") + "</div></div>";
    return { main: h + out + tl, side: stepInspector(S) };
  };
  function evRow(e) {
    if (!e) return "";
    return '<div class="tl-row"><span class="mono num muted">' + esc(e.time) + '</span><div class="tl-main"><div class="tl-title">' + U.agent("supervisor") +
      "<span>" + esc(e.text) + "</span></div></div><span></span></div>";
  }
  function stepRow(S, s) {
    var active = ["running", "executing", "verifying"].indexOf(s.status) > -1;
    var line = s.status === "succeeded" ? s.result : (s.status === "failed" && s.error ? s.error.msg : (active || s.status === "awaiting" ? s.line : ""));
    var appr = s.approvalId ? '<button class="btn" data-action="open-approval" data-id="' + s.approvalId + '">Review</button>' : "";
    return '<div class="tl-row step' + (S.selectedStep === s.id ? " selected" : "") + '" data-action="select-step" data-id="' + s.id + '" tabindex="0" role="button" aria-label="Step ' + s.id + ": " + esc(s.title) + '">' +
      '<span class="mono num muted">' + esc(s.time || "") + "</span>" +
      '<div class="tl-main"><div class="tl-title"><span class="mono">' + s.id + "</span>" + U.agent(s.agent) + "<span>" + esc(s.title) + "</span></div>" +
      (line ? '<div class="tl-line">' + esc(line) + "</div>" : "") + "</div>" +
      '<div class="tl-side">' + (s.tier === "high" ? U.risk("high") : "") + U.stepPill(s) + (s.status === "awaiting" || s.status === "expired" ? appr : "") + "</div></div>";
  }
  function errCard(S, s) {
    if (s.status !== "failed" || !s.error) return "";
    return '<div class="errcard">' + callout("danger", "warn", "<b>" + esc(s.id) + " couldn't read #atlas-dev.</b> Slack access has expired. S3 and S4 are continuing." +
      '<div class="row" style="margin-top:8px"><button class="btn btn-primary" data-action="reconnect-retry" data-id="' + s.id + '">Reconnect and retry</button>' +
      '<button class="btn" data-action="skip-step" data-id="' + s.id + '">Skip this step</button></div>') + "</div>";
  }
  function outcome(S) {
    var r = S.run, items = r.steps.filter(function (s) { return s.tier === "high" || s.id === "S9"; }).map(function (s) {
      var ok = s.status === "succeeded";
      var txt = ok ? s.result : s.id + " " + s.title.toLowerCase() + ": " + (s.status === "rejected" ? "rejected by you" + (s.reason ? ' ("' + s.reason + '")' : "") : s.status);
      return '<div class="outcome-item">' + icon(ok ? "check" : "x", ' class="' + (ok ? "ok-ico" : "bad-ico") + '"') + "<span>" + esc(txt) + "</span></div>";
    }).join("");
    var fb = S.feedback ? '<span class="small muted">Thanks. Your feedback was saved to memory.</span>' :
      '<div class="row"><span class="small">Was this run useful?</span><button class="btn" data-action="feedback" data-v="up">' + icon("up", ' width="16" height="16"') + 'Useful</button>' +
      '<button class="btn" data-action="feedback" data-v="down">' + icon("up", ' width="16" height="16" style="transform:scaleY(-1)"') + "Not useful</button></div>";
    var label = { succeeded: "Succeeded", partial: "Partially succeeded", failed: "Failed", cancelled: "Cancelled" }[r.status];
    return '<section class="panel"><div class="panel-body"><div class="row">' + U.runPill(r.status) + "</div>" +
      '<p class="outcome">' + esc(label) + "</p>" +
      '<div class="metrics small"><div class="metric"><b>' + r.steps.filter(function (s) { return s.status === "succeeded"; }).length + " / 9</b>steps verified or done</div>" +
      '<div class="metric"><b>' + esc(r.duration || "—") + "</b>duration</div><div class=\"metric\"><b>" + r.recoveries + "</b>recoveries</div>" +
      '<div class="metric"><b>3</b>decisions by you</div></div><div class="outcome-list">' + items + "</div>" + fb + "</div></section>";
  }
  function stepInspector(S) {
    var r = S.run, s = r && r.steps.filter(function (x) { return x.id === S.selectedStep; })[0];
    if (!s) return '<aside class="panel" aria-label="Step details"><div class="panel-body"><span class="label">Step details</span><p class="small muted" style="margin:0">Select a step to see its inputs, output, verification and audit IDs.</p></div></aside>';
    var ver = s.tier === "high" || s.tier === "write" ? (s.status === "succeeded" ? "Passed: " + s.result.split(" · ")[1] : "Runs after the action") : "Not needed (read only)";
    return '<aside class="panel" aria-label="Step ' + s.id + ' details"><div class="panel-head"><h2>Step ' + s.id + '</h2><span style="flex:1"></span><button class="btn btn-ghost" data-action="close-step" aria-label="Close">' + icon("x", ' width="16" height="16"') + "</button></div>" +
      '<div class="panel-body"><div class="row">' + U.agent(s.agent) + U.risk(s.tier) + "</div>" + U.stepPill(s) +
      '<div class="payload"><dl><dt>Does</dt><dd>' + esc(s.title) + "</dd><dt>Tool</dt><dd class=\"mono\">" + esc(s.tool || "none (LLM only)") + "</dd>" +
      "<dt>After</dt><dd>" + esc(s.deps.join(", ") || "start") + "</dd><dt>Output</dt><dd>" + esc(s.status === "succeeded" ? s.result : "Not yet") + "</dd>" +
      "<dt>Verified</dt><dd>" + esc(ver) + '</dd><dt>Audit</dt><dd class="mono">' + esc(s.auditSeq ? "#" + s.auditSeq.join(", #") : "—") + "</dd></dl></div>" +
      (s.status === "failed" ? '<button class="btn" data-action="reconnect-retry" data-id="' + s.id + '">Reconnect and retry</button>' : "") +
      (s.approvalId ? '<button class="btn" data-action="open-approval" data-id="' + s.approvalId + '">Open approval</button>' : "") + "</div></aside>";
  }

  /* ---------- SCR-04 Orchestration View ---------- */
  /* Node box is 184 × 112 (styles.css .node); edges attach at the vertical centre (y + 56). */
  var NW = 184, NH = 112;
  var POS = { S1: [24, 196], S2: [244, 32], S3: [244, 196], S4: [244, 360], S5: [464, 114], S6: [684, 32], S7: [684, 196], S8: [684, 360], S9: [904, 196] };
  S_.graph = function (S) {
    var r = S.run;
    if (!r || stateOf(S) === "empty") return { main: head("Orchestration") + empty("No run selected.", "Start one from the Command Center to watch agents work together.", go("command", "Open Command Center", "btn-primary")) };
    var byId = {}; r.steps.forEach(function (s) { byId[s.id] = s; });
    var edges = r.steps.map(function (s) {
      return s.deps.map(function (d) {
        var a = POS[d], b = POS[s.id], x1 = a[0] + NW, y1 = a[1] + NH / 2, x2 = b[0], y2 = b[1] + NH / 2, mx = (x1 + x2) / 2;
        var cls = ["running", "executing", "verifying", "awaiting"].indexOf(s.status) > -1 ? "active" : (byId[d].status === "succeeded" ? "done" : "");
        return '<path class="' + cls + '" d="M' + x1 + " " + y1 + " C" + mx + " " + y1 + " " + mx + " " + y2 + " " + x2 + " " + y2 + '"/>';
      }).join("");
    }).join("");
    var nodes = r.steps.map(function (s) {
      var p = POS[s.id], cls = { awaiting: "s-awaiting", running: "s-running", executing: "s-executing", verifying: "s-verifying", succeeded: "s-succeeded", failed: "s-failed", rejected: "s-rejected", expired: "s-expired" }[s.status] || "";
      return '<button class="node ' + cls + '" style="left:' + p[0] + "px;top:" + p[1] + 'px" data-action="select-step-graph" data-id="' + s.id + '" aria-label="' + s.id + " " + esc(s.title) + ", " + esc(s.status) + '">' +
        '<span class="nid"><span>' + s.id + " · " + esc(AOS.AGENTS[s.agent].name) + "</span>" + (s.tier === "high" ? '<span class="node-risk" title="High-impact">' + icon("bolt") + "</span>" : "") + "</span>" +
        '<span class="nt">' + esc(s.title) + "</span>" + U.stepPill(s) + "</button>";
    }).join("");
    var working = r.steps.filter(function (s) { return ["running", "executing", "verifying"].indexOf(s.status) > -1; });
    var now = working.length ? working.map(function (s) { return '<div class="row small">' + U.agent(s.agent) + "<span>" + esc(s.line) + "</span></div>"; }).join("") :
      '<span class="small muted">' + (r.status === "awaiting" ? "Agents are waiting for your decisions." : "No agent is working right now.") + "</span>";
    return { main: '<div class="run-head"><span class="mono">' + r.id + '</span><h1 class="screen-title">Orchestration</h1>' + U.runPill(r.status) + '<span style="flex:1"></span>' + go("run", "Timeline view") + "</div>" +
      '<div class="graph-wrap live"><div class="graph"><svg class="edges" viewBox="0 0 1112 496" aria-hidden="true">' + edges + "</svg>" + nodes + "</div></div>" +
      '<section class="panel"><div class="panel-head"><h2>Now: ' + working.length + " agent" + (working.length === 1 ? "" : "s") + ' working</h2></div><div class="panel-body now" aria-live="polite">' + now + "</div></section>" };
  };

  /* ---------- SCR-05 Integrations Hub ---------- */
  S_.integrations = function (S) {
    var st = stateOf(S), h = head("Integrations", "Policy allows: Google Workspace, Slack, local files, web research");
    if (st === "loading") return { main: h + loading("Checking connections") };
    if (st === "empty") return { main: h + empty("No apps connected.", "Connect Google or Slack so agents can work across them. Every send or post still needs your approval.",
      '<button class="btn btn-primary" data-action="connect" data-id="google">Connect Google</button><button class="btn" data-action="connect" data-id="slack">Connect Slack</button>') };
    if (st === "error") return { main: h + callout("danger", "warn", "<b>Couldn't check your connections.</b> The local service didn't answer. Nothing was disconnected. <button class=\"link\" data-action=\"state\" data-state=\"normal\">Try again</button>") };
    var cards = S.integrations.map(function (i) {
      var ok = i.status === "connected", none = i.status === "none";
      var pill = ok ? '<span class="pill st-connected">' + icon("check") + "Connected</span>" : none ? '<span class="pill st-pending">' + icon("circle") + "Not connected</span>" : '<span class="pill st-expired">' + icon("warn") + "Token expired</span>";
      var tools = i.tools.map(function (t) { return "<tr><td class=\"mono\">" + esc(t[0]) + "</td><td>" + U.risk(t[1]) + "</td></tr>"; }).join("");
      var btns = (i.id === "google" || i.id === "slack") ? (ok ? '<button class="btn" data-action="disconnect" data-id="' + i.id + '">Disconnect</button>' :
        '<button class="btn btn-primary" data-action="connect" data-id="' + i.id + '">' + (none ? "Connect" : "Reconnect") + "</button>") : '<button class="btn" disabled>Change folder</button>';
      return '<section class="panel span-6"><div class="panel-body int-card"><div class="int-head"><span class="int-logo" aria-hidden="true">' + esc(i.logo) + "</span><div><h2 style=\"margin:0;font-size:16px\">" + esc(i.name) + '</h2><div class="small muted">' + esc(i.account) + "</div></div><span style=\"flex:1\"></span>" + pill + "</div>" +
        '<div class="small"><span class="label">Granted access</span><div class="mono">' + esc(i.scopes.join(", ")) + "</div></div>" +
        '<details><summary class="small">Tools (' + i.tools.length + ")</summary><div class=\"table-wrap\" style=\"margin-top:8px\"><table><tbody>" + tools + "</tbody></table></div></details>" +
        '<div class="row">' + btns + "</div></div></section>";
    }).join("");
    var soon = ["Microsoft 365", "Jira", "Salesforce", "MCP servers", "Google Drive"].map(function (n) { return '<span class="soon">' + esc(n) + " · not available in MVP</span>"; }).join("");
    return { main: h + '<div class="grid">' + cards + "</div>" + '<section class="stack"><span class="label">Coming later</span><div class="row">' + soon + "</div></section>" };
  };

  /* ---------- SCR-06 Semantic Memory ---------- */
  S_.memory = function (S) {
    var st = stateOf(S);
    var h = head("Memory", "What AgentOS knows about your work. Only you can see it; Admins can't read it.",
      '<button class="btn btn-primary" data-action="add-memory">Add memory</button>');
    if (st === "loading") return { main: h + loading("Loading memory") };
    if (st === "error") return { main: h + callout("danger", "warn", "<b>Couldn't open memory.</b> The memory store is locked by another process. Close other AgentOS windows and try again.") };
    var types = ["All", "Preference", "Project", "Team", "Episode", "Feedback"];
    var tools = '<div class="row"><label class="sr-only" for="mem-q">Search memory</label><input id="mem-q" class="search" type="search" placeholder="Search memory, e.g. alex meeting times" value="' + esc(S.memoryQuery) + '">' +
      '<div class="seg" role="group" aria-label="Type">' + types.map(function (t) { return '<button data-action="mem-type" data-t="' + t + '" aria-pressed="' + (S.memoryType === t) + '">' + t + "</button>"; }).join("") + "</div></div>";
    var items = st === "empty" ? [] : S.memory;
    if (!items.length) return { main: h + tools + empty("AgentOS doesn't remember anything yet.", "Add people, projects and preferences, or let AgentOS suggest them after your runs. You confirm each suggestion.", '<button class="btn btn-primary" data-action="add-memory">Add memory</button>') };
    var q = S.memoryQuery.trim().toLowerCase().split(/\s+/).filter(Boolean);
    var match = function (m) {
      if (S.memoryType !== "All" && m.type !== S.memoryType) return false;
      if (!q.length) return true;
      var t = (m.content + " " + m.type).toLowerCase();
      return q.some(function (w) { return t.indexOf(w.replace(/s$/, "")) > -1; });
    };
    var sug = items.filter(function (m) { return m.status === "suggested" && match(m); });
    var act = items.filter(function (m) { return m.status === "active" && match(m); });
    var sugHtml = sug.length ? '<section class="callout callout-warn" style="flex-direction:column;gap:8px"><b>Needs your confirmation (' + sug.length + ")</b>" + sug.map(function (m) {
      return '<div class="row" style="justify-content:space-between;width:100%"><span><span class="tag">Suggested · ' + esc(m.type) + "</span> " + esc(m.content) + ' <span class="small muted">from ' + esc(m.source) + "</span></span>" +
        '<span class="row"><button class="btn" data-action="mem-confirm" data-id="' + m.id + '">Confirm</button><button class="btn" data-action="mem-edit" data-id="' + m.id + '">Edit</button><button class="btn btn-ghost" data-action="mem-dismiss" data-id="' + m.id + '">Dismiss</button></span></div>';
    }).join("") + "</section>" : "";
    var rows = act.map(function (m) {
      return '<tr><td><span class="tag">' + esc(m.type) + "</span></td><td>" + esc(m.content) + '<div class="small muted mono">' + m.id + "</div></td><td class=\"small\">" + esc(m.source) + '</td><td class="small num">' + m.used + " runs</td>" +
        '<td><div class="row"><button class="btn" data-action="mem-edit" data-id="' + m.id + '">Edit</button><button class="btn btn-danger" data-action="mem-delete" data-id="' + m.id + '">Delete</button></div></td></tr>';
    }).join("");
    var table = act.length ? '<div class="table-wrap"><table><thead><tr><th>Type</th><th>What AgentOS knows</th><th>Source</th><th>Used in</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>' + rows + "</tbody></table></div>" :
      '<p class="muted">No memory matches "' + esc(S.memoryQuery) + '". Try fewer words.</p>';
    return { main: h + tools + sugHtml + table + '<p class="small muted" style="margin:0">Team view: Daniel Okafor leads; Sam Patel reports to Daniel; Alex Chen is a peer (Design Lead). Search here is a sample keyword match; the product uses semantic (vector) search.</p>' };
  };

  /* ---------- SCR-07 Approval Center ---------- */
  S_.approvals = function (S) {
    var st = stateOf(S), aud = S.role === "Auditor";
    var h = head("Approvals", "Every send, post, invitation or deletion waits here for your decision.");
    if (st === "loading") return { main: h + loading("Loading approvals") };
    if (st === "error") return { main: h + callout("danger", "warn", "<b>Couldn't load approvals.</b> Nothing has been sent while this is unavailable. <button class=\"link\" data-action=\"state\" data-state=\"normal\">Try again</button>") };
    var pending = S.approvals.filter(function (a) { return a.status === "pending"; });
    var decided = S.approvals.filter(function (a) { return a.status !== "pending"; });
    var list = S.approvalTab === "pending" ? pending : decided;
    if (st === "empty") list = [];
    var tabs = '<div class="tabs" role="tablist"><button class="tab" role="tab" data-action="appr-tab" data-t="pending" aria-selected="' + (S.approvalTab === "pending") + '">Pending ' + pending.length + "</button>" +
      '<button class="tab" role="tab" data-action="appr-tab" data-t="decided" aria-selected="' + (S.approvalTab === "decided") + '">Decided ' + decided.length + "</button></div>";
    if (!list.length) return { main: h + tabs + empty(S.approvalTab === "pending" ? "No approvals waiting." : "No decisions yet.",
      "When an agent wants to send, post, invite or delete, it will ask here first. Nothing like that happens without your click.", go("command", "Open Command Center")) };
    var sel = list.filter(function (a) { return a.id === S.selectedApproval; })[0] || list[0];
    var queue = list.map(function (a) {
      return '<button class="q-item" role="option" aria-selected="' + (a.id === sel.id) + '" data-action="select-approval" data-id="' + a.id + '"><span class="q-top"><b>' + esc(a.action) + "</b>" +
        (a.status === "pending" ? countdown(a) : apprPill(a)) + '</span><span class="small muted">' + esc(a.runId + " · " + a.stepId + " · " + a.integration) + "</span></button>";
    }).join("");
    return { main: h + tabs + (aud ? callout("info", "lock", "Auditors can view approvals but can't decide them.") : "") +
      '<div class="approvals"><div class="panel queue" role="listbox" aria-label="Approval requests">' + queue + '<p class="small muted" style="margin:0;padding:12px 16px;border-top:1px solid var(--border)">Each action needs its own decision.</p></div>' +
      approvalDetail(S, sel, aud) + "</div>" };
  };
  function apprPill(a) {
    var m = { approved: ["st-succeeded", "check", a.verified ? "Done · verified" : "Approved"], rejected: ["st-rejected", "x", "Rejected by you"], expired: ["st-expired", "clock", "Expired"], invalidated: ["st-invalidated", "skip", "Replaced by your edit"], cancelled: ["st-cancelled", "skip", "Cancelled"], pending: ["st-awaiting", "clock", "Needs your approval"] }[a.status];
    return '<span class="pill ' + m[0] + '">' + icon(m[1]) + esc(m[2]) + "</span>";
  }
  function recip(list) {
    return esc(list).split(/,\s*/).map(function (x) { return /@example\.com$/.test(x) ? x : '<span class="ext" title="External recipient">' + x + " (external)</span>"; }).join(", ");
  }
  function approvalDetail(S, a, aud) {
    var f = a.fields, editing = S.editing === a.id && a.status === "pending", d = S.editDraft || {};
    var rows;
    if (editing) {
      var fld = function (k, label, area) {
        var v = d[k] != null ? d[k] : f[k];
        return "<dt><label for=\"edit-" + k + '">' + label + "</label></dt><dd>" + (area ? '<textarea class="edit-field" id="edit-' + k + '" data-edit="' + k + '">' + esc(v) + "</textarea>" :
          '<input class="edit-field" id="edit-' + k + '" data-edit="' + k + '" value="' + esc(v) + '">') + "</dd>";
      };
      rows = a.kind === "email" ? fld("to", "To") + fld("subject", "Subject") + fld("body", "Body", true) :
        a.kind === "slack" ? fld("channel", "Channel") + fld("text", "Message", true) : fld("title", "Title") + fld("when", "When") + fld("attendees", "Attendees");
      rows = '<div class="payload"><dl>' + rows + "</dl></div>";
    } else {
      var dl = a.kind === "email" ? "<dt>From</dt><dd>" + esc(f.from) + "</dd><dt>To</dt><dd>" + recip(f.to) + "</dd><dt>Subject</dt><dd>" + esc(f.subject) + "</dd></dl><div class=\"body\">" + esc(f.body) + "</div>" :
        a.kind === "slack" ? "<dt>Workspace</dt><dd>" + esc(f.workspace) + "</dd><dt>Channel</dt><dd>" + esc(f.channel) + "</dd></dl><div class=\"body\">" + esc(f.text) + "</div>" :
          "<dt>Event</dt><dd>" + esc(f.title) + "</dd><dt>When</dt><dd>" + esc(f.when) + "</dd><dt>Invites</dt><dd>" + recip(f.attendees) + "</dd><dt>Notes</dt><dd>" + esc(f.description) + "</dd></dl>";
      rows = '<div class="payload"><dl>' + dl + "</div>";
    }
    var status = a.status === "pending" ? '<span class="pill st-awaiting">' + icon("clock") + "Needs your approval</span>" : apprPill(a);
    var actions = "";
    if (a.status === "pending" && !aud) {
      if (editing) actions = (S.editError ? callout("danger", "warn", esc(S.editError)) : "") + '<div class="decision"><button class="btn" data-action="edit-cancel">Cancel edit</button><button class="btn btn-primary" data-action="edit-save" data-id="' + a.id + '">Save and review</button></div>';
      else if (S.rejecting === a.id) actions = '<label class="small" for="reject-reason">Reason (optional)</label><input class="edit-field" id="reject-reason" placeholder="e.g. Post after the sync instead">' +
        '<div class="decision"><button class="btn" data-action="reject-cancel">Back</button><button class="btn btn-danger" data-action="reject-confirm" data-id="' + a.id + '">Reject action</button></div>';
      else actions = '<div class="decision"><button class="btn btn-danger" data-action="reject" data-id="' + a.id + '">Reject…</button><button class="btn" data-action="edit" data-id="' + a.id + '">Edit</button>' +
        '<button class="btn btn-primary" data-action="approve" data-id="' + a.id + '">' + (a.kind === "email" ? "Approve and send" : a.kind === "slack" ? "Approve and post" : "Approve and invite") + "</button></div>";
    }
    var note = a.status === "expired" ? callout("warn", "clock", "Expired. Nothing was sent." + (aud ? "" : '<div class="row" style="margin-top:8px"><button class="btn" data-action="request-again" data-id="' + a.id + '">Request again</button>' +
      '<button class="btn btn-ghost" data-action="skip-step" data-id="' + a.stepId + '">Skip this action</button></div>')) :
      a.status === "invalidated" ? callout("info", "info", "This request was replaced by your edit. The new request is in Pending.") :
        a.status === "rejected" ? callout("danger", "x", "Rejected by you" + (a.reason ? ': "' + esc(a.reason) + '"' : "") + ". Nothing was done.") :
          a.status === "approved" ? callout("ok", "check", "Approved " + esc(a.decidedAt) + (a.verified ? " → done → verified." : " → doing it now…")) : "";
    return '<section class="panel" aria-label="Approval detail"><div class="panel-head"><h2>' + esc(a.action) + '</h2><span style="flex:1"></span>' + U.risk("high") + "</div>" +
      '<div class="panel-body"><div class="row">' + status + '<span class="small muted">' + esc(a.integration) + " · " + esc(a.runId) + " · " + esc(a.stepId) + "</span></div>" +
      '<span class="label">What will happen</span>' + rows +
      '<p class="small" style="margin:0"><b>Why this needs approval:</b> ' + esc(a.why) + "</p>" +
      '<p class="small muted" style="margin:0">' + (a.status === "pending" ? "Expires in " + countdown(a) + " · " : "") + '<span class="mono">' + esc(a.hash) + "</span> (sample hash, prototype)" + (editing ? " · will change after you save" : "") + "</p>" +
      note + actions + "</div></section>";
  }

  /* ---------- SCR-08 Audit ---------- */
  S_.audit = function (S) {
    var st = stateOf(S);
    var h = head("Audit", "Every goal, decision and action, in order, with a tamper check.",
      '<label class="sr-only" for="audit-type">Event type</label><select id="audit-type" class="inline">' +
      ["all", "goal", "plan", "governance", "step", "approval", "verification", "memory", "policy"].map(function (t) { return '<option value="' + t + '"' + (S.auditFilterType === t ? " selected" : "") + ">" + (t === "all" ? "All events" : t + ".*") + "</option>"; }).join("") +
      '</select><button class="btn btn-primary" data-action="verify-chain" ' + (S.role === "Member" ? 'disabled title="Admins and Auditors can verify the chain"' : "") + ">" + icon("shield", ' width="16" height="16"') + "Verify chain</button>");
    if (st === "loading") return { main: h + loading("Loading audit events") };
    if (st === "error") return { main: h + callout("danger", "warn", "<b>Couldn't read the audit log.</b> The file is in use. Nothing was changed.") };
    var ev = st === "empty" ? [] : AOS.auditAll(S);
    if (!ev.length) return { main: h + empty("No activity recorded yet.", "Every goal, decision and action will appear here, in order, with a tamper check.") };
    var c = S.chain;
    var chain = c.state === "verified" ? '<div class="chain ok" role="status">' + icon("shield") + "<b>Verified: " + c.count + " events</b><span class=\"small muted\">checked just now · sample chain (prototype)</span></div>" :
      c.state === "broken" ? '<div class="chain bad" role="alert">' + icon("warn") + "<b>Audit chain broken at event #" + c.badSeq + ".</b><span class=\"small\">Events after #" + c.badSeq + " can't be trusted.</span></div>" :
        '<div class="chain unk">' + icon("shield") + "<span>Chain not checked in this session.</span></div>";
    var f = S.auditFilterType;
    var rows = ev.filter(function (e) { return f === "all" || e.type.indexOf(f + ".") === 0; }).slice().reverse().map(function (e) {
      return '<tr><td class="mono num">' + e.seq + '</td><td class="mono num">' + esc(e.time) + "</td><td>" + esc(e.actor) + '</td><td class="mono">' + esc(e.type) + "</td><td>" + esc(e.summary) +
        (e.run ? ' <span class="small muted mono">' + esc(e.run) + (e.step ? " · " + esc(e.step) : "") + "</span>" : "") + '</td><td class="mono">' + esc(e.hash.slice(0, 4) + "…" + e.hash.slice(-4)) + "</td></tr>";
    }).join("");
    return { main: h + chain + '<div class="table-wrap"><table><thead><tr><th>Seq</th><th>Time</th><th>Actor</th><th>Event</th><th>Summary</th><th>Hash</th></tr></thead><tbody>' + rows + "</tbody></table></div>" +
      (S.run ? '<section class="panel"><div class="panel-head"><h2>Decision tree · ' + S.run.id + '</h2></div><div class="tree">' + esc(AOS.decisionTree(S)) + "</div></section>" : "") };
  };

  /* ---------- SCR-09 Settings & Governance ---------- */
  S_.governance = function (S) {
    var admin = S.role === "Admin", st = stateOf(S);
    var tabs = [["profiles", "Profiles & roles"], ["policy", "Policy"], ["prefs", "Preferences"], ["model", "AI model"], ["security", "Security"]];
    var h = head("Settings & Governance", "Policy v" + S.policyVersion + " · last changed by Arjun Mehta 08:55 today");
    var t = '<div class="tabs" role="tablist">' + tabs.map(function (x) { return '<button class="tab" role="tab" data-action="gov-tab" data-t="' + x[0] + '" aria-selected="' + (S.govTab === x[0]) + '">' + x[1] + "</button>"; }).join("") + "</div>";
    var ro = admin ? "" : callout("info", "lock", "Only an Admin can change these settings. You can see what needs approval and why.");
    if (st === "error") ro += callout("danger", "warn", "<b>Policy wasn't saved:</b> the policy file is read-only. Nothing changed.");
    var body = "";
    if (S.govTab === "policy") {
      var rows = S.policy.map(function (p, i) {
        var tier = p.locked || !admin ? U.risk(p.tier) : '<label class="sr-only" for="tier-' + i + '">Risk tier for ' + esc(p.tool) + '</label><select class="inline" id="tier-' + i + '" data-policy="' + i + '">' +
          [["read", "Read"], ["write", "Write"], ["write/high", "Write / High-impact with attendees"], ["high", "High-impact"]].map(function (o) { return '<option value="' + o[0] + '"' + (p.tier === o[0] ? " selected" : "") + ">" + o[1] + "</option>"; }).join("") + "</select>";
        return '<tr><td class="mono">' + esc(p.tool) + "</td><td>" + esc(p.integration) + "</td><td>" + tier + "</td><td class=\"small\">" + esc(p.rule) + "</td></tr>";
      }).join("");
      body = '<div class="table-wrap"><table><thead><tr><th>Tool</th><th>Integration</th><th>Risk tier</th><th>Rule</th></tr></thead><tbody>' + rows + "</tbody></table></div>" +
        '<div class="row"><label for="expiry">Approval expiry</label><select id="expiry" class="inline" ' + (admin ? "" : "disabled") + ">" + [5, 15, 30, 60].map(function (m) { return '<option value="' + m + '"' + (S.approvalExpiry === m ? " selected" : "") + ">" + m + " min</option>"; }).join("") + "</select>" +
        '<label class="switch" style="margin-left:16px"><input type="checkbox" id="autorun" ' + (S.autoRun ? "checked " : "") + (admin ? "" : "disabled") + "> Auto-run plans that only read</label></div>" +
        '<p class="small muted" style="margin:0">' + icon("lock", ' width="14" height="14"') + " Unknown or new tools are High-impact until reviewed. Financial actions are blocked in this version.</p>" +
        (admin ? '<div class="row" style="justify-content:flex-end"><button class="btn" data-action="policy-discard" ' + (S.policyDirty ? "" : "disabled") + '>Discard</button><button class="btn btn-primary" data-action="policy-save" ' + (S.policyDirty ? "" : "disabled") + ">Save as v" + (S.policyVersion + 1) + "</button></div>" : "");
    } else if (S.govTab === "profiles") {
      body = '<div class="table-wrap"><table><thead><tr><th>Profile</th><th>Role</th><th>Can</th></tr></thead><tbody>' +
        [["Arjun Mehta", "Admin", "Everything, including policy and roles. Can't read others' memory."], ["Daniel Okafor", "Member", "Run goals and approve actions in own runs."], ["Tomás Rivera", "Auditor", "View audit for all profiles and verify the chain. Can't approve."]].map(function (p) {
          return "<tr><td>" + esc(p[0]) + '</td><td><span class="tag">' + p[1] + '</span></td><td class="small">' + esc(p[2]) + "</td></tr>";
        }).join("") + "</tbody></table></div>";
    } else if (S.govTab === "prefs") {
      body = '<div class="payload"><dl><dt>Time zone</dt><dd>Asia/Kolkata (shown with attendee local times)</dd><dt>Notifications</dt><dd>Approvals and finished runs (system notifications)</dd><dt>Memory</dt><dd>Kept until you delete it. Episodes keep summaries only.</dd></dl></div>';
    } else if (S.govTab === "model") {
      body = callout("warn", "info", "<b>Provider not chosen yet (decision D-01).</b> AgentOS works with any supported provider. Your API key is stored in the system keychain.");
    } else {
      body = '<div class="payload"><dl><dt>Credentials</dt><dd>System keychain (Windows Credential Manager)</dd><dt>Local service</dt><dd>127.0.0.1 only, new session token each launch</dd><dt>Audit chain</dt><dd>' +
        esc(S.chain.state === "verified" ? "Verified" : S.chain.state === "broken" ? "Broken at #" + S.chain.badSeq : "Not checked this session") + "</dd></dl></div>";
    }
    return { main: h + t + ro + body };
  };

  /* ---------- SCR-S1 Onboarding ---------- */
  S_.onboarding = function () {
    return { main: '<section class="panel" style="max-width:640px"><div class="panel-body"><span class="label">Welcome to AgentOS · first run</span>' +
      '<h1 class="screen-title">Set up this device</h1>' +
      '<label for="ob-name"><b>1 · Your profile</b></label><input class="edit-field" id="ob-name" value="Arjun Mehta"><span class="small muted">The first profile on a device is its Admin.</span>' +
      '<label for="ob-folder"><b>2 · Folder AgentOS may use</b></label><input class="edit-field" id="ob-folder" value="~/AgentOS-Sandbox/"><span class="small muted">Agents can only read and change files inside this folder.</span>' +
      '<label for="ob-key"><b>3 · AI model API key</b></label><input class="edit-field" id="ob-key" type="password" value="sample-key"><span class="small muted">Stored in your system keychain, never in files.</span>' +
      '<b>4 · Connect apps</b><div class="row"><button class="btn" data-action="connect" data-id="google">Connect Google</button><button class="btn" data-action="connect" data-id="slack">Connect Slack</button><span class="small muted">You can skip this.</span></div>' +
      '<div class="row" style="justify-content:flex-end"><button class="btn btn-primary" data-action="finish-onboarding">Finish</button></div></div></section>' };
  };

  /* ---------- Modals ---------- */
  AOS.modals = {
    connect: function (S, m) {
      if (m.id === "google") return '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="m-t"><h2 id="m-t">Connect Google Workspace</h2>' +
        "<p style=\"margin:0\">Your browser will open so you can sign in to Google. AgentOS asks only for:</p><p class=\"mono\" style=\"margin:0\">gmail.readonly, gmail.compose, calendar.readonly, calendar.events</p>" +
        '<p class="small muted" style="margin:0">Sending email and inviting people always needs your approval. (Prototype: no browser opens.)</p>' +
        '<div class="decision"><button class="btn" data-action="modal-close">Cancel</button><button class="btn btn-primary" data-action="connect-ok" data-id="google">Continue in browser</button></div></div>';
      return '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="m-t"><h2 id="m-t">Connect Slack</h2><label for="slack-token">Paste the bot token from your Slack app (it starts with xoxb-).</label>' +
        '<input type="password" id="slack-token" placeholder="xoxb-…" autocomplete="off">' +
        '<p class="small muted" style="margin:0">AgentOS will ask for: channels:read, channels:history, chat:write, users:read. Posting always needs your approval. The token is stored in your system keychain, never in files.</p>' +
        (m.error ? callout("danger", "warn", esc(m.error)) : "") + '<p class="small muted" style="margin:0">Prototype: any value starting with <span class="mono">xoxb-</span> is accepted; nothing is sent to Slack.</p>' +
        '<div class="decision"><button class="btn" data-action="modal-close">Cancel</button><button class="btn btn-primary" data-action="connect-ok" data-id="slack">Connect</button></div></div>';
    },
    confirm: function (S, m) {
      return '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="m-t"><h2 id="m-t">' + esc(m.title) + '</h2><p style="margin:0">' + esc(m.body) + "</p>" +
        '<div class="decision"><button class="btn" data-action="modal-close">Keep</button><button class="btn btn-danger" data-action="confirm-ok">' + esc(m.ok) + "</button></div></div>";
    },
    memory: function (S, m) {
      return '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="m-t"><h2 id="m-t">' + (m.id ? "Edit memory" : "Add memory") + "</h2>" +
        '<label for="mem-type">Type</label><select id="mem-type" class="inline">' + ["Preference", "Project", "Team", "Feedback"].map(function (t) { return "<option" + (m.memType === t ? " selected" : "") + ">" + t + "</option>"; }).join("") + "</select>" +
        '<label for="mem-content">What should AgentOS remember?</label><textarea class="edit-field" id="mem-content">' + esc(m.content || "") + "</textarea>" +
        (m.error ? callout("danger", "warn", esc(m.error)) : "") +
        '<div class="decision"><button class="btn" data-action="modal-close">Cancel</button><button class="btn btn-primary" data-action="mem-save">Save</button></div></div>';
    }
  };
})();
