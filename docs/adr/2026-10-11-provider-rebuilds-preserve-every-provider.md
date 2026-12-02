# Upgrade providers atomically around the shipped rebuild

The merged Notion migration is immutable but rejects CRM providers and drops their metadata,
so two new migrations snapshot the original accounts, temporarily make CRM rows inactive with
collision-free keys, and restore the complete schema; `migrations/batches.json` declares the
three files as one transaction including their applied-name records. Explicit batches preserve
ordinary migrations’ independent transactions while ensuring failure leaves the original data
intact for deployment rollback, and WAL readers see the original or completed schema rather
than temporary placeholders. Tests cover both provider arrival orders, concurrent reads, complete
batch rollback, retry and restoration of legacy committed intermediate states.
