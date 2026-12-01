/* AgentOS design prototype: state, routing, actions and the scripted W-01 flow.
   Everything that "happens" here is scripted sample behaviour for design review.
   No network calls, no real agents, no real integrations. */
(function () {
  "use strict";
  var AOS = window.AOS;
  var ROUTES = ["dashboard", "command", "run", "graph", "approvals", "memory", "integrations", "audit", "governance", "onboarding"];
  var NAV = [
    ["dashboard", "Dashboard", "dashboard"], ["command", "Command Center", "command"], ["run", "Runs", "runs"],
    ["approvals", "Approvals", "approvals"], ["memory", "Memory", "memory"], ["integrations", "Integrations", "integrations"],
    ["audit", "Audit", "audit"], ["governance", "Settings & Governance", "settings"]
  ];
  var TERMINAL = ["succeeded", "rejected", "skipped", "cancelled"];
  var LOAD = Date.now(), BASE = 9 * 3600 + 39 * 60 + 30; // sample clock starts 09:39:30
  var S, timers = [], warned = {};
  var $ = function (id) { return document.getElementById(id); };

  /* ---------- clock, hashing, audit ---------- */
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function clock() {
    var t = BASE + Math.floor((Date.now() - LOAD) / 1000);
    return pad(Math.floor(t / 3600) % 24) + ":" + pad(Math.floor(t / 60) % 60) + ":" + pad(t % 60);
  }
  AOS.fmtLeft = function (expires) {
    var s = Math.max(0, Math.round((expires - Date.now()) / 1000));
    return Math.floor(s / 60) + ":" + pad(s % 60);
  };
  function fnv(str, seed) {
    var h = seed >>> 0;
    for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619) >>> 0; }
    return ("0000000" + h.toString(16)).slice(-8);
  }
  function sampleHash(str) { return fnv(str, 2166136261) + fnv(str, 3735928559); }
  function canon(e) { return [e.seq, e.time, e.actor, e.type, e.summary, e.run, e.step].join("|"); }
  function audit(actor, type, summary, run, step, time) {
    var prev = S.audit.length ? S.audit[S.audit.length - 1].hash : "genesis";
    var e = { seq: S.audit.length ? S.audit[S.audit.length - 1].seq + 1 : 1262, time: time || clock(), actor: actor, type: type, summary: summary, run: run || "", step: step || "" };
    e.hash = sampleHash(prev + canon(e));
    S.audit.push(e);
    if (step && S.run) { var st = stepById(step); if (st) { st.auditSeq = st.auditSeq || []; st.auditSeq.push(e.seq); } }
    if (S.chain.state === "verified") S.chain = { state: "unknown", count: 0, badSeq: null };
    return e;
  }
  AOS.auditAll = function (s) { return s.audit; };
  AOS.activity = function (s) { return s.audit.slice().reverse(); };
  function verifyChain() {
    var prev = "genesis";
    for (var i = 0; i < S.audit.length; i++) {
      var e = S.audit[i];
      if (sampleHash(prev + canon(e)) !== e.hash) { S.chain = { state: "broken", count: i, badSeq: e.seq }; return false; }
      prev = e.hash;
    }
    S.chain = { state: "verified", count: S.audit.length, badSeq: null };
    return true;
  }
  AOS.decisionTree = function (s) {
    var r = s.run, lines = ["goal.submitted", "└─ goal.interpreted (4 memories used)", "   └─ plan.created (9 steps, 3 approvals)"];
    r.steps.forEach(function (st, i) {
      var last = i === r.steps.length - 1, br = last ? "      └─ " : "      ├─ ";
      var tail = st.tier === "high" ? "governance: needs approval ─ approval " + (st.status === "succeeded" ? "✔ ─ tool ✔ ─ verify ✔" : st.status === "rejected" ? "✖ rejected" : st.status) :
        "governance: allowed ─ " + (st.status === "succeeded" ? "done ✔" : st.status);
      lines.push(br + st.id + " " + AOS.AGENTS[st.agent].name + " ─ " + tail);
    });
    return lines.join("\n");
  };

  /* ---------- state ---------- */
  function stepById(id) { return S.run && S.run.steps.filter(function (s) { return s.id === id; })[0]; }
  function apprById(id) { return S.approvals.filter(function (a) { return a.id === id; })[0]; }
  function isTerminal(st) { return TERMINAL.indexOf(st.status) > -1 || (st.status === "failed" && !st.retryable); }
  function isDead(st) { return ["rejected", "skipped", "cancelled"].indexOf(st.status) > -1 || (st.status === "failed" && !st.retryable); }
  function isFinal(r) { return r && ["succeeded", "partial", "failed", "cancelled"].indexOf(r.status) > -1; }
  function later(fn, ms) { var t = setTimeout(fn, ms); timers.push(t); }
  function clearTimers() { timers.forEach(clearTimeout); timers = []; }

  function reset(keep) {
    clearTimers();
    var role = keep && S ? S.role : "Member", ctl = keep && S ? S.controlsOpen : false;
    S = AOS.initialState();
    S.role = role; S.controlsOpen = ctl; S.editDraft = {};
    S.policySnapshot = JSON.stringify(S.policy);
    S.auditSeed.forEach(function (e) { audit(e.actor, e.type, e.summary, e.run, "", e.time); });
    S.route = routeFromHash();
  }

  /* ---------- toasts and announcements ---------- */
  function toast(kind, text, opts) {
    opts = opts || {};
    var t = { id: "t" + Math.random().toString(36).slice(2), kind: kind, text: text, actionLabel: opts.actionLabel, action: opts.action, sticky: opts.sticky, tag: opts.tag };
    S.toasts.push(t);
    if (!t.sticky) later(function () { dropToast(t.id); }, 6000);
    renderToasts();
  }
  function dropToast(id) { S.toasts = S.toasts.filter(function (t) { return t.id !== id; }); renderToasts(); }
  function announce(text, assertive) {
    var el = $(assertive ? "live-assertive" : "live-polite");
    el.textContent = ""; setTimeout(function () { el.textContent = text; }, 30);
  }

  /* ---------- run engine ---------- */
  function plan() {
    if (S.role === "Auditor" || !S.goal.trim()) return;
    clearTimers();
    S.approvals = []; S.run = null; S.feedback = null; S.failureUsed = false; S.selectedStep = null;
    S.cmd = { phase: "planning" };
    audit(AOS.PROFILES[S.role].name, "goal.submitted", '"' + S.goal.slice(0, 48) + (S.goal.length > 48 ? "…" : "") + '"', "RUN-0142");
    announce("Supervisor is reading your goal and checking memory");
    render();
    later(function () {
      if (/\b(pay|invoice|payment|transfer)\b/i.test(S.goal)) {
        S.cmd = { phase: "denied" };
        audit("Governance", "governance.decision", "Denied at plan time: financial action is Blocked", "RUN-0142");
        audit("Supervisor", "plan.rejected", "Plan needs a blocked action", "RUN-0142");
        announce("This plan can't run. Financial actions are blocked by policy.", true);
        render(); return;
      }
      var steps = S.template.steps().map(function (s) { s.status = "pending"; s.time = ""; return s; });
      S.run = { id: "RUN-0142", status: "ready", steps: steps, recoveries: 0, startedAt: "", started: 0,
        events: [{ time: clock(), text: "Understood the goal (4 memories used: Alex, Sam, Project Atlas, Alex's preference)" }, { time: clock(), text: "Made a 9-step plan; 3 actions will need your approval" }] };
      audit("Memory", "memory.read", "4 items used for planning", "RUN-0142");
      audit("Supervisor", "goal.interpreted", "Alex Chen, Sam Patel, next week, 30 min, #atlas-dev, Q3-notes", "RUN-0142");
      audit("Supervisor", "plan.created", "9 steps, 3 approvals needed", "RUN-0142");
      audit("Governance", "governance.decision", "Pre-check passed; S6, S7, S8 need approval", "RUN-0142");
      S.cmd = { phase: "ready" };
      announce("Plan ready: 9 steps, 3 approvals needed");
      render();
    }, 1200);
  }

  function runPlan() {
    var r = S.run; if (!r || r.status !== "ready") return;
    r.status = "running"; r.startedAt = clock(); r.started = Date.now();
    S.cmd = { phase: "started" };
    location.hash = "#run";
    advance();
  }

  function advance() {
    var r = S.run; if (!r || isFinal(r) || r.status === "ready") return;
    r.steps.forEach(function (s) {
      if (s.status !== "pending" && s.status !== "blocked") return;
      var deps = s.deps.map(stepById);
      if (s.afterAny) {
        if (deps.every(isTerminal)) startStep(s); else s.status = "blocked";
        return;
      }
      if (deps.some(isDead)) { s.status = "skipped"; audit("Supervisor", "step.skipped", s.id + " skipped: a step it needs didn't finish", r.id, s.id); return; }
      if (deps.every(function (d) { return d.status === "succeeded"; })) startStep(s); else s.status = "blocked";
    });
    updateRunStatus();
    render();
  }

  function startStep(s) {
    var r = S.run;
    s.time = clock();
    audit("Supervisor", "step.dispatched", s.id + " → " + AOS.AGENTS[s.agent].name, r.id, s.id);
    if (s.tier === "high") {
      s.status = "awaiting";
      createApproval(s);
      audit("Governance", "governance.decision", s.id + " " + s.tool + " is High-impact: needs approval", r.id, s.id);
      return;
    }
    s.status = "running";
    if (s.tool) audit(AOS.AGENTS[s.agent].name, "tool.called", s.tool, r.id, s.id);
    later(function () { finishStep(s); }, s.dur);
  }

  function finishStep(s) {
    var r = S.run; if (!r || r.status === "cancelled" || s.status !== "running") return;
    if (S.injectFailure && s.id === "S4" && !s.retried) {
      s.retried = true; s.status = "retrying"; r.recoveries++;
      audit("Executor", "retry.scheduled", "Google Calendar busy (HTTP 429); retry 1 of 2 in 1 s", r.id, s.id);
      render();
      later(function () { if (s.status !== "retrying") return; s.status = "running"; render(); later(function () { finishStep(s); }, 700); }, 1000);
      return;
    }
    if (S.injectFailure && s.id === "S2" && !S.failureUsed) {
      S.failureUsed = true; s.status = "failed"; s.retryable = true;
      s.error = { cls: "auth", msg: "Slack access has expired (invalid_auth). S3 and S4 are continuing." };
      S.integrations.forEach(function (i) { if (i.id === "slack") i.status = "expired"; });
      audit("Executor", "step.failed", "S2 failed: auth (Slack token expired)", r.id, s.id);
      audit("System", "integration.token_expired", "Slack token expired", r.id);
      toast("error", "S2 couldn't read #atlas-dev: Slack access has expired.", { actionLabel: "Reconnect", action: "reconnect-retry:S2" });
      announce("Step S2 failed. Slack access has expired.", true);
      advance(); return;
    }
    s.status = "succeeded";
    if (s.tool) audit(AOS.AGENTS[s.agent].name, "tool.result", s.result.slice(0, 70), r.id, s.id);
    if (s.tier === "write") audit("Executor", "verification.passed", s.id + " result readable", r.id, s.id);
    audit("Supervisor", "step.succeeded", s.id + " " + s.title, r.id, s.id);
    if (s.id === "S9") saveEpisode();
    announce(AOS.AGENTS[s.agent].name + " finished " + s.id + ": " + s.result);
    advance();
  }

  function createApproval(s) {
    var pl = S.template.payloads()[s.id];
    var a = { id: "APR-0" + S.apprSeq++, stepId: s.id, runId: S.run.id, kind: pl.kind, integration: pl.integration, action: pl.action + (pl.kind === "email" ? " to Alex and Sam" : pl.kind === "slack" ? " in #atlas-dev" : ": Atlas sync"),
      why: pl.why, fields: JSON.parse(JSON.stringify(pl.fields)), status: "pending", created: Date.now(), expires: Date.now() + S.approvalExpiry * 60000 };
    a.hash = "sample:" + sampleHash(JSON.stringify([a.runId, a.stepId, a.kind, a.fields]));
    S.approvals.push(a); s.approvalId = a.id;
    audit("Governance", "approval.requested", a.id + " " + s.tool + " (" + a.hash.slice(0, 11) + "…)", S.run.id, s.id);
    var n = S.approvals.filter(function (x) { return x.status === "pending"; }).length;
    S.toasts = S.toasts.filter(function (t) { return t.tag !== "appr"; });
    toast("warn", n + (n === 1 ? " action needs" : " actions need") + " your approval. (The app also shows a system notification.)", { actionLabel: "Review", action: "go:approvals", sticky: true, tag: "appr" });
    announce("New approval needed: " + a.action, true);
  }

  function approve(id) {
    var a = apprById(id), s = a && stepById(a.stepId);
    if (!a || a.status !== "pending" || S.role === "Auditor" || !s) return;
    var check = "sample:" + sampleHash(JSON.stringify([a.runId, a.stepId, a.kind, a.fields]));
    if (check !== a.hash) { toast("error", "This approval no longer matches the action. Nothing was done."); return; }
    a.status = "approved"; a.decidedAt = clock();
    audit(AOS.PROFILES[S.role].name, "approval.approved", a.id + " hash matched", a.runId, s.id);
    s.status = "executing"; render();
    later(function () {
      if (S.run.status === "cancelled") return;
      audit(AOS.AGENTS[s.agent].name, "tool.result", s.tool + " ok", a.runId, s.id);
      s.status = "verifying"; render();
      later(function () {
        if (S.run.status === "cancelled") return;
        s.status = "succeeded"; a.verified = true; s.result = resultFor(a);
        audit("Executor", "verification.passed", s.result.split(" · ")[1] || "verified", a.runId, s.id);
        toast("ok", s.result);
        advance();
      }, 600);
    }, 600);
    nextApproval(id);
    render();
  }

  /* The outcome text is built from the payload that was actually approved, so an edited action is reported as edited. */
  function resultFor(a) {
    var f = a.fields, n = function (v) { return String(v).split(",").filter(function (x) { return x.trim(); }).length; };
    if (a.kind === "event") return "Event created: " + f.when + " · verified in Google Calendar (" + n(f.attendees) + " attendee" + (n(f.attendees) === 1 ? "" : "s") + ")";
    if (a.kind === "email") return "Email sent to " + f.to + " · verified in Sent";
    return "Posted in " + f.channel + " · verified in channel history";
  }

  function reject(id, reason) {
    var a = apprById(id), s = a && stepById(a.stepId);
    if (!a || a.status !== "pending" || S.role === "Auditor") return;
    a.status = "rejected"; a.reason = reason; a.decidedAt = clock();
    s.status = "rejected"; s.reason = reason;
    S.rejecting = null;
    audit(AOS.PROFILES[S.role].name, "approval.rejected", a.id + (reason ? ' "' + reason + '"' : ""), a.runId, s.id);
    toast("info", "Rejected. Nothing was " + (a.kind === "email" ? "sent." : a.kind === "slack" ? "posted." : "created."));
    nextApproval(id);
    advance();
  }

  function nextApproval(id) {
    var next = S.approvals.filter(function (x) { return x.status === "pending" && x.id !== id; })[0];
    S.selectedApproval = next ? next.id : id;
    if (!next) S.toasts = S.toasts.filter(function (t) { return t.tag !== "appr"; });
  }

  var EMAIL = /^[^@\s,]+@[^@\s,]+\.[^@\s,]+$/;
  function saveEdit(id) {
    var a = apprById(id), d = S.editDraft; if (!a) return;
    var f = JSON.parse(JSON.stringify(a.fields));
    Object.keys(d).forEach(function (k) { f[k] = d[k]; });
    var list = function (v) { return String(v).split(",").map(function (x) { return x.trim(); }).filter(Boolean); };
    var err = "";
    if (a.kind === "email") {
      if (!list(f.to).length || !list(f.to).every(function (x) { return EMAIL.test(x); })) err = "Check the To field: each recipient must be a full email address, separated by commas.";
      else if (!f.subject.trim() || !f.body.trim()) err = "Subject and body can't be empty.";
    } else if (a.kind === "slack") {
      if (!/^#[a-z0-9._-]+$/.test(f.channel.trim())) err = "Channel must look like #channel-name.";
      else if (!f.text.trim()) err = "The message can't be empty.";
    } else if (!list(f.attendees).every(function (x) { return EMAIL.test(x); }) || !f.title.trim()) err = "Each attendee must be a full email address, and the event needs a title.";
    if (err) { S.editError = err; render(); return; }
    a.status = "invalidated";
    audit(AOS.PROFILES[S.role].name, "approval.invalidated", a.id + " replaced by an edit", a.runId, a.stepId);
    var n = { id: "APR-0" + S.apprSeq++, stepId: a.stepId, runId: a.runId, kind: a.kind, integration: a.integration, action: a.action, why: a.why, fields: f,
      status: "pending", created: Date.now(), expires: Date.now() + S.approvalExpiry * 60000, edited: true };
    n.hash = "sample:" + sampleHash(JSON.stringify([n.runId, n.stepId, n.kind, n.fields]));
    S.approvals.push(n); stepById(a.stepId).approvalId = n.id;
    audit("Governance", "approval.requested", n.id + " edited payload (" + n.hash.slice(0, 11) + "…)", n.runId, n.stepId);
    S.editing = null; S.editDraft = {}; S.editError = ""; S.selectedApproval = n.id;
    toast("info", "Saved. The old request was replaced. Review the new one before it runs.");
    render();
  }

  function expireAll() {
    var any = false;
    S.approvals.forEach(function (a) {
      if (a.status !== "pending") return;
      any = true; a.status = "expired"; a.expires = Date.now();
      var s = stepById(a.stepId); if (s) s.status = "expired";
      audit("Governance", "approval.expired", a.id + " expired; nothing was done", a.runId, a.stepId);
    });
    if (!any) { toast("info", "No pending approvals to expire."); return; }
    S.toasts = S.toasts.filter(function (t) { return t.tag !== "appr"; });
    toast("warn", "Pending approvals expired. Nothing was sent.");
    advance();
  }

  function requestAgain(id) {
    var a = apprById(id), s = a && stepById(a.stepId);
    if (!a || a.status !== "expired" || !s || s.status !== "expired") return;
    s.status = "awaiting"; createApproval(s); S.selectedApproval = s.approvalId;
    updateRunStatus(); render();
  }

  function skipStep(id) {
    var s = stepById(id); if (!s || isTerminal(s)) return;
    s.status = "skipped"; s.retryable = false;
    S.approvals.forEach(function (a) { if (a.stepId === id && a.status === "pending") a.status = "cancelled"; });
    audit(AOS.PROFILES[S.role].name, "step.skipped", id + " skipped by you", S.run.id, id);
    advance();
  }

  function retryAfterReconnect(id) {
    var s = stepById(id); if (!s || s.status !== "failed") return;
    s.status = "pending"; s.retryable = false; s.error = null; S.run.recoveries++;
    audit(AOS.PROFILES[S.role].name, "retry.scheduled", "Reconnected Slack; retrying " + id, S.run.id, id);
    advance();
  }

  function updateRunStatus() {
    var r = S.run; if (!r || isFinal(r) || r.status === "ready") return;
    var st = r.steps.map(function (s) { return s.status; });
    var has = function (x) { return st.indexOf(x) > -1; };
    if (has("awaiting")) r.status = "awaiting";
    else if (has("running") || has("executing") || has("verifying") || has("retrying")) r.status = "running";
    else if (r.steps.every(isTerminal)) finalize();
    else r.status = "attention";
  }

  function finalize() {
    var r = S.run, ok = r.steps.filter(function (s) { return s.status === "succeeded"; }).length;
    r.status = ok === r.steps.length ? "succeeded" : ok > 0 ? "partial" : "failed";
    var secs = Math.round((Date.now() - r.started) / 1000);
    r.duration = Math.floor(secs / 60) + "m " + pad(secs % 60) + "s";
    var label = { succeeded: "Succeeded", partial: "Partially succeeded", failed: "Failed" }[r.status];
    r.events[2] = { time: clock(), text: "Finished: " + label + " (" + ok + " of 9 steps done)" };
    audit("Supervisor", "run.completed", label + " · " + ok + " of 9 steps", r.id);
    S.toasts = S.toasts.filter(function (t) { return t.tag !== "appr"; });
    toast(r.status === "succeeded" ? "ok" : "warn", "RUN-0142 finished: " + label + ".", { actionLabel: "Open", action: "go:run" });
    announce("Run finished: " + label, true);
  }

  function saveEpisode() {
    var r = S.run, rej = r.steps.filter(function (s) { return s.status === "rejected"; }).map(function (s) { return s.id; });
    S.memory.unshift({ id: "MEM-0047", type: "Episode", content: "RUN-0142 Atlas sync: " + r.steps.filter(function (s) { return s.tier === "high" && s.status === "succeeded"; }).length +
      " of 3 actions done" + (rej.length ? "; rejected " + rej.join(", ") : "") + "; agenda from #atlas-dev and Q3-notes", source: "RUN-0142", used: 0, status: "active" });
    if (!S.memory.some(function (m) { return m.id === "MEM-0048"; }))
      S.memory.unshift({ id: "MEM-0048", type: "Preference", content: "Weekly Atlas sync works best on Tuesday mornings (London)", source: "RUN-0142", used: 0, status: "suggested" });
    audit("Memory", "memory.written", "1 episode, 1 suggestion (needs your confirmation)", r.id, "S9");
  }

  function cancelRun() {
    var r = S.run; if (!r || isFinal(r)) return;
    clearTimers();
    r.status = "cancelled";
    r.steps.forEach(function (s) { if (!isTerminal(s)) s.status = "cancelled"; });
    S.approvals.forEach(function (a) { if (a.status === "pending") a.status = "cancelled"; });
    audit(AOS.PROFILES[S.role].name, "run.cancel_requested", "Cancelled by you", r.id);
    audit("Supervisor", "run.completed", "Cancelled · nothing more will be sent", r.id);
    S.toasts = S.toasts.filter(function (t) { return t.tag !== "appr"; });
    toast("info", "RUN-0142 cancelled. Nothing more will be sent.");
  }

  /* ---------- rendering ---------- */
  function renderNav() {
    var pend = S.approvals.filter(function (a) { return a.status === "pending"; }).length;
    var warn = S.integrations.some(function (i) { return i.status === "expired"; });
    var cur = S.route === "graph" ? "run" : S.route;
    var p = AOS.PROFILES[S.role];
    $("rail").innerHTML = NAV.map(function (n) {
      var extra = n[0] === "approvals" && pend ? '<span class="nav-badge" aria-label="' + pend + ' pending">' + pend + "</span>" :
        n[0] === "integrations" && warn ? '<span class="nav-warn" aria-label="needs attention"></span>' : "";
      return '<a class="nav-item" href="#' + n[0] + '"' + (cur === n[0] ? ' aria-current="page"' : "") + ">" + AOS.ui.icon(n[2]) + '<span class="nav-text">' + n[1] + "</span>" + extra + "</a>";
    }).join("") + '<div class="rail-foot"><div class="profile"><span class="avatar" aria-hidden="true">' + p.initials + '</span><span class="profile-text"><b>' + AOS.ui.esc(p.name) +
      '</b><br><span class="small muted">' + S.role + "</span></span></div></div>";
    $("bell-count").textContent = pend ? String(pend) : "";
  }

  function renderToasts() {
    var ic = { ok: "check", warn: "clock", error: "warn", info: "info" }, col = { ok: "ok-ico", warn: "warn-ico", error: "bad-ico", info: "" };
    $("toasts").innerHTML = S.toasts.map(function (t) {
      return '<div class="toast" role="status">' + AOS.ui.icon(ic[t.kind], ' class="' + col[t.kind] + '"') + '<div class="t-body">' + AOS.ui.esc(t.text) +
        (t.actionLabel ? ' <button class="link" data-action="toast-act" data-id="' + t.id + '">' + AOS.ui.esc(t.actionLabel) + "</button>" : "") + "</div>" +
        '<button class="btn btn-ghost" data-action="toast-close" data-id="' + t.id + '" aria-label="Dismiss">' + AOS.ui.icon("x", ' width="14" height="14"') + "</button></div>";
    }).join("");
  }

  function renderControls() {
    var c = $("controls"); c.hidden = !S.controlsOpen;
    if (!S.controlsOpen) return;
    var st = S.screenState[S.route] || "normal";
    var theme = document.documentElement.getAttribute("data-theme") || "system";
    c.innerHTML = '<div class="row" style="justify-content:space-between"><h2>Prototype controls</h2><button class="btn btn-ghost" data-action="controls" aria-label="Close controls">' + AOS.ui.icon("x", ' width="16" height="16"') + "</button></div>" +
      '<p class="small muted" style="margin:0">For design review only. These controls aren\'t part of AgentOS.</p>' +
      '<button class="btn btn-primary" data-action="play">Play flagship flow (W-01)</button><button class="btn" data-action="reset">Reset sample data</button>' +
      '<div class="ctl"><label for="ctl-role" class="label">Role</label><select id="ctl-role">' + ["Admin", "Member", "Auditor"].map(function (r) { return "<option" + (S.role === r ? " selected" : "") + ">" + r + "</option>"; }).join("") + "</select></div>" +
      '<div class="ctl"><label for="ctl-state" class="label">Screen state (this screen)</label><select id="ctl-state">' + ["normal", "empty", "loading", "error"].map(function (r) { return '<option value="' + r + '"' + (st === r ? " selected" : "") + ">" + r[0].toUpperCase() + r.slice(1) + "</option>"; }).join("") + "</select></div>" +
      '<label class="switch small"><input type="checkbox" id="ctl-fail"' + (S.injectFailure ? " checked" : "") + "> Inject failures on next run (Slack token expired at S2, Calendar busy at S4)</label>" +
      '<button class="btn" data-action="expire">Expire pending approvals</button><button class="btn" data-action="tamper">Tamper with audit log</button>' +
      '<div class="ctl"><label for="ctl-theme" class="label">Theme</label><select id="ctl-theme">' + [["system", "System"], ["light", "Light"], ["dark", "Dark"]].map(function (t) { return '<option value="' + t[0] + '"' + (theme === t[0] ? " selected" : "") + ">" + t[1] + "</option>"; }).join("") + "</select></div>";
  }

  function render() {
    var fa = document.activeElement, fid = fa && fa.id, ss = null, se = null;
    try { ss = fa.selectionStart; se = fa.selectionEnd; } catch (e) { ss = null; }
    renderNav();
    var scr = AOS.screens[S.route] || AOS.screens.dashboard, out = scr(S);
    $("canvas").innerHTML = out.main;
    var ins = $("inspector");
    if (out.side) { ins.innerHTML = out.side; ins.hidden = false; } else { ins.innerHTML = ""; ins.hidden = true; }
    $("modal-root").innerHTML = S.modal ? '<div class="scrim" data-action="scrim">' + AOS.modals[S.modal.type](S, S.modal) + "</div>" : "";
    renderControls(); renderToasts();
    if (fid) {
      var el = $(fid);
      if (el && el !== document.activeElement) {
        el.focus({ preventScroll: true });
        if (ss != null && typeof el.setSelectionRange === "function") { try { el.setSelectionRange(ss, se); } catch (e) { /* not a text field */ } }
      }
    }
  }

  function routeFromHash() {
    var h = (location.hash || "").replace("#", "");
    return ROUTES.indexOf(h) > -1 ? h : "dashboard";
  }
  function onRoute() {
    S.route = routeFromHash();
    if (S.route === "approvals") S.toasts = S.toasts.filter(function (t) { return t.tag !== "appr"; });
    S.editing = null; S.rejecting = null; S.editError = "";
    render();
    var c = $("canvas"); c.focus({ preventScroll: true }); window.scrollTo(0, 0);
  }

  /* ---------- actions ---------- */
  var A = {
    go: function (el) { location.hash = "#" + el.dataset.route; },
    state: function (el) { S.screenState[S.route] = el.dataset.state; render(); },
    cmdk: function () { location.hash = "#command"; setTimeout(function () { var g = $("goal"); if (g) g.focus(); }, 30); },
    plan: plan,
    "run-plan": runPlan,
    "cancel-plan": function () { S.cmd = { phase: "idle" }; S.run = null; render(); },
    "clear-goal": function () { S.goal = ""; S.cmd = { phase: "idle" }; S.run = null; render(); var g = $("goal"); if (g) g.focus(); },
    example: function (el) {
      S.goal = ["Summarize #atlas-dev from this week and the notes in Q3-notes", AOS.GOAL_W01, "Pay invoice #42 to Northwind"][+el.dataset.i];
      S.cmd = { phase: "idle" }; render();
    },
    "select-step": function (el) { S.selectedStep = el.dataset.id; render(); },
    "select-step-graph": function (el) { S.selectedStep = el.dataset.id; location.hash = "#run"; },
    "close-step": function () { S.selectedStep = null; render(); },
    "open-approval": function (el) { S.selectedApproval = el.dataset.id; S.approvalTab = (apprById(el.dataset.id) || {}).status === "pending" ? "pending" : "decided"; location.hash = "#approvals"; if (S.route === "approvals") render(); },
    "select-approval": function (el) { S.selectedApproval = el.dataset.id; S.editing = null; S.rejecting = null; S.editError = ""; render(); },
    "appr-tab": function (el) { S.approvalTab = el.dataset.t; S.selectedApproval = null; render(); },
    approve: function (el) { approve(el.dataset.id); },
    reject: function (el) { S.rejecting = el.dataset.id; render(); var r = $("reject-reason"); if (r) r.focus(); },
    "reject-cancel": function () { S.rejecting = null; render(); },
    "reject-confirm": function (el) { var r = $("reject-reason"); reject(el.dataset.id, r ? r.value.trim().slice(0, 200) : ""); },
    edit: function (el) { S.editing = el.dataset.id; S.editDraft = {}; S.editError = ""; render(); },
    "edit-cancel": function () { S.editing = null; S.editDraft = {}; S.editError = ""; render(); },
    "edit-save": function (el) { saveEdit(el.dataset.id); },
    "request-again": function (el) { requestAgain(el.dataset.id); },
    "skip-step": function (el) { skipStep(el.dataset.id); },
    "reconnect-retry": function (el) { S.modal = { type: "connect", id: "slack", retry: el.dataset.id }; render(); var t = $("slack-token"); if (t) t.focus(); },
    "cancel-run": function () { S.modal = { type: "confirm", title: "Cancel RUN-0142?", body: "Pending approvals will be cancelled. Nothing more will be sent.", ok: "Cancel run", then: "cancel-run" }; render(); },
    connect: function (el) { S.modal = { type: "connect", id: el.dataset.id }; render(); var t = $("slack-token"); if (t) t.focus(); },
    "connect-ok": function (el) {
      var id = el.dataset.id, m = S.modal;
      if (id === "slack") {
        var v = ($("slack-token") || {}).value || "";
        if (!/^xoxb-\S{4,}$/.test(v.trim())) { m.error = "That token was rejected by Slack (invalid_auth). Check that it starts with xoxb- and was copied in full."; render(); return; }
      }
      S.integrations.forEach(function (i) { if (i.id === id) i.status = "connected"; });
      audit(AOS.PROFILES[S.role].name, "integration.connected", (id === "slack" ? "Slack" : "Google Workspace") + " connected; token stored in keychain");
      S.modal = null; toast("ok", (id === "slack" ? "Slack" : "Google Workspace") + " connected.");
      if (m && m.retry) retryAfterReconnect(m.retry); else render();
    },
    disconnect: function (el) { var id = el.dataset.id; S.modal = { type: "confirm", title: "Disconnect " + (id === "slack" ? "Slack" : "Google Workspace") + "?", body: "AgentOS will delete the token from your keychain. Runs that need it will stop and ask you to reconnect.", ok: "Disconnect", then: "disconnect:" + id }; render(); },
    "confirm-ok": function () {
      var then = S.modal.then; S.modal = null;
      if (then === "cancel-run") cancelRun();
      else if (then.indexOf("disconnect:") === 0) {
        var id = then.split(":")[1];
        S.integrations.forEach(function (i) { if (i.id === id) i.status = "none"; });
        audit(AOS.PROFILES[S.role].name, "integration.disconnected", id + " disconnected; token deleted from keychain");
        toast("info", "Disconnected.");
      } else if (then.indexOf("mem-delete:") === 0) {
        var mid = then.split(":")[1], idx = S.memory.findIndex(function (m) { return m.id === mid; });
        if (idx > -1) {
          S.lastDeleted = { item: S.memory[idx], idx: idx }; S.memory.splice(idx, 1);
          audit(AOS.PROFILES[S.role].name, "memory.deleted", mid + " deleted (content not kept in audit)");
          toast("info", "Memory deleted.", { actionLabel: "Undo", action: "undo-delete" });
        }
      }
      render();
    },
    "modal-close": function () { S.modal = null; render(); },
    scrim: function (el, ev) { if (ev.target === el) { S.modal = null; render(); } },
    "mem-type": function (el) { S.memoryType = el.dataset.t; render(); },
    "mem-confirm": function (el) { var m = S.memory.filter(function (x) { return x.id === el.dataset.id; })[0]; if (m) { m.status = "active"; audit(AOS.PROFILES[S.role].name, "memory.updated", m.id + " confirmed"); toast("ok", "Saved to memory."); } render(); },
    "mem-dismiss": function (el) { S.memory = S.memory.filter(function (x) { return x.id !== el.dataset.id; }); toast("info", "Suggestion dismissed."); render(); },
    "mem-edit": function (el) { var m = S.memory.filter(function (x) { return x.id === el.dataset.id; })[0]; if (!m) return; S.modal = { type: "memory", id: m.id, memType: m.type, content: m.content }; render(); },
    "add-memory": function () { S.modal = { type: "memory", id: null, content: "" }; render(); var c = $("mem-content"); if (c) c.focus(); },
    "mem-save": function () {
      var m = S.modal, content = ($("mem-content").value || "").trim(), type = $("mem-type").value;
      if (!content) { m.error = "Write what AgentOS should remember."; render(); return; }
      if (content.length > 500) { m.error = "Keep it under 500 characters."; render(); return; }
      if (/xox[bp]-|sk-[a-z0-9]{8,}|AIza[0-9A-Za-z_-]{10,}/.test(content)) { m.error = "That looks like a secret or token. AgentOS never stores credentials in memory."; render(); return; }
      var dup = S.memory.filter(function (x) { return x.id !== m.id && x.type === type && x.content.toLowerCase() === content.toLowerCase(); })[0];
      if (dup) { m.error = "AgentOS already remembers this (" + dup.id + ")."; render(); return; }
      if (m.id) { var it = S.memory.filter(function (x) { return x.id === m.id; })[0]; it.content = content; it.type = type; it.status = "active"; audit(AOS.PROFILES[S.role].name, "memory.updated", it.id + " edited (previous version kept)"); }
      else { var nid = "MEM-0" + (50 + S.memory.length); S.memory.unshift({ id: nid, type: type, content: content, source: "You", used: 0, status: "active" }); audit(AOS.PROFILES[S.role].name, "memory.written", nid + " added"); }
      S.modal = null; toast("ok", "Saved to memory."); render();
    },
    "mem-delete": function (el) { S.modal = { type: "confirm", title: "Delete this memory?", body: "AgentOS will stop using it in future plans. The audit log keeps only that it was deleted, not what it said.", ok: "Delete", then: "mem-delete:" + el.dataset.id }; render(); },
    "undo-delete": function () { var d = S.lastDeleted; if (d) { S.memory.splice(d.idx, 0, d.item); S.lastDeleted = null; audit(AOS.PROFILES[S.role].name, "memory.written", d.item.id + " restored (undo)"); toast("ok", "Restored."); } render(); },
    feedback: function (el) {
      S.feedback = el.dataset.v;
      S.memory.unshift({ id: "MEM-0049", type: "Feedback", content: "RUN-0142 marked " + (S.feedback === "up" ? "useful" : "not useful"), source: "RUN-0142", used: 0, status: "active" });
      audit(AOS.PROFILES[S.role].name, "memory.written", "Feedback on RUN-0142 saved", "RUN-0142");
      render();
    },
    "prepare-rec": function (el) { var r = S.recommendations.filter(function (x) { return x.id === el.dataset.id; })[0]; S.goal = r.goal; S.cmd = { phase: "idle" }; location.hash = "#command"; toast("info", "Goal filled in. Review it and press Plan. Nothing runs until you say so."); },
    "dismiss-rec": function (el) { S.recommendations = S.recommendations.filter(function (x) { return x.id !== el.dataset.id; }); toast("info", "Hidden for 7 days."); render(); },
    "verify-chain": function () { var ok = verifyChain(); if (ok) audit(AOS.PROFILES[S.role].name, "audit.chain_verified", S.chain.count + " events verified"); if (ok) S.chain = { state: "verified", count: S.audit.length, badSeq: null }; announce(ok ? "Audit chain verified" : "Audit chain broken at event " + S.chain.badSeq, !ok); render(); },
    "gov-tab": function (el) { S.govTab = el.dataset.t; render(); },
    "policy-save": function () {
      if ((S.screenState.governance || "normal") === "error") { toast("error", "Policy wasn't saved: the policy file is read-only. Nothing changed."); return; }
      S.policyVersion++; S.policyDirty = false; S.policySnapshot = JSON.stringify(S.policy);
      audit(AOS.PROFILES[S.role].name, "policy.changed", "Policy saved as v" + S.policyVersion); toast("ok", "Policy saved as v" + S.policyVersion + "."); render();
    },
    "policy-discard": function () { S.policy = JSON.parse(S.policySnapshot); S.policyDirty = false; render(); },
    "finish-onboarding": function () { toast("ok", "Profile created. You're the Admin of this device. (Prototype)"); location.hash = "#dashboard"; },
    controls: function () { S.controlsOpen = !S.controlsOpen; render(); },
    play: function () { reset(true); S.goal = AOS.GOAL_W01; location.hash = "#command"; render(); toast("info", "Flagship flow ready. Press Plan to start."); },
    reset: function () { reset(true); render(); toast("info", "Sample data restored."); },
    expire: expireAll,
    tamper: function () {
      var e = S.audit[3]; if (!e) return;
      e.summary = e.summary + " (edited outside AgentOS)"; S.chain = { state: "unknown", count: 0, badSeq: null };
      toast("warn", "Event #" + e.seq + " was changed directly in the file. Open Audit and verify the chain."); render();
    },
    "toast-close": function (el) { dropToast(el.dataset.id); },
    "toast-act": function (el) {
      var t = S.toasts.filter(function (x) { return x.id === el.dataset.id; })[0]; if (!t) return;
      dropToast(t.id);
      var p = t.action.split(":");
      if (p[0] === "go") location.hash = "#" + p[1];
      else if (p[0] === "reconnect-retry") A["reconnect-retry"]({ dataset: { id: p[1] } });
      else if (A[p[0]]) A[p[0]]({ dataset: {} });
    }
  };

  document.addEventListener("click", function (ev) {
    var el = ev.target.closest("[data-action]");
    if (!el || el.disabled) return;
    var fn = A[el.dataset.action];
    if (fn) { if (el.tagName === "A") ev.preventDefault(); fn(el, ev); }
  });
  document.addEventListener("keydown", function (ev) {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") { ev.preventDefault(); A.cmdk(); return; }
    if ((ev.ctrlKey || ev.metaKey) && ev.key === "Enter" && ev.target.id === "goal") { ev.preventDefault(); if (S.cmd.phase === "ready") runPlan(); else plan(); return; }
    if (ev.key === "Escape") {
      if (S.modal) { S.modal = null; render(); } else if (S.controlsOpen) { S.controlsOpen = false; render(); }
      else if (S.editing || S.rejecting) { S.editing = null; S.rejecting = null; render(); } else if (S.selectedStep) { S.selectedStep = null; render(); }
      return;
    }
    if ((ev.key === "Enter" || ev.key === " ") && ev.target.classList && ev.target.classList.contains("step")) { ev.preventDefault(); A["select-step"](ev.target); }
  });
  document.addEventListener("input", function (ev) {
    var t = ev.target;
    if (t.id === "goal") {
      S.goal = t.value; $("goal-count").textContent = t.value.length + " / 2000";
      var b = document.querySelector('[data-action="plan"]'); if (b) b.disabled = !t.value.trim() || S.role === "Auditor";
      if (S.cmd.phase === "ready" || S.cmd.phase === "denied") { S.cmd = { phase: "idle" }; S.run = null; render(); }
    } else if (t.dataset && t.dataset.edit) { S.editDraft[t.dataset.edit] = t.value; }
    else if (t.id === "mem-q") { S.memoryQuery = t.value; render(); }
  });
  document.addEventListener("change", function (ev) {
    var t = ev.target;
    if (t.id === "audit-type") { S.auditFilterType = t.value; render(); }
    else if (t.dataset && t.dataset.policy) { S.policy[+t.dataset.policy].tier = t.value; S.policyDirty = true; render(); }
    else if (t.id === "expiry") { S.approvalExpiry = +t.value; S.policyDirty = true; render(); }
    else if (t.id === "autorun") { S.autoRun = t.checked; S.policyDirty = true; render(); }
    else if (t.id === "ctl-role") { S.role = t.value; S.editing = null; S.rejecting = null; render(); }
    else if (t.id === "ctl-state") { S.screenState[S.route] = t.value; render(); }
    else if (t.id === "ctl-fail") { S.injectFailure = t.checked; toast("info", t.checked ? "Failures will be injected on the next run." : "Failure injection off."); }
    else if (t.id === "ctl-theme") {
      if (t.value === "system") document.documentElement.removeAttribute("data-theme"); else document.documentElement.setAttribute("data-theme", t.value);
      try { localStorage.setItem("aos-theme", t.value); } catch (e) { /* storage unavailable */ }
    }
  });
  window.addEventListener("hashchange", onRoute);

  setInterval(function () {
    document.querySelectorAll("[data-countdown]").forEach(function (el) { el.textContent = AOS.fmtLeft(+el.dataset.countdown); });
    S.approvals.forEach(function (a) {
      if (a.status !== "pending") return;
      var left = a.expires - Date.now();
      if (left <= 120000 && !warned[a.id]) { warned[a.id] = true; toast("warn", a.action + ": approval expires in 2 minutes."); }
      if (left <= 0) {
        a.status = "expired"; var s = stepById(a.stepId); if (s) s.status = "expired";
        audit("Governance", "approval.expired", a.id + " expired; nothing was done", a.runId, a.stepId); advance();
      }
    });
  }, 1000);

  try { var th = localStorage.getItem("aos-theme"); if (th && th !== "system") document.documentElement.setAttribute("data-theme", th); } catch (e) { /* storage unavailable */ }
  reset(false);
  render();
})();
