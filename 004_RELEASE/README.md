# 004_RELEASE — finished mod builds, by version

Each subfolder here is a finished, shippable release of the text/font mod
— the actual deliverable this whole project produces for end users, not a
work-in-progress build. Built by `002_TEXT/003_build_and_deploy.py`; this
folder is where you copy the result to once a release is actually ready,
not where the script writes to automatically (that's
`000_WORK/build/text/`).

## Layout

Each version folder (e.g. `clever_play_ua_silent_hill_townfall_UA_0_4/`)
mirrors exactly what a player drops into their own game install:

```
clever_play_ua_silent_hill_townfall_UA_0_4/
├── README_UA.txt                              <- install instructions for the player
└── Townfall/Content/Paks/~mods/
    └── clever_play_ua_silent_hill_townfall_UA_0_4_P.pak(+.ucas/.utoc)
```

Only the audio dub is NOT bundled here — it's a loose-file `.bank`
replacement with a fundamentally different (non-pak) distribution
mechanism (FMOD reads banks directly, bypassing the pak/IoStore layer
entirely — see `003_AUDIO/README.md`), so it ships separately, not as part
of this release artifact.

## What does NOT belong here

Intermediate/backup pak builds from testing — those go to
`000_WORK/build/text/`. Only put a version folder here once it's the real
thing you're about to hand to a player.
