# Task Python uses distro analysis libraries

Install NumPy, pandas, Matplotlib and Pillow through the image's package manager on both
provision and update. Ordinary task `python3` can clean data and render charts without a
network install per task. Task-local environments remain available for additional packages.

The terminal sandbox mounts `/etc/alternatives` and `/etc/matplotlibrc` read-only alongside
the existing read-only system libraries. Debian and Ubuntu numerical-library symlinks under `/usr/lib` resolve through
this public package-selection directory; mounting `/usr` alone leaves NumPy's BLAS dependency
unloadable. Matplotlib's installed data likewise links to its public default configuration in
`/etc/matplotlibrc`. Keep the rest of `/etc` restricted to its existing explicit mounts. This grants
installed-package link resolution, without browser credentials, service configuration, additional
task files, X credentials or write access to the system libraries. The installed Linux conformance
check exercises default Python, data cleaning, grouped means and decoded PNG output in a fresh
task; the existing sandbox conformance continues to check private files and task isolation.
