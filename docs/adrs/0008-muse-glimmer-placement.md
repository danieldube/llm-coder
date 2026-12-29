# Bind Muse Glimmer to the RTX PRO 4500 request

* Status: proposed

## Context

* The requested profile targets one RTX PRO 4500 Blackwell with defined RAM,
  vCPU, disk, and driver requirements.

## Considered Options

* Use the shared configuration values. Selecting the model could then carry
  over different resource sizes or attach a volume from another model.
* Put the requested placement and disk sizes in the profile.

## Decision Outcome

* Set the 32 GB RAM and eight vCPU minima, a 50 GB container disk, and a
  50 GB persistent disk at `/workspace`. Request a CUDA 13.0 placement floor
  and check driver 580 or newer before the Muse launcher starts vLLM.
* Include the optional CUDA floor in the saved fingerprint only when set.
  Existing profiles keep their current fingerprint and placement rules.
