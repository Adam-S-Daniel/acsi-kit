# CI

`ci.yml` runs the unit tests. It runs only when something the tests depend on
changes, so each file the tests read is listed in its path filter, and a test
next to that file's own tests checks that it is still listed.

`release.yml` runs when a version tag is pushed.
