# W-01 · Project Atlas sync

Use the Admin or a Member who owns the run. Prepare the synthetic notes, Google test calendar, two inboxes you control and a private Slack **#atlas-dev** channel. Add a short test conversation about pricing and launch timing. Share the test calendars if you want their availability included. [Setup instructions](../../README.md)

1. Open **Dashboard** and **Integrations**. Check the Google and Slack cards. In **Settings & Governance**, check that **Selected folders** points at the Atlas fixture. From the checkout you can also run `uv run python scripts/check_connectors.py` in `backend` and check its Google and Slack lines individually.
2. In **Command Center**, substitute the two controlled inbox addresses for the brackets and enter this goal.

   > Set up a 30-minute Project Atlas sync with [test address 1] and [test address 2] next week. Check calendar availability, summarise what changed in Slack #atlas-dev and my Atlas notes, email them the agenda and post it in Slack #atlas-dev.

3. Select **Plan**. Answer any clarification about the date or timezone. Inspect the calendar, file and Slack reads, the agenda step, and the three actions. If the plan proposes different recipients or a different channel, stop here. Select **Run plan** for the intended plan.
4. In **Execution Workspace**, open **Graph view** and inspect the independent reads. Confirm actual overlap from step start and finish times. Check the agenda against the returned notes and Slack discussion. Incomplete calendar access should be visible in the free/busy result.
5. In **Approvals**, inspect each request. Check the event time and attendees, email recipients and body, and Slack channel and text. For each correct payload, select **Approve…**, then **Approve and run** in the native dialog. Record the run ID and the three verification messages in the Workspace.
6. Open the Google test calendar, Gmail Sent and Slack history. Match each item to the approved payload and check for duplicates. Confirm the final report lists all three actions and their read-backs. Open **Audit Logs**, select the run to see its decision tree, then **Verify chain**. Record the displayed result.

**If a connector is down**, show the connection error and the blocked step. For an eligible failed read, reconnect in **Integrations**, reopen the run and select **Retry step**. If delivery is uncertain, inspect the destination before considering another action. To continue the presentation, run the files-only goal in the README and label it as a files-only demonstration. Record W-01 as blocked until all three actions are verified.
