# Apply the remaining startup budget to each SSH probe

* Status: proposed

## Context

* OpenSSH connection setup timeouts do not cover the whole readiness command.

## Considered Options

* Rely on OpenSSH connection setup or the outer systemd service timeout.

## Decision Outcome

* Pass the remaining monotonic budget to the subprocess and check the
  deadline before accepting success.

## Consequences

* An SSH probe that times out ends readiness with the existing timeout error.
