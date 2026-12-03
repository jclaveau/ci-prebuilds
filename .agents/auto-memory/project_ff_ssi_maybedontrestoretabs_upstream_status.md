---
name: project_ff_ssi_maybedontrestoretabs_upstream_status
description: Where the `_maybeDontRestoreTabs ... __SSi is undefined` close bug (#369, fixed image-side in #370) stands upstream — PW closed it not-planned, Bugzilla has no bug, and Firefox main renamed the line our patch anchors on
metadata:
  type: project
---

State on 2026-12-03 of the bug #370 patches in `firefox/scripts/apply-and-build.sh`.

**Playwright: microsoft/playwright#43413, closed not_planned 2026-10-15 (yury-s).**
- Accepted cause: under `-silent` Juggler answers `Browser.enable` inside
  `final-ui-startup`, before BrowserGlue's `SessionStore.init()`; a window opened in
  that gap never gets `__SSi`. macOS spared (toolkit `closeWindow` skips the call).
- Reason for not planned: the only reliable repro patched `omni.ja`
  to spin the event loop; stock Firefox did not repro for them; natural rate about
  2/2250, Windows only; their fix (move Juggler's "startup done") touches every
  launch. The null-check fix was never addressed. Companion
  microsoft/playwright-browsers#2596 also closed (repo 404s for us).
- Since closing, 4 stock-Firefox reports, all Windows, with no maintainer reply:
  - Dyskal: 1 per ~60 launches, regressed in 1.58, has a pw:browser log; the
    window that fails is a mid-run `newPage` that stalled, not the startup one.
  - kyrakos5: about 1 per 2000 launches; `ignoreDefaultArgs: ['-silent']` closes
    it, at a cost of launch 0.52→1.87 s.
  - Two more Windows reports.
- Ours (#369) is Linux and mid-run (the 14th context), which is new evidence for them.

**Bugzilla: no bug.**
- Zero hits for `maybeDontRestoreTabs` in summaries or comments.
- Siblings of the same `this._windows[aWindow.__SSi] is undefined` class:
  - 1864827, NEW since 2023: `getClosedTabCountForWindow`, `_closedTabs`.
  - 897095 (2013) and 1228652 (2016): both fixed by correcting the caller
    (closed-window checks), not by null-checking.

**Firefox main** (2026-12) is still unguarded but now reads
`this.#windows[this.#windowIds.get(aWindow)]._maybeDontRestoreTabs = true;`.

**How to apply:**
- On the next PW Firefox bump, the #370 anchor assert fails the build; rewrite it
  for the `#windowIds` form.
- To push it upstream, a Bugzilla bug (Session Restore) for the null check, or a
  comment on #43413 with the Linux mid-run data. Each needs jean's go: it is posting.
