# Lessons

Format: [date] | what went wrong | rule to prevent it

[2026-12-14] | Work started on main; the coordinator then required one feature branch per milestone | One branch per milestone from the start (stacked if dependent), never commit to main, never push unless told; PR text in tasks/prs/<branch>.md
[2026-12-14] | An early freecadcmd probe without FREECAD_USER_HOME rewrote the user's real user.cfg | Always run freecadcmd/freecad for tests with FREECAD_USER_HOME=<scratch>/fchome
[2026-12-14] | freecadcmd could not import freecad.stencil_workbench when the script was just run from the repo | Run FreeCAD test scripts with `-M <repo>` (flat addon dir) so the namespace package is found
[2026-12-14] | The exit code of a FreeCAD test run was hidden by piping it into grep | Capture the exit code (`; echo exit=$?`) before filtering output
[2026-12-14] | Test Gerber macros named O and P collided with the standard aperture templates (IndexError) | Never name AM macros C, R, O or P in fixtures
[2026-12-14] | Exact-area asserts failed on inscribed arc polygons | Compare polygonised curves with a relative tolerance (POLY_REL), not exact analytic values
[2026-12-14] | Expected a smoke-test warning from intuition (area ratio) that the numbers did not produce | Compute the expected value from the fixture before writing the assertion
[2026-12-14] | 3D boolean cuts per hole made recompute slow (~2.4 s) | Cut openings and holes in 2D, extrude once; keep 3D booleans for features that are really 3D (label engraving, underside parts)
[2026-12-14] | FreeCAD Gui.Control.activeTaskDialog() returns a C++ wrapper, not the Python panel | Keep a class-level reference to the open Python panel when tests need to drive it
[2026-12-14] | A PR text claimed a pocket+pins export when the object had been reset to mode None earlier in the test | Check the object's state at the time of the check (and the numbers) before describing what a test covers
[2026-12-14] | Assumed PYTHONDONTWRITEBYTECODE also applies inside FreeCAD; its Python runs with ignore_environment=1 | Expect __pycache__ after FreeCAD runs (git-ignored) and clean it; do not document env vars FreeCAD ignores
[2026-12-14] | Expected "2 pads fewer" for overrides `U3#2=off, C8#1=-0.05`; only `=off` removes a pad, an offset only resizes it | Count only `=off` entries (a component name disables all its pads) when predicting ApertureCount
[2026-12-14] | Moving the board changed report warnings: pads exactly as wide as the min opening measure 0.8 +- 1e-14 depending on position, so `max_inset` falls on either side of 0 | When geometry moves, compare numbers exactly but expect threshold checks at exact boundaries to flip on float noise; report such boundaries instead of matching wording
[2026-12-14] | `ls filament | grep` missed Bambu presets in vendor subfolders (filament/P1P/...), so a test expected a missing Generic PETG preset for the P1P | Look presets up through the vendor index (BBL.json sub_path), never by listing one folder
[2026-12-14] | The Bambu Studio CLI ignores `inherits` in --load-settings and only reads *_full presets that the app does not ship, so a CLI-made project is not a reference for flattened presets | Flatten presets ourselves; treat a CLI slice as proof of the embedded values only, and read every override back from the gcode CONFIG_BLOCK
[2026-12-14] | Ran `git stash` while a FreeCAD smoke test ran in the background from the same checkout | Never stash, checkout or rebase while a test process reads the working tree
[2026-12-14] | A test expectation for the suggested compensation was written from intuition and contradicted the (correct) formula | Derive expected values from the model with the numbers written out in the test comment
