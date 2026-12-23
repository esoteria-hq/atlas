# A press drives only its own Mac

Compose runs on the user's server. Several Macs may be connected. For a spoken request such
as “open the Acme note here”, selecting the most recently active Mac could click in another
window on a different computer.

The desktop includes its own device id in `compose.submit` with a readable front window.
The engine requires the matching live Mac line and the same gateway device identity.
A private or blocked window, an invalid picture and an older client all retain ordinary
Compose without these tools. A pin belongs to one task in memory for up to ten minutes.
A replacement press, lost line or emergency stop prevents the previous run from acting.
A card may wake the same press. A reconnect with the same device id is a different line.

Use only the local connectors the user enabled on that Mac. Opening a press grants nothing.
App access uses the existing grant and bundle check. Compose works with open apps and refuses
password manager targets. Foreground control needs a click for this task, a live lease and a
new observation for each input. The same action checks and approval cards still apply.
Stop releases the lease and cancels outstanding work. The final task result also releases
the lease, keeping the next request independent.

For directions, describe the next visible control. For an explicit action, check the resulting
state and answer in the capsule. Mark computer actions so Tab cannot type a status report.
The WebSocket and fake helper cases live in `tests/api/test_ws_compose_computer.py`.

A pending app permission belongs to the spoken request that asked for it. Closing the
capsule or letting the card time out sends a stop for the original message. A new request
on the same connection and Mac withdraws the previous waiting app permission. If the capsule
disconnects, Apps goes away, the connection changes or the press expires, the server
also refuses a late approval, including Always allow. Opening the card in Approvals keeps
the live request available. A stopped request must never retry a click or scroll whose
result is uncertain.
