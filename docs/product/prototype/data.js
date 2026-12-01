/* AgentOS design prototype: synthetic sample data only.
   Fictional people; e-mail addresses use the reserved example.com domain.
   Nothing here comes from or reaches a real account. */
(function () {
  "use strict";
  var AOS = (window.AOS = window.AOS || {});

  AOS.GOAL_W01 =
    "Set up a 30-minute Project Atlas sync with Alex and Sam next week. " +
    "Summarize what changed in #atlas-dev and the Q3 notes folder, email them the agenda, and post it in #atlas-dev.";

  AOS.PROFILES = {
    Admin: { name: "Arjun Mehta", initials: "AM" },
    Member: { name: "Daniel Okafor", initials: "DO" },
    Auditor: { name: "Tomás Rivera", initials: "TR" }
  };

  AOS.AGENTS = {
    supervisor: { name: "Supervisor", glyph: "Sv" },
    communication: { name: "Communication", glyph: "Cm" },
    scheduler: { name: "Scheduler", glyph: "Sc" },
    file: { name: "File & Data", glyph: "Fd" },
    research: { name: "Research", glyph: "Rs" },
    memory: { name: "Memory", glyph: "Me" },
    governance: { name: "Governance", glyph: "Gv" }
  };

  AOS.AGENDA_TEXT =
    "Hi Alex, Sam,\n\n" +
    "Agenda for our Project Atlas sync on Tue 8 Dec, 10:00–10:30 GMT (15:30–16:00 IST):\n\n" +
    "1. Beta blockers raised in #atlas-dev this week (3 open: login timeout, export crash, rate-limit banner)\n" +
    "2. Q3 retro follow-ups: 4 actions, 2 still unassigned (q3-retro.md)\n" +
    "3. Roadmap change: design review moved to 15 Dec (roadmap-q3.docx)\n" +
    "4. Open issues: 11 in open-issues.csv, 3 marked high priority\n" +
    "5. Decisions needed before the beta freeze\n\n" +
    "Sources are linked in the calendar invite.\n\nDaniel";

  function steps() {
    return [
      { id: "S1", agent: "memory", title: "Recall Atlas team and preferences", tool: "memory.search", tier: "read", deps: [], dur: 800,
        line: "Memory is looking up Project Atlas, Alex, Sam and their preferences",
        result: "Found 4 items: Alex Chen (London, prefers mornings), Sam Patel (Bengaluru), Project Atlas, last sync episode" },
      { id: "S2", agent: "communication", title: "Read #atlas-dev from the last 7 days", tool: "slack.read_channel_history", tier: "read", deps: ["S1"], dur: 2400,
        line: "Communication is reading #atlas-dev for the last 7 days",
        result: "Summarized 23 messages: 3 open beta blockers, design review moved, rate-limit fix merged" },
      { id: "S3", agent: "file", title: "Summarize Q3-notes/ (3 files)", tool: "files.search · files.read", tier: "read", deps: ["S1"], dur: 2600,
        line: "File & Data is reading q3-retro.md, roadmap-q3.docx and open-issues.csv",
        result: "3 files summarized: 4 retro follow-ups, 2 roadmap changes, 11 open issues (3 high)" },
      { id: "S4", agent: "scheduler", title: "Find 30-min slots for 3 people next week", tool: "calendar.query_freebusy", tier: "read", deps: ["S1"], dur: 1600,
        line: "Scheduler is checking Alex's, Sam's and your calendars for 7–11 Dec",
        result: "3 slots fit Alex's morning preference. Best: Tue 8 Dec 10:00 GMT (15:30 IST)" },
      { id: "S5", agent: "communication", title: "Write the agenda from S2 and S3", tool: "", tier: "none", deps: ["S2", "S3"], dur: 1200,
        line: "Communication is drafting a 5-item agenda with sources",
        result: "Agenda written: 5 items, 7 sources" },
      { id: "S6", agent: "scheduler", title: "Create event with Alex and Sam", tool: "calendar.create_event", tier: "high", deps: ["S4", "S5"], dur: 0,
        line: "Scheduler wants to send a calendar invitation",
        result: "Event created: Tue 8 Dec 10:00–10:30 GMT · verified in Google Calendar (2 attendees)" },
      { id: "S7", agent: "communication", title: "Email the agenda to Alex and Sam", tool: "gmail.send_message", tier: "high", deps: ["S4", "S5"], dur: 0,
        line: "Communication wants to send an email",
        result: "Email sent to Alex Chen and Sam Patel · verified in Sent" },
      { id: "S8", agent: "communication", title: "Post the agenda in #atlas-dev", tool: "slack.post_message", tier: "high", deps: ["S4", "S5"], dur: 0,
        line: "Communication wants to post in #atlas-dev",
        result: "Posted in #atlas-dev · verified in channel history" },
      { id: "S9", agent: "memory", title: "Save what happened", tool: "memory.write", tier: "write", deps: ["S6", "S7", "S8"], afterAny: true, dur: 800,
        line: "Memory is saving a summary of this run",
        result: "Saved 1 episode and 1 suggestion for you to confirm" }
    ];
  }

  function payloads() {
    return {
      S6: { kind: "event", integration: "Google Calendar", action: "Send a calendar invitation",
        why: "Creating an event with attendees sends invitations to 2 people.",
        fields: { title: "Project Atlas sync", when: "Tue 8 Dec 2026, 10:00–10:30 GMT (15:30–16:00 IST)",
          attendees: "alex.chen@example.com, sam.patel@example.com", description: "Agenda will be emailed separately. Organizer: daniel.okafor@example.com" } },
      S7: { kind: "email", integration: "Gmail", action: "Send an email",
        why: "Sends email to 2 people from your account.",
        fields: { from: "daniel.okafor@example.com", to: "alex.chen@example.com, sam.patel@example.com",
          subject: "Project Atlas sync: agenda (Tue 8 Dec)", body: AOS.AGENDA_TEXT } },
      S8: { kind: "slack", integration: "Slack", action: "Post a message",
        why: "Posts to #atlas-dev, where 14 people will see it.",
        fields: { workspace: "Atlas Labs (demo)", channel: "#atlas-dev",
          text: "Atlas sync is on Tue 8 Dec, 10:00 GMT / 15:30 IST. Agenda: beta blockers, Q3 retro follow-ups, roadmap change, open issues, decisions before the beta freeze. Details in your inbox." } }
    };
  }

  function memory() {
    return [
      { id: "MEM-0007", type: "Preference", content: "Alex prefers meetings 09:00–12:00 Europe/London", source: "You", used: 6, status: "active" },
      { id: "MEM-0012", type: "Team", content: "Alex Chen · Design Lead · London (Europe/London) · @alex · alex.chen@example.com", source: "You", used: 9, status: "active" },
      { id: "MEM-0013", type: "Team", content: "Sam Patel · Backend Engineer · reports to Daniel Okafor · Bengaluru (Asia/Kolkata) · @sam", source: "You", used: 9, status: "active" },
      { id: "MEM-0031", type: "Project", content: "Project Atlas: beta launch Q1 2027 · channel #atlas-dev · notes in Q3-notes/", source: "You", used: 7, status: "active" },
      { id: "MEM-0044", type: "Episode", content: "RUN-0141 Morning brief: 12 unread client emails, 3 need action; #support quiet", source: "RUN-0141", used: 1, status: "active" },
      { id: "MEM-0039", type: "Feedback", content: "Don't post agendas in #general", source: "RUN-0133", used: 2, status: "active" },
      { id: "MEM-0046", type: "Preference", content: "Daniel prefers agendas as 5 bullet points", source: "RUN-0138", used: 0, status: "suggested" }
    ];
  }

  function integrations() {
    return [
      { id: "google", name: "Google Workspace", logo: "G", status: "connected", account: "daniel.okafor@example.com",
        scopes: ["gmail.readonly", "gmail.compose", "calendar.readonly", "calendar.events"],
        tools: [["gmail.search_messages", "read"], ["gmail.get_message", "read"], ["gmail.create_draft", "write"], ["gmail.send_message", "high"],
          ["calendar.list_events", "read"], ["calendar.query_freebusy", "read"], ["calendar.create_event", "write/high"]] },
      { id: "slack", name: "Slack", logo: "S", status: "connected", account: "Atlas Labs (demo)",
        scopes: ["channels:read", "channels:history", "chat:write", "users:read"],
        tools: [["slack.list_channels", "read"], ["slack.read_channel_history", "read"], ["slack.post_message", "high"]] },
      { id: "files", name: "Local files", logo: "F", status: "connected", account: "~/AgentOS-Sandbox/Atlas (sandboxed)",
        scopes: ["Only this folder and its subfolders"],
        tools: [["files.search", "read"], ["files.read", "read"], ["files.extract", "read"], ["files.move", "write"], ["files.delete", "high"]] },
      { id: "web", name: "Web research", logo: "W", status: "connected", account: "Search provider configured",
        scopes: ["Public web pages over HTTPS"],
        tools: [["web.search", "read"], ["web.fetch", "read"]] }
    ];
  }

  function policy() {
    return [
      { tool: "gmail.send_message", integration: "Google", tier: "high", rule: "Always needs approval" },
      { tool: "calendar.create_event", integration: "Google", tier: "write/high", rule: "Needs approval when it has attendees" },
      { tool: "gmail.create_draft", integration: "Google", tier: "write", rule: "Audited, no approval" },
      { tool: "slack.post_message", integration: "Slack", tier: "high", rule: "Always needs approval" },
      { tool: "files.move", integration: "Local files", tier: "write", rule: "Audited, no approval" },
      { tool: "files.delete", integration: "Local files", tier: "high", rule: "Always needs approval" },
      { tool: "financial.*", integration: "—", tier: "blocked", rule: "Can't be changed in the MVP", locked: true }
    ];
  }

  function auditSeed() {
    return [
      { actor: "Arjun Mehta", type: "policy.changed", summary: "files.delete tier set to High-impact (v3 → v4)", run: "", time: "08:55:10" },
      { actor: "Daniel Okafor", type: "goal.submitted", summary: "\"Brief me on unread client emails and #support this week\"", run: "RUN-0141", time: "09:38:02" },
      { actor: "Supervisor", type: "plan.created", summary: "4 steps, all Read, no approvals", run: "RUN-0141", time: "09:38:05" },
      { actor: "Supervisor", type: "run.completed", summary: "Succeeded · 4 of 4 steps verified", run: "RUN-0141", time: "09:40:01" }
    ];
  }

  AOS.recommendations = function () {
    return [
      { id: "REC-1", text: "You prepare the Atlas sync every Monday", ask: "Prepare this week's Atlas sync?", goal: AOS.GOAL_W01 },
      { id: "REC-2", text: "You asked for a morning brief 4 times this week", ask: "Morning brief of client email and #support?",
        goal: "Brief me on unread client emails and #support this week." }
    ];
  };

  AOS.initialState = function () {
    return {
      role: "Member",
      route: "dashboard",
      screenState: {},
      injectFailure: false,
      failureUsed: false,
      goal: AOS.GOAL_W01,
      cmd: { phase: "idle" },
      run: null,
      approvals: [],
      apprSeq: 391,
      selectedApproval: null,
      approvalTab: "pending",
      editing: null,
      editError: "",
      rejecting: null,
      selectedStep: null,
      audit: [],
      auditSeed: auditSeed(),
      auditFilterType: "all",
      chain: { state: "unknown", count: 0, badSeq: null },
      memory: memory(),
      memoryType: "All",
      memoryQuery: "",
      integrations: integrations(),
      policy: policy(),
      policyVersion: 4,
      policyDirty: false,
      approvalExpiry: 15,
      autoRun: false,
      govTab: "policy",
      recommendations: AOS.recommendations(),
      toasts: [],
      modal: null,
      controlsOpen: false,
      lastDeleted: null,
      feedback: null,
      template: { steps: steps, payloads: payloads }
    };
  };
})();
