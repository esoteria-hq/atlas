# Fit retained browsers to the initial cloud computer's memory

The initial EC2 cloud computer has 4 GB of RAM. During CRM acceptance, retained public task
displays left only 49,576 kB available and browser navigation/read failures recurred. Closing
the disposable test's displays and restarting restored 3,307,552 kB; the next single-browser
run retained 2,538,172 kB after reading the three official pricing pages.

Set the installed Linux service's existing `--browser-limit` to two. Keep its existing display
queue, inactive-display eviction, persistent profiles, execution leases and private control
fences. This trades simultaneous browser work for memory headroom without adding an automatic
data-deletion or private-control release path. The standalone CLI/library default stays four;
an operator can raise the installed limit after measuring a larger machine's workload.

This is a capacity bound, not a guarantee against a page exhausting memory. Record future
pressure and failures explicitly; do not treat a successful run on a clean machine as proof of
every concurrent workload or of hibernation recovery.
