# Regional API accounts bind during setup

Regional APIs reuse Atlas's apps transport, with fixed vendor maps for API bases and OAuth
authorities. Setup verifies the selected identity; Mailgun domain parameters and Desk orgId
headers come from that connection, while Zoho's token API origin must match its chosen authority.
Changing identity requires connecting again. This adds a region choice and Desk portal ID to
setup, but avoids turning model arguments, callback URLs or mutable settings into authority to
send credentials to another host or account. Desk's verified portal also stays in private token
state so refresh cannot lose its binding.
