# Atlas is licensed under Apache 2.0

Status: accepted (2026-12-04).

Atlas goes public as open source. Its own code and documentation were under the MIT License, and
its NOTICE file already names "Atlas" and "Esoteria" as Esoteria's trademarks. Strangers will send
pull requests, and Atlas reads users' mail, calendars and apps.

## Decision

- **Esoteria's own work in Atlas is under the Apache License, Version 2.0** (`LICENSE`, the
  license's text unchanged). Third-party material keeps its own terms (`THIRD_PARTY_NOTICES.md`).
- **A contribution comes in under the same license** (the license's section 5). Contributors sign
  no agreement.
- **`NOTICE` travels with every copy** (section 4): Esoteria's copyright and the trademark line.
- **The Docker image says so** (`org.opencontainers.image.licenses="Apache-2.0"`).

## Considered options

- **Keep MIT**: shorter, and every bit as free to use. It carries no patent grant from
  contributors, no patent termination for whoever sues over Atlas, and no rule that `NOTICE`
  goes with a copy.
- **A contributor agreement on top of Apache 2.0**: would let Esoteria offer Atlas under other
  terms later, at the cost of a step before every first pull request. Not needed for launch.

## Consequences

- Users and companies get a patent grant from everyone who contributes code.
- A changed copy has to mark the files it changed and carry `NOTICE`; the license gives no right
  to Esoteria's names or logos.
- Code under GPL version 2 only can't take in Atlas's code.
